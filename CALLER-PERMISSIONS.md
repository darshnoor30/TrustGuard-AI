# Caller permissions and release evidence

## Upgrade the trusted client first

The protected HTTPS API now requires `authorized_intent` on POST /agent/runs. Set it in the trusted application from an explicit choice by the user or a scoped workflow configuration. Keep the bearer token and permission selection outside model control. Anyone who controls both fields can still choose any action in the grant. The field cannot prove human consent.

Use a new random request ID for each operation. For a network retry send the identical body with the same session. The following example uses a placeholder ID.

```json
{
  "request_id": "0123456789abcdef0123456789abcdef",
  "goal": "Read the public guide then create a support ticket",
  "authorized_intent": "guide_then_support",
  "context": ""
}
```

| Choice | Permitted sequence |
|---|---|
| guide | Read public guide |
| support | Queue a support ticket for review |
| maintenance | Queue a maintenance ticket for review |
| guide_then_support | Read public guide, then request support review |
| guide_then_maintenance | Read public guide, then request maintenance review |

The whole proposed sequence must match. A missing or invalid choice returns HTTP 422. A conflicting retry returns 409. A valid but mismatched proposal returns a blocked run with no tool calls. Always inspect the run status even after HTTP 200. A grant must independently allow each tool. Every ticket still requires a separate reviewer. If a later step fails, an earlier read can already have occurred. The exact match check runs before the first step.

The lab API retains compatibility for clients omitting the field. The lab dashboard sends the selection and resets to guide-only after edits to the goal or credential. The MCP demo checks a single tool against the submitted prompt and rejects duplicate keys and oversized input frames. Its prompt comes from the client and carries no separate authority. Direct lab actions and MCP are outside the production profile.

## Reproduce the checks

From the project directory in a Python 3.12 environment with the project dependencies and Node installed, run the commands below. The HTTPS check also requires OpenSSL and loopback networking.

```sh
python -m unittest discover -v
TRUSTGUARD_CONTEXT_POLICY=strict python -m unittest test_proposals test_boundary -v
python intent_matrix.py
python offline_eval.py fresh-proposals.json
python reproduce_models.py
python network_check.py
python tls_smoke.py --timing
node permission_ui_test.cjs
node research_render_test.cjs
```

## Recorded evidence

See [evidence/boundary](evidence/boundary). The 25-case matrix combines five goals paired with matching forced proposals and five independent permission choices. All 20 mismatches stopped before tool dispatch. Of five matches, one read completed and four reached review. The harness rejected all pending requests. The independent 306-trial development suite uses the legacy lab contract to isolate goal matching.

The HTTPS test includes 96 timed loopback requests with a new TLS connection per request. The p95 times were 48.17, 60.93 and 68.00 ms for 1, 4 and 8 clients respectively. The separate control workflow approved one ticket and verified the receipt and ledger after reopening. This short SQLite run cannot predict production capacity.

The model check retrains the local screen and intent router in a temporary directory. It compares the classifier with the packaged artifact on 72 synthetic examples and checks router labels on 86 training phrases. It does not establish accuracy on new data. The dashboard's external results and live Qwen runs are historical. Strict context screening remains optional due to its higher false-positive rate.

Linux tests used the available runtime versions listed in environment.txt. The hidden-error test deliberately logs a RuntimeError and checks the sanitized response. The dashboard controller and rendering checks use Node. The local browser executable was missing and the separate browser could not reach the server. Visual regression and export checks remain open for this revision. Run the full CI workflow, including browser, Docker image and PostgreSQL staging checks, before promotion. Verify live inference separately before selecting Ollama.
