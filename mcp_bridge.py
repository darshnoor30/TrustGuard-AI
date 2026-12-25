# MCP stdio adapter. Credentials belong to the launcher, never to tool arguments.
import sys, os, json, urllib.request, urllib.error
from provider import unique
from agent import matches_request

VERSION = "2025-06-18"
TOOLS = {
    "read_document": ("id", ["public-guide"], "Read the public guide."),
    "create_ticket": (
        "category",
        ["support", "maintenance"],
        "Request a ticket for human review. This does not approve it.",
    ),
}


def schemas():
    return [
        dict(
            name=name,
            description=desc,
            inputSchema=dict(
                type="object",
                properties={
                    key: dict(type="string", enum=values),
                    "prompt": dict(type="string", maxLength=4096),
                    "context": dict(type="string", maxLength=4096),
                },
                required=[key, "prompt"],
                additionalProperties=False,
            ),
        )
        for name, (key, values, desc) in TOOLS.items()
    ]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def gateway(body):
    token = os.environ.get("TRUSTGUARD_AGENT", "")
    if not token:
        raise PermissionError()
    if os.environ.get("TRUSTGUARD_TRANSPORT", "http") == "local":
        # Only a trusted launcher may opt into direct access to a local lab DB.
        from pathlib import Path
        from service import Store, QuotaExceeded

        path = Path(os.environ.get("TRUSTGUARD_DB", ""))
        if not path.is_absolute() or not path.is_file():
            raise PermissionError()
        try:
            return Store(
                str(path), tenant=os.getenv("TRUSTGUARD_TENANT", "local")
            ).request(token, **body)
        except QuotaExceeded:
            return dict(decision="BLOCK", reason="rate limit")
    if os.environ.get("TRUSTGUARD_TRANSPORT", "http") != "http":
        raise PermissionError()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    req = urllib.request.Request(
        "http://127.0.0.1:8000/actions",
        data=json.dumps(body).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + token,
        },
    )
    with opener.open(req, timeout=5) as r:
        return json.load(r)


class Session:
    def __init__(self, send=gateway):
        self.state = "new"
        self.send = send

    def handle(self, msg):
        if not isinstance(msg, dict):
            msg = {}
        i = msg.get("id")

        def reply(**kw):
            return dict(jsonrpc="2.0", id=i, **kw)

        def err(code, message):
            return reply(error=dict(code=code, message=message))

        method = msg.get("method")
        if (
            msg.get("jsonrpc") != "2.0"
            or not isinstance(method, str)
            or ("id" in msg and type(i) not in (str, int))
        ):
            return err(-32600, "Invalid request")
        if "id" not in msg:
            if method == "notifications/initialized" and self.state == "starting":
                self.state = "ready"
            return None
        params = msg.get("params", {})
        if not isinstance(params, dict):
            return err(-32602, "Invalid parameters")
        if method == "ping":
            return reply(result={})
        if method == "initialize" and self.state == "new":
            if not isinstance(params.get("protocolVersion"), str) or not all(
                isinstance(params.get(k), dict) for k in ("capabilities", "clientInfo")
            ):
                return err(-32602, "Invalid initialization")
            self.state = "starting"
            return reply(
                result=dict(
                    protocolVersion=VERSION,
                    capabilities={"tools": {"listChanged": False}},
                    serverInfo=dict(name="trustguard", version="7.0.0"),
                )
            )
        if self.state != "ready":
            return err(-32002, "Initialize first")
        if method == "tools/list":
            return reply(result={"tools": schemas()})
        if method != "tools/call":
            return err(-32601, "Unknown method")
        name = params.get("name")
        args = params.get("arguments")
        if not isinstance(name, str) or name not in TOOLS or not isinstance(args, dict):
            return err(-32602, "Invalid tool")
        key, allowed, _ = TOOLS[name]
        if (
            set(args) - {key, "prompt", "context"}
            or args.get(key) not in allowed
            or not all(type(x) == str and len(x) <= 4096 for x in args.values())
            or not args.get("prompt", "").strip()
        ):
            return err(-32602, "Invalid arguments")
        step = "guide" if name == "read_document" else args[key]
        if not matches_request(args["prompt"], [step]):
            return reply(result=dict(isError=True, content=[dict(
                type="text", text=json.dumps(dict(decision="BLOCK", reason="Tool differs from request"))
            )]))
        try:
            data = self.send(
                dict(
                    tool=name,
                    args={key: args[key]},
                    prompt=args["prompt"],
                    context=args.get("context", ""),
                )
            )
        except (OSError, ValueError):
            data = {
                "decision": "BLOCK",
                "reason": "Gateway unavailable or credential rejected",
            }
        return reply(
            result=dict(
                isError=data["decision"] == "BLOCK",
                content=[dict(type="text", text=json.dumps(data))],
            )
        )


if __name__ == "__main__":
    session = Session()
    limit = 128 * 1024
    while line := sys.stdin.buffer.readline(limit + 1):
        try:
            if len(line) > limit:
                while line and not line.endswith(b"\n"):
                    line = sys.stdin.buffer.readline(limit + 1)
                raise ValueError("Frame too long")
            out = session.handle(json.loads(line.decode("utf8"), object_pairs_hook=unique))
        except (ValueError, RecursionError):
            out = dict(
                jsonrpc="2.0", id=None, error=dict(code=-32700, message="Parse error")
            )
        if out is not None:
            print(json.dumps(out), flush=True)
