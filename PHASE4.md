# TrustGuard AI | Phase 4 local research build

Python 3.12. Run python -m pip install -r requirements.txt in a fresh virtual environment. Then python -m unittest discover -v, python benchmark.py and python service.py. Open http://127.0.0.1:8000 and use the two temporary credentials printed to the local console. The demo combines agent and reviewer controls in one screen. Keep credentials separate in real integrations. Only synthetic reads and local SQLite ticket writes are implemented.

## Gateway
POST /actions with an agent bearer token and {"tool":"read_document","args":{"id":"public-guide"},"prompt":"Read the public guide","context":""}. Legacy clients may omit text. The gateway cannot inspect withheld text. Forward both the original request and retrieved text from a trusted application. Scope by calling store.issue("reader","agent",tools=["read_document"]). Legacy grants retain their original access. Use GET /pending as reviewer, POST /approvals with {"approval_id":"...","accept":false} to reject or true to approve, and GET /audit to verify links. Refresh to update expiry. Decisions include normalized signal names and a classifier score, no raw prompt in the audit. The hash chain has no independent anchor. Truncation and full rewrites can evade detection. Use a backup when reusing any existing SQLite database.

## MCP
While the gateway runs, launch python with the absolute path to mcp_bridge.py as its argument in a trusted stdio MCP host. Inject TRUSTGUARD_AGENT through the child environment using the temporary agent credential. Do not pass a reviewer token. The adapter targets MCP 2025-06-18 initialize, notifications/initialized, ping, tools/list and tools/call. It sends validated arguments to the fixed loopback gateway, with no proxy or redirects. Example tool arguments for create_ticket are {"category":"support","prompt":"Create a support request"}. The reviewer decides in the dashboard. An approval request is not a completed write. No remote server discovery or arbitrary tool execution.

## Experiments
Run python train.py and restart the service. Fixed train, validation and test splits in corpus.txt. Text normalization, duplicate check, class counts, mean lengths, TF-IDF, logistic regression, word vs character features, regularization and validation threshold selection. Model export uses JSON. evaluation.json contains the data fingerprint, validation trials, confusion counts and errors. Do not tune on test. Scores are uncalibrated. The English synthetic examples are too small to estimate real-world performance. Validate on independent, multilingual, multi-turn data before expanding scope. benchmark.py separately checks authorization outcomes, ticket counts, replay and local transaction timing. It does not measure a live LLM.

## Boundaries
Local research software. No production identity provider, tenancy, rate limiting, independent ledger storage, sandbox or external ticket integration. Trust the launcher, gateway process, filesystem, model artifacts and loopback port. Keep off public networks.

## Windows quick start and evidence

Double-click Start-TrustGuard.cmd on a normal Windows desktop with Python 3.12. The portable build uses a project virtual environment and installs dependencies on first setup. Keep the console open while using the dashboard. For manual installation follow the steps above. See VERIFICATION.md for test results, transport limits and the offline MCP option. HISTORY.md preserves the earlier Phase 3 notes.
