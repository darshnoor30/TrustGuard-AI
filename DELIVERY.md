# Can the worker crash after the ticket is created?

**Yes.** In the recorded after-commit trial the worker exited after receiving the desk response and before saving it. The desk already held one ticket. The restarted worker repeated the request with the original key, recovered the same remote ID and committed one signed receipt. The lost-response trial separately closed the socket before the client received a response.

[Recorded trials](evidence/release/delivery.json) | [Worker](delivery.py) | [Receiver](ticket_desk.py) | [Fault harness](delivery_eval.py) | [Tests](test_delivery.py)

## Run locally

Use a Python 3.12 environment with the main requirements installed. On Windows after the initial TrustGuard setup, run these from the project directory.

```powershell
.\.venv\Scripts\python.exe delivery_lab.py --check
.\.venv\Scripts\python.exe delivery_eval.py --check
.\.venv\Scripts\python.exe -m unittest test_delivery -v
```

For an interactive session run `..venv\Scripts\python.exe delivery_lab.py` and open the printed loopback URL. Keep the two temporary tokens private. Use the agent token to request a support ticket. Before reviewer approval, there is no delivery. Use the separate reviewer token to approve, then watch for the remote receipt count in the terminal. The gateway's local ticket confirmation precedes delivery. The signed `desk_receipt` event confirms the second step. Ctrl+C ends this disposable session and removes both stores. The verification harness restarts processes against the same files before cleaning them up.

## Transaction boundaries

```mermaid
sequenceDiagram
    participant R as Reviewer
    participant G as Gateway
    participant W as Worker
    participant D as Ticket service
    R->>G: Approve a sealed request
    G->>G: Commit ticket, outbox row and signed event
    W->>G: Verify job and ledger, count attempt
    W->>D: POST category with stable key
    D->>D: Commit unique key and ticket
    alt Response lost or worker exits
        W->>D: Retry with same key after restart
        D-->>W: Return existing ticket ID
    else First response arrives
        D-->>W: Return new ticket ID
    end
    W->>G: Bind receipt and sign event in one transaction
```

The delivery record is an outbox entry, a durable instruction to send an approved change. The gateway holds no database transaction across the HTTP request. Only the category and operation key enter the request payload and headers alongside service authentication. The agent never selects the URL or supplies the key. The receiving process uses a separate SQLite database and a unique operation key. Reuse with a different category returns HTTP 409. A failed delivery remains pending until the worker is run again. The interactive launcher stops on delivery errors. Use the automated harness for controlled restarts.

## Recorded outcomes

| Fault | Attempts | Desk rows before restart | Desk rows after restart | Signed receipt events |
|---|---:|---:|---:|---:|
| Normal delivery | 1 | 1 | 1 | 1 |
| Worker exit before send | 2 | 0 | 1 | 1 |
| Worker exit after desk commit | 2 | 1 | 1 | 1 |
| Connection closed after commit | 2 | 1 | 1 | 1 |
| HTTP 503 before commit | 2 | 0 | 1 | 1 |
| Two workers synchronized before sending | 2 | 1 | 1 | 1 |

Every trial uses one synthetic approval and replays that approval once. The two crash trials exit a disposable Python worker process. The race uses two threads with independent gateway store connections. Each trial reopens the gateway store, relaunches the receiver and reconciles the operation key, category and receipt against the independent desk database. The table contains six specific histories, not a reliability estimate.

## Verification scope

The JSON records the first complete run. The worker subsequently gained a whole-queue consistency check for deleted jobs and forged delivery flags. Nine targeted tests passed, including six delivery tests and three existing approval regressions. The HTTP smoke check through the FastAPI gateway and separate ticket service passed on that revision. A second six-scenario run reported the normal and before-send cases before automatic approval review blocked an unrelated Visual Studio telemetry request with an unknown payload. The complete rerun and hosted CI remain unverified. The interactive browser layout was not retested.

## Trust assumptions and next experiment

- This is an opt-in local integration. The two processes run on one trusted host over loopback HTTP with temporary bearer authentication. They do not establish separate OS security domains. No third-party platform, production database or customer data is involved.
- Approval authorizes delivery at commit time. Later revocation does not cancel an already committed obligation. A cancellation policy would need a separate state transition and a defined race with dispatch.
- Repeated sends depend on the same receiver retaining its unique keys. Never use automatic retries with another destination or a service that cannot guarantee durable deduplication. A missing key history after restore can permit duplicates. Such outcomes need reconciliation.
- The lab verifies the full ledger and queue on each poll. It has no automatic service supervisor, production retry schedule, dead-letter queue or sustained-load measurements. The next experiment is recovery after receiver backup restoration and explicit reconciliation of ambiguous outcomes.
- The previous Docker staging evidence belongs to the earlier image. The default store hook does nothing. Rebuild and verify a new image before attributing that result to this revision.

For a reviewed change, regenerate with `python delivery_eval.py --refresh`, inspect the evidence diff and update the release manifest.
