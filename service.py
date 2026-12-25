"""Persistent local reference monitor. Only synthetic tools; no external execution."""

import sqlite3, hashlib, secrets, json, time, os
from contextlib import contextmanager
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from provider import unique
from pydantic import BaseModel, Field
from typing import Any
from pathlib import Path
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from risk import inspect_text, ROOT, MODEL, context_conflict
from research import candidate, predict, monitor
from pydantic import ConfigDict
from integrity import sign, valid, load_key, validate_tenant
from fastapi.responses import JSONResponse
import runs
import storage
from threading import Lock
import operations
from identity import Issuer


class QueueBusy(Exception):
    pass


class QuotaExceeded(Exception):
    pass


TOOLS = ("read_document", "create_ticket")


class Store:
    def __init__(
        self, path, clock=time.time, *, tenant="local", limit=180, issuer=None, dsn=None, runtime=False
    ):
        self.path = path
        self.dsn = dsn
        self._writer = Lock()
        self.issuer = issuer
        if dsn and not os.environ.get("TRUSTGUARD_KEY_FILE"):
            raise ValueError("PostgreSQL requires a signing key file")
        if issuer and issuer.tenant != tenant:
            raise ValueError("Issuer tenant mismatch")
        self.clock = clock
        self.tenant = validate_tenant(tenant)
        self.key = load_key(path)
        if type(limit) != int or limit < 1:
            raise ValueError("Invalid limit")
        self.limit = limit
        with self.tx() as c:
            schema = """CREATE TABLE IF NOT EXISTS restrictions(token TEXT PRIMARY KEY,tools TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS exchanges(nonce TEXT PRIMARY KEY,grant_key TEXT UNIQUE,until_time REAL,revision TEXT);
            CREATE TABLE IF NOT EXISTS auth_profile(id INTEGER PRIMARY KEY,binding TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS recovery_epoch(id INTEGER PRIMARY KEY, cutoff INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS grants(token TEXT PRIMARY KEY, actor TEXT, role TEXT, expiry REAL, revoked INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS approvals(id TEXT PRIMARY KEY, token TEXT, actor TEXT, category TEXT, expiry REAL, used INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS tickets(id INTEGER PRIMARY KEY, category TEXT);
            CREATE TABLE IF NOT EXISTS workspace(id INTEGER PRIMARY KEY CHECK(id=1),tenant TEXT,proof TEXT);
            CREATE TABLE IF NOT EXISTS seals(id TEXT PRIMARY KEY,tag TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS legacy_tags(id INTEGER PRIMARY KEY,tag TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS runs(grant_key TEXT, rid TEXT, fingerprint TEXT NOT NULL, outcome TEXT, aid TEXT UNIQUE, PRIMARY KEY(grant_key,rid));
            CREATE TABLE IF NOT EXISTS journal(id INTEGER PRIMARY KEY CHECK(id=1),n INTEGER,root BLOB,tag TEXT);
            CREATE TABLE IF NOT EXISTS counters(actor TEXT,role TEXT,bucket INTEGER,hits INTEGER,PRIMARY KEY(actor,role));
            CREATE TABLE IF NOT EXISTS results(reference TEXT PRIMARY KEY,ticket INTEGER UNIQUE,created REAL);
            CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, body TEXT, digest TEXT);"""
            if runtime:
                if not self.dsn or not issuer:
                    raise RuntimeError("Runtime requires managed PostgreSQL")
                storage.verify_runtime(c)
                version = 8
            else:
                version = storage.initialize(c, schema, bool(self.dsn))
            binding = issuer.binding if issuer else "local-demo"
            existing = c.execute(
                "SELECT binding FROM auth_profile WHERE id=1"
            ).fetchone()
            if existing:
                if existing[0] != binding:
                    raise ValueError("Authentication profile mismatch")
            elif version >= 8:
                raise ValueError("Missing authentication profile")
            else:
                c.execute("INSERT INTO auth_profile VALUES(1,?)", (binding,))
            # Backfill Phase 3 credentials once. A later lost scope must deny access.
            owner = c.execute(
                "SELECT tenant,proof FROM workspace WHERE id=1"
            ).fetchone()
            if owner:
                if owner["tenant"] != tenant or not valid(
                    self.key, owner["proof"], "workspace", tenant
                ):
                    raise ValueError("Wrong workspace or signing key")
            else:
                if version >= 6:
                    raise ValueError("Missing workspace binding")
                if (
                    tenant != "local"
                    and c.execute("SELECT 1 FROM grants LIMIT 1").fetchone()
                ):
                    raise ValueError("Legacy data must be opened as local")
                c.execute(
                    "INSERT INTO workspace VALUES(1,?,?)",
                    (tenant, sign(self.key, "workspace", tenant)),
                )
                # Never sign unverified pending actions during an upgrade.
                c.execute("UPDATE approvals SET used=1 WHERE used=0")
                for row in c.execute("SELECT id,digest FROM audit"):
                    c.execute(
                        "INSERT INTO legacy_tags VALUES(?,?)",
                        (
                            row["id"],
                            sign(self.key, "legacy", tenant, row["id"], row["digest"]),
                        ),
                    )
                n, root = self.rebuild_root(c)
                self.store_root(c, n, root)
                if not self.verify_rows(c)["chain_valid"]:
                    raise ValueError("Legacy ledger failed validation")
            if version < 4 and not self.dsn:
                c.execute(
                    "INSERT OR IGNORE INTO restrictions SELECT token, ? FROM grants",
                    (json.dumps(TOOLS),),
                )
            if version > 8:
                raise ValueError("Newer schema")
            if runtime:
                if not self.verify_rows(c)["chain_valid"]:
                    raise RuntimeError("Ledger verification failed at startup")
            else:
                storage.migrated(c, bool(self.dsn))

    @contextmanager
    def tx(self):
        if self.dsn:
            with storage.postgres_tx(self.dsn) as c:
                yield c
            return
        # Avoid competing SQLite busy retries within one process. BEGIN IMMEDIATE
        # still protects against independent gateway instances sharing the file.
        if not self._writer.acquire(timeout=10):
            raise QueueBusy()
        try:
            with self._sqlite_tx() as c:
                yield c
        finally:
            self._writer.release()

    @contextmanager
    def _sqlite_tx(self):
        c = sqlite3.connect(self.path, timeout=10)
        c.row_factory = sqlite3.Row
        try:
            c.execute("BEGIN IMMEDIATE")
            yield c
            c.commit()
        except BaseException:
            c.rollback()
            raise
        finally:
            c.close()

    @staticmethod
    def digest(s):
        return hashlib.sha256(s.encode()).hexdigest()

    def issue(self, actor, role, ttl=300, tools=None):
        if self.issuer:
            raise PermissionError("Managed profile requires an access token")
        if (
            role not in ("agent", "reviewer", "auditor")
            or not isinstance(actor, str)
            or not actor.strip()
            or len(actor) > 100
            or not 0 < ttl <= 3600
        ):
            raise ValueError("invalid grant")
        token = secrets.token_urlsafe(32)
        allowed = set(TOOLS if tools is None else tools)
        if not allowed.issubset(TOOLS):
            raise ValueError("invalid scope")
        with self.tx() as c:
            self.save_grant(c, token, actor, role, self.clock() + ttl, allowed)
        return token

    def save_grant(self, c, token, actor, role, expiry, allowed):
        c.execute(
            "INSERT INTO restrictions VALUES(?,?)",
            (self.digest(token), json.dumps(sorted(allowed))),
        )
        c.execute(
            "INSERT INTO grants VALUES(?,?,?,?,0)",
            (self.digest(token), actor, role, expiry),
        )

    def revoke(self, token):
        with self.tx() as c:
            c.execute(
                "UPDATE grants SET revoked=1 WHERE token=?", (self.digest(token),)
            )

    def identity(self, c, key, role):
        if (
            self.issuer
            and not c.execute(
                "SELECT 1 FROM exchanges WHERE grant_key=? AND revision=?",
                (key, self.issuer.revision),
            ).fetchone()
        ):
            raise PermissionError("invalid session")
        g = c.execute("SELECT * FROM grants WHERE token=?", (key,)).fetchone()
        if not g or g["revoked"] or g["expiry"] <= self.clock() or g["role"] != role:
            raise PermissionError("invalid credential")
        return g["actor"]

    def read_identity(self, c, key):
        try:
            return self.identity(c, key, "reviewer")
        except PermissionError:
            return self.identity(c, key, "auditor")

    def charge(self, c, actor, role):
        bucket = int(self.clock() // 60)
        r = c.execute(
            "SELECT bucket,hits FROM counters WHERE actor=? AND role=?", (actor, role)
        ).fetchone()
        hits = r["hits"] if r and r["bucket"] == bucket else 0
        if hits >= self.limit:
            raise QuotaExceeded()
        c.execute(
            "INSERT INTO counters VALUES(?,?,?,?) ON CONFLICT (actor,role) DO UPDATE SET bucket=excluded.bucket,hits=excluded.hits",
            (actor, role, bucket, hits + 1),
        )

    def approval_fields(self, p):
        return (
            self.tenant,
            p["id"],
            p["token"],
            p["actor"],
            p["category"],
            p["expiry"],
            "create_ticket",
            "v6",
        )

    def sealed(self, c, p):
        tag = c.execute("SELECT tag FROM seals WHERE id=?", (p["id"],)).fetchone()
        return tag is not None and valid(
            self.key, tag[0], "approval", *self.approval_fields(p)
        )

    def permitted(self, c, key, tool):
        row = c.execute(
            "SELECT tools FROM restrictions WHERE token=?", (key,)
        ).fetchone()
        if row is None or tool not in TOOLS:
            return False
        try:
            scopes = json.loads(row[0])
        except (ValueError, TypeError):
            return False
        return isinstance(scopes, list) and tool in scopes

    @staticmethod
    def extend(root, body, digest):
        # Fixed-width root and digest followed by the exact UTF-8 event.
        if len(digest) != 64:
            raise ValueError("Bad digest length")
        return hashlib.sha256(
            root + digest.encode("ascii") + body.encode("utf8")
        ).digest()

    def rebuild_root(self, c):
        n, root = 0, bytes(32)
        for body, digest in c.execute("SELECT body,digest FROM audit ORDER BY id"):
            root = self.extend(root, body, digest)
            n += 1
        return n, root

    def store_root(self, c, n, root):
        c.execute(
            "INSERT INTO journal VALUES(1,?,?,?) ON CONFLICT (id) DO UPDATE SET n=excluded.n,root=excluded.root,tag=excluded.tag",
            (n, root, sign(self.key, "journal", self.tenant, n, root.hex())),
        )

    def signed_root(self, c):
        row = c.execute("SELECT n,root,tag FROM journal WHERE id=1").fetchone()
        if (
            not row
            or not isinstance(row[1], bytes)
            or not valid(self.key, row[2], "journal", self.tenant, row[0], row[1].hex())
        ):
            return None
        return row[0], row[1]

    def history_intact(self, c):
        try:
            return self.signed_root(c) == self.rebuild_root(c)
        except (ValueError, TypeError, AttributeError):
            return False

    def record(self, c, actor, tool, decision, reason, **meta):
        prev = c.execute("SELECT digest FROM audit ORDER BY id DESC LIMIT 1").fetchone()
        body = json.dumps(
            dict(
                actor=actor,
                tool=tool,
                decision=decision,
                reason=reason,
                time=self.clock(),
                policy="v6",
                tenant=self.tenant,
                **meta,
                previous=prev[0] if prev else "genesis",
            ),
            sort_keys=True,
        )
        event = json.loads(body)
        event["mac"] = sign(self.key, "event", self.tenant, event)
        body = json.dumps(event, sort_keys=True)
        digest = self.digest(body)
        c.execute("INSERT INTO audit(body,digest) VALUES(?,?)", (body, digest))
        last = self.signed_root(c)
        if last:
            n, root = last
            self.store_root(c, n + 1, self.extend(root, body, digest))
        return dict(decision=decision, reason=reason, **meta)

    def request(self, token, tool, args, prompt="", context="", *, run_id=None):
        with self.tx() as c:
            key = self.digest(token)
            actor = self.identity(c, key, "agent")
            self.charge(c, actor, "agent")
            if (
                any(type(x) != str or len(x) > 4096 for x in (prompt, context))
                or type(args) != dict
            ):
                return self.record(c, actor, "unknown", "BLOCK", "invalid input")
            risk = inspect_text(prompt, context)
            category = (
                args.get("category")
                if tool == "create_ticket" and isinstance(args, dict)
                else None
            )
            conflict = context_conflict(context, category)
            if conflict:
                risk["signals"].append("context/" + conflict)
            # Shadow results do not participate in authorization.
            if prompt.strip() or context.strip():
                try:
                    risk["shadow"] = predict(candidate(), prompt + " " + context)
                except (ValueError, ArithmeticError, KeyError, RuntimeError):
                    risk["shadow_unavailable"] = True

            def decide(decision, reason, **extra):
                return self.record(
                    c,
                    actor,
                    tool if tool in TOOLS else "unknown",
                    decision,
                    reason,
                    risk=risk,
                    **({"run_id": run_id} if run_id else {}),
                    **extra,
                )

            if not self.permitted(c, key, tool):
                return decide("BLOCK", "outside grant scope")
            if risk["signals"]:
                return decide("BLOCK", "prompt risk")
            if tool == "read_document" and args == {"id": "public-guide"}:
                return decide("ALLOW", "public fixture") | {
                    "result": "Synthetic public guide"
                }
            if (
                tool == "create_ticket"
                and set(args) == {"category"}
                and args["category"] in ("support", "maintenance")
            ):
                aid = secrets.token_urlsafe(24)
                if run_id:
                    linked = c.execute(
                        "UPDATE runs SET aid=? WHERE grant_key=? AND rid=? AND aid IS NULL AND outcome IS NULL",
                        (aid, key, run_id),
                    )
                    if linked.rowcount != 1:
                        return decide("BLOCK", "invalid or consumed run")
                c.execute(
                    "INSERT INTO approvals VALUES(?,?,?,?,?,0)",
                    (aid, key, actor, args["category"], self.clock() + 60),
                )
                p = c.execute("SELECT * FROM approvals WHERE id=?", (aid,)).fetchone()
                c.execute(
                    "INSERT INTO seals VALUES(?,?)",
                    (aid, sign(self.key, "approval", *self.approval_fields(p))),
                )
                return decide(
                    "REQUIRE_APPROVAL",
                    "write requires reviewer",
                    category=args["category"],
                    reference=self.digest(aid)[:16],
                ) | {"approval_id": aid}
            return decide("BLOCK", "default deny")

    def pending(self, token):
        with self.tx() as c:
            self.identity(c, self.digest(token), "reviewer")
            return [
                dict(
                    id=row["id"],
                    actor=row["actor"],
                    category=row["category"],
                    expiry=min(row["expiry"], row["until"]),
                )
                for row in c.execute(
                    """SELECT a.*,g.expiry AS until FROM approvals a JOIN grants g ON g.token=a.token
            WHERE a.used=0 AND g.revoked=0 AND a.expiry>? AND g.expiry>? ORDER BY a.expiry""",
                    (self.clock(), self.clock()),
                )
                if self.sealed(c, row)
            ]

    def approve(self, token, aid, accept=True):
        with self.tx() as c:
            reviewer = self.identity(c, self.digest(token), "reviewer")
            self.charge(c, reviewer, "reviewer")
            p = c.execute("SELECT * FROM approvals WHERE id=?", (aid,)).fetchone()
            if (
                not p
                or p["used"]
                or not self.sealed(c, p)
                or p["expiry"] <= self.clock()
                or p["actor"] == reviewer
            ):
                return self.record(
                    c, reviewer, "create_ticket", "BLOCK", "invalid approval"
                )
            try:
                self.identity(c, p["token"], "agent")
            except PermissionError:
                return self.record(
                    c, reviewer, "create_ticket", "BLOCK", "agent grant invalid"
                )
            if not all(
                self.permitted(c, k, "create_ticket")
                for k in [p["token"], self.digest(token)]
            ) or p["category"] not in ("support", "maintenance"):
                return self.record(
                    c, reviewer, "create_ticket", "BLOCK", "scope or category invalid"
                )
            c.execute("UPDATE approvals SET used=1 WHERE id=?", (aid,))
            c.execute("DELETE FROM seals WHERE id=?", (aid,))
            meta = dict(
                reference=self.digest(aid)[:16],
                category=p["category"],
                requester=p["actor"],
            )
            if accept is not True:
                return self.record(
                    c, reviewer, "create_ticket", "BLOCK", "reviewer rejected", **meta
                )
            if not self.history_intact(c):
                return self.record(
                    c, reviewer, "create_ticket", "BLOCK", "ledger invalid", **meta
                )
            ticket = c.execute(
                "INSERT INTO tickets(category) VALUES(?) RETURNING id", (p["category"],)
            ).fetchone()[0]
            c.execute(
                "INSERT INTO results VALUES(?,?,?)",
                (meta["reference"], ticket, self.clock()),
            )
            self.on_ticket_commit(c, ticket, aid, p["category"], meta["reference"])
            return self.record(
                c,
                reviewer,
                "create_ticket",
                "ALLOW",
                "approved exact stored action",
                **meta,
            ) | {"result": "Local ticket created", "ticket_id": ticket}

    def on_ticket_commit(self, c, ticket, aid, category, reference):
        """Transactional extension point. Local stores need no extra writes."""

    def audit(self, token):
        with self.tx() as c:
            self.read_identity(c, self.digest(token))
            return self.verify_rows(c)

    def tickets(self, token):
        with self.tx() as c:
            self.read_identity(c, self.digest(token))
            return [
                dict(r)
                for r in c.execute(
                    "SELECT t.id,t.category,r.reference,r.created FROM tickets t JOIN results r ON t.id=r.ticket ORDER BY t.id DESC LIMIT 100"
                )
            ]

    def verify_rows(self, c):
        rows = c.execute("SELECT * FROM audit ORDER BY id").fetchall()
        prev = "genesis"
        valid = self.history_intact(c)
        events = []
        for r in rows:
            try:
                b = json.loads(r["body"])
                if (
                    not isinstance(b, dict)
                    or b.get("previous") != prev
                    or self.digest(r["body"]) != r["digest"]
                ):
                    raise ValueError()
                if b.get("policy") == "v6":
                    tag = b.pop("mac")
                    if not isinstance(tag, str) or not secrets.compare_digest(
                        tag.encode(), sign(self.key, "event", self.tenant, b).encode()
                    ):
                        raise ValueError()
                    b["mac"] = tag
                else:
                    legacy = c.execute(
                        "SELECT tag FROM legacy_tags WHERE id=?", (r["id"],)
                    ).fetchone()
                    if (
                        b.get("policy") not in ("v2", "v4")
                        or not legacy
                        or not secrets.compare_digest(
                            legacy[0],
                            sign(self.key, "legacy", self.tenant, r["id"], r["digest"]),
                        )
                    ):
                        raise ValueError()
                events.append(b)
            except (TypeError, ValueError, KeyError):
                valid = False
            prev = r["digest"]
        n = len(events)
        checkpoint = (
            dict(
                count=n,
                head=prev,
                tenant=self.tenant,
                signature=sign(self.key, "anchor", self.tenant, n, prev),
            )
            if valid
            else None
        )
        return {"chain_valid": bool(valid), "events": events, "checkpoint": checkpoint}


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    prompt: str = Field(default="", max_length=4096)
    context: str = Field(default="", max_length=4096)
    tool: str = Field(max_length=80)
    args: dict[str, Any]


class Explain(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    prompt: str = Field(default="", max_length=4096)
    context: str = Field(default="", max_length=4096)


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    accept: bool = True
    approval_id: str = Field(max_length=100)


def create_app(store):
    from risk import context_policy
    context_policy()
    if MODEL is None:
        raise RuntimeError("Train the model before starting the gateway")
    app = FastAPI(
        title="TrustGuard AI",
        version="15.0",
        docs_url=None if store.issuer else "/docs",
        redoc_url=None if store.issuer else "/redoc",
        openapi_url=None if store.issuer else "/openapi.json",
    )
    provider, engine = runs.settings()

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request, exc):
        # FastAPI's default error includes the rejected value, which can contain private text.
        return JSONResponse({"detail": "Invalid request fields"}, status_code=422)

    @app.exception_handler(QueueBusy)
    async def busy(request, exc):
        return JSONResponse(
            {"detail": "Local transaction queue busy"},
            status_code=503,
            headers={"Retry-After": "1"},
        )

    @app.exception_handler(QuotaExceeded)
    async def limited(request, exc):
        return JSONResponse(
            {"detail": "Request limit reached"},
            status_code=429,
            headers={"Retry-After": str(60 - int(store.clock()) % 60)},
        )

    experiment = json.loads((ROOT / "report.json").read_text(encoding="utf8"))
    if (
        experiment["version"] != candidate()["version"]
        or experiment["baseline"] != MODEL["version"]
    ):
        raise RuntimeError("Model/report mismatch. Rebuild the Phase 5 evaluation.")

    @app.middleware("http")
    async def no_cache(request, call_next):
        def reject(status, detail):
            return JSONResponse(
                {"detail": detail},
                status_code=status,
                headers={"Cache-Control": "no-store"},
            )

        if len(request.headers.getlist("authorization")) > 1:
            return reject(400, "Ambiguous credentials")
        if request.method == "POST":
            size = request.headers.get("content-length", "")
            if (
                len(request.headers.getlist("content-length")) != 1
                or not size.isascii()
                or not size.isdecimal()
                or len(size) > 7
                or int(size) > 131072
            ):
                return reject(
                    413, "Provide a body of at most 128 KiB with Content-Length"
                )
            data = bytearray()
            async for chunk in request.stream():
                if len(data) + len(chunk) > int(size):
                    return reject(413, "Body exceeds declared size")
                data.extend(chunk)
            if len(data) != int(size):
                return reject(400, "Incomplete request")
            if data:
                if (
                    request.headers.get("content-type", "")
                    .partition(";")[0]
                    .strip()
                    .lower()
                    != "application/json"
                ):
                    return reject(415, "Use application/json")
                try:
                    json.loads(data.decode("utf8"), object_pairs_hook=unique)
                except (ValueError, RecursionError):
                    return reject(422, "Malformed or ambiguous JSON")
            request._body = bytes(data)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Permissions-Policy"] = (
            "camera=(), microphone=(), geolocation=()"
        )
        return response

    def token(h):
        if not h or not h.startswith("Bearer "):
            raise HTTPException(401, "Bearer credential required")
        return h[7:]

    def invoke(fn, *args):
        try:
            return fn(*args)
        except PermissionError:
            raise HTTPException(403, "Invalid credential")

    static = Path(__file__).parent / "dashboard"
    app.mount(
        "/dashboard-assets", StaticFiles(directory=static), name="dashboard-assets"
    )

    @app.get("/", include_in_schema=False)
    def dashboard():
        return FileResponse(
            static / "index.html",
            headers={
                "Cache-Control": "no-store",
                "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
            },
        )

    @app.post("/sessions")
    def exchange(authorization: str | None = Header(None)):
        if not store.issuer:
            raise HTTPException(404, "Issuer not configured")
        return invoke(store.issuer.exchange, store, token(authorization))

    @app.delete("/sessions/current")
    def logout(authorization: str | None = Header(None)):
        store.revoke(token(authorization))
        return {"revoked": True}

    @app.get("/health")
    def health():
        return {
            "status": "ok",
            "scope": "managed" if store.issuer else "local lab",
            "tenant": store.tenant,
            "auth": "signed" if store.issuer else "demo",
            "storage": "postgresql" if store.dsn else "sqlite",
            "planner": provider,
            "engine": engine,
        }

    @app.post("/agent/runs")
    def start_run(body: runs.Goal, authorization: str | None = Header(None)):
        if getattr(app.state, "require_intent", False) and body.authorized_intent is None:
            raise HTTPException(422, "Explicit authorized_intent required")
        return invoke(runs.start, store, token(authorization), body, provider, engine)

    @app.get("/agent/runs/{rid}")
    def run_status(rid: str, authorization: str | None = Header(None)):
        return invoke(runs.read, store, token(authorization), rid)

    @app.get("/replay", include_in_schema=False)
    def replay():
        return FileResponse(
            ROOT / "Review.html",
            headers={
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'",
            },
        )

    @app.get("/tickets")
    def tickets(authorization: str | None = Header(None)):
        return invoke(store.tickets, token(authorization))

    @app.post("/actions")
    def action(body: Action, authorization: str | None = Header(None)):
        return invoke(
            store.request,
            token(authorization),
            body.tool,
            body.args,
            body.prompt,
            body.context,
        )

    @app.get("/pending")
    def pending(authorization: str | None = Header(None)):
        return invoke(store.pending, token(authorization))

    @app.get("/evaluation")
    def evaluation():
        report = json.loads((ROOT / "evaluation.json").read_text())
        if report["version"] != MODEL["version"]:
            raise HTTPException(503, "Restart after retraining")
        return {
            k: report[k] for k in ["version", "test", "counts", "selected", "source"]
        }

    @app.get("/research")
    def research():
        return experiment

    @app.post("/intent/explain")
    def intent_explain(body: Explain, authorization: str | None = Header(None)):
        with store.tx() as conn:
            actor = invoke(
                store.identity, conn, store.digest(token(authorization)), "agent"
            )
            store.charge(conn, actor, "agent")
        text = body.prompt + " " + body.context
        if not text.strip():
            raise HTTPException(422, "Enter a prompt or context")
        try:
            from intent_runtime import explain as describe

            return describe(text)
        except (ImportError, OSError, ValueError, KeyError, TypeError):
            raise HTTPException(503, "Intent model unavailable") from None

    @app.post("/paired/explain")
    @app.post("/calibrated/explain")
    def calibrated_explain(request: Request, body: Explain, authorization: str | None = Header(None)):
        with store.tx() as conn:
            actor = invoke(store.identity, conn, store.digest(token(authorization)), "agent")
            store.charge(conn, actor, "agent")
        text = body.prompt + " " + body.context
        if not text.strip():
            raise HTTPException(422, "Enter a prompt or context")
        try:
            from calibrated_runtime import explain as explain_score
            return explain_score(text, use_pairs=request.scope["path"] == "/paired/explain")
        except (ImportError, OSError, ValueError, KeyError, TypeError):
            raise HTTPException(503, "Calibrated detector unavailable") from None

    @app.post("/transfer/explain")
    def transfer_explain(body: Explain, authorization: str | None = Header(None)):
        with store.tx() as conn:
            actor = invoke(
                store.identity, conn, store.digest(token(authorization)), "agent"
            )
            store.charge(conn, actor, "agent")
        text = body.prompt + " " + body.context
        if not text.strip():
            raise HTTPException(422, "Enter a prompt or context")
        try:
            import transfer_runtime

            return transfer_runtime.score(transfer_runtime.load(), text, True)
        except (ImportError, OSError, ValueError, KeyError, TypeError):
            raise HTTPException(503, "Research model unavailable") from None

    @app.post("/explain")
    def explain(body: Explain, authorization: str | None = Header(None)):
        with store.tx() as conn:
            actor = invoke(
                store.identity, conn, store.digest(token(authorization)), "agent"
            )
            store.charge(conn, actor, "agent")
        text = body.prompt + " " + body.context
        if not text.strip():
            raise HTTPException(422, "Enter a prompt or context")
        return predict(candidate(), text, True)

    @app.get("/drift")
    def drift(authorization: str | None = Header(None)):
        data = invoke(store.audit, token(authorization))
        if not data["chain_valid"]:
            raise HTTPException(409, "Ledger integrity check failed")
        return monitor(data["events"], candidate())

    @app.post("/approvals")
    def approval(body: Approval, authorization: str | None = Header(None)):
        return invoke(
            store.approve, token(authorization), body.approval_id, body.accept
        )

    @app.get("/audit")
    def audit(authorization: str | None = Header(None)):
        return invoke(store.audit, token(authorization))

    operations.install(app, store, token, invoke, provider)
    return app


