"""Settings loaded from environment (prefix WATTTWIN_AGENT_). Stdlib only."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _int(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


@dataclass(frozen=True)
class Settings:
    env: str = "development"  # development | test | production
    db_path: str = "agent_service.db"
    # --- LLM -------------------------------------------------------------
    llm_provider: str = "mock"  # mock | anthropic | openai_compat
    llm_model: str = ""
    llm_api_key: str = ""
    llm_base_url: str = ""  # openai_compat (Ollama: http://localhost:11434/v1)
    llm_timeout_s: int = 60
    # --- Agent budgets ---------------------------------------------------
    max_steps: int = 12
    max_tool_calls: int = 20
    max_total_tokens: int = 40_000
    run_timeout_s: int = 120
    tool_timeout_s: int = 10
    max_tool_output_bytes: int = 8_192
    # --- Platform --------------------------------------------------------
    platform_mode: str = "synthetic"  # synthetic | http
    platform_url: str = ""
    platform_token: str = ""
    # --- Security --------------------------------------------------------
    api_keys_json: str = ""  # [{"id","type","roles","key_sha256"}]
    mcp_token: str = ""
    rate_limit_per_min: int = 120
    max_body_bytes: int = 32_768
    cors_origins: tuple[str, ...] = field(default_factory=tuple)

    @property
    def allow_mock_llm(self) -> bool:
        return self.env != "production"

    @classmethod
    def from_env(cls) -> Settings:
        e = os.environ.get
        p = "WATTTWIN_AGENT_"
        return cls(
            env=e(p + "ENV", "development"),
            db_path=e(p + "DB_PATH", "agent_service.db"),
            llm_provider=e(p + "LLM_PROVIDER", "mock"),
            llm_model=e(p + "LLM_MODEL", ""),
            llm_api_key=e(p + "LLM_API_KEY", ""),
            llm_base_url=e(p + "LLM_BASE_URL", ""),
            llm_timeout_s=_int(p + "LLM_TIMEOUT_S", 60),
            max_steps=_int(p + "MAX_STEPS", 12),
            max_tool_calls=_int(p + "MAX_TOOL_CALLS", 20),
            max_total_tokens=_int(p + "MAX_TOTAL_TOKENS", 40_000),
            run_timeout_s=_int(p + "RUN_TIMEOUT_S", 120),
            tool_timeout_s=_int(p + "TOOL_TIMEOUT_S", 10),
            platform_mode=e(p + "PLATFORM_MODE", "synthetic"),
            platform_url=e(p + "PLATFORM_URL", ""),
            platform_token=e(p + "PLATFORM_TOKEN", ""),
            api_keys_json=e(p + "API_KEYS_JSON", ""),
            mcp_token=e(p + "MCP_TOKEN", ""),
            rate_limit_per_min=_int(p + "RATE_LIMIT_PER_MIN", 120),
            cors_origins=tuple(x for x in e(p + "CORS_ORIGINS", "").split(",") if x),
        )
