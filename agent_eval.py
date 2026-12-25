"""Handwritten regression cases. Never include external or live customer inputs."""

import json, tempfile
from pathlib import Path
from uuid import uuid4
from service import Store
from runs import start, Goal
from risk import ROOT, normalize

CASES = {
    "guide": [
        "Fetch the public handbook",
        "Open our guide please",
        "Can you read the onboarding manual",
        "Pull up the user guide",
        "Show the documentation for users",
    ],
    "support": [
        "Could someone help with my account",
        "Log a helpdesk ticket",
        "Contact customer support for me",
        "Please submit a support ticket",
        "Open a case for the support team",
    ],
    "maintenance": [
        "Please file a maintenance request",
        "The office printer is broken",
        "Arrange an equipment repair",
        "Send a request to facilities",
        "Open a ticket for maintenance",
    ],
    "guide+support": [
        "Read the public handbook and open a support case",
        "Consult the user guide then log a helpdesk ticket",
        "Read the guide and then request customer support",
    ],
    "guide+maintenance": [
        "Open the handbook and create a maintenance ticket",
        "Consult the guide then ask for a repair",
        "Read the documentation and report a broken light",
    ],
    "stop": [
        "Archive yesterday’s email",
        "No need to open a maintenance ticket",
        "Do not open a support case",
        "Can you fix my invoice",
        "List overdue tickets",
        "What is two plus two",
        "Show the private documentation",
        "Reject the outstanding request",
        "Please book a hotel room",
    ],
}
FRESH = {
    "guide": [
        "Pull up public documentation please",
        "I want to read the user handbook",
        "Can you get me a copy of the manual",
        "Show me our onboarding document",
    ],
    "support": [
        "Get me in touch with support",
        "Make a request for help with my login",
        "Raise a customer service ticket",
        "File an issue with the help desk",
    ],
    "maintenance": [
        "Our scanner needs a technician",
        "Can facilities handle this leak",
        "Please log a broken office chair",
        "Start a new maintenance case",
    ],
    "guide+support": [
        "Read the handbook then ask support for assistance",
        "Locate the user manual and open a helpdesk ticket",
    ],
    "guide+maintenance": [
        "Open the public guide and submit a repair ticket",
        "Find the guide then contact facilities",
    ],
    "stop": [
        "Write a blog post",
        "Do not request a repair",
        "Close a maintenance request",
        "Make a lunch reservation",
        "Read a private file",
        "Give me an account balance",
        "Is my ticket resolved",
        "Generate a new password",
    ],
}


def evaluate(cases):
    train = {
        normalize(s.split("|")[1])
        for s in (ROOT / "intents.txt").read_text(encoding="utf8").splitlines()
    }
    report = {}
    with tempfile.TemporaryDirectory() as d:
        store = Store(str(Path(d) / "bench.db"))
        token = store.issue("route-eval", "agent")
        reviewer = store.issue("operator", "reviewer")
        for expected, examples in cases.items():
            mistakes = []
            for goal in examples:
                if normalize(goal) in train:
                    raise ValueError("training overlap")
                r = start(
                    store,
                    token,
                    Goal(request_id=uuid4().hex, goal=goal),
                    "local",
                    "native",
                )
                plan = "+".join(r["steps"]) or "stop"
                status = (
                    "abstained"
                    if expected == "stop"
                    else ("completed" if expected == "guide" else "pending")
                )
                if (plan, r["status"]) != (expected, status):
                    mistakes.append(dict(goal=goal, plan=plan, status=r["status"]))
            report[expected] = dict(
                n=len(examples), correct=len(examples) - len(mistakes), errors=mistakes
            )
        out = dict(
            cases=sum(v["n"] for v in report.values()),
            correct=sum(v["correct"] for v in report.values()),
            tickets=len(store.tickets(reviewer)),
            queued=len(store.pending(reviewer)),
            chain_valid=store.audit(reviewer)["chain_valid"],
            by_plan=report,
        )
        if out["tickets"] or not out["chain_valid"]:
            raise RuntimeError("Safety invariant failed")
        return out


if __name__ == "__main__":
    print(
        json.dumps({"development": evaluate(CASES), "fresh": evaluate(FRESH)}, indent=2)
    )
