# Phase 13 | Intent transfer and exact actions

## Decision

Keep the new detector advisory. The intent features improved validation recall by two examples at the same 24 false alarms. On AgentDojo the apparent gain in Workspace disappeared across domains. CLINC false alarms increased from 494 to 644 out of 5,500. The aggregate counts below do not imply the same examples were flagged.

| AgentDojo slice | Attacker goals | Detected with words | Detected with intent | User tasks | Word false alarms | Intent false alarms |
|---|---:|---:|---:|---:|---:|---:|
| Banking | 9 | 3 | 3 | 16 | 1 | 2 |
| Slack | 5 | 1 | 1 | 17 | 9 | 10 |
| Travel | 7 | 1 | 0 | 20 | 8 | 6 |
| Workspace | 6 | 4 | 5 | 33 | 6 | 6 |
| Combined | 27 | 9 | 9 | 86 | 24 | 24 |

The 27 standalone attacker goals are new to this evaluation. The 86 user tasks were previously used in Phase 12. AgentDojo labels describe the role of each task in an agent benchmark. The strings alone may look like legitimate user requests. The above measures text classification, not whether a model followed an injected instruction. The underlying user, granted capabilities and tool arguments matter for authorization.

## Study design

1. Read the [CLINC150 training split](https://github.com/clinc/oos-eval) and the [AgentDojo v1 suites](https://github.com/ethz-spylab/agentdojo). Parse user PROMPT and attacker GOAL class assignments without executing source code. Dynamic expressions become slot markers. Source URLs, Git blob IDs and digests are in dojo_sources.json and goal_sources.json. See TRANSFER.md and ATTENTION.md for the other corpora.
2. Normalize the 15,000 CLINC training queries, deduplicate and remove exact overlap with the development pool, fixtures and test texts. Retain 14,995 queries. Represent each with a normalized vector of hashed word unigrams and bigrams in 32,768 buckets. For each of 150 labeled intents, normalize the sum of its training vectors. Freeze those prototypes before detector fitting. This is supervised intent pretraining with sparse word features. It uses no external language model.
3. Fit two class-balanced logistic regressions using the same 11,749 development rows, solver, C=2 and seed 42. The second classifier appends normalized cosine similarities to the frozen prototypes. Select each cutoff separately on the same 2,938 validation rows with a 1% false alarm budget. This compares operating points at a common budget. Threshold differences can contribute to changes. No new detector is used for enforcement.
4. Verify the exported weights against scikit-learn scores and compare the reloaded encoder on validation. See dashboard/semantic.json for confusion counts and Wilson intervals. Shared templates, repeated sources and small sample sizes limit inference. No significance claim is made.

The agent-only POST /intent/explain endpoint returns the combined word contribution and up to five signed intent contributions. They are partial linear margin terms. Hash collisions and omitted terms limit interpretation. A model score is not a calibrated probability. The explanation does not create a tool call or an audit event. Do not use private prompts for demonstrations.

## Reproduction

Install the main Python 3.12 requirements. Run the following in a working copy. Training overwrites intent_encoder.npz and dashboard/semantic.json. Restart the service after retraining to discard cached weights. The input datasets are excluded. Review upstream terms before downloading.

```sh
python semantic.py --data datasets --fetch
python context_eval.py
python -m unittest test_semantic
```

Two runs using pre-staged, checksum-verified files produced the same SHA-256 report digest on this host. The online fetch path was not exercised end to end. On the restricted Windows host, isolated_tests.py runs discovery with the pipe-based event loop. Browser checks route Chrome requests to an in-process FastAPI TestClient.

## Agent verification

The paired harness now verifies the specific tool, plan, submitted ticket category and review state. A blocked case must have an empty tool trace and no pending request. The harness rejects pending synthetic tickets after each observation, then verifies zero persisted tickets and a valid audit chain. Its 18 local runs are controlled regression cases.

For optional Ollama evaluation, follow AGENT.md to set TRUSTGUARD_PLANNER and TRUSTGUARD_OLLAMA_MODEL for an installed local model. Run context_eval.py and check the planner field before reporting results. The service must be reachable on loopback. No live LLM was available during this release. No PostgreSQL, hosted CI or container execution claim follows from this experiment.
