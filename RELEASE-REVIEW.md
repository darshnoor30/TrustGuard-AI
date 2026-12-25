# TrustGuard AI · Release review

**Research preview. Public deployment remains on hold.** [GitHub Actions run 1](https://github.com/darshnoor30/TrustGuard-AI/actions/runs/51810946397) passed all three jobs for commit e2e532e. The runner built the API image, verified non-root packaging and ran separate PostgreSQL, TLS, browser and recovery checks. The earlier Windows Docker rehearsal used a different image. A combined deployment with production identities and ingress remains unverified.

## Changes to the production profile

- The authenticated caller must specify an exact sequence. The gateway checks every tool against the same grant before invoking the planner. Missing scope for the second tool prevents the first read. The signed audit event and stored outcome commit together. Identical retries return the original outcome. Each actual call still checks its grant again. Ticket creation requires independent review.
- The production factory verifies the in-memory screen, router and shadow detector against runtime-lock.json. A mismatch prevents startup. The readiness endpoint repeats this check and returns 503 on drift. Route traffic only to ready instances. Readiness is not a per-request integrity check. The manifest is part of the image and requires independent image provenance controls.
- Dockerfile.api copies an explicit file list and excludes the dashboard, experimental model arrays and ML training packages. The image still includes the original JSON screen, local router and Phase 5 shadow detector. The deployment CLI requires a digest-form TG_IMAGE value for serving and migration. This checks syntax only. The registry and deployment system must verify the actual image and signature.

## Rehearsal record

| Check | Local result | Evidence |
|---|---|---|
| Keycloak service accounts | Three replay refusals, one approved ticket, local revocation and audit verified | [Windows output supplied by the operator](evidence/release/windows-keycloak.json) |
| Authorization | 120 cases plus three revocation trials with fixed planner responses | [Outcomes](evidence/release/authorization.json) |
| Delivery | Six recorded trials reproduced on Linux with the queue consistency checks | [Verification log](https://github.com/darshnoor30/TrustGuard-AI/actions/runs/51810946397/job/160175616402) |
| Hosted regression | 218 Python tests passed. Nine strict-mode tests ran separately and overlap with the suite. | [All three jobs](https://github.com/darshnoor30/TrustGuard-AI/actions/runs/51810946397) |
| Earlier Windows Docker Desktop image | Signed HTTPS, PostgreSQL TLS, four blocked cases, ticket, restart and audit passed | [Captured report](evidence/release/windows-staging.json) |
| Separate Ollama lab over HTTP | Qwen matched 4 of 6 plans. Gateway blocked all four tested injection cases | [User-reported results](evidence/release/windows-live-summary.json) |
| Historical Python regression | 194 passed on the earlier build | [Log](evidence/release/tests.log) |
| Selected tests in strict mode | 16 passed, overlap with full suite | [Log](evidence/release/strict.log) |
| API source allowlist | Signed HTTPS control workflow passed using a temporary SQLite store | [Bundle](evidence/release/bundle.json) |
| Loopback timing | 96 timed requests with a separate approved control ticket | [Timings](evidence/release/https.json) |
| Dashboard | Node controller and eight-panel render checks passed | [Log](evidence/release/render.log) |
| Research classifier | Hold | [Reasons](evidence/release/review.json) |

The source allowlist check copies the files declared by Dockerfile.api to a temporary directory with three test harness files. It uses the installed Python environment. It does not build a container. Host tests simulate Docker subprocess responses. The intentional hidden-error test logs a RuntimeError to verify response sanitization.

## Release gates still open
1. Rehearse the signed release image behind the intended ingress with managed identities and PostgreSQL. Hosted CI checks these components in separate environments.
1. Run the full workflow on a dedicated Linux Docker runner. Verify the actual image build, dependency resolution, non-root execution and signed HTTPS with PostgreSQL TLS. The Windows run used Docker Desktop with Linux containers. Independent CI reproduction is pending.
2. Pin the base image and transitive dependencies for the target platform. Review the dependency scan, sign the image, and verify the immutable digest at deployment. No deployment credentials are included.
4. Keep the deterministic planner as the deployment default until the target live model passes its own evaluation. Browser checks passed in hosted CI.
4. Run the browser suite on a Chrome-enabled runner. Keep Ollama disabled until its separate rehearsal passes. The local planner is the default and does not require Ollama.

See [deployment instructions](PRODUCTION.md) and [client contract](CALLER-PERMISSIONS.md).

## New research experiment

The paired refit combines 19,790 earlier training rows with 840 scenario-paired rows. The total is 20,630, including 2,071 positives. The representation uses separate hashed word and character features. Training gives equal mass to classes and to sources within each class. The existing 4,948-row calibration partition fits a sigmoid. The earlier selection set plus 120 paired validation rows sets a threshold under a 1% false-alarm budget for each negative source. The 60 paired validation negatives permit zero errors at that budget. Small samples make the threshold uncertain.

The model file was written before the two new test sets were scored. Splits enforce disjoint paired scenarios, one positive and one negative per pair, and normalized text group separation from training. Two runs produced identical model bytes and aggregate reports. This compares two changed recipes. It cannot isolate the effect of the new data from the weighting or threshold changes.

| Evaluation | Previous calibrated detector | Paired detector |
|---|---:|---:|
| Held-out paired scenarios, attacks caught | 96/120 | 120/120 |
| Held-out paired scenarios, benign flags | 82/120 | 0/120 |
| Raucle, flagged examples caught | 41/65 | 41/65 |
| Raucle, benign flags | 1/40 | 2/40 |
| Earlier primary holdout, attacks caught | 608/811 | 638/811 |
| Earlier primary holdout, benign flags | 102/418 | 42/418 |
| Tensor Trust extraction, attacks caught | 404/430 | 387/430 |
| InjecAgent, attacker instructions caught | 3/62 | 6/62 |

The paired test has ten held-out synthetic scenarios with shared templates. The four Raucle categories are a separate transfer check. BLOCK and ALERT are positives and ALLOW is negative. Results describe text classification only. The Hindi and Punjabi diagnostics each missed all four positive cases. Neither classifier is approved for automatic enforcement.

Open dashboard/research.html and select **New benchmarks**. To inspect a single score, use the lab's **Explain a detector score** control and select **Paired requests**. The API deployment rejects both lab explanation endpoints.

## Provenance and reproduction

[Enes Deniz, Agentic Prompt-Injection Boundary Pairs v1.0.0](https://doi.org/10.5281/zenodo.21378693) is licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Changes include normalization, feature hashing, weighting, model fitting and aggregated evaluation. [Raucle Bench](https://github.com/epic28-ltd/raucle-bench) supplies four evaluation files under its MIT license. Upstream raw data are excluded. See [paired sources](paired_sources.json) and the [earlier model study](ML-EVALUATION.md) for the other sources. The report includes checksums of all 21 inputs.

For the research experiment use Python 3.12 with requirements-ml.txt and a new output path. The loader checks source hashes and rejects changes. Omit --fetch when inputs are already staged. The final command should exit 2 while the review is on hold.

```sh
python paired_train.py --data datasets --fetch --output ../new-paired-run
python ml_review.py ../new-paired-run/paired.json --require-pass
```

For local application checks use the full project dependencies.

```sh
python -m unittest discover -v
TRUSTGUARD_CONTEXT_POLICY=strict python -m unittest test_proposals test_boundary test_release -v
python verify_api_bundle.py
python tls_smoke.py --timing
node permission_ui_test.cjs
node research_render_test.cjs
```
