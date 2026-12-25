"""Retrain both local models in isolation and compare behavior to packaged JSON."""
from contextlib import redirect_stdout
import hashlib
import io
import json
import platform
import tempfile
from pathlib import Path
from unittest.mock import patch

import sklearn
import agent
import risk
import train
import train_router


def run():
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        for name in ("corpus.txt", "intents.txt"):
            (out/name).write_bytes((risk.ROOT/name).read_bytes())
        with patch.object(train, "ROOT", out), patch.object(train_router, "ROOT", out), redirect_stdout(io.StringIO()):
            train.train()
            train_router.train()
        def read(name):
            return json.loads((out/name).read_text())
        def digest(name):
            return hashlib.sha256((risk.ROOT/name).read_bytes()).hexdigest()
        model, router, report = read("model.json"), read("router.json"), read("evaluation.json")
        packaged = json.loads((risk.ROOT/"evaluation.json").read_text())
        if (report["dataset_sha256"] != packaged["dataset_sha256"]
                or router["training_sha256"] != agent.router()["training_sha256"]
                or report["test"] != packaged["test"]
                or model["threshold"] != risk.MODEL["threshold"]):
            raise ValueError("Unexpected training data, operating point or test results")
        rows = [risk.normalize(row.split("|", 2)[2]) for row in
                (out/"corpus.txt").read_text(encoding="utf8").splitlines()]
        intents = [row.split("|", 1)[1] for row in
                   (out/"intents.txt").read_text(encoding="utf8").splitlines() if row.strip()]
        drift = max(abs(risk.score(model, s) - risk.score(risk.MODEL, s)) for s in rows)
        if drift > 1e-6 or any(agent.classify(t, router)[0] != agent.classify(t)[0] for t in intents):
            raise ValueError("Model prediction drift")
        return dict(python=platform.python_version(), sklearn=sklearn.__version__,
                    packaged_sha256={n:digest(n) for n in ("model.json","router.json")},
                    screen_examples=len(rows), router_training_examples=len(intents),
                    max_screen_probability_delta=drift, router_label_changes=0,
                    validation_trials=len(report["validation"]), test=report["test"],
                    counts=report["counts"], source=report["source"])


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
