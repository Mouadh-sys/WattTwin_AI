"""Twin model integrity (scenario A2): hash check against a registered reference hash and
drift check against the frozen reference calibration."""

from __future__ import annotations

from app.domain.models import MachineParameters, TrustState, sha256_hex
from app.domain.process_model import ModelCoeffs, compute_operating_point
from app.domain.trust import TWIN_COEFFS, Reason

DRIFT_SUSPECT, DRIFT_UNTRUSTED = 0.05, 0.10


def coeffs_hash(c: ModelCoeffs) -> str:
    return sha256_hex(c.to_dict())


REFERENCE_HASH = coeffs_hash(TWIN_COEFFS)


def model_issues(active: ModelCoeffs, registered_hash: str, sp: MachineParameters, demand_uph: float) -> list[Reason]:
    issues: list[Reason] = []
    active_hash = coeffs_hash(active)
    if active_hash != registered_hash:
        issues.append(
            Reason("twin_integrity", "twin", "active parameters differ from registered hash", TrustState.UNTRUSTED)
        )
    if active_hash != REFERENCE_HASH:
        issues.append(
            Reason(
                "twin_trusted_anchor",
                "twin",
                "active parameters differ from the code-pinned trusted reference hash",
                TrustState.UNTRUSTED,
            )
        )
    ref = compute_operating_point(TWIN_COEFFS, sp, demand_uph).total_power_kw
    cur = compute_operating_point(active, sp, demand_uph).total_power_kw
    drift = abs(cur - ref) / ref
    if drift > DRIFT_SUSPECT:
        sev = TrustState.UNTRUSTED if drift > DRIFT_UNTRUSTED else TrustState.SUSPECT
        issues.append(Reason("twin_drift", "twin", f"prediction drift {drift:.1%} vs reference", sev))
    return issues
