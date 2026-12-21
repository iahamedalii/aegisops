# AegisOps — Production Multi-Agent Engineering & Incident Copilot

[![AegisOps CI](https://github.com/iahamedalii/aegisops/actions/workflows/ci.yml/badge.svg)](https://github.com/iahamedalii/aegisops/actions/workflows/ci.yml)

**AegisOps** is a containerized, multi-agent SRE & software engineering copilot built with **LangGraph**, **MCP Python SDK v2 (Streamable HTTP)**, **Hybrid RAG (`pgvector` + BM25 + RRF)**, an **isolated Docker code-execution sandbox**, and **Human-in-the-Loop (HITL) approval gates**—running **100% locally on Ollama with zero external API keys**.

> **Demo Video:** _Add your recorded walkthrough link here after deploying on AWS EC2._

---

## Key Engineering Highlights

- **Supervisor + Specialized Multi-Agent Orchestrator (LangGraph + PostgreSQL Checkpointer):** Coordinates `rag_agent`, `ops_agent`, `coding_agent`, deterministic `hitl_gate`, and `synthesize` nodes with durable PostgreSQL checkpoints (`AsyncPostgresSaver`) and strict `max_steps` loop prevention.
- **Two Dedicated MCP v2 Servers over Streamable HTTP:**
  - `rag-mcp-server` (port `8001`): Hybrid dense (`pgvector` HNSW + `nomic-embed-text`) + lexical (`BM25Okapi`) search fused with Reciprocal Rank Fusion ($k=60$) and section-level citations.
  - `ops-mcp-server` (port `8002`): Path-confined workspace inspection (`read_logs`, `inspect_repo_file`, `list_incidents`) plus HITL-guarded write tools (`apply_patch`, `create_incident_report`) tagged with `destructiveHint=True`.
- **Hardened Ephemeral Docker Code Sandbox (`aegisops-sandbox:latest`):** Executes AI-generated Python fixes and `pytest` suites as a non-root user with zero network access, read-only root filesystem, `cap_drop=ALL`, 256 MB RAM / 0.5 vCPU / 64 PID limits, and strict timeout container kill & cleanup.
- **Real-Time SSE Command Center UI (React + TypeScript + Tailwind + Nginx):** Live node-by-node agent execution trace, expandable RAG citation viewer (RRF / dense / BM25 scores), Docker sandbox log/diff drawer, and inline HITL Approve/Reject diff cards.
- **Zero-API-Key Cloud Deployment:** Includes `docker-compose.prod.yml` and `infra/scripts/deploy_ec2.sh` to run the entire 7-container stack (including containerized CPU Ollama) on an AWS EC2 `m7i-flex.large` (8 GiB RAM) instance with only port 80 exposed.

---

## Architecture

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full system topology, graph execution flow, and security boundaries.

| Service | Tech Stack | Role |
| :--- | :--- | :--- |
| `frontend` | React 18, TypeScript, Tailwind, Nginx | Streaming Command Center UI + SSE reverse proxy |
| `backend` | FastAPI, LangGraph, `langchain[mcp]`, Redis | Multi-agent orchestrator, SSE API, HITL resume, rate limiter |
| `rag-mcp-server` | MCP Python SDK v2, `pgvector`, `rank-bm25` | Hybrid RAG search & chunk citation tools |
| `ops-mcp-server` | MCP Python SDK v2 | Workspace logs, source inspection, HITL-guarded patching |
| `aegisops-sandbox` | Hardened Python 3.11-slim container | Ephemeral, network-disabled code & `pytest` verification |
| `postgres` | `pgvector/pgvector:pg17` | Vector embeddings, FTS index, LangGraph checkpoints |
| `redis` | `redis:7-alpine` | Per-IP rate limiting & fast state caching |
| `ollama` | Local host (dev) / Container (EC2 prod) | `qwen3:8b` (dev) or `qwen3:1.7b` (CPU EC2) + `nomic-embed-text` |

---

## Quick Start (Local Development — Windows / macOS / Linux)

### Prerequisites
- Docker Desktop (running)
- [Ollama](https://ollama.com) installed locally with models pulled:
  ```bash
  ollama pull qwen3:8b
  ollama pull nomic-embed-text
  ```

### 1. Configure & Launch
```bash
git clone https://github.com/iahamedalii/aegisops.git
cd aegisops
cp .env.example .env

# Build the hardened code-execution sandbox image
docker build -t aegisops-sandbox:latest ./sandbox

# Start the 6-container local stack
docker compose up -d --build

# Ingest the 4 engineering runbooks & postmortems into pgvector
docker exec aegisops-rag-mcp python -m rag_mcp.ingest --docs-dir /docs/runbooks
```

### 2. Open the UI & Verify Health
- **Web Copilot UI:** `http://localhost:5173`
- **Backend Readiness Probe:** `http://localhost:8000/health/ready`
- **API Docs (Swagger):** `http://localhost:8000/docs`

---

## AWS EC2 Production Deployment (100% Ollama on CPU, Zero API Keys)

Tested for **Ubuntu 24.04 LTS** on an AWS Free Plan eligible **`m7i-flex.large`** (2 vCPUs, 8 GiB RAM, 30 GB gp3 EBS).

1. **Security Group Inbound Rules:** Allow TCP `22` (your IP only) and TCP `80` (`0.0.0.0/0`). Keep all internal service ports closed.
2. **Install Docker & Deploy:**
   ```bash
   sudo apt-get update && sudo apt-get install -y docker.io docker-compose-v2 git
   sudo usermod -aG docker $USER && newgrp docker

   git clone https://github.com/iahamedalii/aegisops.git
   cd aegisops
   chmod +x infra/scripts/deploy_ec2.sh
   ./infra/scripts/deploy_ec2.sh
   ```
3. Visit **`http://<YOUR-EC2-PUBLIC-IP>`** in your browser.
4. Stop the EC2 instance from the AWS Console when you finish testing/recording to preserve your credits.

---

## Running Tests & Linting Locally

```bash
pytest -v
ruff check backend mcp_servers sandbox
cd frontend && npm run typecheck && npm run build
```

---

## Project Structure

```text
aegisops/
├── backend/                   # FastAPI app, LangGraph orchestrator, SSE API, rate limiter
├── frontend/                  # React + TypeScript + Tailwind UI + Nginx SSE proxy
├── mcp_servers/
│   ├── rag_mcp_server/        # MCP v2 Hybrid RAG server (pgvector + BM25 + RRF)
│   └── ops_mcp_server/        # MCP v2 Ops server (read-only + HITL destructiveHint tools)
├── sandbox/                   # Hardened ephemeral Docker executor & safety smoke tests
├── docs/
│   ├── ARCHITECTURE.md        # System diagram, agent flow, and security model
│   └── runbooks/              # Sample runbooks & postmortems ingested into pgvector
├── workspace/                 # Managed engineering target workspace (logs, code, incidents)
├── infra/
│   ├── postgres/              # Extensions & RAG pgvector/FTS schema
│   └── scripts/deploy_ec2.sh  # One-command AWS EC2 production deployment script
├── .github/workflows/ci.yml   # Ruff, Pytest, TypeScript/Vite build, Compose validation
├── docker-compose.yml         # Local development stack (host Ollama GPU)
└── docker-compose.prod.yml    # AWS EC2 production stack (containerized CPU Ollama)
```
