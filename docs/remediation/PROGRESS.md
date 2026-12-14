# Remediation Progress

## Inputs reviewed

- `docs/audit/AUDIT_REPORT.md` — 25 findings (WT-01..WT-25) and P0-P3 roadmap.
- `WattTwin_AI_cahier_de_charge.md` — requirements F-01..F-22 and gates G1-G5.

## Current state

Remediation has started. No implementation task has been completed yet. The initial priority is Phase 1 (honesty and CI), followed by governance/lifecycle, industrial integration, trust/reporting, and hygiene. Every feature and evidence statement will remain explicitly qualified as simulated or emulated where appropriate.

**Input discrepancy:** `docs/audit/AUDIT_REPORT.md` currently contains a duplicate of the specification rather than the stated independent audit: it has no `WT-01`..`WT-25` identifiers or P0-P3 roadmap. Work will proceed against the findings and priorities supplied in the task prompt; no missing audit-specific detail will be invented.

**Repository baseline:** The project directory had no Git history and shared its parent directory with unrelated projects. A project-local Git repository was initialized here and the project snapshot committed as `5b214a8`; no sibling project was staged. The baseline `git diff --cached --check` reported pre-existing trailing whitespace in `docs/audit/AUDIT_REPORT.md` (the copied specification); this is not part of the application changes.

## Task log

| Task | WT IDs | Status | Evidence command and result | Files changed |
|---|---|---|---|---|
| Initialize remediation tracking and review required source documents | — | DONE | Read both files; specification reviewed. `rg 'WT-0[1-9]|WT-1[0-9]|WT-2[0-5]|P0' docs/audit/AUDIT_REPORT.md` returned no matches; audit path is a duplicate specification. | `docs/remediation/PROGRESS.md` |
| Create project-local Git baseline | — | DONE | `git init -b main`; committed project snapshot as `5b214a8`. `git diff --cached --check` reported only existing trailing whitespace in the copied audit/specification file. | Project-local `.git`; baseline commit |
| Correct agent lint and pin Ruff | WT-09 | DONE | `cd agent-service && .venv/bin/ruff check src tests` and `ruff check src --select SIM102`: both passed; `.venv/bin/python -m pytest -q`: 53 passed. Ruff is pinned to 0.11.13; split pre-existing multi-statement lint violations. | `agent-service/pyproject.toml`, `agent-service/tests/test_api.py`, `agent-service/tests/test_auth_decision_llm.py`, `agent-service/tests/test_gateway.py`, `backend/pyproject.toml` |
| Correct accepted-candidate violation count and test rejected probes separately | WT-06 | DONE | `cd backend && .venv/bin/ruff check app/services/dashboard.py tests/test_platform.py` passed; targeted `test_deterministic_happy_path_and_four_eyes` passed, asserting accepted-candidate violations=0 and rejected-probe violations>0. | `backend/app/services/dashboard.py`, `backend/tests/test_platform.py`, `frontend/src/types/industrial.ts` |
| Record actual plant adapter version in experiment manifest and test | WT-07 | DONE | `cd backend && .venv/bin/ruff check app/domain/runner.py app/services/pipeline.py tests/test_platform.py` passed; `pytest -q tests/test_platform.py::test_manifest_and_immutability` passed and confirmed the selected FakePlant version (`fakeplant-0.2.0`) appears in the manifest. Each run now carries the instantiated adapter's own version (OIP versions are recorded when selected). | `backend/app/domain/runner.py`, `backend/app/services/pipeline.py`, `backend/tests/test_platform.py` |
| Replace hardcoded PLC/integration UI claims with live service status | WT-08 | PARTIAL | `cd backend && .venv/bin/ruff check app/api/routes/v1.py app/services/pipeline.py tests/test_platform.py` passed; two targeted service/recommendation tests passed; `rg 'plcWriteIsolated|9 Modbus Inputs Monitored|Altered Modbus power values' .` returned no matches. UI now derives connection labels from `/system/services`, which honestly reports PLC/Modbus as not configured. Frontend lint/build could not be run: `node` is not installed. | `backend/app/api/routes/v1.py`, `backend/app/services/pipeline.py`, `backend/tests/test_platform.py`, `frontend/src/pages/DataTrustSecurityPage.tsx`, `frontend/src/types/industrial.ts` |
| Correct README test counts and document pinned OIP acquisition | WT-20 | DONE | Removed stale hardcoded test counts from README and run guide; `cd agent-service && .venv/bin/pytest -q` reported 53 passed; `pytest -q tests` reported 5 passed (143.68s); backend pytest completed successfully with one OIP-dependent skip. Documented `scripts/phase0/bootstrap_simulator.sh`, the pinned commit source, requirements, and accurate OpenPLC/Modbus limitation. OIP bootstrap itself was not run because Node.js is unavailable here. | `README.md`, `INTEGRATION_GUIDE.md` |
| Add Python dependency locks and manifest source/dependency fingerprints | WT-16, WT-21 | DONE | Generated pinned runtime lockfiles in clean project-local environments: `backend/requirements.lock` (31 pinned packages) and `agent-service/requirements.lock` (22 pinned packages), including pinned build tooling. Both lock installs dry-ran successfully; `pip install --dry-run --no-build-isolation --no-deps .` prepared package metadata for each service. Backend manifest test passed, checking the recorded git commit format and SHA-256 lock hash. Ruff and `git diff --check` passed. Docker image builds were not run. | `backend/requirements.lock`, `agent-service/requirements.lock`, both service Dockerfiles, `docker-compose.yml`, `backend/app/services/pipeline.py`, `backend/tests/test_platform.py`, `README.md` |
| Ensure only backend can approve agent recommendations | WT-04 | DONE | `cd agent-service && .venv/bin/ruff check src tests` passed; `pytest -q` reported 53 passed. The agent-service HTTP decision route now rejects every identity with `BACKEND_APPROVAL_ONLY`, the application service has no decision use case, approval permissions/persistence were removed, and tests verify service and human-role calls cannot approve. | Agent-service API, application, auth, persistence, demo, docs and tests |
| Add observable background experiment lifecycle and cancellation/restart behavior | WT-03 | PENDING | Not run yet. | — |
| Scope twin poisoning to an experiment and restore it automatically | WT-05 | PENDING | Not run yet. | — |
| Make extra collection use the same duration and update evidence | WT-12 | PENDING | Not run yet. | — |
| Establish PLC/Modbus integration, or accurately label and document an emulator | WT-01 | PENDING | Not run yet. | — |
| Improve trust rules, evaluate detection/false-positive rates, and anchor twin hash | WT-02 | PENDING | Not run yet. | — |
| Make A3 invoke the agent with malicious instructions and display the result | WT-14 | PENDING | Not run yet. | — |
| Verify MCP path or accurately document HTTP function-calling transport | WT-13 | PENDING | Not run yet. | — |
| Add JSON/CSV experiment export and report UI/API | WT-17 | PENDING | Not run yet. | — |
| Improve integration-test service readiness checks | WT-11 | PENDING | Not run yet. | — |
| Address remaining security, migrations, frontend tests, constants, and open findings | WT-10, WT-15, WT-18, WT-19, WT-22, WT-23, WT-25 | PENDING | Not run yet. | — |
| Produce remediation report and run all required final checks | WT-01..WT-25 | PENDING | Not run yet. | — |
