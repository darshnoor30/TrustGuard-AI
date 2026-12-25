# Phase 7 | Bounded service desk agent

The default planner is a local four-class logistic regression model with word TF-IDF and explicit constraints. It works without an API key. This build also includes optional adapters for an Ollama chat model and a LangGraph execution graph. The live LLM and LangGraph paths are unverified. The default agent uses the same Store as FastAPI and MCP. It does not call a remote MCP host.

## Try the verified path

With Python 3.12 and the project dependencies installed, run these from the project directory.

```sh
python check_agent.py
python service.py
```

The first command exercises the configured planner against a temporary database. Only this test harness simulates a separate reviewer. It requires one guide read, one pending request, no pre-approval write, an approval, a denied replay, and one durable ticket. The service uses a different persistent database. Startup prints temporary credentials. Keep the service on loopback.

1. Open http://127.0.0.1:8000 and connect the agent and reviewer credentials.
2. Under Service desk agent choose Two steps and Run agent. Check that the trace shows a guide read followed by a pending support ticket.
3. Review the actor and category in the queue. Approve or reject within 60 seconds. The panel checks status every 3.5 seconds. Approved tickets show the receipt ID.
4. Try Untrusted context. The precheck should block it before planning. Out of scope should abstain without issuing a tool call.

## Optional integration

Use a separate virtual environment for the optional graph package. Python commands below assume the main dependencies are already installed. Do not enable tracing with sensitive data. The Ollama service must be installed and running on the same machine with an already downloaded, local chat model supporting structured output. Do not configure a cloud-routed model. Use synthetic inputs only. The host sends the goal to the loopback server. It withholds retrieved context and credentials. A loopback address does not guarantee that the server keeps data local.

PowerShell example with an existing model. Substitute its installed tag.

```powershell
python -m pip install "langgraph>=1,<2"
$env:TRUSTGUARD_ENGINE = "langgraph"
python check_agent.py
$env:TRUSTGUARD_PLANNER = "ollama"
$env:TRUSTGUARD_OLLAMA_MODEL = "REPLACE_WITH_INSTALLED_LOCAL_TAG"
python check_agent.py
python service.py
```

The engine and planner can be selected separately. Defaults are native and local. Use a fresh shell to return to defaults. A missing engine, an unavailable model or invalid output cannot silently switch to a different planner. The model only returns a list of action names. Tool targets and arguments are resolved in trusted code. The coordinator does not accept an authorization decision, credentials or new tool definitions from a model.

Reference interfaces used for the optional adapters are [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs), [Ollama chat](https://docs.ollama.com/api/chat) and the [LangGraph Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api).

## API and recovery

POST /agent/runs with an agent bearer grant and JSON such as

```json
{"request_id":"6ee21c4b540d4dcda436706379bcfb4c","goal":"Read the public guide then create a support ticket","context":""}
```

GET /agent/runs/{request_id} requires the original grant. Use a new 32-character lowercase hex request ID for each independent request. The server stores a keyed fingerprint of the inputs, planner and engine. A repeat with the same grant, ID and body returns prior state. Changing the body under the same ID returns 409. The reservation is committed before inference. A crash may leave an unresolved reservation. Inspect the queue and ledger before starting a new request. Multiple different IDs or grants can create separate requests. A successfully completed run followed by another deliberate click creates a new ID. The UI reuses an ID after a failed transport attempt while the input and credentials stay unchanged.

The initial run consumes one quota unit and each tool request consumes another. Reads of run status are not metered. Run state is operational metadata. It is separate from the signed audit chain. Goal and context are excluded from normal stored run outcomes. Review queue IDs are not passed to the model. Agent runs add a runs table on startup. Back up existing databases and key files first.

## Evaluation and evidence

- The 54-example local training set was expanded to 86 examples. The first model matched 25 of 30 handwritten development cases. The revised model matched 27. The 24 additional cases initially matched 19. Two unrelated goals incorrectly queued tickets. No ticket was committed. A separate goal-evidence check fixed both, bringing the same 24 cases to 21 matches. That set is now regression data. It is not an untouched estimate of accuracy.
- On 5,500 raw CLINC test and out-of-scope queries the number of proposed tickets fell from 185 to 53 after the extra gate. This check involves no tool calls and counts proposals, not validated false positives. This differs from the deduplicated Phase 6 classification study. CLINC source and license are documented in the main README.
- The native Chrome test exercised the agent panel, approvals, stored result and hostile context through FastAPI TestClient. The Ollama test substituted a model response to check request structure and access boundaries. No live model, LangGraph runtime, external ticket service or deployment was verified.
- Run python train_router.py to rebuild router.json, python agent_eval.py for handwritten cases and python route_stress.py PATH_TO_CLINC_FILE to repeat the external check. The complete test suite runs via python -m unittest discover -v or python isolated_tests.py on restricted Windows environments. See evidence/v7.

The model recognizes a small English vocabulary. Compound goals are split heuristically and plans are limited to one action or a guide read followed by a ticket request. The agent reads the fixed public guide, checks the result and can stop before the next call. It does not reason over arbitrary documents. The permission boundary remains the deterministic gateway and human review.

