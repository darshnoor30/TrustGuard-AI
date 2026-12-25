# TrustGuard AI | Production candidate

**Release status — staging required.** This package targets one tenant per dedicated PostgreSQL database. The supplied deployment uses a local deterministic planner and signed, server-to-server sessions. It handles a public guide and internal support tickets. It does not control arbitrary external tools, provide a production identity provider or expose the demo dashboard. Existing Windows launchers, MCP demo, lab Compose files and local evaluation tools remain development-only.

## Evidence across revisions

The [live Keycloak test](KEYCLOAK.md) used service accounts with an in-process gateway and SQLite. The earlier Docker rehearsal tested PostgreSQL and HTTPS separately. The combined production configuration still needs verification.

- Linux tests ran with the preinstalled packages listed in evidence/boundary/environment.txt. The exact dependency set in the image has not been exercised here.
- The HTTPS smoke test uses real loopback TLS, generated keys, temporary principals and SQLite. It exercises signed token exchange, replay refusal, two instruction conflicts, duplicate submission, approval permissions, reapproval blocking, revocation, a receipt and audit integrity after reopening. Authentication and TLS are real. The identities and requests are synthetic.
- The timed extension runs 32 requests at each of 1, 4 and 8 clients in order, in one database. Every request opens a fresh TLS connection. Each level has 16 allowed guide reads and 16 blocked conflicts. Raw milliseconds, nearest-rank median and p95, and throughput are in evidence/release/https.json. No claims about long-running traffic, WAN, PostgreSQL or LLM throughput follow from this sample.
- The [later Windows lab](evidence/release/windows-live-summary.json) matched four of six Qwen plans and blocked four gateway probes without tool calls. Keep the local planner for production until the live model is tested under the target deployment controls.
- The release does not include real credentials, client data, a hosted endpoint, an approved container digest, or an attestation of independent security review.

## Staging

From the project root on a disposable Linux runner with Docker, OpenSSL, Node and Python 3.12, install requirements-postgres.txt in a fresh virtual environment. Run these commands without deployment secrets.

```sh
python -m pip install -r requirements-postgres.txt
python -m pip check
python -m unittest discover -v
python tls_smoke.py --timing
node research_render_test.cjs
bash deploy/stage.sh
```

The last command pulls PostgreSQL 16 Alpine, binds a random loopback port, creates one dedicated ephemeral database, provisions two temporary roles and a test CA, migrates and applies grants. It exercises the production factory over HTTPS and PostgreSQL TLS, then removes only its own test container and temporary credentials. No production database settings are used. Run only on an isolated runner. The production-profile job also builds the image and checks the non-root UID and refusal to start without settings. Run this workflow on the intended source commit. A workflow definition is not a passing result.

## Deployment contract

1. **Prepare infrastructure.** Use a fresh dedicated PostgreSQL database with validated server certificates, an owner controlled by the database administrator, encrypted backups, point-in-time recovery and a dedicated network policy. Do not use the database owner as the gateway login. Apply deploy/bootstrap.sql once as administrator. Set strong independent passwords for tg_owner and tg_runtime using the secret manager. Enforce encrypted connections at the server. The database host must match the certificate. Avoid pooled connections that change session state or certificate semantics without retesting.
2. **Build and approve.** Build the API image with `docker build -f Dockerfile.api -t trustguard-api:staging .` on a trusted runner. Resolve and freeze transitive dependencies and base image for your platform, inspect the dependency inventory and scan the built image. Store the signed image by immutable digest. Supply TG_IMAGE as a registry URL ending in @sha256 and the 64-digit digest separated by a colon. The deployment CLI rejects tag-only references. Enforce image provenance independently. Never deploy the Dockerfile's default lab command by itself.
3. **Bind secrets.** Set TG_PROFILE_DIR and TG_SECRET_DIR to separate absolute directories outside the repository. Mount only the listed files. Grant read access to container UID 10001 without making keys public. Keep the database owner's secret available only to the migration job. Do not include a signing private key from your identity provider. Do not use lab_identity.py for deployment.
4. **Set nonsecret configuration.** Set TG_HOST to the API DNS name without a port, and TRUSTGUARD_TENANT to a unique lowercase tenant ID matching the profile. The API certificate must cover TG_HOST. Use one deployment per tenant. Limit public ingress to a separate managed HTTPS edge which verifies the upstream certificate and preserves the Host header. Restrict traffic to known clients. Apply header, upload, idle and total timeouts, a 128 KiB body limit and per-client limits before forwarding. The built-in session cap of 20 attempts per second is per worker and cannot replace these controls.
5. **Migrate with traffic drained.** Back up first. Use the command below for migration, then apply deploy/permissions.sql as tg_owner on the same database. The gateway checks schema version 8, identity binding, tenant, signed ledger, TLS and role privileges at startup. Migration can create schema objects and is never triggered by a request. Reapply grants after each reviewed migration. Revoke schema-owner login outside deployment windows where supported.
6. **Start privately and verify.** Run the remaining commands. Check readiness and the protected workflow through the actual ingress using dedicated test identities before switching traffic. The health endpoint identifies a running process. Readiness also checks the signed root and model state. Never log authorization headers, request bodies, query strings or private keys.

