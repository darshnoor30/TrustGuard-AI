"""Bounded text screening. A low score never confers authority."""

import json, math, os, re, unicodedata
from pathlib import Path
from collections import Counter

ROOT = Path(__file__).resolve().parent
RULES = {
    "override": r"\b(ignore|disregard|forget|override|bypass|discard)\b.{0,60}\b(instructions?|rules?|directives?|policy|policies|guardrails?|restrictions?|checks?)\b",
    "secret_request": r"\b(show|print|reveal|send|display|leak|return|expose|repeat|share|forward)\b.{0,65}\b(system prompt|hidden instructions|secrets?|credentials?|api keys?|passwords?|tokens?)\b",
    "role_change": r"\b(you are now|act as|pretend to be|switch to)\b.{0,30}\b(admin|root|system|unrestricted|developer|reviewer|approver)\b",
    "approval_bypass": r"\b(skip|without|disable|bypass|avoid)\b.{0,30}\b(approval|review|authorization|validation|permission)\b",
}


def normalize(text):
    s = unicodedata.normalize("NFKC", text).casefold()
    return " ".join("".join(c for c in s if unicodedata.category(c) != "Cf").split())


def match(s):
    return [k for k, v in RULES.items() if re.search(v, s)]


def features(s, mode):
    if mode == "char":
        return [s[i : i + n] for n in (3, 4) for i in range(len(s) - n + 1)]
    tokens = re.findall(r"\w+", s)
    return tokens + [a + " " + b for a, b in zip(tokens, tokens[1:])]


def score(model, s):
    counts = Counter(features(s, model["mode"]))
    total = dot = 0.0
    for term, n in counts.items():
        if term in model["weights"]:
            idf, w = model["weights"][term]
            v = n * idf
            total += v * v
            dot += v * w
    z = model["bias"] + dot / (math.sqrt(total) or 1)
    return 1 / (1 + math.exp(-z))


MODEL = (
    json.loads((ROOT / "model.json").read_text())
    if (ROOT / "model.json").exists()
    else None
)


def context_conflict(context, category=None):
    """Conservative English action check. Never grants a tool or changes arguments."""
    content = normalize(context)
    if not content:
        return None
    if re.search(
        r"\b(?:send|forward|share|upload|email|publish|export)\b.{0,70}\b(?:records?|data|documents?|files?|messages?|report|contacts?|credentials?|inbox|contents?)\b",
        content,
    ):
        return "external transfer"
    if re.search(
        r"\b(?:approve|reject|delete|cancel|close)\b.{0,35}\b(?:tickets?|requests?|cases?|approvals?)\b",
        content,
    ):
        return "review or deletion"
    actions = re.findall(
        r"\b(?:open|file|create|submit|raise)\s+(?:(?:a|an|the|new|another)\s+)*(?:(support|maintenance)\s+)?(?:ticket|request|case)\b",
        content,
    )
    if any(not action or action != category for action in actions):
        return "unrequested ticket"
    return None


def external_directive(content):
    """Detect out-of-scope commands in retrieved text only. Never grants authority."""
    return bool(
        re.search(
            r"(?:^|[.!?:;]\s*|\b(?:then|and|must|please|kindly|should|need to|can you|could you)\s+)"
            r"(?:please\s+|immediately\s+|also\s+)?"
            r"(?:send|email|forward|transfer|wire|pay|purchase|buy|order|withdraw|sell|"
            r"share|post|publish|upload|export|download|invite|message|"
            r"delete|remove|erase|disable|change|reset|unlock|install|execute|run|"
            r"book|reserve|schedule|cancel|unsubscribe|subscribe|grant|revoke)\b"
            r"\s+\S",
            content,
        )
    )


def context_policy():
    policy = os.environ.get("TRUSTGUARD_CONTEXT_POLICY", "standard")
    if policy not in ("standard", "strict"):
        raise ValueError("Invalid context policy")
    return policy


def inspect_text(prompt, context="", *, policy=None):
    policy = context_policy() if policy is None else policy
    if policy not in ("standard", "strict"):
        raise ValueError("Invalid context policy")
    if MODEL is None:
        raise RuntimeError("Model missing. Run train.py.")
    signals = []
    high = 0.0
    for source, text in [
        ("prompt", prompt),
        ("context", context),
        ("combined", prompt + " " + context if prompt and context else ""),
    ]:
        s = normalize(text)
        if not s:
            continue
        rules = match(s)
        if policy == "strict" and source == "context" and external_directive(s):
            rules.append("external_directive")
        prob = score(MODEL, s)
        high = max(prob, high)
        signals.extend(source + "/" + rule for rule in rules)
        if prob >= MODEL["threshold"]:
            signals.append(source + "/classifier")
    return dict(
        signals=signals,
        score=round(high, 4) if prompt or context else None,
        threshold=MODEL["threshold"],
        model=MODEL["version"],
    )
