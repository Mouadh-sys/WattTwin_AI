# wattwin_v_oip — Integration & Run Guide

Runbook, in order. Tested from a clean unzip (Python 3.13, Node 22, SQLite). Run everything inside **WSL2 Ubuntu**.

Three services, three terminals:

| Terminal | Service | Port |
|---|---|---|
| T1 | backend (FastAPI) | 8000 |
| T2 | agent-service | 8100 |
| T3 | frontend (React/Vite) | 3000 |

## 0. Prerequisites

```bash
python3 --version   # needs >= 3.12
node --version      # needs >= 20
```

If missing:
```bash
sudo apt update && sudo apt install -y python3 python3-venv python3-pip nodejs npm
```
(`apt` installs system packages; `python3-venv` provides virtual environments.)

## 1. Unzip and create one Python environment

```bash
unzip wattwin_v_oip.zip && cd wattwin_v_oip
python3 -m venv .venv                 # isolated Python env in ./.venv
source .venv/bin/activate             # use it in this shell (redo in every new terminal)
pip install -e "backend[dev]" -e "agent-service[dev]"   # install both services in editable mode + test tools
```

## 2. Start the backend (T1)

```bash
source .venv/bin/activate
cd backend
uvicorn app.main:app --port 8000      # starts the API; SQLite file watttwin.db is created automatically
```

Check (any terminal): `curl -s localhost:8000/api/v1/system/services` should answer `401` or JSON, not "connection refused".

## 3. Start the agent-service (T2)

The agent only accepts calls from the backend, which authenticates with a key. The agent stores only its sha256 hash.

```bash
source .venv/bin/activate
cd agent-service
export WATTTWIN_AGENT_PLATFORM_MODE=http                    # talk to the real backend, not synthetic data
export WATTTWIN_AGENT_PLATFORM_URL=http://127.0.0.1:8000    # backend address
export WATTTWIN_AGENT_PLATFORM_TOKEN=dev-agent-token        # must equal backend WATTTWIN_AGENT_SERVICE_TOKEN
export WATTTWIN_AGENT_API_KEYS_JSON='[{"id":"backend-bff","type":"service","roles":["service"],"key_sha256":"70e438d67a29f531b606f90d455fe0fd56f8f3e685f7d021ab6d92a2623c2691"}]'
uvicorn agent_service.main:app --port 8100
```

That hash is `sha256("dev-agent-bff-key")`, the backend's default key, so it works with no extra backend config.
Without any LLM variable the agent uses the built-in scripted model (always works).

## 4. Start the frontend (T3)

```bash
cd frontend
npm ci                                # install exact dependency versions from package-lock.json
npm run dev -- --port 3000            # dev server
```

Open http://localhost:3000. Logins (username = password): `engineer`, `approver`, `auditor`, `admin`.

## 5. Verify the integration (2 minutes)

1. Login as `engineer` → **New Experiment** → create → **Run Sim** (the backend simulates, the UI replays).
2. Page **AI Agent** → "Scripted" → **Run agent** → status `AWAITING_HUMAN` and a tool-call trace.
3. Sign out, login as `approver` → **Recommendations** → approve. (The engineer who created it cannot approve: that is intended.)
4. Page **Audit** → chain verified.

Automated checks:
```bash
(cd backend && pytest -q)          # backend unit/API tests
(cd agent-service && pytest -q)    # agent-service unit/API tests
pytest tests -q                    # cross-service HTTP integration tests
python3 scripts/evaluate.py        # real A1/A2/A3 numbers -> evaluation_results.json (needs T1 + T2 running)
```

## 6. Use Ollama (local LLM) instead of the scripted model

Install Ollama on **Windows** (ollama.com) or in WSL2, then:
```bash
ollama pull qwen2.5:7b      # downloads the model (~4.7 GB, once)
ollama serve                # skip if the Ollama app already runs
```
Restart T2 with these extra variables:
```bash
export WATTTWIN_AGENT_LLM_PROVIDER=openai_compat            # generic OpenAI-style client
export WATTTWIN_AGENT_LLM_BASE_URL=http://127.0.0.1:11434/v1
export WATTTWIN_AGENT_LLM_MODEL=qwen2.5:7b
export WATTTWIN_AGENT_LLM_API_KEY=ollama                    # ignored by Ollama, must be non-empty
export WATTTWIN_AGENT_LLM_TIMEOUT_S=120                     # local 7B models are slow
```
In **AI Agent**, choose "Configured LLM (Ollama, local)".

- If Ollama on Windows is not reachable from WSL2 at `127.0.0.1`, use the Windows host IP: `ip route | awk '/default/ {print $3}'`.
- A 7B model can produce invalid output. The output validator then rejects it and **no recommendation is created**. That is the security design working, not a bug. Retry, or use the scripted model for the demo.
- The path agent → Ollama-style endpoint → backend was tested with a fake OpenAI-compatible server. **A real qwen2.5:7b run is not tested**: do it once before presenting.

