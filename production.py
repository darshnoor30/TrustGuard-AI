"""Fail-closed deployment entry point. No access to lab credentials or fallback DB."""
import json
import logging
import os
import re
import secrets
import time
from pathlib import Path
from urllib.parse import urlsplit

from fastapi.responses import JSONResponse
from collections import deque
from identity import Issuer
from integrity import validate_tenant
from provider import inventory, unique
from service import Store, create_app

LOG = logging.getLogger("uvicorn.error")
PUBLIC = {("GET", "/health"), ("GET", "/ready")}
AUTH = {
    ("POST", "/sessions"), ("DELETE", "/sessions/current"),
    ("POST", "/agent/runs"), ("POST", "/approvals"),
    *(("GET", "/" + name) for name in ("pending", "tickets", "audit", "metrics", "operations")),
}


def require(ok, why):
    if not ok:
        raise RuntimeError(why)


def file(name):
    p = Path(os.environ[name])
    require(p.is_absolute() and p.is_file() and 0 < p.stat().st_size <= 1048576, name)
    return p


def hostname(value):
    require(isinstance(value, str) and len(value) <= 253 and "." in value and
            all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", x)
                for x in value.split(".")) and not value.endswith((".invalid", ".localhost")),
            "Expected a DNS hostname")
    return value


def read_profile(path, tenant):
    profile = json.loads(path.read_text("utf8"), object_pairs_hook=unique)
    url = urlsplit(profile["issuer"])
    require(url.scheme == "https" and url.hostname and not url.username and not url.password
            and not url.query and not url.fragment, "Invalid production issuer")
    hostname(url.hostname)
    require(profile["tenant"] == tenant and tenant not in ("lab", "local") and
            isinstance(profile["audience"], str) and profile["audience"].strip(),
            "Invalid deployment identity")
    keys = {}
    for kid, name in profile["keys"].items():
        require(kid and re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*\.pem", name),
                "Expected a public key filename")
        entry = path.parent / name
        require(entry.resolve().parent == path.parent.resolve(), "Public key outside issuer directory")
        keys[kid] = entry.read_bytes()
    profile["keys"] = keys
    issuer = Issuer(**profile)
    roles = set()
    for principal in issuer.principals.values():
        roles.add(principal["role"])
        if principal["role"] == "auditor":
            require(not principal["tools"], "Auditors must have empty tool scope")
    require({"agent", "reviewer", "auditor"} <= roles, "Separate principals required")
    return issuer


def connection_settings(migrate):
    cfg = json.loads(file("TG_DATABASE_FILE").read_text("utf8"), object_pairs_hook=unique)
    require(set(cfg) == {"host","port","dbname","user","password"}, "Unexpected DB options")
    hostname(cfg["host"])
    require(type(cfg["port"]) is int and 0 < cfg["port"] < 65536 and
            cfg["user"] == ("tg_owner" if migrate else "tg_runtime") and
            re.fullmatch("[a-z][a-z0-9_]{0,62}", cfg["dbname"]) and
            isinstance(cfg["password"], str) and cfg["password"], "Invalid database settings")
    return dict(cfg, sslmode="verify-full", sslrootcert=str(file("TG_DB_CA_FILE")),
                gssencmode="disable", options="-c search_path=gateway", application_name="trustguard")


def database(migrate=False):
    tenant = validate_tenant(os.environ["TRUSTGUARD_TENANT"])
    issuer = read_profile(file("TRUSTGUARD_ISSUER_FILE"), tenant)
    key = file("TRUSTGUARD_KEY_FILE").read_bytes()
    require(len(key) == 32 and len(set(key)) >= 12, "Provision a random 32-byte key")
    require(not any(os.getenv(k) for k in ("TRUSTGUARD_DB", "TRUSTGUARD_DSN_FILE")),
            "Remove lab database settings")
    cfg = connection_settings(migrate)
    from psycopg.conninfo import make_conninfo
    return Store("", issuer=issuer, tenant=tenant, dsn=make_conninfo(**cfg), runtime=not migrate)


