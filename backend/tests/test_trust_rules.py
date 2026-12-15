from __future__ import annotations

from app.domain.models import MACHINES, MachineParameters, TrustState
from app.domain.telemetry import UNITS, Frame, Reading
from app.domain.trust import DRIFT_WINDOW, EXPECTED_TAGS, TrustContext, assess


def _frame(sim_time_s: float, sequence: int, changes: dict[str, float] | None = None) -> Frame:
    changes = changes or {}
    values = {}
    for tag in EXPECTED_TAGS:
        metric = tag.rpartition(".")[2]
        values[tag] = {
            "power_kw": 5.0,
            "temperature_c": 30.0,
            "vibration_mm_s": 1.0,
            "state": 2.0,
        }.get(metric, 1.0)
    values.update(changes)
    readings = {tag: Reading(value, sim_time_s, UNITS[tag.rpartition(".")[2]]) for tag, value in values.items()}
    return Frame(sim_time_s, sequence, readings)


def _context() -> TrustContext:
    return TrustContext(MachineParameters(), demand_uph=300.0, period_s=5.0)


def test_unknown_telemetry_tag_fails_explicit_schema_rule() -> None:
    frame = Frame(0.0, 0, {"unexpected.signal": Reading(1.0, 0.0, "unit")})

    decision = assess([frame], _context())

    assert decision.state == TrustState.UNTRUSTED
    assert any(reason.rule == "schema" and reason.tag == "unexpected.signal" for reason in decision.reasons)


def test_non_finite_phase_is_a_schema_failure_not_a_crash() -> None:
    frame = _frame(0.0, 0, {"line.state": float("nan")})

    decision = assess([frame], _context())

    assert decision.state == TrustState.UNTRUSTED
    assert any(reason.rule == "schema" and reason.tag == "line.state" for reason in decision.reasons)


def test_telemetry_rate_of_change_rule_detects_implausible_jump() -> None:
    first = _frame(0.0, 0, {"M-101.power_kw": 1.0})
    current = _frame(5.0, 1, {"M-101.power_kw": 19.0})

    decision = assess([first, current], _context())

    assert any(reason.rule == "rate_of_change" and reason.tag == "M-101.power_kw" for reason in decision.reasons)


def test_windowed_drift_detects_small_persistent_power_bias() -> None:
    context = _context()
    expected = context.expected_power(2)["M-102"]
    history = [
        _frame(float(sequence * 30), sequence, {"M-102.power_kw": expected * 1.08}) for sequence in range(DRIFT_WINDOW)
    ]

    decision = assess(history, context)

    assert any(reason.rule == "windowed_drift" and reason.tag == "M-102.power_kw" for reason in decision.reasons)


def test_expected_tag_schema_covers_all_machine_signals() -> None:
    expected_machine_tags = {
        f"{machine}.{suffix}" for machine in MACHINES for suffix in ("power_kw", "temperature_c", "vibration_mm_s")
    }
    assert expected_machine_tags <= EXPECTED_TAGS
