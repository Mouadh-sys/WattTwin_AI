"""Typed application settings, loaded from environment / .env."""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration. Secrets must come from the environment, never defaults."""

    model_config = SettingsConfigDict(
        env_prefix="WATTTWIN_",
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    api_host: str = "0.0.0.0"  # noqa: S104 - container bind, documented in .env.example
    api_port: int = 8000

    database_url: str = "sqlite:///./watttwin.db"  # Postgres: set WATTTWIN_DATABASE_URL

    # Industrial I/O. Values are placeholders until the Phase 0 gate closes (ADR-0002).
    sim_modbus_host: str = "127.0.0.1"
    sim_modbus_port: int = Field(default=5020, ge=1, le=65535)
    modbus_unit_id: int = Field(default=1, ge=0, le=255)
    plant: Literal["fake", "oip", "plc_emulator"] = "fake"

    openplc_url: str = "https://127.0.0.1:8443"
    openplc_user: str = "openplc"
    openplc_password: str = "openplc"  # noqa: S105 - dev default, overridden by env

    # --- authentication (report 5.5). Humans: JWT. Agent service: static service token.
    # users = "username:password:role,..." (roles: admin, engineer, approver, auditor).
    # Dev defaults exist only in development/test; any other env must set everything explicitly.
    users: str = "engineer:engineer:engineer,approver:approver:approver,auditor:auditor:auditor,admin:admin:admin"
    jwt_secret: str = "dev-only-change-me-dev-only-change-me"  # noqa: S105
    jwt_ttl_minutes: int = Field(default=60, ge=1, le=1440)
    agent_service_token: str = "dev-agent-token"  # noqa: S105
    # Base64 Ed25519 private seed (32 bytes) of the independent validator. Empty = ephemeral key
    # (signatures do not survive a restart; fine for dev, set it in compose/production).
    validator_key_b64: str = ""
    # Where the dashboard finds the agent microservice (returned by /system/services).
    agent_service_url: str = "http://localhost:8100"
    # Bearer key of the backend inside the agent service (role "service": create/read runs only).
    agent_service_key: str = "dev-agent-bff-key"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings singleton."""
    return Settings()
