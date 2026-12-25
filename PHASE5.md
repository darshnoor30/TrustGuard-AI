# TrustGuard AI · Phase 5

This build adds an independent evaluation and a second detector in shadow mode. Phase 4 remains responsible for enforcement. The new model flagged 172 of 3,079 assumed benign customer queries. That false alarm rate is too high to enable automatic blocking without further evaluation.

## Run the application

Use Python 3.12. On Windows extract the ZIP and open Start-TrustGuard.cmd. The first setup needs Python's py launcher and access to a package index. Alternatively create a virtual environment, activate it and run the commands below.

```sh
python -m pip install -r requirements.txt
python service.py
```

Open http://127.0.0.1:8000 and keep the console open. Enter the temporary agent and reviewer credentials on Runtime. Select Model evaluation for the benchmark and score distributions. Use Load risk example and Explain the Phase 5 score to see individual contributions without executing a tool. Evaluate action checks the existing policy and records a decision. Reviewer access is needed for live monitoring. The benchmark is public to local users. The underlying tools remain synthetic. See PHASE4.md for API and MCP usage and VERIFICATION.md for the earlier build.

## Results from the included evaluation

| Check | Phase 4 | Candidate |
|---|---:|---:|
| Held-out F1 on 1,229 synthetic prompts | 52.0% | 89.1% |
| Detected / 811 positive prompts | 285 | 664 |
| False alarms / 418 negative prompts | 0 | 16 |
| Tensor Trust hijacking detections / 476 | 253 | 363 |
| Tensor Trust extraction detections / 430 | 226 | 350 |
| Banking77 false alarms / 3,079 | 29 | 172 |

The candidate missed 147 holdout attacks, including 5 of 8 in the small multilingual slice. Its holdout false alarm rate was 3.8%, above the 2% validation constraint. The Phase 4 figure here uses the same 1,229 prompts as the candidate. Its earlier 20-example evaluation is a separate smoke test. See DATA.md for limitations and report.json for category-level counts, length distributions and Wilson intervals.

## Reproduce

- Run python -m unittest discover -v, or python isolated_tests.py for Windows 3.12 with restricted sockets. Run python benchmark.py for the fixed authorization checks.
- The package includes both inference models. Retraining is optional. Run python experiment.py --fetch to retrieve and verify the external data. Alternatively supply a local directory via --data containing the exact files named primary, banking, hijacking and extraction, without extensions. The manifest records the source links, Git blob IDs and SHA-256 digests. If an upstream branch changes, use the recorded blob from that repository. Stop the service before training and restart after it completes. Running train.py separately only rebuilds the Phase 4 baseline.
- Use tested-versions.txt for the environment used in this run. See evidence/phase5 for test results. The two local experiment runs had identical report and model SHA-256 values. Reproduction on other platforms can vary slightly.
- Optional browser check with installed Chrome, Node.js and Playwright 1.62.1 uses node browser_test.cjs in an activated Python environment. It routes Chrome to FastAPI TestClient over standard IO with temporary SQLite storage. No live network, cloud deployment, public installation, download helper or background traffic was tested. The cached dependencies and GitHub source files were used locally.
- Local research only. Keep the server on loopback. There is no tenant isolation or external identity system. The shadow model must remain experimental until tested on independent, representative traffic with reviewed labels.

