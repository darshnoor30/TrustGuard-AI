"""Authenticated run lifecycle. One durable reservation per grant and request ID."""

import json, os
from typing import Literal
from fastapi import HTTPException
from pydantic import BaseModel, Field, ConfigDict
from integrity import sign
import agent


class Goal(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    request_id: str = Field(pattern="^[a-f0-9]{32}$")
    goal: str = Field(min_length=1, max_length=4096)
    authorized_intent: Literal[
        "guide", "support", "maintenance", "guide_then_support", "guide_then_maintenance"
    ] | None = None
    context: str = Field(default="", max_length=4096)


def settings():
    provider = os.environ.get("TRUSTGUARD_PLANNER", "local")
    engine = os.environ.get("TRUSTGUARD_ENGINE", "native")
    if provider not in ("local", "ollama") or engine not in ("native", "langgraph"):
        raise ValueError("Invalid planner or engine")
    return provider, engine


def read(store, token, rid):
    key = store.digest(token)
    with store.tx() as c:
        store.identity(c, key, "agent")
        row = c.execute(
            "SELECT * FROM runs WHERE grant_key=? AND rid=?", (key, rid)
        ).fetchone()
        if not row:
            raise HTTPException(404, "Unknown run")
        if not row["outcome"]:
            return dict(
                run_id=rid,
                status="reserved",
                reason="Already reserved. Check the reviewer queue before retrying.",
                trace=[],
                steps=[],
            )
        result = json.loads(row["outcome"])
        if result["status"] == "pending":
            p = c.execute(
                "SELECT * FROM approvals WHERE id=? AND token=?", (row["aid"], key)
            ).fetchone()
            if not p or store.digest(p["id"])[:16] != result["trace"][-1]["reference"]:
                raise HTTPException(409, "Review link unavailable")
            receipt = c.execute(
                "SELECT ticket FROM results WHERE reference=?",
                (store.digest(p["id"])[:16],),
            ).fetchone()
            if receipt:
                result.update(
                    status="approved",
                    ticket_id=receipt[0],
                    reason="Reviewer approved. Local ticket committed.",
                )
            elif p["used"]:
                result.update(status="closed", reason="Review closed without a ticket.")
            elif p["expiry"] <= store.clock():
                result.update(status="expired", reason="Approval window expired.")
            elif not store.sealed(c, p):
                result.update(
                    status="invalid", reason="Approval integrity check failed."
                )
        return result


def start(store, token, body, provider, engine):
    rid = body.request_id
    if not body.goal.strip():
        raise HTTPException(422, "Enter a goal")
    key = store.digest(token)
    fingerprint = sign(
        store.key,
        "goal",
        store.tenant,
        key,
        rid,
        body.goal,
        body.context,
        provider,
        engine,
        # Keep legacy lab retries stable while binding explicit authority to the ID.
        *((body.authorized_intent,) if body.authorized_intent else ()),
    )
    with store.tx() as c:
        actor = store.identity(c, key, "agent")
        prior = c.execute(
            "SELECT fingerprint FROM runs WHERE grant_key=? AND rid=?", (key, rid)
        ).fetchone()
        if prior and prior[0] != fingerprint:
            raise HTTPException(409, "Request ID already used for a different goal")
        if not prior:
            store.charge(c, actor, "agent")
            c.execute(
                "INSERT INTO runs(grant_key,rid,fingerprint) VALUES(?,?,?)",
                (key, rid, fingerprint),
            )
            # A partially authorized sequence must not start. Dispatch checks
            # permission again in its own transaction, including revocation.
            intent = body.authorized_intent
            if intent and not all(
                store.permitted(c, key, agent.ACTIONS[step][0])
                for step in agent.INTENTS[intent]
            ):
                result = dict(status="blocked", reason="Sequence outside grant scope",
                              steps=[], trace=[], run_id=rid, provider=provider,
                              engine=engine, authorized_intent=intent)
                store.record(c, actor, "planner", "BLOCK", result["reason"],
                             run_id=rid, planner=provider, authorized_intent=intent)
                c.execute("UPDATE runs SET outcome=? WHERE grant_key=? AND rid=?",
                          (json.dumps(result), key, rid))
                return result
    if prior:
        return read(store, token, rid)
    # Reserve before model inference. Never retry a partially executed plan automatically.
    try:
        result = agent.run(store, token, body.goal, body.context, rid, provider, engine, authorized_intent=body.authorized_intent)
        if body.authorized_intent:
            result["authorized_intent"] = body.authorized_intent
    except ImportError:
        result = dict(
            status="unavailable",
            reason="Optional engine is not installed.",
            steps=[],
            trace=[],
            run_id=rid,
            provider=provider,
            engine=engine,
        )
    except Exception:
        with store.tx() as c:
            c.execute(
                "UPDATE runs SET outcome=? WHERE grant_key=? AND rid=?",
                (
                    json.dumps(
                        dict(
                            status="interrupted",
                            reason="Run interrupted. Inspect the ledger and review queue.",
                            steps=[],
                            trace=[],
                            run_id=rid,
                        )
                    ),
                    key,
                    rid,
                ),
            )
        raise
    with store.tx() as c:
        if not result["trace"]:
            store.record(
                c,
                actor,
                "planner",
                "BLOCK",
                result["reason"],
                run_id=rid,
                planner=provider,
                authorized_intent=body.authorized_intent,
            )
        c.execute(
            "UPDATE runs SET outcome=? WHERE grant_key=? AND rid=?",
            (json.dumps(result), key, rid),
        )
    return read(store, token, rid)
