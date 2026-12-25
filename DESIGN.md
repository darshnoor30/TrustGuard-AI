# Trust boundary and design review

## The decision

A text classifier can advise a policy engine. It cannot grant access. TrustGuard mediates two fixed actions, reading a public fixture and inserting a local ticket. The caller must possess a valid agent credential. An independent review credential must authorize the exact pending write before it expires. The only managed side effect is a SQLite insert. A client with direct database access is outside this boundary.

```mermaid
flowchart TD
  Client[Agent] -->|Bearer grant| API[FastAPI]
  Client -->|stdio| Bridge[MCP bridge]
  Bridge -->|HTTP| API
  Bridge -->|Trusted local mode| Store
  API --> Store[Workspace store]
  Store --> Auth{Role, quota and tool scope}
  Auth -->|Deny| Log[Ledger]
  Auth -->|Eligible| Check{Text and arguments}
  Check -->|Risk or invalid target| Log
  Check -->|Public read| Log
  Check -->|Ticket| Queue[Sealed request]
  Queue --> Review{Independent reviewer}
  Review -->|Reject or invalid| Log
  Review -->|Valid and unused| Write[Ticket and receipt]
  Write --> Log
```

## Guarantees and counterexamples

| Boundary | Enforced behavior | Residual risk |
|---|---|---|
| Caller | 256-bit opaque bearer grants, SHA-256 at rest, TTL and revocation | No identity provider, device binding or human identity proof. A shared terminal can expose both roles. |
| Workspace | A configured name and key bind one SQLite store. A different name or key cannot reopen it. | Separate instances need separate files, keys and OS permissions. There is no shared multi-tenant service. |
| Scope | The server checks fixed tools, exact argument keys, category and target. Write scope is rechecked for both parties. | Only mediated calls are controlled. Direct tool access is outside the model. |
| Text | Rules and the original classifier can veto requests. The candidate records a score. | Legacy requests may omit text. Trusted ingestion is needed to ensure the gateway sees every source. |
| Approval | A domain-separated HMAC covers request ID, token hash, actor, workspace, expiry, category, policy and tool. The reviewer cannot replace arguments. | Exact actor comparisons assume a trusted issuer maps one user to a stable identifier. |
| Atomicity | BEGIN IMMEDIATE serializes writers. Consumption, seal removal, ticket, receipt and event commit together. An injected write failure rolls everything back. | Two separate submissions can create distinct requests. A remote ticket API would need idempotency keys and a transactional outbox. |
| Budget | Default 180 per actor and role per fixed minute across issued grants. Applies to action requests, explanations and reviews. | Read endpoints and invalid credentials are outside the quota. Minute boundaries permit bursts. This is not a denial-of-service control. |
| Evidence | New events include HMACs and SHA-256 links. An authenticated root binds the ordered event bytes and stored hashes. | An attacker controlling the host, signing key or full snapshot can subvert local evidence. Preserve a checkpoint elsewhere. |
| Privacy | Raw prompts, context, plaintext bearer tokens and approval secrets are excluded from event bodies. | Actor IDs, labels, decisions, references and scores remain sensitive. Explanations disclose words from the submitted text. |

### Integrity and cost

Each append extends the ordered digest and signs its value and count under a distinct HMAC domain. Before a write, the gateway recomputes this digest from the stored event bytes and digest columns in order. It compares against the authenticated value in the same transaction. This avoids parsing every JSON record and checking every per-event MAC on the approval path. The audit endpoint still checks both. A mismatch denies the write. Reads can continue during an integrity incident. No process automatically repairs a damaged ledger.

Both methods are linear in history size. The measurement script seeds synthetic events, then times 20 sequential approvals per initial ledger size, including local commits. It excludes network, request creation and human delay. Median and nearest-rank p95 are descriptive for one Windows run. Future scaling work should compare externally witnessed segments and a bounded active tail, with explicit corruption and rollback tests.

### Migration and key handling

Start with a fresh database for the demo. Before upgrading an older store, stop writers and back up the database and any key. Opening a legacy database validates the available hash chain, records keyed tags for those rows, and invalidates unsigned pending approvals. Reissue them through the gateway. Legacy data can only be opened under the local workspace. Existing v4 scopes are retained. The migration cannot establish the authenticity of historical records before first opening them.

Set TRUSTGUARD_TENANT to a lowercase workspace name and TRUSTGUARD_DB to a private database path. By default a 32-byte secret is stored beside the database with a .key suffix. For separation, set TRUSTGUARD_KEY_FILE to a pre-provisioned file containing 32 random bytes. Protect it with OS permissions and separate backups. Never distribute keys, database snapshots or exports in a repository. Use the same configuration for trusted local MCP. The demo creates temporary storage. Do not run tests with operational secrets in the environment.

### Verification procedure

Use Save checkpoint twice, preserving the first export independently. The files include chronological events and a signed checkpoint. On the trusted host run the following command, substituting your actual filenames.

```sh
python integrity.py trustguard.db.key local earlier.json later.json
```

A successful check establishes the anchored prefix and verifies later v6 event MACs. A checkpoint cannot detect a rollback to a state newer than itself. The recorded HTML verifies hashes only. A rewritten HTML file could present different evidence. Generate a fresh trace with demo.py to review the running implementation.

### Deployment decision

Keep this build on loopback with synthetic tools. Before a pilot with real data, require separately authenticated identities, TLS, managed secret rotation, protected external audit storage, request and read limits, an authorized connector, retention and recovery tests, and an independent security review. This repository contains no external SaaS integration or deployment credentials.

