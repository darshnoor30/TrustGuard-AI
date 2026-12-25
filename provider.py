"""Local Ollama transport. No redirects, environment proxies or remote URL override."""

import json, os, re, urllib.request
from threading import BoundedSemaphore

SLOTS = BoundedSemaphore(2)
BASE = "http://127.0.0.1:11434/api/"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Ambiguous JSON")
        result[key] = value
    return result


def configured():
    name = os.environ.get("TRUSTGUARD_OLLAMA_MODEL", "")
    if (
        not re.fullmatch(r"[a-zA-Z0-9_.:/-]{1,120}", name)
        or "://" in name
        or "cloud" in name.lower()
    ):
        raise ValueError("Local model must be configured")
    return name


def request(route, body=None):
    if route not in ("tags", "chat"):
        raise ValueError("Unknown route")
    limit = 32768 if body else 524288
    req = urllib.request.Request(
        BASE + route,
        data=json.dumps(body).encode() if body else None,
        headers={"Content-Type": "application/json"},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with opener.open(req, timeout=20 if body else 2) as response:
        raw = response.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Response too large")
    obj = json.loads(raw, object_pairs_hook=unique)
    if type(obj) is not dict:
        raise ValueError("Expected object")
    return obj


def inventory():
    name = configured()
    tag = name if ":" in name.split("/")[-1] else name + ":latest"
    expected = os.getenv("TRUSTGUARD_OLLAMA_DIGEST", "")
    if expected and not re.fullmatch("[0-9a-f]{64}", expected):
        raise ValueError("Invalid model digest")
    entries = request("tags")["models"]
    matches = [e for e in entries if e.get("name") == tag]
    if len(matches) != 1:
        raise ValueError("Model not installed")
    model = matches[0]
    digest = model["digest"]
    if (
        not re.fullmatch("[0-9a-f]{64}", digest)
        or (expected and digest != expected)
        or model.get("remote_host")
        or model.get("remote_model")
    ):
        raise ValueError("Model metadata rejected")
    return digest


def complete(body):
    if not SLOTS.acquire(blocking=False):
        raise ValueError("Planner busy")
    try:
        if os.getenv("TRUSTGUARD_OLLAMA_DIGEST"):
            inventory()
        out = request("chat", body)
        name = body["model"]
        tags = {name} if ":" in name.split("/")[-1] else {name, name + ":latest"}
        msg = out["message"]
        if (
            out.get("done") is not True
            or out.get("done_reason") not in (None, "stop")
            or out.get("model") not in tags
            or msg.get("role") != "assistant"
            or msg.get("tool_calls")
            or out.get("error")
            or type(msg.get("content")) is not str
        ):
            raise ValueError("Invalid model envelope")
        return json.loads(msg["content"], object_pairs_hook=unique)
    finally:
        SLOTS.release()
