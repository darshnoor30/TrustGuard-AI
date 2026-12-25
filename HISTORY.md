# TrustGuard AI — Phase 1 reference monitor

A dependency-free, offline Python prototype for external authorization of mock AI-agent tool actions. Run `python trustguard.py` and `python -m unittest -v` with Python 3.10+.

## Threat model and scope
The agent is untrusted; the host process and credential provisioning interface are trusted. Only fixed mock tools are mediated. No real files, network, LLM or external services are accessed. The policy denies unknown actions and requires a separate reviewer for mock ticket creation. Approval binds the original credential and category, expires after 60 seconds and is consumed once under a process-local lock.

Audit hashes link records in memory; they are not durable or independently anchored. This is not a sandbox or production authorization service. No protection is claimed against a compromised host, direct tool access or arbitrary prompt injection. Authentication failures are not yet audited. Credentials and pending approvals need bounded storage and revocation before service exposure.

## Next milestones
1. Persistent transactional ledger, revocation, quotas, strict API schemas and independent service identity.
2. Versioned policies, durable approval workflow, isolated tool adapters and provenance.
3. MCP integration with pinned tool definitions and independent authorization.
4. Reproducible prompt-risk ML experiments and held-out agent security benchmarks; compare task completion, unauthorized action success and latency.
5. Governance UI, deployment, security review and measured benchmarks.

Reference: OWASP AI Agent Security and MCP Security Cheat Sheets. No dataset is needed for this first deterministic slice.

## Phase 2: persistent HTTP gateway

Install `pip install -r requirements.txt`, then run `python service.py`. Open http://127.0.0.1:8000/docs and use the printed local demo credentials as `Bearer TOKEN` in the authorization header. POST `/actions` with `{"tool":"read_document","args":{"id":"public-guide"}}` or `{"tool":"create_ticket","args":{"category":"support"}}`. Submit the returned approval ID to POST `/approvals` with the reviewer credential. GET `/audit` with the reviewer credential. Run `python -m unittest -v` (18 tests passed in the development environment).

SQLite is a deliberate local-first choice; approvals, mock ticket writes and audit records share a transaction. Tokens are stored as hashes. Provisioning and revocation are trusted local Python operations, not public endpoints. Audit verification detects some changes but cannot prevent full-chain rewriting or truncation. No external tools, ML, MCP, production authentication, tenant isolation, or production deployment are included. Keep the service on loopback; do not expose it publicly. The local database contains security metadata and should be protected. The original in-memory prototype is retained for comparison.

## Phase 3: interactive local dashboard

Run `python service.py` and open http://127.0.0.1:8000/ (not just `/docs`). Paste the agent and reviewer credentials printed in the terminal into the respective password fields. Click Verify reviewer & refresh, then simulate a public read, private read and ticket request. Approve the ticket as reviewer within 60 seconds; repeating approval is rejected. The dashboard reads actual API responses and reviewer-authorized audit events. Approval request counts are historical event counts, not outstanding approvals. Credentials are not saved in browser storage. This is a loopback-only synthetic lab, not a production deployment. The existing ML and MCP milestones remain pending.

Verification: 20 Python tests (including dashboard asset delivery and API workflow), plus JavaScript syntax check. Full browser interaction could not be verified in the development environment because browser navigation to the local server was blocked.
