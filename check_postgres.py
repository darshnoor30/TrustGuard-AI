"""Integration check. Use only a disposable test database with schema privileges."""

from concurrent.futures import ThreadPoolExecutor
import os, tempfile, secrets
from pathlib import Path
import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo
from service import Store
from test_identity import SignedTests


def run():
    url = os.environ["TG_TEST_DSN"]
    name = "tg_test_" + secrets.token_hex(12)
    with (
        psycopg.connect(url, autocommit=True) as admin,
        tempfile.TemporaryDirectory() as tmp,
    ):
        key = Path(tmp) / "ledger.key"
        key.write_bytes(secrets.token_bytes(32))
        os.environ["TRUSTGUARD_KEY_FILE"] = str(key)
        schema = sql.Identifier(name)
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        try:
            SignedTests.setUpClass()
            fixture = SignedTests()
            issuer = fixture.profile()

            def connect():
                return Store(
                    "test",
                    tenant="lab",
                    issuer=issuer,
                    dsn=make_conninfo(url, options="-c search_path=" + name),
                )

            s = connect()
            agent = issuer.exchange(s, fixture.make())["token"]
            reviewer = issuer.exchange(s, fixture.make("tom"))["token"]
            aid = s.request(agent, "create_ticket", {"category": "support"})[
                "approval_id"
            ]
            with ThreadPoolExecutor(2) as pool:
                results = list(
                    pool.map(lambda _: s.approve(reviewer, aid)["decision"], range(2))
                )
            assert sorted(results) == ["ALLOW", "BLOCK"]
            reopened = connect()
            assert len(reopened.tickets(reviewer)) == 1
            assert reopened.audit(reviewer)["chain_valid"]
            print(
                "PASS | PostgreSQL signed sessions, concurrent approval, restart and audit"
            )
        finally:
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))


if __name__ == "__main__":
    run()