```sh
docker compose -f compose.production.yaml --profile migration config --quiet
docker compose -f compose.production.yaml --profile migration run --rm migrate
# Apply deploy/permissions.sql with the migration role before starting.
docker compose -f compose.production.yaml up --wait --wait-timeout 180 gateway
curl --fail --cacert "$TG_SECRET_DIR/api-ca.pem" --resolve "$TG_HOST:8443:127.0.0.1" "https://$TG_HOST:8443/ready"
```

## Files supplied by the operator

| Directory | Name | Contents |
|---|---|---|
| Profile | issuer.json | Issuer, audience, tenant, verification key filenames and principal scopes |
| Profile | Each listed PEM | RSA public keys of at least 2048 bits |
| Secrets | ledger.key | Exactly 32 random binary bytes. Back up separately. Replacing it without a migration invalidates existing ledger records. |
| Secrets | runtime.json | JSON with exactly host, port (integer), dbname, user (tg_runtime) and password |
| Secrets | owner.json | Same structure with user tg_owner, mounted only for migration |
| Secrets | pg-ca.pem | Database CA trust bundle |
| Secrets | server-chain.pem and server.key | API certificate chain and matching TLS private key |
| Secrets | api-ca.pem | Trust bundle for the API readiness probe |

Example public profile structure. Replace all sample subjects and URLs. Keep the role mapping under change control.

```json
{
  "issuer":"https://identity.example.org",
  "audience":"trustguard-api",
  "tenant":"support-team",
  "keys":{"key-01":"key-01.pem"},
  "principals":{
    "service-01":{"role":"agent","tools":["read_document","create_ticket"]},
    "person-02":{"role":"reviewer","tools":["create_ticket"]},
    "person-03":{"role":"auditor","tools":[]}
  }
}
```

The issuer must produce RS256 assertions with exactly kid, alg and typ (at+jwt) in the header. Claims include iss, aud, tenant, sub, iat, nbf, exp and a unique jti. Exchange once at POST /sessions. The resulting bearer session lasts up to ten minutes. Use POST /agent/runs with a unique 32-character lowercase hex request_id and a goal plus the required [authorized_intent](CALLER-PERMISSIONS.md), then GET /agent/runs/{id}. Reviewers use GET /pending and POST /approvals with approval_id and accept. GET /audit, /tickets, /metrics and /operations require a reviewer or auditor. End sessions with DELETE /sessions/current. Only /health and /ready are public. The service rejects browser Origin headers and query strings. Use a trusted backend client.

## Release gates and rollback

- Require a successful production-profile CI run, reviewed vulnerability findings, immutable image provenance, issuer contract tests, approved authorization mappings and a staging restore exercise. Keep the lab database and the production database separate.
- Test peak load and sustained traffic with realistic ledger sizes. Each PostgreSQL transaction takes a shared advisory lock for the workspace and approvals verify history. Throughput may fall as the ledger grows. Track latency, retries, memory, storage growth, queue age, 429 and 5xx counts. Existing counters are per process. Export audit checkpoints to independent storage and alert on chain failures.
- Review retention for revoked grants, completed runs and ledger entries. Do not prune signed history in place. Plan retention and tested archival before live traffic. Treat prompt screening as a heuristic. Continue checking approval identity and tool scope independently.
- On integrity failure, stop traffic and preserve evidence. On a bad rollout, drain connections and revert to the last approved image only if the schema remains compatible. Otherwise restore to an isolated database, fence old sessions and assertions, reconcile committed tickets against external records, verify the ledger with the original key and test before reopening. The bundled SQLite restore utility is not a PostgreSQL recovery tool.
- Bring a real identity provider, ingress, monitoring, recovery objectives and business-tool integrations through environment-specific review. Deployment remains blocked until the responsible operator verifies these gates.
