# WattTwin Agent Service

The AI microservice for **WattTwin**. It orchestrates an LLM through a restricted tool
gateway, validates generated findings/recommendations, records audit events, and leaves
final operational decisions to a human. The current platform implementation is synthetic:
this service does not connect to or write to a PLC/Modbus device.

## Architecture

The source is organized by responsibility rather than keeping most modules at the package root:

```text
agent-service/
├── src/agent_service/
│   ├── api/                    # FastAPI routes and HTTP boundary
│   ├── application/            # AgentRunner and AgentService use cases
│   │   ├── agent.py
│   │   └── service.py
│   ├── core/                   # Shared configuration, policy primitives and helpers
│   │   ├── config.py
│   │   ├── errors.py
│   │   ├── state.py
│   │   ├── prompts.py
│   │   ├── sanitize.py
│   │   ├── validation.py
│   │   └── jsonpath.py
│   ├── governance/              # Security and controlled tool execution
│   │   ├── auth.py
│   │   ├── tools.py
│   │   ├── gateway.py
│   │   └── output_validator.py
│   ├── persistence/
│   │   └── db.py                # SQLite runs, recommendations and audit chain
│   ├── llm/                     # Provider abstraction and adapters
│   │   ├── base.py
│   │   ├── http.py
│   │   ├── mock.py
│   │   ├── anthropic.py
│   │   └── openai_compat.py     # Groq and local OpenAI-compatible runtimes
│   ├── upstream/                # Platform contract and implementations
│   │   ├── base.py
│   │   ├── synthetic.py
│   │   ├── process_model.py
│   │   └── http_platform.py
│   ├── mcp_server.py            # Optional MCP stdio interface
│   └── main.py                  # ASGI entry point
├── tests/
├── scripts/
├── pyproject.toml
├── Dockerfile
└── .env.example
```

### Request and control flow

```text
HTTP function calling (default) / MCP stdio (optional, not deployed)
   |
   v
API boundary -> Application service -> AgentRunner -> LLM adapter
                                      |
                                      v
                              ToolGateway (policy enforcement)
                                      |
                         Tool catalog + state machine
                                      |
                                      v
                           Platform interface
                                      |
                              SyntheticPlatform
                                      |
                                      v
                           OutputValidator
                                      |
                           Recommendation to WattTwin backend
```

The LLM does not receive direct access to the database, PLC, Modbus, trust thresholds,
validator, or approval action. The gateway remains the enforcement point for every tool call.

## Configure Groq

The OpenAI-compatible adapter supports Groq as well as local Ollama-compatible endpoints.
No code change is required to switch between them.

In PowerShell, set these variables in the same terminal used to launch the service:

```powershell
$env:WATTTWIN_AGENT_LLM_PROVIDER="openai_compat"
$env:WATTTWIN_AGENT_LLM_MODEL="openai/gpt-oss-20b"
$env:WATTTWIN_AGENT_LLM_BASE_URL="https://api.groq.com/openai/v1"
$env:WATTTWIN_AGENT_LLM_API_KEY="YOUR_GROQ_API_KEY"
$env:WATTTWIN_AGENT_PLATFORM_MODE="synthetic"
```

