# AegisOps System Architecture

## 1. High-Level Topology

```text
                    +---------------------------------------------------+
                    |         React + TypeScript Copilot UI             |
                    |  (Nginx Port 80/5173 | SSE Stream | HITL Diff UI) |
                    +-------------------------+-------------------------+
                                              | HTTP / SSE (/api/v1/*)
                                              v
                    +---------------------------------------------------+
                    |          FastAPI Backend & Orchestrator           |
                    |  LangGraph StateGraph + Redis Rate Limiter (8000) |
                    +----+--------------------+--------------------+----+
                         |                    |                    |
          MCP v2 (HTTP)  |     MCP v2 (HTTP)  |    Docker Socket   |  Local Inference
                         v                    v                    v
            +--------------------+  +--------------------+  +------------------+
            |  rag-mcp-server    |  |  ops-mcp-server    |  | Docker Sandbox   |
            |  (Port 8001)       |  |  (Port 8002)       |  | (Ephemeral)      |
            |  - search_runbooks |  |  Read-only:        |  | - network=none   |
            |  - get_chunk       |  |    read_logs       |  | - read_only=true |
            |  - list_docs       |  |    inspect_file    |  | - 256MB / 0.5CPU |
            +---------+----------+  |    list_incidents  |  | - cap_drop=ALL   |
                      |             |  HITL Guarded:     |  | - strict timeout |
                      v             |    apply_patch     |  +------------------+
            +--------------------+  |    create_incident |
            | PostgreSQL 17      |  +---------+----------+
            | + pgvector (HNSW)  |            |
            | + LangGraph State  |            v
            +--------------------+  +--------------------+
                                    | Target workspace/  |
                                    | (logs, code, incs) |
                                    +--------------------+
```

## 2. Multi-Agent LangGraph Execution Flow

1. **Planner / Supervisor (`planner_node`)**: Reads the user prompt and compact state summary, decomposes work, selects the next worker (`rag_agent`, `ops_agent`, `coding_agent`, or `synthesize`), and enforces a strict `ORCHESTRATOR_MAX_STEPS` loop-prevention guardrail.
2. **Internal RAG Worker (`rag_agent_node`)**: Queries `rag-mcp-server` over MCP Python SDK v2 Streamable HTTP. Runs dense cosine search (`pgvector` HNSW, `nomic-embed-text` 768-dim) + lexical `BM25Okapi` fused via Reciprocal Rank Fusion ($k=60$). Grades relevance and rewrites the query at most once if initial hits are weak.
3. **Ops / Tool Worker (`ops_agent_node`) & Deterministic HITL Gate (`hitl_gate_node`)**:
   - Read-only MCP tools (`read_logs`, `inspect_repo_file`, `list_workspace_files`, `list_incidents`) execute immediately within a path-traversal-confined workspace.
   - Destructive MCP tools (`apply_patch`, `create_incident_report`, tagged with `destructiveHint=True`) route into `hitl_gate_node`, which invokes LangGraph `interrupt()`. The full graph state checkpoints to PostgreSQL (`AsyncPostgresSaver`) and streams an `interrupted` SSE event to the UI with a unified diff preview.
   - Because `hitl_gate_node` is deterministic (zero LLM calls), resuming via `Command(resume={"approved": true|false})` executes or skips the exact reviewed tool call with zero prompt drift.
4. **Sandboxed Coding Assistant (`coding_agent_node`)**: Reads the full inspected file, generates a minimal fix and `pytest` suite, runs them inside an ephemeral hardened `aegisops-sandbox:latest` container, and self-corrects up to `ORCHESTRATOR_MAX_RETRIES` times before returning verified diffs and test logs.
5. **Synthesizer (`synthesize_node`)**: Produces the final grounded engineering report citing exact runbook filenames, section headers, sandbox test outcomes, and HITL approval results.

## 3. Production Security Boundaries

- **Network Isolation (Production Compose):** Only Nginx port `80` is exposed publicly on AWS EC2. PostgreSQL, Redis, Ollama, FastAPI, and both MCP servers stay strictly on the private Docker bridge network.
- **Sandbox Containment:** Ephemeral containers run as non-root `sandboxuser` with `--network=none`, `--read-only`, `cap_drop=["ALL"]`, `no-new-privileges`, `256m` memory cap, `0.5` vCPU cap, `64` PID limit, and hard container kill + removal on timeout.
- **Path Confinement:** `ops-mcp-server` resolves and validates every path against `workspace_root`, rejecting `..` traversal and absolute paths.
- **Rate Limiting:** Redis-backed fixed-window per-IP rate limiting guards orchestrator endpoints against runaway bursts.
