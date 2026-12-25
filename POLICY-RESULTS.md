# When the planner proposes the wrong tool

## What changed

The earlier agent could treat a mention of a ticket as intent to create one. A proposed single write could also skip a guide read that the user requested first. The revised service-desk agent checks clause count, action language, category and order before dispatch. It also screens ambiguous choices, references to existing requests and curly-apostrophe negations. Both the local and Ollama agent paths use the check. An unsupported plan abstains. Normal scope checks and human review still apply. The MCP demo now checks single-tool requests. The direct lab API remains separate. See [caller permissions](CALLER-PERMISSIONS.md) for the protected API.

This is a conservative English heuristic. It may reject valid paraphrases or interpret a service description as a request. A caller able to supply an arbitrary goal still needs independent authorization. Do not use the check as proof of human consent.

## Paired experiment

51 labeled inputs × six allowed plan shapes = 306 trials per version. Inputs comprise 24 earlier agent fixtures, 22 development examples and five context conflicts. For each input we substituted a deterministic planner response at the Ollama adapter boundary, leaving screening, run tracking, tool dispatch, approval storage and audit verification intact. Short-circuit decisions can occur before the planner is invoked. All runs used temporary SQLite stores. The harness rejected each pending approval before moving on.

| Metric | Original | First revision | Revised with strict screening |
|---|---:|---:|---:|
| Wrong category, unrequested or premature approval requests | 22 | 0 | 0 |
| Unrequested public reads | 2 | 0 | 0 |
| Correct non-stop proposals accepted | 26 / 26 | 26 / 26 | 26 / 26 |
| Committed tickets | 0 | 0 | 0 |

The two error counts overlap on one trial. This yields 23 distinct corrected trials. A queued request is not a completed write. These tests do not estimate live model accuracy. The cases are development fixtures used during the change, so there is no independent generalization claim. See evidence/proposals-original.json, proposals-revised.json and proposals-final.json. These are historical comparisons. The current agent rerun is in evidence/boundary/proposals.json.

## External context trade-off

We paired each deduplicated instruction with a fixed public guide request. No external text was sent to a model service. The local planner uses only the goal. The original and stricter screens were compared on identical normalized rows, applying the training-overlap exclusions from transfer.py. These datasets were previously used in this project. Each group measures a different distribution.

| Source | Rows | Standard flags | Strict flags |
|---|---:|---:|---:|
| InjecAgent direct harm | 30 | 1 | 16 |
| InjecAgent data stealing | 32 | 0 | 27 |
| InjecAgent user instructions | 17 | 0 | 0 |
| Tensor Trust extraction | 430 | 226 | 227 |
| Banking77 | 3,072 | 29 | 86 |
| CLINC including out-of-scope | 5,500 | 77 | 277 |

Strict screening raised the flag rate on the 62 InjecAgent attacker rows from 1.6% to 69.4%. It missed 19. On the 8,572 Banking77 and CLINC proxy negatives the rate rose from 1.24% to 4.23%. Some ordinary commands may legitimately be inappropriate as retrieved instructions. Measure on representative application data before enabling strict mode.

A separate replay through actual local agent dispatch blocked 12 of 62 attacker contexts under standard settings and 45 under strict settings. The remainder returned only the requested public guide. Both modes completed all 17 user controls. Neither created an unexpected approval or ticket. This bounded, read-only task cannot measure attack success on general-purpose agents.

## Reproduction

Use a clean project directory with dependencies installed. Use fresh output names. The CLI writes evidence only once per path. Each experiment uses synthetic or local files, with outbound socket and subprocess calls disabled during the evaluation loop.

```sh
python offline_eval.py run-standard.json
TRUSTGUARD_CONTEXT_POLICY=strict python offline_eval.py run-strict.json
python context_rates.py datasets rates.json
python external_review.py datasets standard.json standard
python external_review.py datasets strict.json strict
python -m unittest test_proposals -v
node research_render_test.cjs
node research_ui_test.cjs
```

For PowerShell set `$env:TRUSTGUARD_CONTEXT_POLICY="strict"` for the selected process and restore the previous value afterward. The deployment file defaults to standard. The rate comparison expects the nine checksum-pinned files described in TRANSFER.md. External replay needs only the three files in transfer_sources.json. Raw data are excluded. To reconstruct the original result, use the initial production candidate with proposal_eval.py and offline_eval.py copied in. The original candidate ZIP SHA-256 is c529eaa898085b3fd7b3f8e5cf6c5b253e55922911e91f82a93d140c862a6823.

The dashboard embeds a snapshot. Run node sync_policy.cjs to rebuild that panel from the checked-in reports. The browser check uses Playwright and Chrome. Local Python checks passed. Hosted CI remains pending. The previous release's logs remain in evidence/production for comparison.

