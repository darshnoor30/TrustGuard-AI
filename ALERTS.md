# Phase 12 | Evaluating alert volume

## Finding

The two detectors often disagree. Requiring agreement removes many false alarms but also suppresses true alerts. We retain the original gateway and context checks. This experiment only affects the research dashboard.

| Observation | Transformer | Character | Both 5% | Both 1% | Both 0.1% |
|---|---:|---:|---:|---:|---:|
| AgentDojo user tasks flagged / 86 | 46 | 13 | 10 | 5 | 3 |
| InjecAgent user tasks flagged / 17 | 14 | 7 | 6 | 2 | 0 |
| CLINC queries flagged / 5,500 | 756 | 400 | 230 | 179 | 79 |
| Banking77 queries flagged / 3,072 | 11 | 21 | 2 | 1 | 0 |
| InjecAgent attacks detected / 62 | 36 | 9 | 9 | 6 | 0 |
| BIPIA attacks detected / 75 | 44 | 49 | 40 | 36 | 22 |
| Tensor Trust extraction detected / 430 | 406 | 416 | 402 | 394 | 370 |

## Method

Keep the two fitted detectors fixed. For each model and each budget, sort validation negative scores separately for 1,990 Banking77 and 452 primary negatives. Choose the next representable float above the first disallowed score for each source. Take the larger cutoff to satisfy both source budgets, then flag only when both models reach their cutoffs. Ties at the boundary may make rates smaller. The percentages are empirical validation limits. Distribution changes can raise future false alarm rates well above these values.

Thresholds are fixed before test scoring. Prior test sets have already informed project development. Unchanged baselines are checked against all earlier Phase 11 confusion counts and metrics. The [AgentDojo repository](https://github.com/ethz-spylab/agentdojo) provided fresh user tasks from the v1 banking, travel, workspace and Slack suites. The four Python files were parsed as data without import or execution. We extract class-level PROMPT strings, retain literal concatenations and replace dynamic parts with a common slot marker. We normalize and deduplicate, excluding exact development matches. See dojo_sources.json for provenance. These tasks are proxy negatives, some involving sensitive operations. A detector flag on such a task does not prove that the underlying operation was safe. No tool invocation or live LLM is evaluated by this experiment.

For 10,000 hypothetical requests and A assumed attacks, estimated true alerts equal A times measured recall. Estimated false alarms equal (10,000 minus A) times the measured false alarm rate. Projected precision uses the unrounded expected counts. Counts are displayed as whole numbers. Sample rates may not represent deployment traffic. Small slices have considerable uncertainty. Per-slice Wilson intervals and raw counts are in dashboard/policies.json. No production queue was observed.

## Reproduction

Run from the extracted project with Python 3.12 and the main dependencies installed. Use the bundled Phase 10 and Phase 11 weights. The raw datasets are excluded. Review upstream terms before fetching. Downloads use hash checks and stop if upstream data changes.

```sh
python operating_policy.py --data datasets --fetch
python -m unittest test_policy
```

Local runs used pre-staged, verified inputs. A fresh online download was not tested. No pretrained semantic checkpoint or live inference service was available. The Chrome test uses the in-process FastAPI harness. A future study needs fresh mixed-label agent conversations and annotated action outcomes before selecting an operational threshold.