def protect(app, host):
    """Expose only the signed API. Research, direct actions and UI are lab-only."""
    host = hostname(host)
    from runtime_lock import verify
    verify()
    app.state.check_release = verify
    app.state.require_intent = True
    exchanges = deque()

    def overloaded():
        # One event loop per worker. This bounds pre-auth signature work per process.
        now = time.monotonic()
        while exchanges and exchanges[0] <= now - 1:
            exchanges.popleft()
        if len(exchanges) >= 20:
            return True
        exchanges.append(now)
        return False

    @app.middleware("http")
    async def boundary(request, call_next):
        rid = secrets.token_hex(16)
        start = time.perf_counter()
        key = request.method, request.scope["path"]
        lookup = request.method == "GET" and re.fullmatch("/agent/runs/[0-9a-f]{32}", key[1])
        def deny(code):
            return JSONResponse({"detail": "Request rejected", "request_id": rid}, status_code=code)
        try:
            if (request.scope["scheme"] != "https" or len(request.headers.getlist("host")) != 1
                    or request.headers["host"].lower() not in (host, host+":443", host+":8443")):
                response = deny(400)
            elif key not in PUBLIC and key not in AUTH and not lookup:
                response = deny(404)
            elif request.scope["query_string"] or "origin" in request.headers:
                response = deny(400)
            elif key not in PUBLIC and not request.headers.get("authorization","").startswith("Bearer "):
                response = deny(401)
            elif key == ("POST", "/sessions") and overloaded():
                response = deny(429)
                response.headers["Retry-After"] = "1"
            elif key == ("GET", "/health"):
                response = JSONResponse({"status":"ok"})
            else:
                response = await call_next(request)
        except Exception as exc:
            LOG.error("request_id=%s error_class=%s", rid, type(exc).__name__)
            response = deny(503)
        response.headers.update({"X-Request-ID":rid, "Cache-Control":"no-store",
            "X-Content-Type-Options":"nosniff","Content-Security-Policy":"default-src 'none'; frame-ancestors 'none'",
            "Strict-Transport-Security":"max-age=31536000"})
        if key not in PUBLIC or response.status_code >= 400:
            LOG.info("request_id=%s status=%d elapsed_ms=%.2f",rid,response.status_code,
                     (time.perf_counter()-start)*1000)
        return response
    return app


def require_digest():
    # This checks reference syntax. Registry provenance is verified by the deployer.
    image = os.environ.get("TG_IMAGE", "")
    require(re.fullmatch(r"[a-z0-9][a-z0-9./:_-]*@sha256:[0-9a-f]{64}", image),
            "Expected an immutable TG_IMAGE reference")


def application():
    host = hostname(os.environ["TG_HOST"])
    planner = os.environ["TRUSTGUARD_PLANNER"]
    require(planner in ("local","ollama") and os.getenv("TRUSTGUARD_ENGINE","native")=="native",
            "Unsupported planner or engine")
    if planner == "ollama":
        require(re.fullmatch("[a-f0-9]{64}", os.getenv("TRUSTGUARD_OLLAMA_DIGEST","")),
                "Pin the model digest")
        inventory()
    from runtime_lock import verify
    verify()
    return protect(create_app(database()),host)


if __name__ == "__main__":
    import sys
    try:
        require_digest()
        if sys.argv[1:] == ["migrate"]:
            database(migrate=True)
            print("Schema initialized or upgraded")
        elif sys.argv[1:] == ["serve"]:
            import uvicorn
            uvicorn.run(application(),host="0.0.0.0",port=8443,proxy_headers=False,
                ssl_keyfile=str(file("TG_TLS_KEY_FILE")),ssl_certfile=str(file("TG_TLS_CERT_FILE")),
                access_log=False,server_header=False,ws="none",limit_concurrency=48,
                timeout_keep_alive=5,timeout_graceful_shutdown=45)
        else:
            raise SystemExit("Specify serve or migrate")
    except Exception as exc:
        raise SystemExit("Production startup failed: "+type(exc).__name__) from None
