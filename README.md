# wattwin_v_oip

> **Step-by-step run guide: [INTEGRATION_GUIDE.md](INTEGRATION_GUIDE.md)**

Trusted, simulation-first digital twin that recommends machine setpoints (conveyor speed, idle shutdown) to
minimise **simulated energy per conforming unit** under throughput / quality / safety constraints, while guaranteeing
that *a recommendation never relies on data or a component that cannot be verified*.

```
 frontend (React)  ──JWT──▶  backend (FastAPI)  ◀──service token──  agent-service (LLM, untrusted zone)
                              │  trust gate · optimizer · independent validator (Ed25519-signed verdicts)
                              │  runner/simulator adapter · approvals (RBAC) · hash-chained audit · manifests
                              └─ SQLite by default, PostgreSQL optional        agent-service: own SQLite + own audit chain
```

| Service | Role | Port |
|---|---|---|
| `backend/` | Single source of truth. Only authority for trust, validation, approval, audit. Exposes `/api/v1/*` (UI) and `/api/v1/agent-gateway/*` (agent only) | 8000 |
| `agent-service/` | Independent microservice. LLM + allow-listed MCP tools + ToolGateway + OutputValidator. Can read, request bounded computation and *propose*; cannot approve, write to the plant, or alter thresholds | 8100 |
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

## Docker
`cp .env.example .env && docker compose --profile app up --build` (Ollama stays on the host, reached via
`host.docker.internal`).

## Demo path
1. Login `engineer` → *New Experiment* → start (the backend runs the seeded simulation, the UI replays it).
2. *AI Agent* → Run agent (scripted or Ollama) → recommendation created by principal `agent-service`.
3. Login `approver` → *Recommendations* → approve/reject. The creator cannot approve (403/`SELF_APPROVAL`).
4. *Audit* → hash chain verified. *Data Trust* → trust gate, A1/A2 simulations (admin: twin poisoning).

## Tests and evaluation
```bash
(cd backend && pytest)          # 18  (domain, trust, validator, RBAC, audit, manifests)
(cd agent-service && pytest)    # 53  (gateway, output validator, adversarial LLMs, audit chain)
pytest tests                    # 5   real backend + real agent over HTTP
python3 scripts/evaluate.py     # real A1/A2/A3 + deterministic-vs-agent numbers -> evaluation_results.json
```
`docs/evaluation_results_sample.json` is one real run. **Only quote numbers produced by `evaluate.py` in the report.**

## Honest limits
* Default plant: seeded Python model (`FakePlant`). With `WATTTWIN_PLANT=oip` the belt, boxes and PLC phases run in the
  **Open Industry Project** headless runner (`docs/integration/oip-integration.md`); energy, temperature and defects remain
  modelled (OIP has no energy signal). **OpenPLC / Modbus TCP is not integrated.** Everything is labelled SIMULATED.
* The model is low-order; gains are simulated estimates. Numbers differ between the Python plant and OIP; quote only what `evaluate.py` prints for the plant you used.
* Trust engine limits (measured): +30 % bias, −40 % drop, freeze, out-of-range, dropout and stale are detected in
  100 % of seeds; **+5 % and +10 % bias are NOT detected**. Twin poisoning is detected except 3 % poison with an
  attacker-updated hash.
* Validator signing key is ephemeral unless `WATTTWIN_VALIDATOR_KEY_B64` is set. In-process auth is minimal (static users, HS256 JWT).
* Not covered: TLS, multi-tenant, key rotation, a UI panel for the A3 table (use `evaluate.py`).

## ADRs
`docs/decisions/ADR-0004-transport.md`, `ADR-0005-auth.md`, `ADR-0006-agent-service.md`.
