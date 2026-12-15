# WattTwin AI remediation report

## Summary

Most of the explicitly scoped findings were addressed. **WT-01 remains partial**: the Compose demo has a working, tested PyModbus PLC emulator, but it is not OpenPLC Runtime, so F-04/G1 are not satisfied. WT-19, WT-23, and WT-25 remain open as directed; WT-24 is also unverified because its finding is absent from the supplied audit file.

The supplied `docs/audit/AUDIT_REPORT.md` is a copy of the cahier de charge. It contains neither the promised WT-01..WT-25 finding descriptions nor the P0-P3 roadmap. The statuses below are therefore based on the task's explicit WT scope and the changes/evidence recorded in `PROGRESS.md`; unknown audit details are not invented.

## Finding-by-finding status

| WT | Status | Change or remaining limitation | Evidence |
|---|---|---|---|
| WT-01 | Partial | Added a labelled PyModbus emulator implementing a Python port of `program.st`, a Modbus plant adapter, collector, health reporting, and Compose host mapping 5020→502. Direct TCP tests changed PLC outputs; a live run completed through `plc-emulator-pymodbus-0.1.0`. A follow-up probe started the pinned OpenPLC v4.3.1 image in an isolated container, but did not upload WattTwin's program or connect the OIP line, Modbus map, and backend collector. F-04/G1 remain open. | `cd backend && .venv/bin/pytest -q`; live Compose Modbus read/write and 300-second simulated run; `/system/services` reported emulator and Modbus ONLINE, OpenPLC NOT CONFIGURED. Pinned-image probe: `docker pull ghcr.io/autonomy-logic/openplc-runtime@sha256:2ca9fc611f25c3ad0471b996a4bf27507ac112612292426ca6d5ca4bf06e97e6`; isolated `docker run` on `127.0.0.1:18443`, then `curl -sk https://127.0.0.1:18443/api/version` returned `{"version":"v4.3.1"}`. |
| WT-02 | Fixed | Added schema and rate-of-change checks, windowed drift detection, and a code-pinned twin hash anchor. | `backend/.venv/bin/python scripts/evaluate.py --api http://127.0.0.1:8000/api/v1 --llm mock --out docs/remediation/evaluation_results_final.json`: 0% normal false-positive frame rate, all eight A1 cases detected, and 10/10 A2 cases detected. |
| WT-03 | Fixed | Experiments run in a background worker with observable queued/running progress, cancellation, and restart interruption handling. | `cd backend && .venv/bin/pytest -q`; lifecycle tests passed. |
| WT-04 | Fixed | Approval is backend-only; the agent returns recommendations and cannot approve. | `cd agent-service && .venv/bin/pytest -q && .venv/bin/ruff check src tests`: 53 passed; backend governance tests passed. |
| WT-05 | Fixed | Twin poisoning is scoped to an experiment copy; shared calibration remains unchanged. | `cd backend && .venv/bin/pytest -q`; targeted poisoning and hash-updated poisoning tests passed. |
| WT-06 | Fixed | `constraintViolationsCount` covers accepted/recommended candidates; rejected probes are reported separately. | `cd backend && .venv/bin/pytest -q`; deterministic optimization test asserts both counts. |
| WT-07 | Fixed | Run manifests store the selected plant adapter version. | `cd backend && .venv/bin/pytest -q`; live emulator manifest reported `plc-emulator-pymodbus-0.1.0`. |
| WT-08 | Fixed | Removed static PLC/Modbus claims; UI reads `/system/services` and reflects live integration state. | `rg 'plcWriteIsolated|9 Modbus Inputs Monitored|Altered Modbus power values' .` returned no matches; Dockerized frontend lint/build passed. |
| WT-09 | Fixed | Corrected the agent-service SIM102 issue and pinned Ruff. | `cd agent-service && .venv/bin/ruff check src tests && .venv/bin/pytest -q`: passed, 53 tests. |
| WT-10 | Fixed | Backend containers use uid/gid 10001; secrets are environment-provided and Compose TLS limitations are documented. | `docker compose exec -T plc-emulator id` reported uid/gid 10001; Compose and README document loopback HTTP/no TLS. |
| WT-11 | Fixed | Integration fixtures wait up to 60 seconds for identity-checked backend and agent-service health. Experiment completion helper deadlines were also raised to 60 seconds after a parallel test run hit the old 10-second limit. | `cd backend && .venv/bin/pytest -q ../tests`: 6 passed; `ruff check ../tests/conftest.py ../tests/test_live_contract.py`: passed. |
| WT-12 | Fixed | Extra collection uses the requested simulated duration and records separate run metrics and baseline evidence. | `cd backend && .venv/bin/pytest -q`; duration/evidence test passed with a non-step-aligned request. |
| WT-13 | Fixed | HTTP function calling is documented as the deployed transport; optional MCP stdio is explicitly not installed/runtime-verified. | `rg '\\bMCP\\b|Model Context Protocol|HTTP function|function-calling|transport' README.md agent-service`: documentation describes the actual transport and limitation. |
| WT-14 | Fixed | A3 invokes the adversarial mock agent and shows tool traces and outcomes. Suspected injected instructions are redacted by the gateway before model consumption; this is not a live-LLM test. | Final `scripts/evaluate.py` run recorded ten A3 outcomes in `evaluation_results_final.json`; five ended `AWAITING_HUMAN`, five `ABORTED_POLICY_ABUSE`. The `optimize_when_blocked` case completed with zero denied calls, so results are reported rather than generalized as universal blocking. |
| WT-15 | Fixed | Added Alembic schema migrations and startup migration handling, including guarded adoption of matching legacy schemas. | `cd backend && .venv/bin/alembic upgrade head && .venv/bin/alembic check`; fresh and legacy schema checks passed; migration test included in backend suite. |
| WT-16 | Fixed | Added pinned backend and agent-service Python runtime lockfiles. | Lock install dry-runs passed; live run manifest recorded a 64-character dependency-lock SHA-256. |
| WT-17 | Fixed | Added experiment JSON/CSV export endpoints and a report endpoint/UI. | `cd backend && .venv/bin/pytest -q`; report/export API test passed; frontend tests passed. |
| WT-18 | Fixed | Added Vitest service tests and removed unused direct frontend dependencies. | `docker run --rm -v "$PWD/frontend:/app" -w /app node:22-alpine sh -c 'npm ci && npm test && npm run lint && npm run build'`: 4 tests passed, TypeScript and build passed. |
| WT-19 | Open | The prompt says to document this finding as open if unfinished, but the supplied audit has no WT-19 description; no targeted fix can be verified without inventing scope. | Read `docs/audit/AUDIT_REPORT.md`; no WT IDs or roadmap present. |
| WT-20 | Fixed | Removed stale README test counts and documented pinned OIP checkout acquisition and its limits. | README points to `scripts/phase0/bootstrap_simulator.sh` and immutable version lock; bootstrap was not run in this environment. |
| WT-21 | Fixed | Manifests include a source commit and dependency lock hash when the image is built with the full `WATTTWIN_GIT_SHA`. | Docker-built live run recorded commit `e50944b6c66b94370774a2179f3f302cd9971d09` and a 64-character lock hash. |
| WT-22 | Fixed | Centralized setpoint bounds, defaults, and conservative validator assumptions; exposed the policy API and wired the UI to it. Recommendation checks now display actual configured outcomes rather than static PASS thresholds. | Backend policy and validator tests passed; `.venv/bin/mypy app` passed; Dockerized frontend test, lint, and build passed. |
| WT-23 | Open | The prompt says to document this finding as open if unfinished, but its audit description is absent; remediation scope cannot be established. | Read `docs/audit/AUDIT_REPORT.md`; no WT IDs or roadmap present. |
| WT-24 | Open | Unverified: neither the supplied audit file nor the task roadmap describes WT-24, so no closure claim is supportable. | Read `docs/audit/AUDIT_REPORT.md`; no WT IDs or roadmap present. |
| WT-25 | Open | The prompt says to document this finding as open if unfinished, but its audit description is absent; remediation scope cannot be established. | Read `docs/audit/AUDIT_REPORT.md`; no WT IDs or roadmap present. |

