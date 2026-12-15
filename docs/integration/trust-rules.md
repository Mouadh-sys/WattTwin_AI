# Trust-rule contract and measured limits

The trust engine evaluates each simulated telemetry frame before any optimisation gate.
These limits are calibrated for this seeded academic model; they are not industrial
operating limits.

## Rules

| Rule | Behavior |
|---|---|
| Schema | Every frame must contain the registered machine and line tags with their declared units. Unknown tags, absent required tags, wrong units, non-finite values, invalid line phases, or non-increasing frame time/sequence are `UNTRUSTED`. |
| Range and freshness | Each numeric signal is checked against the per-metric bounds in `backend/app/domain/trust.py`; samples older than three configured periods are untrusted. |
| Rate of change | Adjacent frames are checked using simulated elapsed time. Maximum absolute rates are 3 kW/s, 1 degC/s, 2 mm/s per second, 0.5 m/s per second, and 250 units/h per second. Unit and defect counters must not decrease. |
| Windowed power drift | For each machine, the mean relative residual against the twin is checked over up to 20 frames with at least four ACTIVE-phase samples. Absolute mean residual above 6% is untrusted. |
| Other consistency checks | Persistent per-frame twin residual, lagged temperature/power consistency, and frozen continuous signals are also evaluated. |

The twin hash has two integrity references: the database's registered hash and a
code-pinned reference hash derived from the versioned baseline coefficients. Updating
the database hash to match poisoned coefficients therefore does not bypass the trusted
reference check. The experiment manifest still records the source commit and dependency
lock fingerprint for reproducibility.

## Seeded evaluation

`backend/app/services/security_eval.py::eval_a1(seeds=5)` uses the deterministic FakePlant
and five seeds, measuring frame-level false positives and attack detection after attack
start. The current run measured a 0% false-positive frame rate and 100% detection for
5%, 10%, and 30% positive power bias; mean detection delays were 402 s, 186 s, and 18 s
respectively. Negative 40% bias, freeze, out-of-range, dropout, and stale attacks were
also detected in all five seeds. These are simulation results, not field performance.

`eval_a2()` detected every tested twin poisoning factor from 1.03 through 1.85, both
when the stored hash was unchanged and when it was updated to match the poisoned
coefficients. The latter is detected by the code-pinned trusted anchor.
