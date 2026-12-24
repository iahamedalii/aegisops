"""Unit tests for Ollama grammar-constrained JSON mode in invoke_json_model."""

from pydantic import BaseModel

from app.orchestrator.llm import (
    build_ollama_chat_model,
    invoke_json_model,
    with_json_mode,
)


class _SampleDecision(BaseModel):
    action: str


class _FakeModel:
    async def ainvoke(self, messages):  # noqa: ANN001, ANN201
        return '{"action": "inspect_repo_file"}'


def test_with_json_mode_sets_ollama_format_without_mutating_base_model() -> None:
    base = build_ollama_chat_model(
        base_url="http://localhost:11434",
        model="qwen3:8b",
    )
    json_copy = with_json_mode(base)

    assert getattr(base, "format", None) is None
    assert getattr(json_copy, "format", None) == "json"


async def test_invoke_json_model_keeps_protocol_compatibility() -> None:
    result = await invoke_json_model(
        _FakeModel(),
        system_prompt="Return JSON.",
        user_prompt="Choose action.",
        schema=_SampleDecision,
    )
    assert result.action == "inspect_repo_file"
