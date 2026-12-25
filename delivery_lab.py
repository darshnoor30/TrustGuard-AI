"""Disposable interactive lab and optional end-to-end HTTP smoke check."""
import os
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch

from delivery import DeliveryStore, desk_client
from delivery_eval import desk, remote, require
from network_check import serve
import http.client
import json
from service import create_app


def run(check=False):
    with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ, TRUSTGUARD_KEY_FILE="", TRUSTGUARD_PLANNER="local", TRUSTGUARD_ENGINE="native"):
        root = Path(tmp)
        db = DeliveryStore(str(root/"gateway.db"))
        agent = db.issue("demo-agent","agent",3600)
        reviewer = db.issue("demo-reviewer","reviewer",3600)
        with desk(root/"desk.db") as (port,token), serve(create_app(db)) as ui:
            send = desk_client(port,token)
            if check:
                def call(path, bearer=None, body=None):
                    conn = http.client.HTTPConnection("127.0.0.1",ui,timeout=10)
                    headers = {"Content-Type":"application/json"}
                    if bearer:
                        headers["Authorization"] = "Bearer " + bearer
                    try:
                        conn.request("POST" if body else "GET",path,
                                     json.dumps(body) if body else None,headers)
                        response = conn.getresponse()
                        require(response.status==200, f"{path} returned {response.status}")
                        return json.loads(response.read())
                    finally:
                        conn.close()
                require(call("/ready")["ready"],"Not ready")
                call("/agent/runs",agent,dict(request_id="a"*32,goal="Create a support ticket",
                                             authorized_intent="support"))
                queue = call("/pending",reviewer)
                require(len(queue)==1 and db.deliver_one(send)=="idle","Premature delivery")
                call("/approvals",reviewer,dict(approval_id=queue[0]["id"]))
                require(db.deliver_one(send)=="confirmed" and db.deliver_one(send)=="idle",
                        "Approval did not deliver")
                require(len(remote(root/"desk.db"))==1 and call("/audit",reviewer)["chain_valid"],
                        "HTTP verification failed")
                print("Signed ledger and one external ticket verified over loopback HTTP")
                return
            print(f"Open http://127.0.0.1:{ui}/  |  Synthetic data only. Ctrl+C removes both stores.")
            print("Private demo agent token",agent)
            print("Private demo reviewer token",reviewer,flush=True)
            while True:
                if db.deliver_one(send)=="confirmed":
                    print("Remote receipt recorded. Desk tickets:",len(remote(root/"desk.db")),flush=True)
                time.sleep(1)


if __name__=="__main__":
    try:
        run("--check" in sys.argv)
    except KeyboardInterrupt:
        pass
