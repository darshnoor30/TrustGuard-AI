# Recovery and deployment rehearsal

## Verified scenario

Two child processes serve the signed FastAPI app on independent loopback ports and share one temporary SQLite database. The drill creates its own keys and synthetic identities. The designated test worker exits with code 73 only when it observes a ticket and its receipt inside an open transaction before the matching audit insert. This fault exists only in resilience.py. No external kill command or production route is used.

The survivor found zero tickets and the original review still pending. The first retry created one ticket and the second was blocked. A replacement worker and the survivor then raced on ten requests with two HTTP submissions each. Each race had one approval and one block. We captured a backup with both workers running and one additional request pending, stopped the workers, restored to a new path and started another worker. The new server returned 11 approved tickets and a valid audit chain. It rejected a prior session and an unused earlier assertion. The dashboard displays this recorded experiment separately from live readiness.

Run `python resilience.py` to reproduce. Success emits a JSON object. The packaged experiment ran twice with identical result files. The experiment does not simulate machine power loss, unavailable storage, an external ticket service or independent hosts. SQLite transactions cover the local synthetic ticket only.

## Managed SQLite backup

Use a private filesystem directory. Snapshots contain application data, grants and audit entries in plaintext. The authentication tag does not encrypt the file. Protect the signing key separately. Keep the source database and snapshot destinations under trusted operator control. The CLI refuses demo mode and PostgreSQL.

With a managed lab already provisioned as in OPERATIONS.md, use a shell with its original settings. Example PowerShell commands follow.

```powershell
$env:TRUSTGUARD_TENANT = "lab"
$env:TRUSTGUARD_DB = "secrets/lab.db"
$env:TRUSTGUARD_KEY_FILE = "secrets/ledger.key"
$env:TRUSTGUARD_ISSUER_FILE = "secrets/identity/issuer.json"
$tag = python recovery.py backup secrets/first.tgsnapshot
if ($LASTEXITCODE -ne 0) { throw "Backup failed" }
```

Archive the exact printed tag in independent storage with its trusted timestamp. Retain the original keys, identity configuration and snapshot in appropriately protected locations. Each backup needs a new destination. The SQLite online backup API creates a consistent image. Verification checks SQLite integrity, workspace binding, the ledger and receipt counts and categories. Historical databases with unlinked legacy tickets will fail this conservative check. Investigate mismatches before taking a replacement backup.

## Restore without overwriting the original

Stop writers before switching databases. Choose an acceptable recovery point using the separately retained tag and reconcile activity since that snapshot. Reusing the tag from an untrusted copy of the manifest cannot establish freshness. A valid older backup can lose later writes. Recovery cannot reconstruct them.

```powershell
python recovery.py restore secrets/first.tgsnapshot secrets/recovered.tgrestore --expected-tag $tag
if ($LASTEXITCODE -ne 0) { throw "Restore failed" }
$env:TRUSTGUARD_DB = "secrets/recovered.tgrestore/restored.db"
python -m uvicorn service:managed_app --factory --host 127.0.0.1 --port 8765
```

Use an unused destination. Failed restores may leave an empty directory. The CLI validates the manifest, hashes the staged bytes, verifies the database, revokes grants, closes outstanding approvals, removes seals and records a signed restore event. It publishes a new file only after successful checks. On Windows publication uses rename with no replacement. Other platforms use a hard link in the same filesystem.

Issue fresh credentials after the cutoff second. Assertions with issuance time at or before the restore cutoff are denied. Keep issuer and gateway clocks synchronized. Verify ticket counts, the ledger, a trusted checkpoint and the last restore time in reviewer operations before resuming. Reconcile pending work manually. Never reuse an old key file with a different database.

## Optional live PostgreSQL and Ollama test

The manually dispatched workflow in .github/workflows/live.yml requires an explicit local model name and tag, an independently verified 64-character lowercase SHA-256 model digest and a numeric Ollama release version. It uses a disposable runner and synthetic data, downloads the named image and model, verifies the digest, warms the model and runs a signed HTTP rehearsal through PostgreSQL. The model process shares the gateway network namespace and listens on loopback. The overlay publishes no model port. Successful runs upload live-result.json. No workflow was published or dispatched by this release.

The two Compose configurations passed configuration parsing. Docker Desktop startup timed out, WSL access was denied and no local Ollama service or model was available. Live PostgreSQL and inference remain unverified. The model must support structured output and fit runner resources. Test network reachability in the same local launch environment. A connection from another isolated shell timed out even for a bare test listener on the same port.

This release has no independent security review or production-scale benchmark. It does not establish a recovery time objective, a guaranteed recovery point or multi-region availability.
