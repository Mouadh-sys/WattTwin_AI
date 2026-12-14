# Open Industry Project integration (plant = OIP headless runner)

Status: working end to end on the pinned OIP commit `dcebf5312c3c6d8aa141bb5786bb58545f3c1675` (see
`industrial/configurations/versions.lock.json`). Selected with `WATTTWIN_PLANT=oip`; default stays the Python plant.

## What OIP does here
- `industrial/oip-project/` is an OIP project: spawner → belt conveyor → despawner, plus a PLC program (`plc/program.st`).
- The PLC program implements the machine phases (0 STANDBY, 1 IDLE, 2 ACTIVE, 3 STARTUP), the belt speed setpoint
  and the idle-shutdown policy, and releases one box per feed interval.
- `backend/app/domain/oip_plant.py` (`OipPlant`) implements the same `SimulatorAdapter` as `FakePlant`. For each seeded run
  it builds a declarative OIP test spec (setpoints, demand bursts, feed rate), runs
  `node scripts/test-project.mjs <project> --trace ... --json` headless, and reads back the tag traces
  (Phase, BeltRunning, SpeedSP, Delivered).
- Runs are deterministic and cached by (spec, project sources hash). Repeated seeds run in parallel processes.

## What is measured by OIP and what is modelled (do not blur this in the report)
| Quantity | Source |
|---|---|
| Phase sequence, idle-shutdown behaviour, restart | OIP + PLC program |
| Belt running/speed, boxes released and delivered, transit | OIP physics |
| Throughput (units/h) | OIP delivered count |
| Power, energy, temperature, vibration | **Analytic machine model** driven by the OIP phase/speed (OIP has no energy signal, Phase 0 finding U8) |
| Defective units | **Modelled** (seeded binomial on OIP-delivered boxes) |
| Feed cadence limit (capacity per m/s) | PLC logic fed with the model constant |

Not integrated: OpenPLC runtime and Modbus TCP (the PLC program runs in OIP's embedded ST engine). The attack/security
evaluations (A1/A2) keep using the Python plant because they need hundreds of runs.

## Cost
About 3 s of wall time per 1000 simulated seconds plus ~4 s start-up per run. Default experiment (3600 s, 5 seeds):
~25 s to start; a full optimize (candidates x 5 seeds) ~100 s on 4 cores. Use `repeats` 3 and 1800 s for quick demos.

## Findings the OIP run revealed that the Python plant could not
- A release pulse shorter than the 60 Hz physics step silently drops boxes at some feed intervals (fixed: pulse held 3 scans).
- With idle shutdown 0 s boxes still on the belt are stranded when the line stops.

## Verified run (cloud sandbox, Node 24.24, 4 cores, defaults: 3600 s, 5 seeds, demand 250 units/3600 s)
- Experiment start: 25 s. Optimize: 100-180 s. Trust gate TRUSTED.
- cand_001 (0.85 m/s, idle shutdown 0 s): 28.5 % lower energy per unit, 241 uph (limit 200), validator ACCEPTED.
- cand_005 (0.6 m/s): REJECTED, 168 uph < 200.
- Approval by a second user and audit chain verification passed.
These numbers are specific to this plant/model and are not the Python-plant numbers; rerun `scripts/evaluate.py` for yours.
Not tested: Windows/WSL2 hardware, Node 22 (OIP requires >= 24).
