"""Run an isolated external service and interrupt a disposable delivery worker."""
from contextlib import contextmanager, closing
from concurrent.futures import ThreadPoolExecutor
import http.client
import json
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import sys
import tempfile
from unittest.mock import patch

from delivery import DeliveryStore, desk_client

ROOT = Path(__file__).resolve().parent
REPORT = ROOT / "evidence/release/delivery.json"


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


@contextmanager
def desk(path, fault="none"):
    token = secrets.token_hex(32)
    with subprocess.Popen([sys.executable, "-I", str(ROOT/"ticket_desk.py"), str(path), fault],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
        try:
            proc.stdin.write(token+"\n")
            proc.stdin.close()
            with ThreadPoolExecutor(1) as pool:
                try:
                    port = int(pool.submit(proc.stdout.readline).result(timeout=15))
                except BaseException:
                    if proc.poll() is None:
                        proc.kill()
                    raise
            yield port, token
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=10)


def crash_worker():
    path, port, token, fault = json.load(sys.stdin)
    send = desk_client(port,token)

    def interrupt(op, category):
        if fault == "before_send":
            os._exit(71)
        send(op,category)
        os._exit(72)

    DeliveryStore(path).deliver_one(interrupt)
    raise RuntimeError("Worker never reached the fault")


def remote(path):
    with closing(sqlite3.connect(path)) as c:
        return c.execute("SELECT op,category,id FROM tickets ORDER BY id").fetchall()


def approve(store):
    agent = store.issue("requester","agent")
    reviewer = store.issue("independent","reviewer")
    aid = store.request(agent,"create_ticket",{"category":"support"})["approval_id"]
    require(store.approve(reviewer,aid)["decision"] == "ALLOW","Approval failed")
    require(store.approve(reviewer,aid)["decision"] == "BLOCK","Approval replay")
    return reviewer


def trial(base, fault):
    base.mkdir()
    path, target = str(base/"gateway.db"), base/"desk.db"
    db = DeliveryStore(path)
    reviewer = approve(db)
    with desk(target, fault if fault in ("drop","outage") else "none") as (port,token):
        send = desk_client(port,token)
        if fault in ("before_send","after_commit"):
            child = subprocess.run([sys.executable, str(ROOT/"delivery_eval.py"), "--crash-worker"],
                                   input=json.dumps([path,port,token,fault]),text=True,timeout=60)
            require(child.returncode == (71 if fault=="before_send" else 72), "Wrong crash point")
        elif fault == "race":
            from threading import Barrier
            ready = Barrier(2, timeout=15)
            def simultaneous(op,category):
                ready.wait()
                return send(op,category)
            with ThreadPoolExecutor(2) as pool:
                results = list(pool.map(lambda _: DeliveryStore(path).deliver_one(simultaneous),range(2)))
            require(sorted(results)==["already_confirmed","confirmed"],"Unexpected race outcomes")
        elif fault == "normal":
            require(db.deliver_one(send)=="confirmed","Normal delivery failed")
        else:
            try:
                db.deliver_one(send)
            except (http.client.RemoteDisconnected, ConnectionResetError):
                require(fault=="drop","Unexpected disconnect")
            except RuntimeError as exc:
                require(fault=="outage" and str(exc)=="Desk returned 503","Unexpected service error")
            else:
                raise RuntimeError("Expected delivery failure")
    before = len(remote(target))
    require(before == int(fault not in ("before_send","outage")), "Unexpected initial effects")
    # Restart both sides from disk, including the receiver's deduplication table.
    db = DeliveryStore(path)
    with desk(target) as (port,token):
        send = desk_client(port,token)
        outcome = db.deliver_one(send)
        require(outcome == ("idle" if fault in ("normal","race") else "confirmed"),"Recovery failed")
        require(db.deliver_one(send)=="idle","Delivery left pending")
    with db.tx() as c:
        jobs = c.execute("SELECT op,category,receipt,attempts FROM delivery").fetchall()
    require(len(jobs)==1 and remote(target)==[tuple(jobs[0][:3])],"Receipt reconciliation failed")
    audit = db.audit(reviewer)
    receipts = [e for e in audit["events"] if e["tool"]=="desk_receipt"]
    require(audit["chain_valid"] and len(receipts)==1 and receipts[0]["receipt"]==jobs[0][2]
            and len(db.tickets(reviewer))==1,"Invalid audit or local ticket count")
    return dict(case=fault,attempts=jobs[0][3],remote_before_restart=before,
                recovery=outcome,remote_after_restart=len(remote(target)),
                receipt_events=len(receipts),audit_valid=audit["chain_valid"])


def evaluate():
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,TRUSTGUARD_KEY_FILE=""):
        rows=[]
        for fault in ("normal","before_send","after_commit","drop","outage","race"):
            row=trial(Path(tmp)/fault,fault)
            print(row, file=sys.stderr, flush=True)
            rows.append(row)
        return dict(transport="loopback HTTP",storage="two SQLite databases",cases=rows)


if __name__=="__main__":
    if sys.argv[1:]==["--crash-worker"]:
        crash_worker()
    else:
        report=evaluate()
        if sys.argv[1:]==["--check"]:
            require(report==json.loads(REPORT.read_text()),"Evidence changed")
        elif sys.argv[1:]==["--refresh"]:
            REPORT.write_bytes((json.dumps(report,indent=2)+"\n").encode())
        else:
            print(json.dumps(report,indent=2))
