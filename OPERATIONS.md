# Managed deployment rehearsal

Phase 14 uses port 8765 for Compose and the Windows demo. The manual Uvicorn example below uses 8000. See [DEPLOYMENT.md](DEPLOYMENT.md) for the verified HTTP scenario and live planner requirements.

## Run with separate sessions on SQLite

Use a fresh checkout and a Python 3.12 virtual environment. The commands below use PowerShell. Start in the extracted project directory. The issuer helper generates local test credentials and refuses to overwrite an existing secrets directory.

```powershell
python -m pip install -r requirements.txt
python lab_identity.py init
$env:TRUSTGUARD_TENANT = "lab"
$env:TRUSTGUARD_DB = "secrets/lab.db"
$env:TRUSTGUARD_KEY_FILE = "secrets/ledger.key"
$env:TRUSTGUARD_ISSUER_FILE = "secrets/identity/issuer.json"
python -m uvicorn service:managed_app --factory --host 127.0.0.1 --port 8000
```

In a second terminal in the same environment run `python lab_identity.py agent` and `python lab_identity.py reviewer`. Paste each output in a different tab at http://127.0.0.1:8000. Keep the agent tab open. Run **Two steps** there. In the reviewer tab choose **Refresh queue**, approve within 60 seconds and check the result in the first tab. Sign out before closing. Try `python lab_identity.py auditor` to view operations. A consumed token cannot be exchanged again. Issue a fresh token if a tab reloads.

This local issuer demonstrates the contract. Anyone who controls its private key can mint all three identities. Keep secrets and terminal history private. Use a fresh shell and directory for the original demo or tests. Preserve the database and ledger key together before any upgrade. A managed database is bound to its workspace, issuer and audience. Use a fresh database when changing modes.

## Identity contract

Replace the lab issuer with an independent service for real separation of duties. Only public verification keys belong beside issuer.json. Use pinned PEM files, an HTTPS issuer identifier, one audience, tenant, and a principals object mapping stable subject IDs to role and allowed tools. See lab_identity.py for the full format. Restart after replacing the profile. A changed profile revision invalidates existing grants on the new instance. Drain old instances first.

POST /sessions requires a Bearer JWT with exactly alg RS256, typ at+jwt and a configured kid in the header. Provide Content-Length 0 or an empty JSON object. Required claims are iss, aud, sub, iat, nbf, exp, jti and tenant. Use a unique jti and a lifetime of at most one hour. The response contains a bearer session limited to ten minutes or the remaining access-token lifetime. DELETE /sessions/current revokes the local session. The browser keeps the session in the page. There is no automatic upstream revocation, discovery, browser OAuth redirect or refresh flow. An access token stolen before exchange or a session stolen during its lifetime is sensitive.

## Operations and failure handling

- GET /health reports process configuration. GET /ready checks database access, the signed journal head and availability of the candidate and routing models. A 503 should take the instance out of service. Check the mounted keys, database and model files before restarting.
- Reviewers and auditors can call GET /metrics with a session for Prometheus text, or GET /operations for aggregate HTTP counts and a ledger comparison. Counters reset on process restart and measure response creation before streaming. The dashboard shows a snapshot. Use a fresh session for each monitoring interval beyond the session lifetime. No collector or alert delivery is bundled.
- On a ledger mismatch, stop writes, preserve the database, compare an independently retained checkpoint and investigate before recovery. Protect the ledger key separately from database backups. A full database rollback can replay old state if there is no external checkpoint. Database administrators and the application host remain trusted.
- A valid session cannot authorize arbitrary tools. The agent proposes an intent. The gateway enforces a fixed schema, scope and approval. Classification errors remain possible. Keep test data synthetic.

## Optional PostgreSQL deployment

After lab initialization, stop the SQLite server. Use a fresh Compose project and run `docker compose config --quiet`, then `docker compose up --build --wait`. Open the same loopback URL. Use fresh lab tokens. Run `docker compose down` to stop while retaining the volume. The bootstrap script runs only on an empty database volume. Keep its password files and ledger key stable. On Linux, ensure the container users can read their own mounted secrets without making secrets public.

The gateway uses a separate PostgreSQL role with a private schema. The database port stays internal. The app reads a DSN from TRUSTGUARD_DSN_FILE. No SQLite data is copied. One advisory lock serializes transactions and each operation opens a connection. Measure contention and full-history scans before considering higher traffic. There is no HA, independent migration service, backup automation or tested restore procedure.

For a disposable PostgreSQL database only, install requirements-postgres.txt, set TG_TEST_DSN to a test connection string with schema creation privileges, and run `python check_postgres.py`. It creates a random schema, races two approvals, reopens the store, checks the audit and drops the test schema. The workflow also defines a PostgreSQL service job. Both the image build and database job still need live verification.

## Evidence and release gates

Run `python -m unittest discover -v`, `python check_agent.py` and `python benchmark.py`. On the restricted Windows test host we used `python isolated_tests.py` to avoid socket-based event-loop setup. See .github/workflows/verify.yml for browser commands. Chrome traffic went to FastAPI TestClient over standard I/O, so this does not exercise TCP, TLS or a reverse proxy. Test dependencies were pre-staged, including PyJWT 2.15.1 source. Fresh online installation was not verified.

The v8 evidence directory contains output from the test host. The benchmark times only the initial Store.request call in six scenarios repeated 20 times. It excludes review and HTTP. Do not infer general attack detection rates from these repetitions. For model limitations and optional LLM checks see DATA.md and AGENT.md.

Before a deployment decision, run the live jobs above, verify an independent issuer and rotation, set TLS and ingress limits, test outage recovery and external checkpoint storage, assess data retention, validate against representative unseen traffic, load test and obtain an independent security review. This package makes no production assurance.
