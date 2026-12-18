"""Live MCP Python SDK v2 Client smoke test against running ops-mcp-server."""

import argparse
import asyncio
import json
import sys

from mcp import Client


async def run_smoke_test(url: str) -> None:
    """Verify tool discovery, destructiveHint metadata, and read-only ops tools."""
    async with Client(url) as client:
        tools_res = await client.list_tools()
        print(f"Connected to {url} (protocol={client.protocol_version})")
        print("Discovered ops tools:")
        for tool in tools_res.tools:
            ann = tool.annotations
            destructive = ann.destructive_hint if ann else None
            read_only = ann.read_only_hint if ann else None
            print(f"  - {tool.name} (read_only={read_only}, destructive={destructive})")

        incidents_res = await client.call_tool("list_incidents", {"status": "open"})
        assert not incidents_res.is_error, f"list_incidents failed: {incidents_res}"
        print("\nOpen incidents:")
        print(json.dumps(incidents_res.structured_content, indent=2))

        logs_res = await client.call_tool(
            "read_logs",
            {"service": "checkout-api", "level": "ERROR", "tail": 10},
        )
        assert not logs_res.is_error, f"read_logs failed: {logs_res}"
        print("\nCheckout API ERROR logs:")
        print(json.dumps(logs_res.structured_content, indent=2))

        file_res = await client.call_tool(
            "inspect_repo_file",
            {"relative_path": "services/checkout_api/payment_client.py"},
        )
        assert not file_res.is_error, f"inspect_repo_file failed: {file_res}"
        file_payload = file_res.structured_content or {}
        print(
            f"\nInspected {file_payload.get('relative_path')} "
            f"({file_payload.get('total_lines')} lines):"
        )
        print(file_payload.get("numbered_content", ""))


def main() -> None:
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    parser = argparse.ArgumentParser(description="Live MCP v2 smoke test for ops-mcp-server.")
    parser.add_argument(
        "--url",
        default="http://localhost:8002/mcp",
        help="Streamable HTTP endpoint for ops-mcp-server.",
    )
    args = parser.parse_args()
    asyncio.run(run_smoke_test(args.url))


if __name__ == "__main__":
    main()
