"""Strict Pydantic v2 configuration for ops-mcp-server."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict


class OpsSettings(BaseSettings):
    """Typed runtime settings for workspace file inspection, logs, and guarded writes."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    service_name: str = Field(default="aegisops-ops-mcp")
    service_version: str = Field(default="0.3.0")
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        default="INFO"
    )
    ops_workspace_dir: str = Field(default="workspace")
    ops_max_file_bytes: int = Field(default=262_144, ge=1024, le=2_097_152)
    ops_mcp_allowed_hosts: str = Field(
        default=(
            "localhost,localhost:*,127.0.0.1,127.0.0.1:*,"
            "ops-mcp-server,ops-mcp-server:*,host.docker.internal,host.docker.internal:*"
        )
    )

    @computed_field  # type: ignore[prop-decorator]
    @property
    def workspace_root(self) -> Path:
        """Return resolved workspace root Path."""
        return Path(self.ops_workspace_dir).resolve()

    @computed_field  # type: ignore[prop-decorator]
    @property
    def allowed_host_list(self) -> list[str]:
        """Return Host header allowlist entries for MCP Streamable HTTP transport."""
        return [h.strip() for h in self.ops_mcp_allowed_hosts.split(",") if h.strip()]


@lru_cache(maxsize=1)
def get_ops_settings() -> OpsSettings:
    """Return a cached OpsSettings instance."""
    return OpsSettings()