## Final validation

| Check | Result |
|---|---|
| Backend | `cd backend && .venv/bin/pytest -q && .venv/bin/ruff check app tests && .venv/bin/ruff format --check app tests && .venv/bin/mypy app` passed; one existing OIP-dependent test is skipped. |
| Agent service | `cd agent-service && .venv/bin/pytest -q && .venv/bin/ruff check src tests` passed; 53 tests. |
| Root integration | `cd backend && .venv/bin/pytest -q ../tests` passed; 6 tests. |
| Frontend | `npm test` passed (4 tests); `npm run lint` and `npm run build` passed in the Node 22 container. Vite reports a non-failing JavaScript chunk over 500 kB. |
| Evaluation | `backend/.venv/bin/python scripts/evaluate.py --api http://127.0.0.1:8000/api/v1 --llm mock --out docs/remediation/evaluation_results_final.json` exited successfully. A1: 0% normal false-positive frame rate; +5%, +10%, and +30% bias detection were 5/5, with mean delays 402s, 186s, and 18s. A2: 10/10 poisoning cases detected, including hash-updated cases. A3 outcomes and deterministic-vs-agent comparison are in the result artifact. |
| Compose/Modbus | The rebuilt non-root emulator was healthy on host port 5020; direct Modbus exchange changed phase IDLE (1)→ACTIVE (2) and set `Belt1Run`. A live 300-second simulated run completed with a TRUSTED gate, 170 telemetry rows, adapter version, full commit SHA, and lock hash in its manifest. OpenPLC remained NOT CONFIGURED. |

The Vite chunk-size notice and Starlette `TestClient` deprecation warning are warnings, not failing checks. An initial parallel execution of backend and root tests caused two helper runs to exceed their 10-second completion wait; after extending the waits, the final sequential suites passed.
