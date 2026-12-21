"""MCP tool discovery and invocation layer built on langchain[mcp] MCPAdapter."""

import json
import warnings
from dataclasses import dataclass
from typing import Any, Protocol

from langchain_core.tools import BaseTool

from app.core.logging import get_logger

logger = get_logger(__name__)

# Explicit safety net: these ops write tools ALWAYS trigger HITL interrupts.
DESTRUCTIVE_TOOL_FALLBACK = {"apply_patch", "create_incident_report"}


@dataclass(frozen=True)
class ToolDescriptor:
    """Lightweight metadata describing an available MCP tool."""

    name: str
    server: str
    description: str
    destructive: bool
    parameters: tuple[str, ...] = ()


class MCPToolClient(Protocol):
    """Protocol abstracting MCP tool discovery and invocation for offline testing."""

    async def start(self) -> None: ...

    async def close(self) -> None: ...

    def list_descriptors(self, server: str | None = None) -> list[ToolDescriptor]: ...

    def is_destructive(self, tool_name: str) -> bool: ...

    async def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]: ...


def detect_destructive_tool(tool: BaseTool) -> bool:
    """Read destructiveHint from langchain.mcp tool metadata with a hard safety fallback."""
    if tool.name in DESTRUCTIVE_TOOL_FALLBACK:
        return True

    metadata = getattr(tool, "metadata", None) or {}
    mcp_meta = metadata.get("mcp", {}) if isinstance(metadata, dict) else {}
    tool_meta = mcp_meta.get("tool", {}) if isinstance(mcp_meta, dict) else {}
    annotations = tool_meta.get("annotations", {}) if isinstance(tool_meta, dict) else {}

    if isinstance(annotations, dict):
        if annotations.get("destructiveHint") is True:
            return True
        if annotations.get("destructive_hint") is True:
            return True
    elif annotations is not None:
        if getattr(annotations, "destructiveHint", False) is True:
            return True
        if getattr(annotations, "destructive_hint", False) is True:
            return True
    return False


def extract_tool_parameters(tool: BaseTool) -> tuple[str, ...]:
    """Extract parameter names from a LangChain BaseTool schema for cleaner 8B prompts."""
    try:
        args = tool.args
        if isinstance(args, dict):
            return tuple(sorted(str(k) for k in args.keys()))
    except Exception:
        pass
    return ()


def parse_tool_result(raw_result: Any) -> dict[str, Any]:
    """Normalize LangChain MCPAdapter tool return values into a JSON dict."""
    if isinstance(raw_result, dict):
        return raw_result

    artifact = getattr(raw_result, "artifact", None)
    if isinstance(artifact, dict):
        structured = artifact.get("structured_content") or artifact.get("structuredContent")
        if isinstance(structured, dict):
            return structured

    content = getattr(raw_result, "content", raw_result)
    if isinstance(content, tuple) and len(content) == 2:
        content, maybe_artifact = content
        if isinstance(maybe_artifact, dict):
            structured = maybe_artifact.get("structured_content") or maybe_artifact.get(
                "structuredContent"
            )
            if isinstance(structured, dict):
                return structured

    if isinstance(content, list):
        texts: list[str] = []
        for block in content:
            if isinstance(block, dict) and "text" in block:
                texts.append(str(block["text"]))
            else:
                texts.append(str(block))
        joined = "\n".join(texts).strip()
        try:
            parsed = json.loads(joined)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            return {"text": joined}

    if isinstance(content, str):
        try:
            parsed = json.loads(content)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            return {"text": content}

    return {"result": str(raw_result)}


class LangChainMCPToolkit:
    """Connects rag-mcp-server and ops-mcp-server via langchain.mcp.MCPAdapter."""

    def __init__(self, *, rag_mcp_url: str, ops_mcp_url: str) -> None:
        self._urls = {
            "rag": rag_mcp_url,
            "ops": ops_mcp_url,
        }
        self._adapters: dict[str, Any] = {}
        self._tools: dict[str, BaseTool] = {}
        self._descriptors: dict[str, ToolDescriptor] = {}
        self._started = False

    async def start(self) -> None:
        """Open MCPAdapter sessions and discover tools from both MCP servers."""
        if self._started:
            return

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            from langchain.mcp import MCPAdapter

        for server_name, url in self._urls.items():
            adapter = MCPAdapter(url)
            try:
                await adapter.__aenter__()
                discovered = await adapter.list_tools()
                self._adapters[server_name] = adapter
                for tool in discovered:
                    destructive = detect_destructive_tool(tool)
                    self._tools[tool.name] = tool
                    self._descriptors[tool.name] = ToolDescriptor(
                        name=tool.name,
                        server=server_name,
                        description=tool.description or "",
                        destructive=destructive,
                        parameters=extract_tool_parameters(tool),
                    )
                logger.info(
                    "mcp_adapter_connected",
                    server=server_name,
                    url=url,
                    tools=[t.name for t in discovered],
                )
            except Exception as exc:
                logger.warning(
                    "mcp_adapter_connect_failed",
                    server=server_name,
                    url=url,
                    error=str(exc),
                )
        self._started = True

    async def close(self) -> None:
        """Close all open MCPAdapter sessions cleanly."""
        for server_name, adapter in list(self._adapters.items()):
            try:
                await adapter.__aexit__(None, None, None)
            except Exception as exc:
                logger.warning("mcp_adapter_close_error", server=server_name, error=str(exc))
        self._adapters.clear()
        self._tools.clear()
        self._descriptors.clear()
        self._started = False

    def list_descriptors(self, server: str | None = None) -> list[ToolDescriptor]:
        """Return discovered MCP tool descriptors, optionally filtered by server."""
        items = list(self._descriptors.values())
        if server:
            return [d for d in items if d.server == server]
        return items

    def is_destructive(self, tool_name: str) -> bool:
        """Return True if the tool carries destructiveHint=True or is in the safety set."""
        if tool_name in DESTRUCTIVE_TOOL_FALLBACK:
            return True
        desc = self._descriptors.get(tool_name)
        return bool(desc.destructive) if desc else False

    async def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Invoke an MCP tool lazily re-connecting if needed."""
        if not self._started or tool_name not in self._tools:
            await self.start()

        tool = self._tools.get(tool_name)
        if tool is None:
            raise KeyError(
                f"MCP tool '{tool_name}' is not available. "
                f"Loaded tools: {sorted(self._tools.keys())}"
            )

        raw = await tool.ainvoke(arguments)
        return parse_tool_result(raw)
