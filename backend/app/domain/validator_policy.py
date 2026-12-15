"""Canonical setpoint bounds, defaults, and conservative validator assumptions."""

SPEED_BOUNDS = (0.4, 1.2)
IDLE_BOUNDS = (0, 120)
DEFAULT_SPEED_MPS = 1.0
DEFAULT_IDLE_SHUTDOWN_S = 120
DEFAULT_MIN_THROUGHPUT_UPH = 200.0
DEFAULT_MAX_DEFECT_RATE_PCT = 4.0
DEFAULT_MAX_TEMPERATURE_C = 85.0

REFERENCE_CAPACITY_UPH_PER_MPS = 600.0
CAPACITY_DERATE = 0.95
CAP_UPH_PER_MPS = REFERENCE_CAPACITY_UPH_PER_MPS * CAPACITY_DERATE
THROUGHPUT_OUTPUT_DERATE = 0.95
DUTY = 0.5
STARTUP_LOSS = 10.0 / 150.0
DEFECT_MULTIPLIER = 1.2
DEFECT_BASE_PCT = 1.6
DEFECT_SPEED_SLOPE_PCT_PER_MPS = 6.0
DEFECT_REFERENCE_SPEED_MPS = DEFAULT_SPEED_MPS
DEFECT_ADDITIVE_GUARD_PCT = 1.0
AMBIENT_TEMPERATURE_C = 25.0
PROCESSING_IDLE_POWER_KW = 2.0
PROCESSING_DYNAMIC_POWER_KW = 8.6
TEMPERATURE_PER_KW_C = 4.0
TEMPERATURE_RISE_GUARD = 1.1


def public_policy() -> dict[str, object]:
    return {
        "setpoints": {
            "conveyorSpeedMps": {
                "min": SPEED_BOUNDS[0],
                "max": SPEED_BOUNDS[1],
                "default": DEFAULT_SPEED_MPS,
            },
            "idleShutdownS": {
                "min": IDLE_BOUNDS[0],
                "max": IDLE_BOUNDS[1],
                "default": DEFAULT_IDLE_SHUTDOWN_S,
            },
        },
        "defaultConstraints": {
            "minThroughputUph": DEFAULT_MIN_THROUGHPUT_UPH,
            "maxDefectRatePct": DEFAULT_MAX_DEFECT_RATE_PCT,
            "maxTemperatureC": DEFAULT_MAX_TEMPERATURE_C,
        },
        "conservativeMargins": {
            "referenceCapacityUphPerMps": REFERENCE_CAPACITY_UPH_PER_MPS,
            "throughputCapacityUphPerMps": CAP_UPH_PER_MPS,
            "throughputCapacityDeratePct": round((1.0 - CAPACITY_DERATE) * 100.0, 6),
            "throughputOutputDeratePct": round((1.0 - THROUGHPUT_OUTPUT_DERATE) * 100.0, 6),
            "dutyCycleFraction": DUTY,
            "startupLossPct": round(STARTUP_LOSS * 100.0, 6),
            "defectBasePct": DEFECT_BASE_PCT,
            "defectReferenceSpeedMps": DEFECT_REFERENCE_SPEED_MPS,
            "defectSpeedSlopePctPerMps": DEFECT_SPEED_SLOPE_PCT_PER_MPS,
            "defectRateMultiplier": DEFECT_MULTIPLIER,
            "defectAdditiveGuardPercentagePoints": DEFECT_ADDITIVE_GUARD_PCT,
            "ambientTemperatureC": AMBIENT_TEMPERATURE_C,
            "processingIdlePowerKw": PROCESSING_IDLE_POWER_KW,
            "processingDynamicPowerKw": PROCESSING_DYNAMIC_POWER_KW,
            "temperaturePerKwC": TEMPERATURE_PER_KW_C,
            "temperatureRiseGuardPct": round((TEMPERATURE_RISE_GUARD - 1.0) * 100.0, 6),
        },
    }
