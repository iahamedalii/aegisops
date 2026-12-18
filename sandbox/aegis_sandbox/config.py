"""Strict Pydantic v2 configuration for the isolated Docker code-execution sandbox."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class SandboxSettings(BaseSettings):
    """Resource caps and safety limits enforced on every ephemeral sandbox container."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    sandbox_image: str = Field(default="aegisops-sandbox:latest")
    sandbox_default_timeout_seconds: int = Field(default=10, ge=1, le=30)
    sandbox_max_timeout_seconds: int = Field(default=30, ge=1, le=60)
    sandbox_memory_limit: str = Field(default="256m")
    sandbox_nano_cpus: int = Field(default=500_000_000, ge=100_000_000)
    sandbox_pids_limit: int = Field(default=64, ge=16, le=256)
    sandbox_max_output_chars: int = Field(default=16_000, ge=512, le=100_000)
    sandbox_max_payload_bytes: int = Field(default=90_000, ge=1024, le=120_000)


@lru_cache(maxsize=1)
def get_sandbox_settings() -> SandboxSettings:
    """Return a cached SandboxSettings instance."""
    return SandboxSettings()
