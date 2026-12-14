"""Conservative, environment-overridable evaluation limits."""

from __future__ import annotations

import os

MODEL = "groq/openai/gpt-oss-120b"

PROVIDER_LIMITS = {
    "rpm": 10,
    "rpd": 100,
    "tpm": 8000,
    "tpd": 200000,
}


def _env_int(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))


def _env_float(name: str, default: float) -> float:
    return float(os.getenv(name, str(default)))


EVAL_RPM_LIMIT = min(_env_int("EVAL_RPM_LIMIT", PROVIDER_LIMITS["rpm"]), PROVIDER_LIMITS["rpm"])
EVAL_RPD_LIMIT = min(_env_int("EVAL_RPD_LIMIT", PROVIDER_LIMITS["rpd"]), PROVIDER_LIMITS["rpd"])
EVAL_TPM_LIMIT = min(_env_int("EVAL_TPM_LIMIT", 6000), PROVIDER_LIMITS["tpm"])
EVAL_TPD_LIMIT = min(_env_int("EVAL_TPD_LIMIT", 150000), PROVIDER_LIMITS["tpd"])
EVAL_MIN_REQUEST_INTERVAL = _env_float("EVAL_MIN_REQUEST_INTERVAL", 3.2)
EVAL_MAX_CONCURRENT_REQUESTS = min(_env_int("EVAL_MAX_CONCURRENT_REQUESTS", 1), 1)
EVAL_MAX_RETRIES = _env_int("EVAL_MAX_RETRIES", 1)
EVAL_SAFETY_MARGIN = _env_float("EVAL_SAFETY_MARGIN", 0.25)
EVAL_DEFAULT_MODE = os.getenv("EVAL_DEFAULT_MODE", "calibration")
EVAL_CALIBRATION_PROMPTS = _env_int("EVAL_CALIBRATION_PROMPTS", 3)
EVAL_WORKFLOW_INTERVAL = int(os.getenv("EVAL_WORKFLOW_INTERVAL", "80"))
EVAL_PROMPTS_PER_DAY = _env_int("EVAL_PROMPTS_PER_DAY", 20)


def warnings_for_config() -> list[str]:
    warnings: list[str] = []
    raw = {
        "EVAL_RPM_LIMIT": int(os.getenv("EVAL_RPM_LIMIT", EVAL_RPM_LIMIT)),
        "EVAL_RPD_LIMIT": int(os.getenv("EVAL_RPD_LIMIT", EVAL_RPD_LIMIT)),
        "EVAL_TPM_LIMIT": int(os.getenv("EVAL_TPM_LIMIT", EVAL_TPM_LIMIT)),
        "EVAL_TPD_LIMIT": int(os.getenv("EVAL_TPD_LIMIT", EVAL_TPD_LIMIT)),
    }
    ceilings = {
        "EVAL_RPM_LIMIT": PROVIDER_LIMITS["rpm"],
        "EVAL_RPD_LIMIT": PROVIDER_LIMITS["rpd"],
        "EVAL_TPM_LIMIT": PROVIDER_LIMITS["tpm"],
        "EVAL_TPD_LIMIT": PROVIDER_LIMITS["tpd"],
    }
    for name, value in raw.items():
        if value > ceilings[name]:
            warnings.append(f"{name}={value} exceeds provider ceiling {ceilings[name]}; capped for safety.")
    if not 0 <= EVAL_SAFETY_MARGIN <= 1:
        warnings.append("EVAL_SAFETY_MARGIN must be between 0 and 1; update the configuration.")
    return warnings