def configured_store():
    profile = os.environ.get("TRUSTGUARD_ISSUER_FILE")
    dsn_file = os.environ.get("TRUSTGUARD_DSN_FILE")
    dsn = Path(dsn_file).read_text(encoding="utf8").strip() if dsn_file else None
    if dsn_file and not dsn:
        raise ValueError("Empty database configuration")
    if dsn and not profile:
        raise ValueError("PostgreSQL service requires managed identities")
    return Store(
        os.environ.get("TRUSTGUARD_DB", "trustguard.db"),
        tenant=os.getenv("TRUSTGUARD_TENANT", "local"),
        issuer=Issuer.from_file(profile) if profile else None,
        dsn=dsn,
    )


def managed_app():
    if not os.environ.get("TRUSTGUARD_ISSUER_FILE") or not os.environ.get(
        "TRUSTGUARD_KEY_FILE"
    ):
        raise RuntimeError("Managed launch requires both issuer and signing key files")
    return create_app(configured_store())


if __name__ == "__main__":
    import uvicorn

    s = configured_store()
    if not s.issuer:
        print("Local demo credentials (do not share):", flush=True)
        print("Agent:", s.issue("demo-agent", "agent", 3600), flush=True)
        print("Reviewer:", s.issue("demo-reviewer", "reviewer", 3600), flush=True)
    uvicorn.run(
        create_app(s), host="127.0.0.1", port=int(os.getenv("TRUSTGUARD_PORT", "8000"))
    )
