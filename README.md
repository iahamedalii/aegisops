# AegisOps — Local-First Multi-Agent Engineering & Incident Copilot

AegisOps is a containerized multi-agent incident triage, codebase inspection, and sandboxed bug-fix workbench powered **100% by local Ollama models with zero external API keys**. It combines Hybrid RAG over engineering runbooks (`pgvector` + `pg_trgm` + RRF), two isolated **Model Context Protocol (MCP v2)** tool servers, an offline **Docker code-execution sandbox**, and **PostgreSQL-checkpointed Human-in-the-Loop (HITL) approvals** before any file is written to disk.

---

## Live Demo & Walkthrough

* **Unedited Demo Video (Local RTX 4060 · `qwen3:8b`):** [Watch the full walkthrough on Google Drive](https://drive.google.com/file/d/1axjnmL6VNAe-bzAXBERw2LCL_q8lq_sM/view?usp=sharing)
* **On-Demand AWS EC2 Deployment:** AegisOps is deployed and verified on an Ubuntu 24.04 LTS AWS EC2 `m7i-flex.large` instance running all 7 containers (including containerized CPU Ollama). To conserve AWS credits, the instance stays **stopped** between demos—**reach out if you'd like me to spin it up so you can test it live.**

---

## Interface & Workflow Showcase

### 1. Runbook + Log Triage (`pgvector` + `pg_trgm` RRF)
Cross-checks live service error logs against indexed postmortems and produces a cited incident report with hybrid retrieval scores.

![Runbook and Log Triage](docs/screenshots/runbook-log-triage.png)

### 2. Isolated Docker Sandbox (`pytest`, `--network none`)
Verifies generated Python fixes inside an ephemeral, non-root, offline container (`aegisops-sandbox:latest`) before proposing any change to disk.

<p align="center">
  <img src="docs/screenshots/docker-sandbox-proof.png" alt="Isolated Docker Sandbox Verification" width="460" />
</p>

### 3. Human-in-the-Loop Approval Gate (`apply_patch`)
Execution automatically pauses in PostgreSQL before any write tool runs so an engineer can inspect the target file and approve or reject the patch.

![HITL Approval Gate](docs/screenshots/hitl-approval-gate.png)

### 4. Post-Approval Report & Markdown Export
After approval, AegisOps applies the patch, summarizes the remediation with test proof, and enables one-click `.md` report download.

![Final Approved Report](docs/screenshots/final-approved-report.png)

---

## Architecture

```mermaid
flowchart LR
    UI["React + Tailwind UI<br/>(Nginx :5173 / :80)"] -- "HTTP / SSE (15s keepalive)" --> API["FastAPI + LangGraph<br/>Orchestrator (:8000)"]
    API --> PG[("PostgreSQL 17<br/>pgvector + pg_trgm<br/>+ Checkpoints")]
    API --> RD[("Redis 7<br/>Rate Limiter")]
    API --> OL["Ollama<br/>qwen3:8b / qwen3:1.7b<br/>+ nomic-embed-text"]
    API -- "MCP v2 (Streamable HTTP)" --> RAG["rag-mcp-server (:8001)<br/>3 Read-Only Tools"]
    API -- "MCP v2 (Streamable HTTP)" --> OPS["ops-mcp-server (:8002)<br/>7 Workspace Tools"]
    API -- "Docker Socket" --> SBX["aegisops-sandbox:latest<br/>--network none · non-root<br/>256m RAM · 0.5 CPU"]
    RAG --> PG
    RAG --> OL
```

### Core Engineering Highlights
* **Zero External API Keys:** All reasoning, JSON tool selection, and 768-dim embeddings run locally through Ollama (`format="json"` native grammar constraints for structured agent routing, normal Markdown generation for final reports).
* **Stateful Multi-Agent Graph (LangGraph + PostgreSQL):** Dedicated `planner`, `rag_agent` (with relevance grading + query rewrite), `ops_agent`, `coding_agent`, `hitl_gate`, and `synthesize` nodes persisted in PostgreSQL checkpoints.
* **10 MCP v2 Tools (Streamable HTTP):**
  * **`rag-mcp-server` (3 tools):** `search_runbooks`, `get_document_chunk`, `list_indexed_documents`
  * **`ops-mcp-server` (7 tools):** `list_workspace_files`, `read_logs`, `inspect_repo_file`, `search_code`, `list_incidents`, `apply_patch` *(HITL-gated)*, `create_incident_report` *(HITL-gated)*
* **Hardened Offline Execution Sandbox:** Runs generated fixes and `pytest` suites inside an ephemeral container (`aegisops-sandbox:latest`) with `--network none`, non-root `sandboxuser`, `256m` memory cap, `0.5` CPU cap, `64` PID cap, and pre-installed Python backend libraries (`pytest`, `pytest-asyncio`, `pydantic`, `fastapi`, `flask`, `httpx`, `sqlalchemy`, `psycopg[binary]`, `redis`, `fakeredis`).
* **Production SSE Reliability & Observability:** 15-second SSE keepalive heartbeats paired with a 600s Nginx proxy read timeout prevent dropped connections during slow CPU inference, while the Activity panel highlights errors, interrupted stages, and failed checklist items immediately.

---

## Quick Start (Run AegisOps Out of the Box)

### Option A: Local Setup (Docker Desktop + Host Ollama — Recommended)

**Prerequisites:** Docker Desktop (with Compose v2) and [Ollama](https://ollama.com/) installed locally.

1. **Clone the repository and pull the local models:**
   ```bash
   git clone https://github.com/iahamedalii/aegisops.git
   cd aegisops
   ollama pull qwen3:8b
   ollama pull nomic-embed-text
   ```

2. **Create `.env` and build the offline sandbox image:**
   ```bash
   cp .env.example .env
   docker build -t aegisops-sandbox:latest ./sandbox
   ```
   *(Edit `POSTGRES_PASSWORD` in `.env` if needed.)*

3. **Start the full stack and ingest the sample runbooks:**
   ```bash
   docker compose up -d --build
   docker exec aegisops-rag-mcp python scripts/ingest_runbooks.py
   ```

4. **Pre-warm the model in VRAM (optional, avoids first-turn cold start) and open the UI:**
   ```bash
   ollama run qwen3:8b "Reply with OK."
   ```
   Open **`http://localhost:5173`** in your browser. Wait for the top-right status bar to show `qwen3:8b / pgvector ready / 10 MCP tools`, then click any of the built-in demo scenarios (**Checkout 502 Triage**, **Fix Retry Storm Bug**, or **Postgres Pool Exhaustion**).

5. **Reset the built-in sample workspace after approving a patch:**
   ```bash
   git checkout -- workspace/
   ```

---

### Option B: AWS EC2 Deployment & Restart Cheat Sheet (Ubuntu 24.04 LTS)

Tested on **`m7i-flex.large`** (2 vCPU, 8 GiB RAM, 30 GB EBS) with Security Group inbound rules allowing **TCP 80** (`0.0.0.0/0`) and **TCP 22** (your current IPv4 `/32`).

#### First-Time Setup on a Fresh EC2 Instance
```bash
sudo apt-get update && sudo apt-get install -y docker.io docker-compose-v2 git
sudo usermod -aG docker $USER && newgrp docker

git clone https://github.com/iahamedalii/aegisops.git
cd aegisops
chmod +x infra/scripts/deploy_ec2.sh
./infra/scripts/deploy_ec2.sh
```
The deploy script generates a strong `POSTGRES_PASSWORD` in `.env` from `.env.prod.example`, builds `aegisops-sandbox:latest`, launches all 7 containers (including containerized Ollama), pulls `qwen3:1.7b` and `nomic-embed-text`, and ingests the sample runbooks. Access the app at `http://<EC2_PUBLIC_IPV4>`.

#### Restarting & Updating a Stopped EC2 Instance Later
1. Start the instance in **AWS Console → EC2 → Instances** and copy its new **Public IPv4 address**.
2. If your local IPv4 changed, update the Security Group **SSH (port 22)** inbound rule to `<YOUR_IPV4>/32` *(grab it on Windows PowerShell with `(Invoke-RestMethod https://api.ipify.org)`)*.
3. SSH in, pull the latest commits, and rebuild changed services (keeps Postgres data and pulled Ollama models intact):
   ```bash
   ssh -i "path/to/aegisops.pem" ubuntu@<EC2_PUBLIC_IPV4>
   cd ~/aegisops
   git pull
   docker compose -f docker-compose.prod.yml up -d --build
   docker compose -f docker-compose.prod.yml ps
   ```
4. Reset the sample demo bug anytime with `git checkout -- workspace/`.
5. When finished, **Stop** (do not Terminate) the instance in the EC2 console to pause compute charges while preserving your volumes and models.

---

## Connect Another Project (External Repository)

Out of the box, AegisOps inspects its own built-in sample app (`aegisops/workspace/`). You can also point AegisOps at **any other local project on your machine** (a separate repository—not the `aegisops` folder itself) without changing any code.

### Step 1: Connect Your External Codebase (Required)
Open `aegisops/.env` and set `OPS_WORKSPACE_HOST_DIR` to the root directory of the **other project** you want AegisOps to inspect (use forward slashes `/` on Windows):

```dotenv
# Linux / macOS — path to your OTHER project (not aegisops)
OPS_WORKSPACE_HOST_DIR=/path/to/another-project

# Windows (Docker Desktop) — path to your OTHER project (not aegisops)
# OPS_WORKSPACE_HOST_DIR=C:/path/to/another-project
```

Recreate `ops-mcp-server` to mount the new directory:
```bash
docker compose up -d ops-mcp-server
```

Open **`http://localhost:5173`**, click **New Session**, and start asking questions about that codebase, searching symbols, reading logs, or requesting targeted single-file bug fixes.

### Step 2: Connect Markdown Docs / Runbooks (Optional)
**Skip this step if your other project does not have a Markdown docs/runbooks folder.** AegisOps works fine for code search, file inspection, sandbox testing, and patching without it (`rag-mcp-server` safely keeps its default mount).

If your other project *does* have a folder containing `.md` files (such as `docs/`, `runbooks/`, or architecture notes) that you want searchable via Hybrid RAG, add `RAG_DOCS_HOST_DIR` in `aegisops/.env`:

```dotenv
# Optional: only set this if your other project has a folder of .md docs/runbooks
RAG_DOCS_HOST_DIR=/path/to/another-project/your-md-docs-folder
```

Then recreate `rag-mcp-server` and index those Markdown files into `pgvector`:
```bash
docker compose up -d rag-mcp-server
docker exec aegisops-rag-mcp python scripts/ingest_runbooks.py
```

### Switching Back to the Built-In Demo Workspace
Remove or comment out `OPS_WORKSPACE_HOST_DIR` (and `RAG_DOCS_HOST_DIR` if you set it) in `aegisops/.env`, then run:
```bash
docker compose up -d ops-mcp-server rag-mcp-server
```

### What Works Best (Scope & Boundaries)
* **Well-supported:**
  * Repo-wide code search (`search_code`), file inspection (`inspect_repo_file`), directory exploration, and log triage (`read_logs`).
  * Grounded Q&A with exact citations across Markdown runbooks or docs (when Step 2 is configured).
  * **Single-file / targeted Python bug fixes** verified with `pytest` inside the offline Docker sandbox (`aegisops-sandbox:latest`) and applied only after your explicit **Approve & Apply** review.
* **Intentionally out of scope:**
  * Multi-file architectural refactors or fixes requiring external internet access or custom non-Python build toolchains inside the sandbox (the sandbox runs with `--network none` by design).

---

## Measured Performance & Hardware Trade-Offs

| Environment | Chat / Coding Model | Typical Full Triage + Sandbox + Approval Time | Notes |
| :--- | :--- | :--- | :--- |
| **Local GPU (RTX 4060, 8 GB VRAM)** | `qwen3:8b` | **~1 – 2 min** | Best experience once warmed in VRAM; fast multi-step planning and sandbox iteration. |
| **AWS EC2 `m7i-flex.large` (2 vCPU, 8 GiB RAM)** | `qwen3:1.7b` (CPU) | **~5 – 14 min** (~4.6 tok/s) | Zero-API-key cloud proof-of-concept; 15s SSE keepalive heartbeats + 600s Nginx timeout keep long CPU streams stable. |

---

## Running Tests & Quality Checks

```bash
# Backend, MCP servers, and sandbox unit tests
pytest -v

# Linting across Python services
ruff check backend mcp_servers sandbox

# Standalone Docker sandbox isolation & library smoke test
python sandbox/scripts/smoke_test_sandbox.py
```

---

## Project Layout

```text
aegisops/
├── backend/                 # FastAPI app, LangGraph orchestrator, SSE streaming, Redis rate limiter
├── frontend/                # React + Vite + Tailwind vintage UI & Nginx reverse proxy config
├── mcp_servers/
│   ├── rag_mcp_server/      # Hybrid RAG MCP v2 server (pgvector + pg_trgm + RRF)
│   └── ops_mcp_server/      # Workspace inspection, code search, log reader & HITL patch tools
├── sandbox/                 # Hardened offline Docker sandbox image & runner
├── docs/
│   ├── runbooks/            # Built-in sample runbooks & postmortems
│   └── screenshots/         # UI & workflow screenshots
├── workspace/               # Built-in sample buggy service & logs for out-of-the-box demos
├── infra/
│   ├── postgres/            # pgvector + pg_trgm schema initialization
│   └── scripts/             # deploy_ec2.sh automated EC2 bootstrap script
├── docker-compose.yml       # Local stack (uses host Ollama)
└── docker-compose.prod.yml  # EC2 production stack (containerized Ollama + Nginx on port 80)
```
