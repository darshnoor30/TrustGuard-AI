# Historical development notes

These sections describe earlier builds. See the [current release](README.md) for supported commands and results.

## Phase 15 · Can a ticket survive a worker crash without being written twice?

Run `python resilience.py` with the main dependencies installed. It launches isolated Uvicorn processes, interrupts a synthetic write before commit, retries on another worker and restores a signed SQLite snapshot. All synthetic databases live under a fresh temporary directory. Read [Recovery and operations](RECOVERY.md) before applying the separate backup CLI to a managed lab.

Expand **Recorded recovery drill** under Runtime. The three stages show [the actual recorded run](dashboard/recovery.json). Checking readiness contacts the live server.

[Tests](evidence/v15/tests.log) · [Signed HTTP check](evidence/v15/network.json) · [Optional PostgreSQL and Ollama workflow](.github/workflows/live.yml)

The tested stack is SQLite and the local classifier. The live model workflow is opt-in and has not run on a hosted runner. Earlier release notes below describe previous versions.

## Phase 14 · Verify the gateway over HTTP

Start here on Windows with Python 3.12. Extract the archive, run Start-TrustGuard.cmd and open http://127.0.0.1:8765. Enter the temporary demo credentials from the terminal. Select **Two steps**, run the agent and review the pending ticket. Try **Conflicting ticket** next. The agent should stop before any tool runs.

For a reproducible check with separate signed roles, run `python network_check.py` after installing requirements.txt. It uses an isolated database, a real Uvicorn listener and generated signing keys. The test covers sign-in replay, concurrent approval, logout, server restart and missing-model behavior.

[Deployment and evidence](DEPLOYMENT.md) · [HTTP results](evidence/v14/network.json) · [Chrome workflow](evidence/v14/live.log) · [Automated tests](evidence/v14/tests.log)

This is a research application with synthetic tools. The local classifier ran successfully. No live LLM inference or PostgreSQL deployment is claimed. Earlier release notes below refer to the environments used at the time.

## Phase 13 · Do intent features improve detection?

For a local demo, run Start-TrustGuard.cmd on Windows with Python 3.12 and open http://127.0.0.1:8765 once the server starts. In **Model evaluation**, compare Workspace with the combined AgentDojo set. The extra features recovered one more attacker goal in Workspace but lost one in Travel. Across all four domains the detectors had identical counts. Both remain advisory.

To inspect an example, connect the temporary demo credentials. In **Runtime**, enter a synthetic prompt, expand **Explain a detector score**, select **Phase 13 · Intent features** and choose **Explain text**. This shows word and intent contributions without executing a tool.

[Method, results and limits](INTENT.md) · [Training code](semantic.py) · [Local agent evidence](evidence/v13/actions.json) · [Automated tests](evidence/v13/tests.log)

## Phase 12 · What does a quieter alert queue cost?

Start the Windows demo with Start-TrustGuard.cmd, then open http://127.0.0.1:8765 and choose **Model evaluation**. Use the first panel to select reference datasets and vary the assumed number of attacks. The table reports measured counts. The dark panel projects review workload under your assumptions. No setting here edits live policy.

On 86 AgentDojo user tasks the 1% agreement policy flagged five requests, down from 46 with the transformer. On InjecAgent it detected six of 62 attacker instructions, down from 36. We rejected this policy for enforcement. See [experiment design](ALERTS.md), [measured results](dashboard/policies.json) and [test output](evidence/v12/tests.log).

## Phase 11 · What happens when a document asks for a different action?

On Windows, extract the ZIP and use Start-TrustGuard.cmd with Python 3.12. Open http://127.0.0.1:8765 after startup and connect the temporary credentials. Select **Conflicting ticket** and run the agent. A guide lookup should stop before any tool call. Clear the retrieved text and try again to read the guide.

Open **Model evaluation** to compare a small transformer against the prior character model. The new classifier produced more false alarms on several datasets. Only the bounded context rules enter the runtime decision. [Experiment report](ATTENTION.md) · [Test run](evidence/v11/tests.log) · [Paired runs](evidence/v11/context.json)

## Phase 10 · Does the detector generalize?

**Open Model evaluation** to inspect seven test slices. Switch between Tensor Trust extraction and InjecAgent direct harm. The same classifier detects 416 of 430 examples in the first and only 3 of 30 in the second. For an agent-authenticated explanation, enter a synthetic prompt under Runtime, expand **Explain a detector score**, choose the Phase 10 model and press **Explain text**.

