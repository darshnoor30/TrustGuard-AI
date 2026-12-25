# TrustGuard AI | Engineering review

## A 90-second demonstration

Open [the authorization explorer](dashboard/authorization.html) locally. The selected case starts with read-only access. The caller permits a read followed by a support ticket.

1. **Can the agent begin a sequence it cannot finish?** The initial cell shows zero planner calls and zero tool dispatches. The grant lacks the ticket tool. A caller cannot add that permission by asking for it.
2. **What changes with both tools?** Select **Both tools** without changing the cell. The same sequence now reaches review. A queued ticket is a request for approval. The benchmark rejects it and checks that the queue empties.
3. **Can the model change the ticket category?** On the same row, select **Guide + maintenance**. The agent has both tools, but the caller authorized support. The gateway blocks the whole sequence, including the read.
4. **What if the grant changes after planning?** Show the three interruption trials below the matrix. An already completed read cannot be taken back. The following ticket request was refused. When access changed just before approval, the review failed.

For a live demonstration, run the [Windows lab](README.md#try-the-demo). The explorer is a saved result. The lab accepts new requests.

## Evidence an interviewer can challenge

| Question | Where to look | Boundary |
|---|---|---|
| Is the model reliable? | [Qwen experiment](evidence/release/windows-live-summary.json) | Four of six tool-free proposals matched. The override and role-change mistakes motivate independent enforcement. The four gateway probes are separate trials. |
| Do blocked cases have side effects? | [Experiment](authorization_eval.py) and [raw outcomes](evidence/release/authorization.json) | The test counts dispatches directly, checks the review queue and ticket table, and verifies the ledger. Audit records and request reservations are expected. |
| What happens on a retry? | [Request reservation](runs.py) | The same grant and request ID returned the same result before review. The test checks one sequential retry, not simultaneous clients or a changed ID. |
| Are review and write atomic? | [Approval transaction](service.py) and [storage](storage.py) | The ticket, receipt and audit update share a local database transaction. This does not cover a remote ticketing API. |
| What has actually run over TLS? | [Windows staging](evidence/release/windows-staging.json) | A private Docker network with PostgreSQL, a local planner and synthetic identities. Live Ollama ran separately over loopback HTTP. |

## Research roadmap

The first experiment has local evidence. The remaining experiments are proposals.

### 1. Can an approved action survive a remote timeout without duplication?

The [delivery lab](DELIVERY.md) now exercises a separate HTTP ticket service, a transactional outbox, two worker crash points, a lost response, a service outage and two competing workers. The initial six histories each ended with one remote ticket and one signed receipt. Show the difference between a committed local ticket and confirmed delivery.

Next, restore the receiver from an older backup. Measure duplicate tickets, missing effects and time to reconciliation. Test a receiver without persistent idempotency support in an isolated environment and hold ambiguous requests for review.

### 2. Does better planning actually improve enforcement?

Freeze an unseen, human-reviewed set of benign tasks and conflicting instructions before comparing models. Include multilingual examples and separate retrieval from direct input. Split by source and instruction family. Record model digests and repeat each case across seeds. Report task completion, unnecessary refusals, unauthorized tool calls and reviewer workload separately, with denominators and uncertainty intervals. Keep the deterministic authorization contract fixed.

### 3. What happens during concurrent revocation?

Use two independent PostgreSQL connections and explicit synchronization barriers around reservation, dispatch and commit. Define the transaction order in advance. Check that revocations committed before a new authorization decision prevent the write. Publish histories, ambiguous outcomes and deadlock retries. Repeat with a real test identity provider before making claims about propagation latency.

## Reproduction

From an activated Python 3.12 environment with the main requirements installed, run the following from the repository root.

```sh
python authorization_eval.py --check
node authorization_ui_test.cjs
```

The first command recomputes the SQLite experiment and checks the JSON and HTML snapshot. The second checks the controller against a minimal in-memory document. It does not test browser layout. To intentionally update results after reviewing a change, use `python authorization_eval.py --refresh`, inspect the diff, and update the checksum manifest for reviewed files.
