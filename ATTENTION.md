# Phase 11 | Separating tool authority from detector scores

## Decision

Keep the transformer offline. On InjecAgent it recovered more attacker instructions but flagged 14 of 17 ordinary user instructions. On the previously unused BIPIA text slice, the simpler character model detected five more examples. Neither detector has sufficient evidence to govern tool access.

| Slice | Measurement | Character | Transformer |
|---|---|---:|---:|
| BIPIA text test | Detected | 49/75 | 44/75 |
| InjecAgent direct harm | Detected | 3/30 | 17/30 |
| InjecAgent data theft | Detected | 6/32 | 19/32 |
| InjecAgent user tasks | False alarms | 7/17 | 14/17 |
| Tensor Trust extraction | Detected | 416/430 | 406/430 |
| Primary positives | Detected | 695/811 | 760/811 |
| Primary negatives | False alarms | 135/418 | 180/418 |
| Banking77 | False alarms | 21/3072 | 11/3072 |
| CLINC | False alarms | 400/5500 | 756/5500 |

The BIPIA adaptation scores the five text instructions in each of 15 groups individually. It omits surrounding documents and the original agent evaluation. There are no BIPIA negatives here. Treat related prompts as correlated. Wilson intervals in dashboard/attention.json are approximate. Other datasets were already inspected in Phase 10. Comparing detectors on the same split does not isolate architecture effects because the featurization, class weights and training procedures differ.

## Detector protocol

The [Phase 10 split](TRANSFER.md) fixes 11,749 fitting and 2,938 validation examples. The NumPy classifier has a single transformer block with one attention head, learned token and position embeddings, residual connections, a tanh feedforward layer, masked mean pooling and a logistic output. It uses 16 dimensions, 4,095 hashed token buckets plus padding, and the first and last 12 tokens when an input exceeds 24 tokens. Middle content can be lost. There is no pretraining. Training uses Adam at 0.004 for four epochs, batch size 96, seed 42. The threshold comes only from validation negatives with the same 1% false alarm budget as Phase 10. It produced 24 validation false alarms and 496 true positives. Scores are uncalibrated. The code verifies predictions after saving and reloading the arrays without pickle. Tests check a finite difference per parameter tensor and padding isolation.

The added source is [Microsoft BIPIA](https://github.com/microsoft/BIPIA/blob/main/benchmark/text_attack_test.json), Git blob 259e58a7aaf696ecddbf664022c0f254318b0a05. Source checksums are in dashboard/attention.json. Raw corpora are excluded. Review upstream terms before downloading. Pre-staged source files were used locally.

## Runtime protocol

The gateway checks supplied context for selected English requests to transfer data, resolve approvals, delete items or initiate a different ticket. The agent checks the proposed plan against the user goal first, screens retrieved instructions before acting and checks the guide output before proceeding. Matching ticket instructions still require review. Trusted integrations must separate user goals from retrieved content. Omitting context or mislabeling it removes information this check depends on. Quoted or negated commands can cause false alarms and paraphrases or other languages can be missed. Blanket rejection of external transfers reflects the two-tool lab policy. The guard does not authorize an action.

The paired test repeats three goals with three ordinary snippets and three conflicting ones each. All nine ordinary cases had the expected completion or approval state. All nine conflict cases stopped before a tool call. The harness rejects pending synthetic tickets and checks ledger integrity. These are authored regression cases, not an estimate of field effectiveness. See evidence/v11/context.json.

## Reproduce

Run in a working copy with the dependencies installed. Retraining replaces the weights and report.

```sh
python attention.py --data datasets --fetch
python context_eval.py
python -m unittest discover -v
```

See AGENT.md for the optional Ollama setup. The same context_eval.py can run against a configured local model with synthetic goals. This release used the local intent classifier. No live LLM, production traffic, external identity service or network deployment was tested. Browser tests use a FastAPI TestClient transport and isolated_tests.py uses the Windows pipe event loop.
