"""Operator-only SQLite backup and restore. No network endpoint. Always use a fresh directory."""

import argparse, hashlib, hmac, json, os, sqlite3, tempfile, shutil, time
from contextlib import closing
from pathlib import Path
from identity import Issuer
from integrity import sign, valid
from service import Store, configured_store


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check(store, c):
    if c.execute("PRAGMA integrity_check").fetchall()[0][0] != "ok":
        raise ValueError("SQLite integrity failure")
    result = store.verify_rows(c)
    if not result["chain_valid"]:
        raise ValueError("Invalid ledger")
    workspace = c.execute("SELECT tenant,proof FROM workspace WHERE id=1").fetchone()
    if (
        not workspace
        or workspace[0] != store.tenant
        or not valid(store.key, workspace[1], "workspace", store.tenant)
    ):
        raise ValueError("Workspace mismatch")
    expected = {
        (e["reference"], e["category"])
        for e in result["events"]
        if e.get("policy") == "v6"
        and e["tool"] == "create_ticket"
        and e["decision"] == "ALLOW"
        and "reference" in e
    }
    actual = set(
        tuple(row)
        for row in c.execute(
            "SELECT results.reference,tickets.category FROM results JOIN tickets ON tickets.id=results.ticket"
        )
    )
    if (
        actual != expected
        or len(actual) != c.execute("SELECT count(*) FROM results").fetchone()[0]
        or len(actual) != c.execute("SELECT count(*) FROM tickets").fetchone()[0]
    ):
        raise ValueError("Ticket and receipt history disagree")
    return dict(checkpoint=result["checkpoint"], tickets=len(actual))


def backup(store, directory):
    if store.dsn or not store.issuer:
        raise ValueError("Managed SQLite only")
    directory.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        image = Path(tmp) / "snapshot.db"
        with (
            closing(
                sqlite3.connect(
                    Path(store.path).resolve().as_uri() + "?mode=ro", uri=True
                )
            ) as source,
            closing(sqlite3.connect(image)) as dest,
        ):
            source.backup(dest)
            dest.row_factory = sqlite3.Row
            facts = check(store, dest)
        meta = dict(
            format=1,
            tenant=store.tenant,
            created=int(time.time()),
            digest=sha(image),
            **facts,
        )
        tag = sign(store.key, "sqlite-snapshot", meta)
        image.replace(directory / "snapshot.db")
        (directory / "manifest.json").write_text(
            json.dumps(dict(meta=meta, tag=tag), indent=2), encoding="utf8"
        )
        return tag


def restore(directory, target, expected_tag):
    if os.getenv("TRUSTGUARD_DSN_FILE"):
        raise ValueError("PostgreSQL is not supported here")
    key = Path(os.environ["TRUSTGUARD_KEY_FILE"]).read_bytes()
    profile = Issuer.from_file(os.environ["TRUSTGUARD_ISSUER_FILE"])
    signed = json.loads((directory / "manifest.json").read_bytes())
    tag, meta = signed["tag"], signed["meta"]
    if (
        len(key) != 32
        or not valid(key, tag, "sqlite-snapshot", meta)
        or not hmac.compare_digest(tag, expected_tag)
    ):
        raise ValueError("Snapshot identity mismatch")
    tenant = os.getenv("TRUSTGUARD_TENANT", "local")
    if meta["format"] != 1 or meta["tenant"] != tenant or profile.tenant != tenant:
        raise ValueError("Snapshot configuration mismatch")
    target.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(dir=target) as tmp:
        staged = Path(tmp) / "restoring.db"
        shutil.copyfile(directory / "snapshot.db", staged)
        if not hmac.compare_digest(sha(staged), meta["digest"]):
            raise ValueError("Snapshot bytes changed")
        store = Store(str(staged), tenant=tenant, issuer=profile)
        with store.tx() as c:
            facts = check(store, c)
            if any(meta[k] != v for k, v in facts.items()):
                raise ValueError("Checkpoint mismatch")
            revoked = c.execute("UPDATE grants SET revoked=1 WHERE revoked=0").rowcount
            closed = c.execute("UPDATE approvals SET used=1 WHERE used=0").rowcount
            c.execute("DELETE FROM seals")
            now = int(store.clock())
            prev = c.execute("SELECT cutoff FROM recovery_epoch WHERE id=1").fetchone()
            if now < meta["created"] or (prev and now < prev[0]):
                raise ValueError("Clock precedes backup")
            c.execute(
                "INSERT INTO recovery_epoch VALUES(1,?) ON CONFLICT(id) DO UPDATE SET cutoff=excluded.cutoff",
                (now,),
            )
            store.record(
                c,
                "operator",
                "restore",
                "ALLOW",
                "Verified SQLite snapshot restored",
                revoked=revoked,
                closed=closed,
                prior_head=facts["checkpoint"]["head"],
            )
            check(store, c)
        final = target / "restored.db"
        # Windows rename fails if the destination exists. POSIX link gives the
        # same no-clobber behavior without a check-then-rename race.
        if os.name == "nt":
            staged.rename(final)
        else:
            os.link(staged, final)
    return dict(
        database=str(final),
        revoked=revoked,
        closed=closed,
        tickets=facts["tickets"],
        cutoff=now,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    create = sub.add_parser("backup")
    create.add_argument("destination", type=Path)
    recover = sub.add_parser("restore")
    recover.add_argument("snapshot", type=Path)
    recover.add_argument("target", type=Path)
    recover.add_argument("--expected-tag", required=True)
    args = parser.parse_args()
    if args.action == "backup":
        if (
            os.getenv("TRUSTGUARD_DSN_FILE")
            or not all(
                os.getenv(k)
                for k in [
                    "TRUSTGUARD_KEY_FILE",
                    "TRUSTGUARD_ISSUER_FILE",
                    "TRUSTGUARD_DB",
                ]
            )
            or not Path(os.environ["TRUSTGUARD_DB"]).is_file()
        ):
            parser.error(
                "Set managed SQLite environment variables and use an existing database"
            )
        print(backup(configured_store(), args.destination))
    else:
        print(json.dumps(restore(args.snapshot, args.target, args.expected_tag)))