## 6b. Connect the real Open Industry Project (OIP)

By default the backend uses the Python plant. To use **OIP** as the plant, do this once (OIP needs **Node 24**; yours is 22).

```bash
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.1/install.sh | bash   # installs nvm, a Node version manager
source ~/.bashrc                                                                  # reloads the shell so `nvm` exists
nvm install 24 && nvm use 24                                                      # installs and selects Node 24
node --version                                                                   # must print v24.x
cd ~ && git clone https://github.com/Open-Industry-Project/Open-Industry-Project.git   # downloads OIP
cd Open-Industry-Project && git checkout dcebf5312c3c6d8aa141bb5786bb58545f3c1675      # pins the version the project was tested on
npm install                                                                       # ~700 MB, about 5 minutes
```

Check OIP alone works (should print `all 4 test(s) passed`):
```bash
npm run test-project -- examples/projects/start-stop-motor
```

Then start the **backend (T1)** with OIP enabled, in a terminal where Node 24 is active (`nvm use 24`):
```bash
cd ~/wattwin_v_oip && source .venv/bin/activate && cd backend
export WATTTWIN_PLANT=oip                              # use OIP instead of the Python plant
export WATTTWIN_OIP_DIR=$HOME/Open-Industry-Project    # where OIP was cloned
export WATTTWIN_OIP_CACHE=$HOME/.wt_oip_cache          # caches identical runs (faster reruns)
uvicorn app.main:app --port 8000
```
Everything else (agent, frontend) is unchanged. Timing: creating an experiment takes ~25 s and the optimizer ~100 s
(each run is a real OIP simulation). In the UI, use **repeats 3** and a duration of 1800 s for quick demos.

What OIP simulates and what stays modelled is in `docs/integration/oip-integration.md`. Short version: OIP runs the
belt, boxes, PLC phases and idle-shutdown logic. Energy, temperature and defects are still modelled from OIP's phases,
because OIP has no energy signal. The optional Compose `plc-emulator` is separate from OIP and is a PyModbus
emulation, not OpenPLC Runtime.

## 7. Demo script

1. Create + run an experiment (healthy data) → **Data Trust: TRUSTED**.
2. Run the agent (scripted) → inspect the simulated recommendation and confidence interval produced by that run.
3. Login `approver` → approve → show **Audit**.
4. **Data Trust & Security** → run the sensor-spoofing simulation → the trust gate blocks optimization.
5. **AI Agent** → "Adversarial" models → forbidden calls are denied; invented numbers are rejected.

## 8. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| UI shows "agent-service is not reachable" | T2 not running, or `WATTTWIN_AGENT_API_KEYS_JSON` missing/wrong hash |
| Agent run ends `PLATFORM_*` / 401 | `WATTTWIN_AGENT_PLATFORM_TOKEN` differs from backend `WATTTWIN_AGENT_SERVICE_TOKEN` (default `dev-agent-token`) |
| Agent run `LLM_ERROR` | Ollama not running / wrong base URL / model not pulled (`ollama list`) |
| Login fails in UI | Backend not on port 8000; or set `VITE_API_URL` before `npm run dev` |
| CORS error in browser console | UI not on `localhost:3000`; set `WATTTWIN_CORS_ORIGINS=http://localhost:<port>` for the backend |
| "Run the experiment first" | Click **Run Sim** before using Agent/Recommendations |
| Port already used | `pkill -f uvicorn` then restart |
| Reset all data | Stop services, delete `backend/watttwin.db` and `agent-service/*.db` |

## 9. Optional: PostgreSQL and Docker

Backend with Postgres: `docker compose up -d postgres`, then in T1 `export WATTTWIN_DATABASE_URL=postgresql+psycopg://watttwin:watttwin_dev_only@localhost:5433/watttwin`.
Full stack: `cp .env.example .env && WATTTWIN_PLANT=plc_emulator docker compose --profile app up --build`.
The PLC emulator is reachable on host port 5020 (container port 502); the host does not bind privileged ports.

## 10. What to say honestly in the report

- Default plant is a seeded Python simulator. With `WATTTWIN_PLANT=oip`, the belt, boxes and embedded PLC phases run in **Open Industry Project**. With `WATTTWIN_PLANT=plc_emulator`, process steps exchange Modbus with the separately labelled PyModbus PLC emulator. That service is not OpenPLC Runtime; energy/temperature/defects remain modelled. All results are labelled SIMULATED.
- Trust engine measurement (five FakePlant seeds): +5%, +10%, and +30% positive power bias were detected in all seeds (mean delays 402 s, 186 s, and 18 s; 0% false-positive frame rate). −40% bias, freeze, out-of-range, dropout, and stale were also detected in all seeds.
- The code-pinned twin hash detects tested poisoning from 3% upward even when the database hash is updated. See `docs/integration/trust-rules.md` for thresholds and scope.
- Quote only numbers printed by `scripts/evaluate.py`.
- Dev users, static JWT secret and default tokens are for the demo; production mode refuses default secrets.
