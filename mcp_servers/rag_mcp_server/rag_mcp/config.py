"""Strict Pydantic v2 configuration for rag-mcp-server."""

from functools import lru_cache
from typing import Literal
from urllib.parse import quote_plus

from pydantic import Field, SecretStr, computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict


class RagSettings(BaseSettings):
    """Typed runtime settings for document ingestion, hybrid search, and MCP server."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Server
    service_name: str = Field(default="aegisops-rag-mcp")
    service_version: str = Field(default="0.2.0")
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        default="INFO"
    )
    rag_mcp_allowed_hosts: str = Field(
        default=(
            "localhost,localhost:*,127.0.0.1,127.0.0.1:*,"
            "rag-mcp-server,rag-mcp-server:*,host.docker.internal,host.docker.internal:*"
        )
    )

    # PostgreSQL + pgvector
    postgres_host: str = Field(default="localhost")
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    postgres_db: str = Field(default="aegisops")
    postgres_user: str = Field(default="aegisops")
    postgres_password: SecretStr = Field(default=SecretStr(""))
    postgres_pool_min_size: int = Field(default=1, ge=1)
    postgres_pool_max_size: int = Field(default=8, ge=1)

    # Ollama Embeddings
    ollama_base_url: str = Field(default="http://localhost:11434")
    ollama_embed_model: str = Field(default="nomic-embed-text")
    ollama_embed_timeout_seconds: float = Field(default=30.0, gt=1.0, le=120.0)

    # RAG & Hybrid Retrieval Tuning
    rag_docs_dir: str = Field(default="docs/runbooks")
    rag_embed_dim: int = Field(default=768, ge=64, le=4096)
    rag_chunk_size: int = Field(default=900, ge=200, le=4000)
    rag_chunk_overlap: int = Field(default=150, ge=0, le=1000)
    rag_rrf_k: int = Field(default=60, ge=1, le=200)
    rag_candidate_k: int = Field(default=20, ge=1, le=100)
    rag_default_top_k: int = Field(default=5, ge=1, le=20)
    rag_embed_batch_size: int = Field(default=16, ge=1, le=128)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def database_url(self) -> str:
        """Build a PostgreSQL connection string."""
        user = quote_plus(self.postgres_user)
        password = quote_plus(self.postgres_password.get_secret_value())
        auth = f"{user}:{password}" if password else user
        return f"postgresql://{auth}@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"

    @computed_field  # type: ignore[prop-decorator]
    @property
    def allowed_host_list(self) -> list[str]:
        """Return Host header allowlist entries for MCP Streamable HTTP transport."""
        return [h.strip() for h in self.rag_mcp_allowed_hosts.split(",") if h.strip()]


@lru_cache(maxsize=1)
def get_rag_settings() -> RagSettings:
    """Return a cached RagSettings instance."""
    return RagSettings()
