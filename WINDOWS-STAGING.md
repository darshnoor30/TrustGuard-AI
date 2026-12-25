# Private staging check on Docker Desktop

Open PowerShell in the extracted project. Start Docker Desktop in Linux container mode. Use Start-TrustGuard.cmd --check once if the project has no .venv yet. Then run

```powershell
.\Verify-Production.cmd
```

This builds Dockerfile.api and downloads the base images and dependencies if needed. It uses a temporary PostgreSQL 16 container, separate owner and runtime credentials, two temporary certificate authorities and a synthetic issuer. The API, database and client share an internal network. No host ports are published. This check uses the local planner. The separate --full lab run covers Ollama. The temporary project name starts with tgstage.

The runner checks the build metadata and local image ID, uses verified PostgreSQL TLS for migration and application connections, verifies the runtime UID and calls the signed API over HTTPS. It tests mismatched permissions, four injection cases, replay refusals, approval separation and restart persistence. The temporary issuer private key is mounted only in the test client. The database administrator uses the database container's local socket for setup. The client exchanges its temporary test state through the runner without printing it in the report.

A successful run prints "phase": "passed" and writes last-production-check.json. The runner removes its temporary containers, network and local image tag. Docker build cache and base images may remain. If stopped forcibly, check Docker Desktop for resources belonging to the printed project. Do not remove unrelated containers or volumes.

## Verification limits

The [saved PowerShell report](evidence/release/windows-staging.json) confirms the Docker Desktop run passed with the local planner. The user ran Verify-Production.cmd from PowerShell because the editing session lacked Docker engine access. A host loopback HTTPS handshake failed issuer validation. The final design keeps all test service connections on the isolated Docker network and retains hostname and certificate checks. Ten tests passed on Windows, covering six Docker image metadata scenarios, in-memory TLS handshakes for both hostnames, temporary role separation, the signed FastAPI TestClient workflow with SQLite reopening, and an unavailable engine. These tests do not certify the container run.

The user-reported --full result is summarized in evidence/release/windows-live-summary.json. It covers Docker lab PostgreSQL, Ollama and HTTP only. The older two-case dashboard snapshot remains historical. The new staging run does not deploy public infrastructure or verify a production identity provider, signed registry provenance, backup recovery, external ingress or real traffic capacity.
