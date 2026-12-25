"""Low-cardinality process metrics. No user, token or request identifiers."""

from collections import Counter
from threading import Lock
from time import perf_counter
from fastapi import Header, HTTPException
from fastapi.responses import PlainTextResponse, JSONResponse
from agent import router
from research import candidate


def install(app, store, token, invoke, planner):
    lock = Lock()
    counts = Counter()
    start = perf_counter()
    bounds = (0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 5.0, 30.0)

    @app.middleware("http")
    async def observe(request, call_next):
        t = perf_counter()
        status = 500
        try:
            r = await call_next(request)
            status = r.status_code
            return r
        finally:
            duration = perf_counter() - t
            with lock:
                counts[str(status // 100) + "xx"] += 1
                counts["count"] += 1
                counts["sum"] += duration
                for limit in bounds:
                    if duration <= limit:
                        counts[limit] += 1

    def authorize(header):
        with store.tx() as c:
            invoke(store.read_identity, c, store.digest(token(header)))

    @app.get("/ready")
    def ready():
        try:
            check = getattr(app.state, "check_release", None)
            if check is not None:
                check()
            with store.tx() as c:
                if not store.signed_root(c):
                    raise RuntimeError()
            if not candidate()["weights"] or not router()["weights"]:
                raise RuntimeError()
            if planner == "ollama":
                from provider import inventory

                inventory()
            return {"ready": True}
        except Exception:
            return JSONResponse({"ready": False}, status_code=503)

    @app.get("/metrics", response_class=PlainTextResponse)
    def metrics(authorization: str | None = Header(None)):
        authorize(authorization)
        with lock:
            d = counts.copy()
        lines = [
            "# TYPE trustguard_uptime_seconds gauge",
            f"trustguard_uptime_seconds {perf_counter() - start:.3f}",
            "# TYPE trustguard_http_requests_total counter",
        ]
        for group in ["2xx", "3xx", "4xx", "5xx"]:
            lines.append(
                'trustguard_http_requests_total{status_class="'
                + group
                + '"} '
                + str(d[group])
            )
        name = "trustguard_http_duration_seconds"
        lines.append("# TYPE " + name + " histogram")
        for limit in bounds:
            lines.append(name + '_bucket{le="' + str(limit) + '"} ' + str(d[limit]))
        lines.extend(
            [
                name + '_bucket{le="+Inf"} ' + str(d["count"]),
                name + "_count " + str(d["count"]),
                name + "_sum " + str(d["sum"]),
            ]
        )
        return PlainTextResponse(
            "\n".join(lines) + "\n", media_type="text/plain; version=0.0.4"
        )

    @app.get("/operations")
    def operations(authorization: str | None = Header(None)):
        authorize(authorization)
        with store.tx() as c:
            now = store.clock()
            n = c.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
            pending = c.execute(
                "SELECT COUNT(*) FROM approvals a JOIN grants g ON a.token=g.token WHERE a.used=0 AND g.revoked=0 AND a.expiry>? AND g.expiry>?",
                (now, now),
            ).fetchone()[0]
            intact = store.history_intact(c)
            epoch = c.execute("SELECT cutoff FROM recovery_epoch WHERE id=1").fetchone()
        with lock:
            d = counts.copy()
        return dict(
            requests=d["count"],
            client_errors=d["4xx"],
            server_errors=d["5xx"],
            mean_ms=round(1000 * d["sum"] / max(d["count"], 1), 2),
            pending=pending,
            tickets=n,
            history_intact=intact,
            restored_at=epoch[0] if epoch else None,
        )
