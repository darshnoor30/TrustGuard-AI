# Should the calibrated detector replace the gateway classifier?

**Decision — hold.** The new model detects more primary attacks than the original classifier. Its false alarms and missed instructions on other sources make it unsuitable for automatic blocking. The existing gateway and all tool permissions remain unchanged.

## Try it

Open dashboard/research.html and select **ML evaluation**. Choose a dataset to compare raw counts, recall and false alarms. Export results saves the underlying JSON. To score an individual text, launch the local lab, connect an agent credential, fill the prompt or context, then select **Explain a detector score → Calibrated · Research only → Explain text**. The score uses both text fields together. The output separates word and character contributions in log odds without echoing the input. The protected deployment does not expose this lab endpoint.

## Measurement

| Detector | Primary attacks caught / 811 | Primary benign flags / 418 | Tensor Trust extraction / 430 | InjecAgent attacks / 62 |
|---|---:|---:|---:|---:|
| Original 40-example classifier | 58 | 0 | 213 | 0 |
| Original plus rules | 285 | 0 | 226 | 1 |
| Earlier character model | 695 | 135 | 416 | 9 |
| Earlier small transformer | 760 | 180 | 406 | 36 |
| New calibrated classifier | 608 | 102 | 404 | 3 |
| Original plus rules plus new classifier | 608 | 102 | 412 | 4 |

All methods received the same normalized individual texts with their own thresholds. The rules row models the original single-text screen. It excludes retrieved-context conflict checks, approvals and runtime permissions. These are detection counts. They say nothing about completed tool calls. The two InjecAgent attacker subsets have 30 and 32 entries. No test slice was used to select the new configuration. Earlier development already examined most of these benchmarks, so they are not a blind certification.

The new detector raised 2 false alarms on 3,070 Banking77 texts and 21 on 5,483 CLINC queries. Both sources also contribute training negatives. It flagged 5 of 86 AgentDojo user tasks and missed all four positive examples in each small Hindi and Punjabi diagnostic. English, Hindi and Punjabi diagnostics use eight parallel handwritten examples each. Their purpose is to reveal language limitations. The multilingual, obfuscation, split-payload and hard-negative slices come from the primary test and must not be added to it.

## Design and limitations

- Inputs use 14 verified upstream files. The [original dataset notes](DATA.md), [transfer sources](TRANSFER.md), [transformer notes](ATTENTION.md) and dojo_sources.json describe provenance. The original injection corpus is by Mirza Akhi under CC BY 4.0. This experiment normalizes and partitions text, creates hashed features and fits derived models. No endorsement is implied. [CLINC](https://github.com/clinc/oos-eval) contributes 15,000 additional training queries treated as proxy negatives. The [AgentDojo](https://github.com/ethz-spylab/agentdojo) tasks are read as text using an AST parser. No external Python is executed. Raw upstream datasets are excluded from this package.
- The development pool contains 29,686 normalized examples. Exact duplicates are removed. Conflicting labels fail the run. Unicode normalization, case folding, format-character removal, whitespace folding and digit grouping keep matching groups together. Exclude original fixtures and prevent group overlap from development into evaluation. Shared templates and paraphrases can remain.
- The six-fold stratified group split uses seed 17 and strata by source and class. Four folds fit logistic regression on 19,790 texts including 1,651 positives. One fold fits a sigmoid calibrator on 4,948 texts. The remaining 4,948 determine the threshold and model. All additional CLINC training rows are proxy negatives. The experiment does not claim 19,790 independent attacks.
- Compare word, character and combined hashed features with equal class weights or equal source mass within each class. Each channel uses 65,536 buckets. The chosen model uses both channels and balanced classes. The earlier frozen transformer is a benchmark with a different training recipe. Comparisons do not isolate architecture.
- On selection, maximize detections under a 1% empirical false-alarm budget per negative source. Break ties by fewer false alarms and lower calibrated Brier score. The selected threshold is about 0.03615. Calibration reduced Brier score from 0.00312 to 0.00168 on selection. Primary holdout Brier was 0.27524. The large shift means the score cannot be interpreted as a reliable field probability. The report includes reliability bins, estimated calibration error, average precision for mixed slices, confusion counts and Wilson intervals. Correlated examples can make intervals optimistic.
- The review script applies project-specific minimums chosen during this analysis. It checks for recall below 90%, false alarms above 1% and new false alarms from adding the model to the original screen. These are diagnostic criteria, not industry standards. Tiny slices are deliberately conservative. Passing would require further human review. No script promotes a model or rewrites the active classifier.

## Reproduce in a fresh Python 3.12 virtual environment

Use requirements-ml.txt for the standalone experiment. Use the project's regular requirements for the full gateway suite. Keep generated data outside version control. The source loader downloads only when explicitly requested, checks the stored digests and refuses source changes. If a branch moves, supply the pinned files locally. Use a new output directory each run.

```sh
python -m pip install -r requirements-ml.txt
python calibrated_train.py --data datasets --fetch --output ../ml-run-1
python calibrated_train.py --data datasets --output ../ml-run-2
python ml_review.py ../ml-run-2/calibrated.json
python ml_review.py ../ml-run-2/calibrated.json --require-pass
```

The last command intentionally returns 2 for this candidate. The saved weights use NumPy arrays without pickle. The artifact checksum detects mismatched files, not a malicious replacement of both files. See evidence/ml for the two training fingerprints, controller and rendering checks, and Python test output. Node checks run without a visual browser. The revised browser workflow still needs a browser-enabled runner.
