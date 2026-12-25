# Concurrent approval experiment

## What happens when reviewers disagree?

The first valid decision committed for an approval ID wins. The API consumes the stored approval and writes its outcome in one transaction. If the winning reviewer rejects, the request closes without a ticket. Later votes return BLOCK. This policy has no veto period or majority voting. A later rejection cannot undo a committed ticket.

Each run uses four fresh SQLite databases, one per concurrency level, with an independent reviewer credential per worker. For each level, ten requests receive all approvals, ten receive all rejections and ten alternate votes by reviewer index. In the single-worker control the alternating group always approves. A thread barrier releases each batch against POST /approvals using a shared FastAPI TestClient. Requests can reach the database in any order.

The harness requires one terminal response per batch and a block on every subsequent vote. It reopens the store, verifies the ledger and event count, compares approved references with persisted receipts, checks ticket counts and rules out unresolved approvals. The recorded runs each covered 120 batches and 870 votes. All 750 losing submissions were blocked in each run. The number of tickets depends on who wins a split vote.

## Observations on one Windows host

| Reviewers | Votes | Baseline p95 ms | Queued p95 ms | Baseline votes/s | Queued votes/s |
|---:|---:|---:|---:|---:|---:|
| 1 | 30 | 39.25 | 55.78 | 36.67 | 23.48 |
| 4 | 120 | 147.26 | 173.13 | 31.85 | 25.25 |
| 8 | 240 | 400.49 | 326.76 | 20.98 | 26.32 |
| 16 | 480 | 975.87 | 564.27 | 15.89 | 28.88 |

The baseline lets threads compete for SQLite's immediate transaction. Phase 9 serializes acquisition in a Store instance before opening the connection. SQLite still coordinates separate instances. Lock acquisition has no fairness guarantee. Waiting ten seconds for this process lock returns HTTP 503 with Retry-After 1. Other database failures are separate. Retry the original approval ID after a queue timeout. Do not create a new request for the same intended write.

Latency uses nearest-rank percentiles from after barrier release through HTTP response, excluding scenario setup. Rates divide completed votes by total batch time, including dispatch and synchronization. Timing includes in-process client overhead. The baseline and queued runs occurred sequentially with uncontrolled background load. The single-worker and four-worker measurements worsened. The higher-concurrency improvements warrant repeated trials on a dedicated host. This experiment cannot establish a production service objective or predict network, PostgreSQL or multi-process capacity.

## Reproduction

From an installed Python 3.12 environment, run the following commands in the project root. Results print to standard output. Use UTF-8 if saving them for the dashboard.

```sh
python contention.py --baseline
python contention.py
python -m unittest test_contention test_controls
```

The bundled [baseline](evidence/v9/baseline.json) and [queued results](dashboard/races.json) retain every synthetic vote and latency. The harness omits bearer tokens. Synthetic receipt references are short hashes. The browser explorer reads the second file. The queue-timeout test simulates failure to acquire the lock. The rollback test raises an exception before audit insertion and reopens storage. Neither test simulates abrupt power loss.

