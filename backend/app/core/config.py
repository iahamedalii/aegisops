"""Application settings backed by strict Pydantic v2 validation."""

from functools import lru_cache
from typing import Literal
from urllib.parse import quote_plus

from pydantic import Field, SecretStr, computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed runtime configuration loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_name: str = Field(default="aegisops-backend")
    app_version: str = Field(default="0.1.0")
    app_env: Literal["development", "staging", "production", "test"] = Field(
        default="development"
    )
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        default="INFO"
    )
    cors_origins: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"
    )

    # PostgreSQL + pgvector
    postgres_host: str = Field(default="localhost")
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    postgres_db: str = Field(default="aegisops")
    postgres_user: str = Field(default="aegisops")
    postgres_password: SecretStr = Field(default=SecretStr(""))
    postgres_pool_min_size: int = Field(default=1, ge=1)
    postgres_pool_max_size: int = Field(default=10, ge=1)

    # Redis & Rate Limiting
    redis_host: str = Field(default="localhost")
    redis_port: int = Field(default=6379, ge=1, le=65535)
    redis_db: int = Field(default=0, ge=0)
    redis_password: SecretStr = Field(default=SecretStr(""))
    rate_limit_requests_per_minute: int = Field(default=60, ge=1, le=1000)

    # Local LLM (Ollama)
    llm_provider: Literal["ollama"] = Field(default="ollama")
    ollama_base_url: str = Field(default="http://localhost:11434")
    ollama_chat_model: str = Field(default="qwen3:8b")
    ollama_coding_model: str = Field(default="qwen3:8b")
    ollama_embed_model: str = Field(default="nomic-embed-text")
    ollama_timeout_seconds: float = Field(default=5.0, gt=0.1, le=60.0)
    ollama_inference_timeout_seconds: float = Field(default=120.0, gt=1.0, le=600.0)

    # MCP Servers
    rag_mcp_url: str = Field(default="http://localhost:8001/mcp")
    ops_mcp_url: str = Field(default="http://localhost:8002/mcp")

    # Multi-Agent Orchestrator
    orchestrator_max_steps: int = Field(default=8, ge=2, le=20)
    orchestrator_max_retries: int = Field(default=2, ge=0, le=5)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def cors_origin_list(self) -> list[str]:
        """Parse comma-separated CORS origins into a clean list."""
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def database_url(self) -> str:
        """Build a PostgreSQL connection string without logging secrets."""
        user = quote_plus(self.postgres_user)
        password = quote_plus(self.postgres_password.get_secret_value())
        auth = f"{user}:{password}" if password else user
        return f"postgresql://{auth}@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"

    @computed_field  # type: ignore[prop-decorator]
    @property
    def redis_url(self) -> str:
        """Build a Redis connection URL."""
        password = quote_plus(self.redis_password.get_secret_value())
        auth = f":{password}@" if password else ""
        return f"redis://{auth}{self.redis_host}:{self.redis_port}/{self.redis_db}"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
