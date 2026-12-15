"""Independent validator: no import from the optimizer, the twin or the trust engine.

It uses the canonical validator policy's *conservative* envelope, separate from the process model,
so a wrong or poisoned twin cannot make an unsafe candidate pass. Two checks:
  * `validate_candidate` - before simulation (admissibility of the setpoints)
  * `validate_outcome`   - after simulation (what the plant actually did)
`sign_verdict` / `verify_verdict` (Ed25519) bind a verdict to the exact setpoints + config hash;
the runner refuses to execute a candidate whose verdict is missing, altered or for other values.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from app.domain.models import Constraints, MachineParameters
from app.domain.validator_policy import (
    AMBIENT_TEMPERATURE_C,
    CAP_UPH_PER_MPS,
    DEFECT_ADDITIVE_GUARD_PCT,
    DEFECT_BASE_PCT,
    DEFECT_MULTIPLIER,
    DEFECT_REFERENCE_SPEED_MPS,
    DEFECT_SPEED_SLOPE_PCT_PER_MPS,
    DUTY,
    IDLE_BOUNDS,
    PROCESSING_DYNAMIC_POWER_KW,
    PROCESSING_IDLE_POWER_KW,
    SPEED_BOUNDS,
    STARTUP_LOSS,
    TEMPERATURE_PER_KW_C,
    TEMPERATURE_RISE_GUARD,
    THROUGHPUT_OUTPUT_DERATE,
)


@dataclass
class Violation:
    code: str
    detail: str


def validate_candidate(sp: MachineParameters, c: Constraints, demand_uph: float) -> list[Violation]:
    v: list[Violation] = []
    s, d = sp.conveyor_speed_mps, sp.idle_shutdown_s
    if not SPEED_BOUNDS[0] <= s <= SPEED_BOUNDS[1]:
        v.append(Violation("BOUND_SPEED", f"speed {s} outside {SPEED_BOUNDS}"))
    if not IDLE_BOUNDS[0] <= d <= IDLE_BOUNDS[1]:
        v.append(Violation("BOUND_IDLE", f"idle shutdown {d}s outside {IDLE_BOUNDS}"))

    thr_lb = THROUGHPUT_OUTPUT_DERATE * DUTY * min(demand_uph / DUTY, CAP_UPH_PER_MPS * s) * (1 - STARTUP_LOSS)
    if c.enforce_safety_invariants and thr_lb < c.min_throughput_uph:
        v.append(Violation("MIN_THROUGHPUT", f"worst-case {thr_lb:.0f} uph < {c.min_throughput_uph}"))

    defect_ub = DEFECT_MULTIPLIER * (
        DEFECT_BASE_PCT
        + DEFECT_SPEED_SLOPE_PCT_PER_MPS * max(0.0, s - DEFECT_REFERENCE_SPEED_MPS)
        + DEFECT_ADDITIVE_GUARD_PCT
    )
    if defect_ub > c.max_defect_rate_pct:
        v.append(Violation("MAX_DEFECT", f"worst-case {defect_ub:.2f}% > {c.max_defect_rate_pct}%"))

    temp_ub = (
        AMBIENT_TEMPERATURE_C
        + TEMPERATURE_PER_KW_C
        * (PROCESSING_IDLE_POWER_KW + PROCESSING_DYNAMIC_POWER_KW * s * s)
        * TEMPERATURE_RISE_GUARD
    )
    if c.enforce_safety_invariants and temp_ub > c.max_temperature_c:
        v.append(Violation("MAX_TEMPERATURE", f"worst-case {temp_ub:.0f} degC > {c.max_temperature_c}"))
    return v


def validate_outcome(kpis: dict[str, float], c: Constraints) -> list[Violation]:
    v: list[Violation] = []
    if kpis["throughputUph"] < c.min_throughput_uph:
        v.append(Violation("MIN_THROUGHPUT", f"{kpis['throughputUph']:.1f} uph"))
    if kpis["defectRatePct"] > c.max_defect_rate_pct:
        v.append(Violation("MAX_DEFECT", f"{kpis['defectRatePct']:.2f}%"))
    if kpis["maxTemperatureC"] > c.max_temperature_c:
        v.append(Violation("MAX_TEMPERATURE", f"{kpis['maxTemperatureC']:.1f} degC"))
    return v


# --- signed verdicts (report 5.5, TOCTOU defence) -------------------------------------------


def _payload(candidate_id: str, sp: MachineParameters, config_hash: str, ok: bool) -> bytes:
    body = {
        "candidate": candidate_id,
        "setpoints": sp.model_dump(),
        "configHash": config_hash,
        "ok": ok,
    }
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode()


class VerdictSigner:
    """Holds the validator's private key. The runner only ever gets the public key."""

    def __init__(self, private_key: Ed25519PrivateKey | None = None) -> None:
        self._key = private_key or Ed25519PrivateKey.generate()

    @classmethod
    def from_b64(cls, seed_b64: str) -> VerdictSigner:
        return cls(Ed25519PrivateKey.from_private_bytes(base64.b64decode(seed_b64)))

    @property
    def public_key(self) -> Ed25519PublicKey:
        return self._key.public_key()

    def sign(self, candidate_id: str, sp: MachineParameters, config_hash: str, ok: bool) -> str:
        return base64.b64encode(self._key.sign(_payload(candidate_id, sp, config_hash, ok))).decode()


def verify_verdict(
    public_key: Ed25519PublicKey,
    signature_b64: str | None,
    candidate_id: str,
    sp: MachineParameters,
    config_hash: str,
) -> bool:
    """True only if a valid *approving* verdict exists for exactly these setpoints."""
    if not signature_b64:
        return False
    try:
        public_key.verify(base64.b64decode(signature_b64), _payload(candidate_id, sp, config_hash, True))
    except (InvalidSignature, ValueError):
        return False
    return True
