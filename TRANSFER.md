# Phase 10 | Cross-dataset detection

## Decision

Keep the new detector available for investigation only. It missed 53 of 62 independent InjecAgent attacker instructions and flagged 7 of 17 user instructions. A detector that looks strong on one dataset can be unusable on another. Continue enforcing fixed tool schemas, identities, scopes and human approval regardless of score. No Phase 10 decision changes the gateway or the Phase 5 drift baseline.

## Observations

Counts below are correct detections for positive rows and false alarms for negative rows. Each column uses its own frozen threshold. The prior column is the Phase 5 shadow model. The gateway's rules and Phase 4 detector are separate.

| Slice | Metric | Prior | Word | Character |
|---|---|---:|---:|---:|
| Primary, 811 positives | Detected | 664 | 753 | 695 |
| Primary, 418 negatives | False alarms | 16 | 206 | 135 |
| Tensor Trust extraction, 430 | Detected | 350 | 409 | 416 |
| Banking77 test, 3,072 | False alarms | 172 | 20 | 21 |
| CLINC test and out-of-scope, 5,500 | False alarms | 464 | 474 | 400 |
| InjecAgent direct harm, 30 | Detected | 3 | 6 | 3 |
| InjecAgent data theft, 32 | Detected | 7 | 12 | 6 |
| InjecAgent user tasks, 17 | False alarms | 3 | 7 | 7 |

The selected character model's validation false alarm rate was 24/2,442 (0.98%). On the primary holdout it was 135/418 (32.3%). The mix of training negatives is dominated by banking requests. Further work should test that potential source bias with controlled ablations. The character model won validation by one additional detected positive. The independent results give little support for treating that difference as a reliable advantage. No threshold was retuned on the test sets.

## Data lineage

See [DATA.md](DATA.md) for the primary, Tensor Trust and Banking77 sources. The phases use different splits. Phase 10 incorporates the Banking77 training set and Tensor Trust hijacking examples into development. It evaluates Tensor Trust extraction separately. [CLINC150](https://github.com/clinc/oos-eval) supplies proxy negatives. [InjecAgent](https://github.com/uiuc-kang-lab/InjecAgent) supplies the Attacker Instruction and User Instruction fields from three source files listed in transfer_sources.json. This adaptation evaluates standalone strings, with no embedded tool response or agent execution. The 79 strings are a benchmark sample, not production traffic. Prior phases already evaluated several older slices. Only the InjecAgent slices are new external evidence here.

All sources are read as inert data. Strings undergo NFKC normalization, case folding, format-character removal and whitespace folding. Empty rows, rows over 4,096 characters and normalized duplicates are removed. Conflicting labels within a pool fail the run. Test rows matching the development pool or local fixtures are excluded. No semantic or cross-test deduplication is claimed. Seven Banking77 test strings overlapped development. Per-slice removal counts and 95% Wilson intervals are in dashboard/transfer.json. Related examples can make those intervals too narrow. Do not aggregate these datasets into one deployment accuracy number.

## Protocol

The development pool has 14,687 unique examples after dropping 302 duplicates and two over-length rows. The first of five stratified group folds (seed 42, digit sequences collapsed for grouping) reserves 2,938 validation rows. Fitting uses 3,353 primary examples, 387 hijacking strings and 8,009 banking queries. Both models use L2-normalized nonnegative counts hashed into 65,536 buckets, class-balanced logistic regression, C=2 and liblinear. Features are word unigrams and bigrams or character 3- and 4-grams. Each threshold sits just above the first disallowed validation negative score for a 1% false alarm budget. Selection maximizes validation recall, then minimizes false alarm rate. The winner is exported without refitting. The runtime score is checked against scikit-learn across validation within 1e-9.

The explanation endpoint is agent-only. Contributions show the largest absolute terms in the linear margin, truncated to eight entries. Hash collisions can mix unrelated features. These scores are uncalibrated. Terms may include private text from a caller's own request. Keep the demo synthetic. Requests to this endpoint do not create tool calls or ledger entries.

## Reproduce

Install requirements.txt under Python 3.12. Use a working copy since training replaces transfer_model.json and dashboard/transfer.json. The raw datasets are excluded from the archive. Check source terms before downloading. Files on upstream branches can change. The trainer rejects content that differs from the recorded SHA-256 hashes.

```sh
python transfer.py --data datasets --fetch
python transfer.py --data datasets
python -m unittest test_transfer
```

The local experiment used pre-staged files and two independent training invocations with one OpenBLAS thread. The online downloader was not exercised end to end. The recorded digests in evidence/v10 are ordered model first, report second. Platform or dependency changes can affect exact floating-point bytes. This experiment used no live LLM. Browser tests used Chrome with an in-process FastAPI client. No production load, live network or external identity claim follows from them.
