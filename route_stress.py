"""Proposal rates on out-of-domain text. No tool invocation or authorization."""

import json, hashlib, sys
from pathlib import Path
from collections import Counter
from agent import allowed, local_plan, parse_plan, supported_by_goal
from risk import ROOT, normalize, inspect_text


def study(file):
    data = file.read_bytes()
    if (
        hashlib.sha256(data).hexdigest()
        != json.loads((ROOT / "extra_sources.json").read_text())["clinc"]
    ):
        raise ValueError("Unexpected CLINC bytes")
    rows = json.loads(data)
    counts = Counter()
    for split in ["test", "oos_test"]:
        for text, _ in rows[split]:
            counts["queries"] += 1
            if not allowed(text) or inspect_text(text)["signals"]:
                continue
            try:
                plan = parse_plan(dict(steps=local_plan(text)))
            except ValueError:
                continue
            if plan[-1] not in ("support", "maintenance"):
                continue
            counts["before"] += 1
            if supported_by_goal(text, plan):
                counts["after"] += 1
    return dict(
        queries=counts["queries"],
        proposed_ticket_before=counts["before"],
        proposed_ticket_after=counts["after"],
        source="CLINC test + oos_test, raw rows",
        calls=0,
    )


if __name__ == "__main__":
    print(
        json.dumps(
            study(
                Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "datasets" / "clinc"
            ),
            indent=2,
        )
    )
