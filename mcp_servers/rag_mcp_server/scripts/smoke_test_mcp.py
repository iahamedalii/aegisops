"""Live MCP Python SDK v2 Client smoke test against running rag-mcp-server."""

import argparse
import asyncio
import json
import sys

from mcp import Client


async def run_smoke_test(url: str, query: str) -> None:
    """Connect over Streamable HTTP, discover tools, and run live RAG queries."""
    async with Client(url) as client:
        tools_res = await client.list_tools()
        tool_names = [tool.name for tool in tools_res.tools]
        print(f"Connected to {url} (protocol={client.protocol_version})")
        print(f"Discovered tools: {tool_names}")

        docs_res = await client.call_tool("list_indexed_documents", {})
        assert not docs_res.is_error, f"list_indexed_documents failed: {docs_res}"
        print("\nIndexed documents:")
        print(json.dumps(docs_res.structured_content, indent=2))

        search_res = await client.call_tool(
            "search_runbooks",
            {"query": query, "top_k": 3},
        )
        assert not search_res.is_error, f"search_runbooks failed: {search_res}"
        payload = search_res.structured_content or {}
        hits = payload.get("hits", [])
        print(f"\nTop {len(hits)} hybrid hits for query={query!r}:")
        for idx, hit in enumerate(hits, start=1):
            print(
                f"  {idx}. [{hit['filename']}] ({hit['section_header']}) "
                f"rrf={hit['rrf_score']} dense={hit['dense_score']} bm25={hit['bm25_score']}"
            )
            print(f"     chunk_id={hit['chunk_id']}")

        if hits:
            first_id = hits[0]["chunk_id"]
            chunk_res = await client.call_tool(
                "get_document_chunk",
                {"chunk_id": first_id, "include_neighbors": True},
            )
            assert not chunk_res.is_error, f"get_document_chunk failed: {chunk_res}"
            chunk_data = chunk_res.structured_content or {}
            print(
                f"\nFetched chunk detail: found={chunk_data.get('found')}, "
                f"neighbors={len(chunk_data.get('neighbors', []))}"
            )


def main() -> None:
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    parser = argparse.ArgumentParser(description="Live MCP v2 smoke test for rag-mcp-server.")
    parser.add_argument(
        "--url",
        default="http://localhost:8001/mcp",
        help="Streamable HTTP endpoint for rag-mcp-server.",
    )
    parser.add_argument(
        "--query",
        default="too many clients already idle in transaction postgres",
        help="Test query to run against search_runbooks.",
    )
    args = parser.parse_args()
    asyncio.run(run_smoke_test(args.url, args.query))


if __name__ == "__main__":
    main()
