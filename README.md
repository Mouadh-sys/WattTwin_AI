# wattwin_v_oip

> **Step-by-step run guide: [INTEGRATION_GUIDE.md](INTEGRATION_GUIDE.md)**

Simulation-first digital twin prototype that recommends machine setpoints (conveyor speed, idle shutdown) to
minimise **simulated energy per conforming unit** under throughput / quality / safety constraints, with trust and
validation gates before recommendations can be approved.

```
 frontend (React)  ──JWT──▶  backend (FastAPI)  ◀──service token──  agent-service (LLM, untrusted zone)
                              │  trust gate · optimizer · independent validator (Ed25519-signed verdicts)
                              │  runner/simulator adapter · approvals (RBAC) · hash-chained audit · manifests
                              └─ SQLite by default, PostgreSQL optional        agent-service: own SQLite + own audit chain
```

| Service | Role | Port |
|---|---|---|
| `backend/` | Single source of truth. Only authority for trust, validation, approval, audit. Exposes `/api/v1/*` (UI) and `/api/v1/agent-gateway/*` (agent only) | 8000 |
| `agent-service/` | Independent microservice. LLM + allow-listed HTTP function calls + ToolGateway + OutputValidator. Optional MCP stdio is not deployed or runtime-verified. Can read, request bounded computation and *propose*; cannot approve, write to the plant, or alter thresholds | 8100 |
| `frontend/` | Operator console (login, experiments, replay, trust, agent, recommendations, audit) | 3000 |

The UI talks to the agent **only through the backend** (`/api/v1/agent/*`, BFF).

## Run locally (no Docker)
```bash
# 1. backend
cd backend && pip install -e ".[dev]" && uvicorn app.main:app --port 8000
# 2. agent-service (mock LLM, or Ollama below)
cd agent-service && pip install -e ".[dev]"
WATTTWIN_AGENT_PLATFORM_MODE=http WATTTWIN_AGENT_PLATFORM_URL=http://127.0.0.1:8000 \
WATTTWIN_AGENT_PLATFORM_TOKEN=dev-agent-token \
WATTTWIN_AGENT_API_KEYS_JSON='[{"id":"backend-bff","type":"service","roles":["service"],"key_sha256":"70e438d67a29f531b606f90d455fe0fd56f8f3e685f7d021ab6d92a2623c2691"}]' \
uvicorn agent_service.main:app --port 8100
# 3. frontend
cd frontend && npm ci && npm run dev -- --port 3000
```
Dev logins (username = password): `engineer`, `approver`, `auditor`, `admin`.
Backend env for the agent link: `WATTTWIN_AGENT_SERVICE_URL=http://127.0.0.1:8100` (default) and
`WATTTWIN_AGENT_SERVICE_KEY=dev-agent-bff-key` (its sha256 is the one registered above).

### Ollama (local LLM instead of Groq)
```bash
ollama serve & ollama pull qwen2.5:7b
export WATTTWIN_AGENT_LLM_PROVIDER=openai_compat WATTTWIN_AGENT_LLM_BASE_URL=http://127.0.0.1:11434/v1 \
       WATTTWIN_AGENT_LLM_MODEL=qwen2.5:7b WATTTWIN_AGENT_LLM_API_KEY=ollama
```
In the *AI Agent* page choose "Configured LLM (Ollama, local)". A small model may produce invalid output; that is
safe by design (the OutputValidator rejects it and no recommendation is created).

### Gemini API (optional hosted LLM)
For Compose, put your Google AI Studio key in the **root `.env`** file (copied from `.env.example`) as
`LLM_API_KEY=...`; do not paste it into chat, commit it, or put it in frontend/build settings. Configure the
OpenAI-compatible Gemini endpoint and a model available to your Google AI Studio project:
```dotenv
LLM_PROVIDER=openai_compat
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
LLM_MODEL=gemini-2.5-flash
LLM_API_KEY=your-google-ai-studio-key
```
Then restart the `agent-service` container (`docker compose --profile app up -d --force-recreate agent-service`).
Compose passes the key only to the backend-isolated agent service; a live Gemini request has not been tested until
you configure a valid key. For a direct local agent-service run, use `WATTTWIN_AGENT_LLM_API_KEY` instead.

