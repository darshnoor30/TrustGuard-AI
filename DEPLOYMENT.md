# Phase 14 | Deployment evidence

## What was verified

The release was exercised on Windows with Python 3.12, SQLite, Uvicorn and the local classifier. The signed workflow used newly generated lab keys and a temporary database. The test server opened a loopback TCP socket. The browser test used isolated Chrome contexts and ordinary HTTP requests without Playwright routing. Neither test touched a production account.

- Three signed identities exchanged access tokens. Each second exchange was refused.
- Duplicate submission returned the same run. Agent and auditor approval attempts were denied. Two concurrent reviewer submissions gave one approval and one block.
- One support ticket persisted, its receipt was available and the audit chain verified after restarting the Uvicorn server and reopening storage in the same process.
- A conflicting instruction caused no tool calls. Revoked reviewer credentials could no longer read pending approvals.
- The unavailable-model test deliberately selected a missing local model with an unmatched digest. The readiness endpoint returned 503. The agent returned unavailable with no fallback, tool calls, pending reviews or tickets.
- The dashboard displays runtime configuration and a fresh readiness check. Readiness checks the signed journal head and model availability. Full audit verification and inference need separate tests.

These results do not establish resilience to OS crashes, power loss, reverse proxies, network partitions or distributed writes. The real HTTP check supplements the existing routed browser suite.

## Reproduce locally

Use a Python 3.12 virtual environment with requirements.txt. Run from the extracted project directory in a fresh shell without deployment secrets.

```sh
python -m unittest discover -v
python network_check.py
npm install --no-save --ignore-scripts playwright@1.62.1
node live_browser.cjs python
```

The browser test requires Google Chrome. Add --demo to the Node command to launch an interactive browser on 127.0.0.1 port 8765 with both demo grants already connected. It approves one synthetic ticket and starts a temporary database. Closing that browser ends the demonstration and removes the temporary database. The Windows launcher instead uses a persistent SQLite database.

## Ollama integration

No running Ollama model was available on the test host. The live check returned unavailable. The failed availability probe is included in evidence/v14/ollama.json. Mocked response tests cover the parsing contract. For a separately provisioned, locally hosted structured-output model, use an exact installed tag. The following PowerShell commands use a placeholder.

```powershell
$env:TRUSTGUARD_OLLAMA_MODEL = "YOUR_LOCAL_MODEL:TAG"
python network_check.py --ollama
```

The check uses only the local Ollama inventory and chat endpoints. It exits with code 2 if inventory verification fails. It pins the discovered digest during the check and runs the signed HTTP scenario only after a matching local model is found. An inventory response alone cannot pass the scenario. For normal service use, set TRUSTGUARD_PLANNER to ollama and TRUSTGUARD_OLLAMA_DIGEST to an independently verified lowercase SHA-256 model digest. A digest check compares metadata before inference and does not attest the inference server. The host and model installation must be trusted.

Redirects and environment proxies are disabled for the planner. The adapter bounds response size and allows two concurrent inferences per process. An incomplete, ambiguous or unexpected response is rejected. The user goal goes to the planner, while retrieved context and credentials remain outside the prompt. Use only synthetic goals in this lab. A socket timeout is not a hard end-to-end deadline.

## Service and container controls

Managed mode hides interactive API documentation and the OpenAPI schema. The gateway rejects ambiguous credentials, duplicate JSON keys, oversized bodies and non-JSON POST bodies. Validation errors omit rejected field contents. The response policy disables caching, embedding and unused browser permissions. Terminate TLS and apply ingress limits before considering exposure beyond loopback.

The Compose configuration publishes only 127.0.0.1 port 8765 and leaves PostgreSQL internal. Follow OPERATIONS.md for lab initialization. Docker Compose configuration validation passed. Docker Desktop timed out and the engine pipe was absent, so the image build and PostgreSQL runtime remain unverified here. The CI workflow provisions an isolated stack and invokes network_check.py --ci-compose before cleanup. That mode creates synthetic records and is restricted to the disposable CI job. No hosted CI success is claimed.

Before deployment, verify the live model and container jobs, independent issuer controls, least-privilege database access, restore procedures, secret rotation, representative workloads and external security review. See OPERATIONS.md for remaining operational limits.
