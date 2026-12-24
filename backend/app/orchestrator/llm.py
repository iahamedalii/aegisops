"""Local Ollama LLM factory and resilient JSON extraction helpers."""

import json
import re
from typing import Any, Protocol, TypeVar

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_ollama import ChatOllama
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)

THINK_TAG_RE = re.compile(r"<think>.*?</think>", flags=re.DOTALL | re.IGNORECASE)
FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", flags=re.DOTALL | re.IGNORECASE)


class AsyncChatModel(Protocol):
    """Minimal async chat model interface for testability and provider swapping."""

    async def ainvoke(self, messages: list[BaseMessage]) -> Any: ...


def build_ollama_chat_model(
    *,
    base_url: str,
    model: str,
    temperature: float = 0.0,
    timeout_seconds: float = 120.0,
) -> ChatOllama:
    """Create a local ChatOllama model tuned for deterministic tool/agent planning."""
    return ChatOllama(
        model=model,
        base_url=base_url,
        temperature=temperature,
        reasoning=False,
        client_kwargs={"timeout": timeout_seconds},
    )


def with_json_mode(model: AsyncChatModel) -> AsyncChatModel:
    """Enable Ollama grammar-constrained JSON output without mutating the base model."""
    if isinstance(model, ChatOllama):
        return model.model_copy(update={"format": "json"})
    return model


def strip_thinking_tags(text: str) -> str:
    """Remove any <think>...</think> reasoning wrapper emitted by reasoning models."""
    return THINK_TAG_RE.sub("", text).strip()


def extract_json_object(raw_text: str) -> dict[str, Any]:
    """Parse a JSON object cleanly even if wrapped in prose or Markdown code fences."""
    cleaned = strip_thinking_tags(raw_text)
    if not cleaned:
        raise ValueError("Empty LLM response when JSON object was expected.")

    fence_match = FENCE_RE.search(cleaned)
    candidate = fence_match.group(1).strip() if fence_match else cleaned

    try:
        parsed = json.loads(candidate)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    start = candidate.find("{")
    end = candidate.rfind("}")
    if start != -1 and end > start:
        parsed = json.loads(candidate[start : end + 1])
        if isinstance(parsed, dict):
            return parsed

    raise ValueError(f"Could not extract valid JSON object from model output: {cleaned[:240]!r}")


def coerce_message_text(response: Any) -> str:
    """Normalize LangChain AIMessage or string output into plain text."""
    if isinstance(response, str):
        return strip_thinking_tags(response)
    content = getattr(response, "content", "")
    if isinstance(content, str):
        return strip_thinking_tags(content)
    if isinstance(content, list):
        parts = [
            item.get("text", "") if isinstance(item, dict) else str(item)
            for item in content
        ]
        return strip_thinking_tags("\n".join(parts))
    return strip_thinking_tags(str(content))


async def invoke_json_model(
    model: AsyncChatModel,
    *,
    system_prompt: str,
    user_prompt: str,
    schema: type[T],
) -> T:
    """Invoke a chat model and validate its JSON response against a Pydantic v2 schema."""
    messages: list[BaseMessage] = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_prompt),
    ]
    json_model = with_json_mode(model)
    raw = await json_model.ainvoke(messages)
    text = coerce_message_text(raw)
    data = extract_json_object(text)
    return schema.model_validate(data)
