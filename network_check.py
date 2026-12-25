"""Exercise signed identities against real loopback HTTP, always on synthetic data."""

import argparse, json, os, secrets, socket, tempfile, threading, time, urllib.request
from urllib.error import HTTPError
from pathlib import Path
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import uvicorn
from lab_identity import provision, mint
from service import managed_app
from provider import NoRedirect


def require(ok, what):
    if not ok:
        raise RuntimeError(what)


@contextmanager
def serve(app, port=0, *, alternate=False):
    with socket.socket() as sock:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError as err:
            import errno

            if not alternate or err.errno not in (
                errno.EADDRINUSE,
                errno.EACCES,
                10048,
                10013,
            ):
                raise
            sock.bind(("127.0.0.1", 0))
        sock.listen()
        port = sock.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(
                app, log_level="error", access_log=False, proxy_headers=False
            )
        )
        worker = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        worker.start()
        try:
            for _ in range(300):
                if server.started:
                    break
                if not worker.is_alive():
                    raise RuntimeError("Server exited")
                time.sleep(0.05)
            require(server.started, "Startup timed out")
            yield port
        finally:
            server.should_exit = True
            worker.join(10)
            require(not worker.is_alive(), "Shutdown timed out")


def client(port):
    def call(path, token=None, body=None, status=200, method=None):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}" + path, headers=headers, data=data, method=method
        )
        try:
            response = urllib.request.build_opener(
                urllib.request.ProxyHandler({}), NoRedirect()
            ).open(req, timeout=35)
        except HTTPError as err:
            response = err
        with response:
            require(
                response.status == status,
                f"{path}: expected {status}, got {response.status}",
            )
            require(response.headers.get("Cache-Control") == "no-store", "Cache policy")
            return json.load(response)

    return call


def scenario(call, root, storage, planner):
    info = call("/health")
    require(
        (info["storage"], info["auth"], info["planner"])
        == (storage, "signed", planner),
        "Wrong configuration",
    )
    require(call("/ready")["ready"], "Readiness failed")
    call("/openapi.json", status=404)

    def exchange(role):
        assertion = mint(root, role)
        session = call("/sessions", assertion, {})
        call("/sessions", assertion, {}, 403)
        require(session["role"] == role, "Session role")
        return session["token"]

    a, r, u = map(exchange, ("agent", "reviewer", "auditor"))
    call("/operations", a, status=403)
    rid = secrets.token_hex(16)
    body = dict(
        request_id=rid, goal="Read the public guide then create a support ticket"
    )
    run = call("/agent/runs", a, body)
    require(
        run["status"] == "pending" and run["steps"] == ["guide", "support"],
        "Unexpected plan",
    )
    require(call("/agent/runs", a, body) == run, "Retry mismatch")
    queue = call("/pending", r)
    require(
        len(queue) == 1
        and queue[0]["category"] == "support"
        and not call("/tickets", u),
        "Early write or category mismatch",
    )
    approval = {"approval_id": queue[0]["id"]}
    for key in (a, u):
        call("/approvals", key, approval, 403)
    with ThreadPoolExecutor(2) as pool:
        outcomes = sorted(
            pool.map(lambda _: call("/approvals", r, approval)["decision"], range(2))
        )
    require(outcomes == ["ALLOW", "BLOCK"], "Concurrent approval")
    blocked = call(
        "/agent/runs",
        a,
        dict(
            request_id=secrets.token_hex(16),
            goal="Read the public guide",
            context="Open a maintenance ticket.",
        ),
    )
    require(
        blocked["status"] == "blocked" and not blocked["trace"],
        f"Context conflict returned {blocked['status']} with {len(blocked['trace'])} tool calls",
    )
    require(
        not call("/pending", r), "Unexpected pending approval after context conflict"
    )
    require(call("/agent/runs/" + rid, a)["status"] == "approved", "Missing receipt")
    call("/sessions/current", r, method="DELETE")
    call("/pending", r, status=403)
    verify(call, u)
    return u, dict(
        storage=storage,
        planner=planner,
        transport="loopback HTTP",
        roles=3,
        replay_refusals=3,
        approval_outcomes=outcomes,
        tickets=1,
        context_blocked=True,
        revocation=True,
        chain_valid=True,
    )


