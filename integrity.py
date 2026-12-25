"""Domain-separated HMACs and independent checkpoint verification."""

import hashlib, hmac, json, os, secrets, re
from pathlib import Path


def validate_tenant(name):
    if not isinstance(name, str) or not re.fullmatch("[a-z][a-z0-9-]{0,39}", name):
        raise ValueError("Invalid workspace identifier")
    return name


def load_key(path):
    source = os.environ.get("TRUSTGUARD_KEY_FILE")
    f = Path(source) if source else Path(str(path) + ".key")
    if not source and not f.exists():
        try:
            fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as stream:
                stream.write(secrets.token_bytes(32))
        except FileExistsError:
            pass
    key = f.read_bytes()
    if len(key) != 32:
        raise ValueError("Signing key must be 32 raw bytes")
    return key


def sign(key, domain, *fields):
    b = json.dumps(
        [domain, *fields], sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()
    return hmac.new(key, b, hashlib.sha256).hexdigest()


def valid(key, tag, domain, *fields):
    return (
        isinstance(tag, str)
        and tag.isascii()
        and hmac.compare_digest(tag, sign(key, domain, *fields))
    )


def verify_checkpoint(key, tenant, receipt, events):
    try:
        n = receipt["count"]
        if type(n) != int or not 0 <= n <= len(events) or tenant != receipt["tenant"]:
            return False
        if not valid(key, receipt["signature"], "anchor", tenant, n, receipt["head"]):
            return False
        head = "genesis"
        for i, event in enumerate(events):
            if event["previous"] != head:
                return False
            if i >= n or event.get("policy") == "v6":
                payload = dict(event)
                tag = payload.pop("mac", None)
                if payload.get("tenant") != tenant or not valid(
                    key, tag, "event", tenant, payload
                ):
                    return False
            head = hashlib.sha256(
                json.dumps(event, sort_keys=True).encode()
            ).hexdigest()
            if i + 1 == n and head != receipt["head"]:
                return False
        return n > 0 or receipt["head"] == "genesis"
    except (TypeError, KeyError, ValueError):
        return False


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(
        description="Check a saved checkpoint against a later chronological ledger export."
    )
    for arg in ["key_file", "tenant", "checkpoint", "ledger"]:
        p.add_argument(arg)
    a = p.parse_args()
    key = Path(a.key_file).read_bytes()
    ok = verify_checkpoint(
        key,
        a.tenant,
        json.loads(Path(a.checkpoint).read_text())["checkpoint"],
        json.loads(Path(a.ledger).read_text())["events"],
    )
    print("Verified anchored prefix" if ok else "Verification failed")
    raise SystemExit(0 if ok else 1)
