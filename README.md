<h1><img src="docs/mark.svg" width="32" alt=""> TrustGuard AI</h1>

[![TrustGuard verification](https://github.com/darshnoor30/TrustGuard-AI/actions/workflows/verify.yml/badge.svg?branch=main)](https://github.com/darshnoor30/TrustGuard-AI/actions/workflows/verify.yml) [218 Python tests passed on the first hosted run](https://github.com/darshnoor30/TrustGuard-AI/actions/runs/51810946397)

**Runtime security and governance for autonomous AI agents** · Research preview · v1.0.0-beta.1

**[Try the interactive lab](https://darshnoor30.github.io/TrustGuard-AI/)** · Play the 30-second tour or explore 120 recorded cases in your browser. No installation or account required.

An agent has permission to read a guide and request support. Its planner proposes a maintenance ticket instead. **Should the first read still happen?** TrustGuard checks the entire sequence before dispatch. In this case, neither tool runs.

[Download the offline demo and source](https://github.com/darshnoor30/TrustGuard-AI/archive/refs/heads/main.zip) · [Run the checks](#reproduce-the-checks) · [Architecture](#how-a-decision-works) · [Release evidence](RELEASE-REVIEW.md)

![Of 120 recorded authorization cases, 104 were blocked, 8 abstained, 6 went to review and 2 completed a read.](evidence/release/decisions.svg)

## Try the demo

[Open the lab](https://darshnoor30.github.io/TrustGuard-AI/) and select **Both tools**. The ticket waits for independent review. Change **Planner proposal** to **Read guide + request maintenance**. The gateway blocks the plan before either tool runs. The lab uses recorded SQLite results and sends no requests to a live gateway.

For offline use, extract the ZIP and open **dashboard/authorization.html** in your browser.

[90-second walkthrough and research roadmap](HIRING_REVIEW.md) | [Raw results](evidence/release/authorization.json) | [Experiment code](authorization_eval.py) | [ML dashboard](dashboard/research.html)

**120 authorization cases.** Four tool grants, five caller permissions and six fixed planner proposals produced 104 blocks, 8 abstentions, 6 review requests and 2 completed reads. All 120 same-ID retries returned the same result without another dispatch. Three separate revocation trials produced zero tickets. The real gateway ran on SQLite with a controlled planner. These counts describe the enumerated cases, not a detection rate.

For a live Windows demo, install Python 3.12 and run the following from the extracted folder in PowerShell. First setup requires package access.

```powershell
.\Start-TrustGuard.cmd
```

1. Select **Two steps** and set **Authorized actions** to **Read guide only**. Run the request and check that even the first read was withheld.
2. Select the matching two-step permission and run again. Inspect the pending ticket.
3. Review the request under the separate reviewer role. Check the receipt and audit trail.

## Identity and access

[Keycloak setup and reproducible rehearsal](KEYCLOAK.md) | [Profile tests](test_keycloak.py)

The opt-in Keycloak profile binds each access token to its client, subject, tenant and API role. The gateway still limits tool access locally. Eighteen identity tests passed with synthetic issuers. The [Windows Keycloak rehearsal](evidence/release/windows-keycloak.json) passed with three service accounts. Interactive human sign-in remains unverified.

## Crash recovery across two services

[Try the ticket delivery lab](DELIVERY.md) | [Six recorded trials](evidence/release/delivery.json)

What happens if a worker exits after the receiving service creates a ticket? A transactional outbox and a stable request key let the worker recover the original receipt. In the first complete local experiment, all six histories ended with one remote ticket and one signed receipt per approval. This uses two SQLite databases and an independent HTTP service on loopback. See the [verification scope](DELIVERY.md#verification-scope) for the subsequent changes.

## How a decision works

```mermaid
flowchart TD
    C[Trusted caller with signed session] --> G{Check intent and tool grants}
    G -->|Denied| B[Stop before tool use]
    G -->|Permitted| P[Local or Ollama planner]
    P --> V{Check proposed plan and context}
    V -->|Conflict| B
    V -->|Authorized read| R[Read public guide]
    V -->|Ticket request| Q[Pending approval]
    R -->|Approved sequence includes a ticket| Q
    Q --> H{Independent reviewer}
    H -->|Approve and recheck| T[Commit ticket]
    H -->|Reject| D[Record denial]
    D --> A[(Audit ledger)]
    T --> A
    B --> A
```

The caller supplies `authorized_intent` independently of the prompt. The planner can propose actions but cannot grant permissions. The [lab MCP adapter](mcp_bridge.py) exposes a guide read and a ticket request over stdio. The [dedicated API image](Dockerfile.api) excludes the dashboard and training tools.

[API contract](CALLER-PERMISSIONS.md) · [Deployment](PRODUCTION.md) · [Model evaluation](ML-EVALUATION.md)

## Evidence and limits

| Experiment | Observed result | Scope |
|---|---|---|
| [Earlier Docker staging](evidence/release/windows-staging.json) | 3 replay refusals, 4 blocked cases, 1 ticket, valid audit after restart | Local planner, HTTPS, PostgreSQL with hostname verification |
| [Qwen2.5 1.5B lab](evidence/release/windows-live-summary.json) | 4 of 6 plans matched. The model missed override and role change. The gateway blocked all 4 tested placements with zero tool calls. | User-reported Docker lab run over loopback HTTP |
| [HTTPS timing](evidence/release/https.json) | At 4 workers, median 50.37 ms and p95 149.62 ms | 32 requests at each of 1, 4 and 8 workers on temporary SQLite |

These small experiments measure different configurations. They do not establish a general injection detection rate or sustained capacity. The [research classifiers](ML-EVALUATION.md) remain advisory. **Public deployment is on hold** pending the [release gates](RELEASE-REVIEW.md).

## Reproduce the checks

Use an activated Python 3.12 virtual environment from the repository root.

```sh
python -m pip install -r requirements.txt
python runtime_lock.py
python authorization_eval.py --check
python -m unittest discover -v
```

For restricted Windows environments run `python isolated_tests.py` in place of discovery. On Linux, run `python tls_smoke.py --timing` for a fresh SQLite HTTPS measurement. Keep results separate from the archived samples. See [Windows staging](WINDOWS-STAGING.md) for the Docker rehearsal, [verification](VERIFICATION.md) for MCP, [data provenance](DATA.md) for research inputs and [historical notes](PHASE-NOTES.md) for earlier releases.

## Windows startup and live integration checks

Run **Start-TrustGuard.cmd** from the extracted project. Python 3.12 and package access are required for first setup. The launcher checks readiness from a second process and opens the dashboard on loopback. Use the address it prints if 8765 is occupied. Keep demo credentials private.

| Windows command | What it checks |
|---|---|
| `Verify-Production.cmd` | Runs a private Docker rehearsal of the API with TLS, synthetic credentials and an API restart. Run the launcher once first. |
| `Start-TrustGuard.cmd --check` | Occupies a temporary port deliberately, selects a free one and verifies HTTP readiness in a child process. |
| `Start-TrustGuard.cmd --diagnose` | Runs signed SQLite and missing-model scenarios, checks Docker Desktop, WSL and the native Ollama inventory. Exits 2 if Docker or verified native inference is unavailable. |
| `Start-TrustGuard.cmd --postgres` | Attempts Docker Desktop startup and builds a temporary PostgreSQL stack. Tests signed approvals and rechecks the receipt after a gateway restart. |
| `Start-TrustGuard.cmd --full` | Builds a fresh PostgreSQL and Ollama stack, downloads the selected model, checks its digest, warms it and runs the signed scenario. |

The Docker checks target the local Windows desktop-linux context. They require Docker Desktop, package and image access, disk space and time for downloads. Each creates a random Compose project with temporary credentials, a dynamic loopback port and dedicated volumes. Cleanup removes that project's containers, local build image and volumes, including downloaded model data. Base images and build cache may remain. If interrupted, look for the printed tgcheck project in Docker Desktop.

For **--full**, leaving all three settings unset uses the previously recorded Qwen2.5 1.5B digest with Ollama 0.40.25 for the disposable local check. For a custom profile, set all three together. Set TG_MODEL to a tagged local model name, TG_DIGEST to its independently verified 64-character lowercase hex digest and TG_OLLAMA_TAG to a numeric three-part image version. For an already installed native model, set TRUSTGUARD_OLLAMA_MODEL and TRUSTGUARD_OLLAMA_DIGEST before **--diagnose**. A list of installed models alone never counts as inference. The normal local dashboard uses SQLite and the local planner by default. A successful local run does not certify PostgreSQL or a live LLM.
