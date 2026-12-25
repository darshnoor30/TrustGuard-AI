"""Run the synthetic evaluation without network, subprocess or external service calls."""

import sys
import runpy


def restrict(event, args):
    if event.startswith("socket.") or event in {
        "subprocess.Popen",
        "os.system",
        "os.startfile",
    }:
        raise PermissionError("This evaluation runs offline")


if __name__ == "__main__":
    sys.addaudithook(restrict)
    runpy.run_module("proposal_eval", run_name="__main__")
