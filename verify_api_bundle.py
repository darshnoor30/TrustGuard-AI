"""Exercise the API source allowlist without building a Docker image."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent


def check():
    # The harness is separate. The app imports only from this build's file list.
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder/"dashboard").mkdir()
        copied = []
        for line in (ROOT/"Dockerfile.api").read_text().splitlines():
            if not line.startswith("COPY "):
                continue
            for name in line.split()[1:-1]:
                if Path(name).name != name or (ROOT/name).is_symlink():
                    raise ValueError("Expected literal root files")
                if ("!"+name not in (ROOT/".dockerignore").read_text().splitlines()
                        and name != "requirements-api.txt"):
                    raise ValueError("Not in Docker build context")
                shutil.copyfile(ROOT/name, folder/name)
                copied.append(name)
        if any(n.endswith(".npz") or n.startswith(("calibrated","paired")) for n in copied):
            raise RuntimeError("Unexpected lab model")
        for name in ("lab_identity.py","network_check.py","tls_smoke.py"):
            shutil.copyfile(ROOT/name,folder/name)
        result = subprocess.run([sys.executable,"tls_smoke.py"],cwd=folder,
                                capture_output=True, text=True, timeout=120, check=True)
        return dict(kind="source bundle only", files=copied, https=json.loads(result.stdout))


if __name__ == "__main__":
    print(json.dumps(check(),indent=2))