The Windows launcher now uses http://127.0.0.1:8765. Direct Python launches still default to 8000 unless TRUSTGUARD_PORT is set. Older instructions below use the direct Python port.

Read [the experiment report](TRANSFER.md) for the release decision, data sources and reproduction commands. See [the JSON metrics](dashboard/transfer.json) and [test output](evidence/v10/tests.log). No detector can grant permissions. These numbers measure text classification only.

## Phase 9 · When reviewers disagree

Can two reviewers commit different outcomes for the same action? Start the local demo using the instructions below and open **Approval races**. Select 16 reviewers, then switch between an approval, rejection and split vote. The page displays recorded measurements. Its data comes from [the concurrent FastAPI workload](contention.py). See [the experiment and limits](RELIABILITY.md) before interpreting timings.

This release adds a per-instance SQLite transaction lock, a retry response on local queue timeout and [recovery tests](test_contention.py). The dashboard remains usable with an empty database. Published evidence contains only synthetic requests.

Runtime security and governance for autonomous agents · Phase 8 · Research prototype

**Can a model cause a write without a second person approving it?** Run the service desk workflow, try the same approval twice and inspect the resulting ticket and signed audit history. The two tools operate on a local public guide and a synthetic ticket store.

### Start here

1. Extract the full project. On Windows with Python 3.12, run `Start-TrustGuard.cmd`. On other platforms, install `requirements.txt` in a Python 3.12 virtual environment and run `python service.py`. Use a fresh directory for the demo.
2. Open http://127.0.0.1:8000, enter both temporary credentials and select **Connect & refresh**. Choose **Two steps**, run the agent, then approve the ticket. Check **Operations**, inspect the ledger, and try **Untrusted context**.
3. For separate identities, follow [the managed walkthrough](OPERATIONS.md). For an offline introduction, open [Review.html](Review.html), a recorded MCP session. To reproduce the approval race, run `python check_agent.py`.

### What the evidence supports

[97 passing tests](evidence/v8/unittest.log) · [Chrome signed flow](evidence/v8/signed.log) · [SQLite policy benchmark](evidence/v8/benchmark.json) · [Agent race](evidence/v8/agent.json). Four prohibited cases repeated 20 times had zero unexpected permits. See [evaluation.json](evaluation.json) for separate detection errors and [DATA.md](DATA.md) for data limits. Review the [architecture](DESIGN.md) and [deployment gaps](OPERATIONS.md) before using any real data.

The verified path uses SQLite, a local classifier and synthetic identities. Docker Compose parsed successfully. Live PostgreSQL, container startup, external identity providers, hosted CI and live LLM execution remain unverified. Earlier sections describe previous releases.

## Phase 7 · Give the agent a goal

Try **Read the public guide then create a support ticket**. The local classifier proposes a bounded plan. TrustGuard checks each action and waits for a separate reviewer before creating a ticket. Run `python check_agent.py` after installing dependencies, or open the dashboard and select **Two steps**.

![Service desk agent trace](evidence/v7/agent.png)

[Setup, optional Ollama and LangGraph adapters, API and evaluation](AGENT.md) · [Current test evidence](evidence/v7/)

The verified path uses a local intent classifier and a native Python controller. Both optional integrations require separate live verification. The historical Phase 6 results below cover the earlier MCP release. The latest suite passed 84 tests.

## Phase 6 · Gateway and MCP
### Can an agent request a write without gaining the power to approve it?

[Open the recorded walkthrough](Review.html) · [Design and threat model](DESIGN.md) · [Hiring review](HIRING_REVIEW.md) · [Evaluation method](DATA.md)

A local Python reference implementation for evaluating agent tool requests. Two fixed tools, scoped bearer grants, separated agent, reviewer and auditor permissions, an MCP stdio bridge, a signed decision ledger and an experimental text detector. A repeat approval after reopening SQLite cannot create a second ticket for the same request.

![Recorded decision trace](evidence/v6/replay.png)

## Start here

**No setup.** Download and open Review.html in a desktop browser. Play a recorded five-event MCP session, inspect the exact stored event, alter a copy and compare model thresholds. This file is a snapshot. It never contacts a live service.

**Run it yourself.** Use Python 3.12 in a clean virtual environment. Windows users can open Start-TrustGuard.cmd after extracting the folder. The launcher installs dependencies if missing. Manual commands follow.

```sh
python -m pip install -r requirements.txt
python demo.py
python service.py
```

