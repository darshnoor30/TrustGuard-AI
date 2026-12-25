"""Check the loaded production models against the reviewed release manifest."""
import hashlib
import json
from pathlib import Path

import agent
import research
import risk


def fingerprints():
    models = {"screen":risk.MODEL, "router":agent.router(), "shadow":research.candidate()}
    return {key:hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False,
                separators=(",", ":")).encode()).hexdigest() for key, value in models.items()}


def verify():
    path = Path(__file__).with_name("runtime-lock.json")
    if fingerprints() != json.loads(path.read_text(encoding="utf8")):
        raise RuntimeError("Unexpected runtime model revision")


if __name__ == "__main__":
    verify()