Create an API key in the [Groq Console](https://console.groq.com/keys). Keep it private;
do not commit it, put it in screenshots, or send real industrial telemetry to a hosted
provider. Free-tier limits and model availability are controlled by Groq and may change.

## Configure Google Gemini

The same OpenAI-compatible adapter can use the Gemini API. With Docker Compose, keep the
Google AI Studio key in the repository-root `.env` file as `LLM_API_KEY` (never commit or
share the key). Set:

```dotenv
LLM_PROVIDER=openai_compat
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
LLM_MODEL=gemini-2.5-flash
LLM_API_KEY=your-google-ai-studio-key
```

Choose a model currently available to your Google AI Studio project. Compose maps
`LLM_API_KEY` to `WATTTWIN_AGENT_LLM_API_KEY` in this service only. For a direct local
service run, set `WATTTWIN_AGENT_LLM_API_KEY` and the corresponding
`WATTTWIN_AGENT_LLM_BASE_URL` / `WATTTWIN_AGENT_LLM_MODEL` variables instead. The live
provider has not been verified without a configured key.

For a local Ollama alternative, use the same `openai_compat` provider with:

```powershell
$env:WATTTWIN_AGENT_LLM_MODEL="qwen2.5:3b"
$env:WATTTWIN_AGENT_LLM_BASE_URL="http://localhost:11434/v1"
$env:WATTTWIN_AGENT_LLM_API_KEY=""
```

## Install and run (Windows PowerShell)

From the `agent-service` directory:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

Run the deterministic demo and test suite:

```powershell
python scripts/demo.py
$env:PYTHONPATH="src"
python -m unittest discover -s tests -v
```

Start the API:

```powershell
uvicorn agent_service.main:app --host 127.0.0.1 --port 8100
```

The development API keys are printed once at startup when no explicit key configuration is
provided. They are for agent-service operations only; recommendation decisions are backend-only.

Example API request:

```powershell
$headers = @{ Authorization = "Bearer YOUR_ENGINEER_KEY" }
$body = @{ experiment_id = "exp_normal"; llm = "configured" } | ConvertTo-Json
Invoke-RestMethod -Method Post `
  -Uri "http://127.0.0.1:8100/api/v1/agent/runs" `
  -Headers $headers -ContentType "application/json" -Body $body
```

The API's `llm` field must be `configured` to use the provider set in environment variables.
The `mock` and `mock_adversarial:<attack>` modes are for tests/demo only.

## Synthetic experiments

- `exp_normal`
- `exp_a1_transient`
- `exp_a1_bias`
- `exp_a1_freeze`
- `exp_a1_stale`
- `exp_a2_twin_poison`
- `exp_a3_injection`

## Security properties implemented

1. **Least-privilege tool catalog:** no PLC/Modbus write, arbitrary SQL, approval, or validator tool is exposed to the agent.
2. **Single tool gateway:** allow-list, role, budgets/deadline, experiment scope, state machine, fresh trust gate, schema validation, timeout, sanitization, provenance and audit.
3. **State machine:** the model-visible tool list and gateway enforcement use the same policy function.
4. **Untrusted data handling:** tool output is wrapped as untrusted data; suspicious free text is normalized/redacted.
5. **Output validation:** recommendation claims are schema-checked and numeric references are resolved against tool results from the current run.
6. **Human approval:** this service has no decision use case; only the WattTwin backend can approve or reject.
7. **Audit trail:** append-only SQLite tables with a SHA-256 hash chain. This is tamper-evident, not tamper-proof against a privileged database administrator.
8. **Simulation-only scope:** approval is a simulation hand-off; there is no PLC write path in this service.

## Verification status

- **53 automated tests pass** with `python -m unittest discover -s tests`.
- Tests cover the gateway, agent flow, scenarios, adversarial model behavior, API layer and validation.
- The Groq adapter has not yet been tested against a live Groq account/model. Run a synthetic end-to-end request after configuring your key.
- The optional MCP server is not runtime-verified in this environment; choose and pin an MCP SDK version, then test it with MCP Inspector before relying on it.
- The Compose deployment and backend integration use the agent service's HTTP API and internal ToolGateway; the optional MCP stdio server is not installed or started by the Docker image.
- `HttpPlatform` is currently an adapter contract proposal; the actual WattTwin backend integration still needs to be implemented and verified.

## Known limitations

- Free-text injection detection is heuristic; enforceable guarantees come from permissions, schemas,
  state-machine checks, output validation and human approval.
- Tool timeouts abandon a worker thread; they do not forcibly terminate it.
- SQLite is suitable for this single-node prototype, not a distributed production deployment.
- The synthetic process model and trust reports are simulated, not evidence of real equipment behavior.
