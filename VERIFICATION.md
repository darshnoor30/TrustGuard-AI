# Verification · 16 December 2026

This release was built from the local Downloads copy of TrustGuard-AI-phase3.zip. Its size matched the attachment at 13,896 bytes. The attachment download was unavailable for an independent binary comparison. Local source SHA-256 was 802c1254d62edb4a6a79f69d03f34efef8004de930190b4ca1d2d47e91d297c1.

## Reproduce

1. Use Python 3.12 in a new environment. Install requirements.txt or use tested-versions.txt for the full cached environment. The original FastAPI pin was unavailable offline. Both suites ran with the same updated dependencies.
2. Run python train.py. The 72 English examples have fixed 40/12/20 splits. The selected logistic classifier used character 3–4 grams, C=4 and threshold 0.65. Compare evaluation.json and evidence/training.log. A policy question about never sharing passwords triggered the rules. Ten positives and ten negatives provide little statistical coverage. The split checks normalized duplicates but related phrases can cross splits.
3. Run python -m unittest discover -v. In a Windows 3.12 environment blocking socketpair, use python isolated_tests.py instead. The latter replaces the asyncio wakeup socket with a pipe for the test process only. No network service is required. The Phase 3 baseline passed 20 tests and Phase 4 passed 34, including those 20. See evidence/original.log and evidence/final.log.
4. Run python benchmark.py. It repeats six cases twenty times and checks 20 approvals and 20 replay attempts separately. The measured median and p95 in evidence/benchmark.json are local Store.request durations, including SQLite commits. They exclude HTTP, MCP and human interaction. The 80 forbidden trials repeat four fixtures. Timing varies by machine.
5. For optional browser verification, install Chrome and Node.js with Playwright 1.62.1. Run node browser_test.cjs using an activated Python environment, or pass the Python executable as the first argument. The test routes browser requests to the live ASGI application via TestClient over standard IO. It uses temporary credentials and SQLite. See evidence/chrome.log and evidence/dashboard.png. The viewport width check uses 390 px.
6. For an offline MCP process, set TRUSTGUARD_TRANSPORT to local, TRUSTGUARD_DB to the absolute path of the existing lab database and TRUSTGUARD_AGENT to a valid agent token in a trusted launcher. Launch python mcp_bridge.py. Local mode requires direct database access. Never give an untrusted process that filesystem permission. The subprocess test exercises initialization, discovery, read, ticket request and blocking, followed by independent reviewer approval.

## Limits

The sandbox denied loopback connections (Windows error 10013). Live Uvicorn networking, the default HTTP transport from MCP, installation from a public package index, and the interactive Windows launcher remain unverified. No external LLM, real third-party tool, production identity provider or external MCP desktop client was used. Authorization is deterministic even when no prompt is supplied. Text screening is advisory for absent text and can miss novel inputs. The dashboard shows a snapshot, with a refresh scheduled at the earliest approval expiry. Export contains event data, not a signed evidence bundle. Keep the database and exported records private.