## Run the demo with Docker Compose
```bash
cp .env.example .env
WATTTWIN_GIT_SHA="$(git rev-parse HEAD)" WATTTWIN_PLANT=plc_emulator docker compose --profile app up --build
```
The demo is bound to localhost: frontend `http://localhost:3000`, backend `http://localhost:8000`, agent service
`http://localhost:8100`, PostgreSQL `localhost:5433`, and Modbus TCP `localhost:5020` (container port 502). Log in
with `engineer`/`engineer`, `approver`/`approver`, `auditor`/`auditor`, or `admin`/`admin`; these credentials and the
`.env.example` secrets are for local development only. The Compose profile includes a **PyModbus PLC emulator** that
executes a Python port of `industrial/oip-project/plc/program.st`; it is explicitly **not OpenPLC Runtime**. Leave
`WATTTWIN_PLANT=fake` (the default) for fast runs, or use `WATTTWIN_PLANT=plc_emulator` as above to route simulation
steps through the emulator and Modbus collector. `/system/services` reports the live emulator/Modbus connection.
Container builds install the exact runtime versions in `backend/requirements.lock` and
`agent-service/requirements.lock`; manifests record the backend commit and its lockfile hash. Set
`WATTTWIN_GIT_SHA` as shown so a container run records the source commit (otherwise it is marked `unavailable`).

## Optional Open Industry Project checkout
The OIP runner is fetched at the immutable commit recorded in `industrial/configurations/versions.lock.json`:
```bash
./scripts/phase0/bootstrap_simulator.sh
```
This requires Git, Node.js >=24, and npm, and installs the pinned checkout's Node dependencies under the ignored
`vendor/open-industry-project/` directory. To select it for a local backend run, set
`WATTTWIN_PLANT=oip` and `WATTTWIN_OIP_DIR="$PWD/vendor/open-industry-project"`. This is the OIP embedded PLC runner;
it is **not** OpenPLC Runtime and does not provide Modbus TCP.

## Demo path
1. Login `engineer` → *New Experiment* → start (the backend runs the seeded simulation, the UI replays it).
2. *AI Agent* → Run agent (scripted or Ollama) → recommendation created by principal `agent-service`.
3. Login `approver` → *Recommendations* → approve/reject. The creator cannot approve (403/`SELF_APPROVAL`).
4. *Audit* → hash chain verified. *Data Trust* → trust gate, A1/A2 simulations (admin: twin poisoning).

## Tests and evaluation
```bash
(cd backend && pytest)          # backend unit/API tests
(cd agent-service && pytest)    # agent-service unit/API tests
pytest tests                    # cross-service HTTP integration tests
(cd frontend && npm test)       # frontend report/export service tests
python3 scripts/evaluate.py     # real A1/A2/A3 + deterministic-vs-agent numbers -> evaluation_results.json
```
`docs/evaluation_results_sample.json` is one real run. **Only quote numbers produced by `evaluate.py` in the report.**

## Honest limits
* Default plant: seeded Python model (`FakePlant`). With `WATTTWIN_PLANT=oip` the belt, boxes and embedded PLC phases run
  in **Open Industry Project** (`docs/integration/oip-integration.md`). With `WATTTWIN_PLANT=plc_emulator`, simulation
  steps exchange Modbus TCP with the PyModbus emulator; its Python PLC port is not a compiled IEC runtime. **OpenPLC is
  not integrated**, and energy, temperature and defects remain modelled. Everything is labelled SIMULATED.
* The model is low-order; gains are simulated estimates. Numbers differ between the Python plant and OIP; quote only what `evaluate.py` prints for the plant you used.
* Validator bounds, defaults, and conservative throughput/defect/temperature assumptions have one backend source
  (`backend/app/domain/validator_policy.py`), exposed at `GET /api/v1/system/validator-policy` and used by the UI.
  Experiment-specific constraints remain configurable; the conservative margins are not.
* Trust engine limits (measured): +30 % bias, −40 % drop, freeze, out-of-range, dropout and stale are detected in
  100 % of five seeds; the windowed drift rule detected +5 % and +10 % power bias in all five seeds (mean delays
  402 s and 186 s; 0 % false-positive frame rate). A code-pinned twin hash detects tested hash-updated poisoning
  from 3 % upward. See [`docs/integration/trust-rules.md`](docs/integration/trust-rules.md) for rule thresholds and
  evaluation scope.
* Validator signing key is ephemeral unless `WATTTWIN_VALIDATOR_KEY_B64` is set. In-process auth is minimal (static users, HS256 JWT).
* The backend and agent-service containers run as non-root users. Secrets/configuration are supplied through environment variables; `.env.example` values are development-only.
* TLS is not configured in Compose; HTTP endpoints are bound to loopback for the demo. Do not expose them remotely without a separately configured TLS-terminating reverse proxy. Multi-tenant isolation and key rotation are also not implemented.
* The A3 page runs an adversarial mock agent and shows its tool trace; `scripts/evaluate.py` provides the repeatable evaluation table. Neither exercises a live LLM.

## ADRs
`docs/decisions/ADR-0004-transport.md`, `ADR-0005-auth.md`, `ADR-0006-agent-service.md`.