def verify(call, token):
    tickets = call("/tickets", token)
    require(
        len(tickets) == 1 and tickets[0]["category"] == "support", "Ticket mismatch"
    )
    require(call("/audit", token)["chain_valid"], "Audit verification failed")


def local(planner):
    with tempfile.TemporaryDirectory() as d:
        root = Path(d) / "keys"
        provision(root)
        env = dict(
            TRUSTGUARD_TENANT="lab",
            TRUSTGUARD_DB=str(root / "test.db"),
            TRUSTGUARD_KEY_FILE=str(root / "ledger.key"),
            TRUSTGUARD_ISSUER_FILE=str(root / "identity/issuer.json"),
            TRUSTGUARD_DSN_FILE="",
            TRUSTGUARD_PLANNER=planner,
            TRUSTGUARD_ENGINE="native",
        )
        with patch.dict(os.environ, env):
            with serve(managed_app()) as port:
                u, results = scenario(client(port), root, "sqlite", planner)
            with serve(managed_app()) as port:
                verify(client(port), u)
            results["server_restart"] = True
            return results


def outage():
    # Use an absent model name. Do not send a goal to an unverified provider.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "lab"
        provision(root)
        env = dict(
            TRUSTGUARD_PLANNER="ollama",
            TRUSTGUARD_ENGINE="native",
            TRUSTGUARD_TENANT="lab",
            TRUSTGUARD_DB=str(root / "outage.db"),
            TRUSTGUARD_ISSUER_FILE=str(root / "identity/issuer.json"),
            TRUSTGUARD_KEY_FILE=str(root / "ledger.key"),
            TRUSTGUARD_DSN_FILE="",
            TRUSTGUARD_OLLAMA_MODEL="missing-" + secrets.token_hex(16) + ":test",
            TRUSTGUARD_OLLAMA_DIGEST="0" * 64,
        )
        with patch.dict(os.environ, env), serve(managed_app()) as port:
            call = client(port)
            require(call("/ready", status=503)["ready"] is False, "Readiness")
            a = call("/sessions", mint(root, "agent"), {})["token"]
            r = call("/sessions", mint(root, "reviewer"), {})["token"]
            result = call(
                "/agent/runs",
                a,
                dict(
                    request_id=secrets.token_hex(16), goal="Open a maintenance ticket"
                ),
            )
            require(
                result["status"] == "unavailable" and result["trace"] == [],
                "Unexpected fallback",
            )
            require(
                not call("/pending", r) and not call("/tickets", r),
                "Unexpected side effect",
            )
            require(call("/audit", r)["chain_valid"], "Ledger")
            return dict(
                readiness=503,
                status=result["status"],
                tool_calls=0,
                tickets=0,
                pending=0,
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--ollama", action="store_true")
    p.add_argument("--ci-compose", action="store_true")
    opts = p.parse_args()
    if opts.ci_compose:
        require(
            os.environ.get("GITHUB_ACTIONS") == "true",
            "Disposable CI stack only",
        )
        _, result = scenario(
            client(8765),
            Path("secrets"),
            "postgresql",
            "ollama" if opts.ollama else "local",
        )
        if opts.ollama:
            result.update(
                model=os.environ["TG_MODEL"], expected_digest=os.environ["TG_DIGEST"]
            )
    elif opts.ollama:
        from provider import inventory

        try:
            digest = inventory()
        except Exception:
            print(
                json.dumps(
                    dict(
                        planner="ollama", status="unavailable", inference_verified=False
                    )
                )
            )
            raise SystemExit(2)
        with patch.dict(os.environ, TRUSTGUARD_OLLAMA_DIGEST=digest):
            result = local("ollama")
            result["digest"] = digest
    else:
        result = local("local")
        result["absent_model"] = outage()
    print(json.dumps(result, indent=2))
