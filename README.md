# AegisOps — Multi-Agent Engineering & Incident Copilot

AegisOps is a containerized, local-first Multi-Agent Engineering & Incident Copilot built on a **Planner (Supervisor) + Specialized Workers** architecture using LangGraph, Model Context Protocol (MCP), Hybrid RAG, and a Docker-sandboxed Coding Assistant.

## Current Build Status
- **Phase 1 (Complete):** Monorepo scaffold, Docker Compose (`postgres` with `pgvector`, `redis`, `backend`), strict Pydantic v2 config, structured JSON logging, Ollama host bridge, health/readiness endpoints, and pytest suite.
- **Phase 2 (Next):** Internal Hybrid RAG engine & `rag-mcp-server`.

## Local LLM Configuration (Zero API Keys)
Runs natively on Windows via Ollama (tuned for 8 GB VRAM GPUs such as NVIDIA RTX 4060):
- **Chat / Planner / Coding:** `qwen3:8b`
- **Embeddings:** `nomic-embed-text`

## Phase 1 Quickstart (Windows PowerShell)
```powershell
Copy-Item .env.example .env
ollama pull qwen3:8b
ollama pull nomic-embed-text
docker compose up -d --build
```

Verify liveness and readiness:
```powershell
Invoke-RestMethod http://localhost:8000/health
Invoke-RestMethod http://localhost:8000/health/ready
Invoke-RestMethod http://localhost:8000/api/v1/meta
```

## Run Unit Tests
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt -r backend\requirements-dev.txt
pytest -v
```