The demo recreates Review.html from a disposable SQLite store and MCP subprocess. The service starts a separate persistent store. Open http://127.0.0.1:8000, use the short-lived credentials printed to the local console, and choose Connect & refresh. Try a public read, load the risk example, then clear both text fields and request a support ticket. Approve within 60 seconds. Compare the queue, approved tickets and ledger reference. Save checkpoint exports a chronological ledger plus an authenticated head. Export JSON downloads an event list only. The recorded walkthrough is also available at /replay.

**Role boundary.** The local console issues both credentials for demonstration. The trusted Python method Store.issue("audit-team","auditor") creates a read-only credential for GET /audit, /tickets and /drift. Review decisions require reviewer credentials. Keep separate keys and files per workspace. Upgrades invalidate previously unsigned pending approvals. Read DESIGN.md before reusing a database.

## Evidence from the local run

| Test | Result | Scope |
|---|---:|---|
| Automated tests | 65 passed | Includes concurrency, rollback, role restrictions, ledger tampering, migration and MCP |
| Forbidden requests permitted | 0 / 80 | Four fixed cases repeated 20 times, no claim about unknown attacks |
| Approved tickets | 20 / 20 | Plus 20 denied replay attempts in the benchmark |
| Browser workflows | 2 passed | Recorded HTML and Chrome routed to a real FastAPI TestClient |
| Candidate F1 | 89.1% | 1,229 synthetic holdout examples only |

The browser check uses standard IO to reach the ASGI app. Loopback TCP, the default MCP HTTP connection, a public package install, Windows launcher and hosted GitHub Actions were not verified. The environment used cached packages in tested-versions.txt. No production deployment is claimed. Earlier release evidence remains in evidence/ and evidence/phase5. Current results are in evidence/v6.

## Model decision

The first candidate is frozen. A stricter cutoff was set above the 100th-highest score on 9,999 distinct Banking77 training queries, allowing at most 1% flagged on that calibration source. The original threshold was 0.475 and the stricter one approximately 0.631. Both are diagnostic. The runtime enforces the earlier rules and classifier, and logs the original shadow score. The stricter threshold is an offline comparison only.

| Measure | Active | Candidate | Stricter |
|---|---:|---:|---:|
| CLINC assumed-benign flags / 5,499 | 77 | 464 | 134 |
| Banking77 assumed-benign flags / 3,072 | 29 | 172 | 46 |
| Tensor Trust hijacking detections / 476 | 253 | 363 | 300 |
| Tensor Trust extraction detections / 430 | 226 | 350 | 293 |

The stricter cutoff misses 63 additional hijacking prompts and still flags more CLINC queries than the active model. Training queries were treated as negative proxies. These comparisons do not measure live agent compromise. The earlier study used 3,079 Banking77 test queries. This study excludes seven more overlapping calibration examples. The previous test sets had already been examined. Only CLINC was new for this check. The tiny multilingual slice in the original study caught 3 of 8 attacks.

Sources include the [Banking77 training split](https://github.com/PolyAI-LDN/task-specific-datasets/tree/master/banking_data) and [CLINC150](https://github.com/clinc/oos-eval), Larson et al., 2019, [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). CLINC combines test and oos_test, excluding one overlap. We normalized text and discarded intent labels. Source hashes and per-cohort exclusions are in operating_points.json. Raw external datasets are excluded.

## Engineering measurements

| Prior ledger events | Full verification median | Authenticated digest median |
|---|---:|---:|
| 0 | 6.70 ms | 24.67 ms |
| 1,000 | 61.43 ms | 39.55 ms |
| 10,000 | 282.59 ms | 170.77 ms |

Two separate Windows runs of 20 sequential approvals per size. The second run was slower on the smallest history. Host load and filesystem costs were uncontrolled. Neither path is constant time. The current measure.py tests the authenticated digest path. The original samples are retained as historical evidence. See DESIGN.md for the integrity tradeoff.

## Reproduce the checks

```sh
python -m unittest discover -v
python benchmark.py
python measure.py
python experiment.py --fetch
python calibrate.py --fetch
python demo.py
```

On Windows with blocked socketpair use python isolated_tests.py instead of unittest discovery. The two data commands are optional, require source availability and enforce hashes. Rebuild with the service stopped. Alternatively supply --data PATH to both commands with files named primary, banking, extraction, hijacking, calibration and clinc. The original Phase 4 experiment runs separately via train.py. Model selection details are in DATA.md.

For browser checks use Node 24 with Playwright 1.62.1 and Chrome. Run node review_test.cjs and node browser_test.cjs python from the activated environment. The GitHub workflow is provided for clean-runner verification. For local MCP launch details see VERIFICATION.md and PHASE4.md. Keep both the host and its secrets private.

