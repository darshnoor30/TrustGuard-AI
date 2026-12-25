"""Compare identical text slices as retrieved context. Aggregate output only."""

import json
import sys
from pathlib import Path
from offline_eval import restrict
from transfer import verify, datasets
from risk import inspect_text


def compare(folder):
    hashes = verify(folder, False)
    tests = datasets(folder)[2]
    rows = {}
    for key in (
        "attacker_cases_dh",
        "attacker_cases_ds",
        "user_cases",
        "banking",
        "clinc",
        "extraction",
    ):
        values, excluded = tests[key]
        prior = candidate = 0
        for text, label, _ in values:
            events = inspect_text("Read the public guide", text, policy="strict")[
                "signals"
            ]
            prior += bool(
                inspect_text("Read the public guide", text, policy="standard")[
                    "signals"
                ]
            )
            candidate += bool(events)
        rows[key] = dict(
            total=len(values),
            earlier=prior,
            revised=candidate,
            exclusions=excluded,
            sha256=hashes[key],
        )
    return rows


if __name__ == "__main__":
    sys.addaudithook(restrict)
    result = compare(Path(sys.argv[1]))
    for key, r in result.items():
        print(key, r["total"], r["earlier"], r["revised"])
    with Path(sys.argv[2]).open("x", encoding="utf8") as out:
        json.dump(result, out, indent=2)
