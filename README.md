# AegisOps — Local-First Multi-Agent Engineering & Incident Copilot

AegisOps is a containerized multi-agent incident triage, codebase inspection, and sandboxed bug-fix workbench powered **100% by local Ollama models with zero external API keys**. It combines Hybrid RAG over engineering runbooks (`pgvector` + `pg_trgm` + RRF), two isolated **Model Context Protocol (MCP v2)** tool servers, an offline **Docker code-execution sandbox**, and **PostgreSQL-checkpointed Human-in-the-Loop (HITL) approvals** before any file is written to disk.

---

## Live Demo & Walkthrough

* **Unedited Demo Video (Local RTX 4060 · `qwen3:8b`):** [Watch the full walkthrough on Google Drive](https://drive.google.com/file/d/1axjnmL6VNAe-bzAXBERw2LCL_q8lq_sM/view?usp=sharing)
* **On-Demand AWS EC2 Deployment:** AegisOps is deployed and verified end-to-end on an Ubuntu 24.04 LTS AWS EC2 `m7i-flex.large` instance running all 7 containers (including containerized CPU Ollama). To avoid idle compute and EBS storage costs, the EC2 instance is **terminated** between demos—**reach out if you'd like me to spin up a fresh instance so you can test it live.**

---

## Interface & Workflow Showcase

<table>
  <tr>
    <th align="center">1. Runbook + Log Triage (<code>pgvector</code> + <code>pg_trgm</code> RRF)</th>
    <th align="center">2. Human-in-the-Loop Approval Gate (<code>apply_patch</code>)</th>
  </tr>
  <tr>
    <td align="center">
      <img src="docs/screenshots/runbook-log-triage.png" alt="Runbook and Log Triage" width="360" />
    </td>
    <td align="center">
      <img src="docs/screenshots/hitl-approval-gate.png" alt="HITL Approval Gate" width="360" />
    </td>
  </tr>
</table>

*Click either screenshot to inspect full-size. The isolated Docker sandbox (`pytest`, `--network none`) run and post-approval Markdown report export are shown end-to-end in the demo video above.*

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

### Option B: Deploying on a Fresh AWS EC2 Instance (and Teardown)

Complete end-to-end runbook for spinning AegisOps up from scratch on a brand-new EC2 instance (reusing your existing Key Pair and Security Group), restarting a stopped instance if you choose to pause instead of terminate, and tearing everything down with zero idle AWS charges.

#### 1. Launch a Fresh Ubuntu EC2 Instance (AWS Console)
Go to **AWS Console → EC2 → Instances → Launch instances** and configure these exact settings:

* **Name:** `aegisops-prod`
* **AMI:** **Ubuntu Server 24.04 LTS (HVM), SSD Volume Type** (`64-bit (x86)`)
* **Instance type:** **`m7i-flex.large`** *(2 vCPU, 8 GiB RAM — required so containerized Ollama plus the other 6 containers run comfortably without OOM)*
* **Key pair (login):** Select your **existing `.pem` key pair** (for example, `aegisops.pem` — no need to create a new key)
* **Network settings** *(click **Edit**)*:
  * **Auto-assign public IP:** **Enable**
  * **Firewall (security groups):** **Select existing security group** → choose your existing AegisOps Security Group
  * Confirm the Security Group has these **2 Inbound Rules** (**EC2 → Network & Security → Security Groups → Inbound rules**):
    | Type | Protocol | Port | Source | Purpose |
    | :--- | :--- | :--- | :--- | :--- |
    | **HTTP** | TCP | `80` | `0.0.0.0/0` | Serves the React UI and `/api/` reverse proxy via Nginx |
    | **SSH** | TCP | `22` | `<YOUR_CURRENT_IPV4>/32` | SSH admin access (update this rule if your home/Wi-Fi IP rotated) |
  * *Quick check for your current public IPv4:*
    * **Windows PowerShell:** `(Invoke-RestMethod https://api.ipify.org)`
    * **macOS / Linux:** `curl -s https://api.ipify.org`
* **Configure storage:**
  * Change root EBS volume size from the default `8 GiB` to **`30 GiB`** (`gp3`) *(needed for Docker images + Ollama model weights)*
  * Expand **Advanced** and verify **Delete on termination** is set to **`Yes`**
* Click **Launch instance**, wait until **Instance state** shows **`Running`** and **Status check** shows **`2/2 checks passed`**, then copy the new **Public IPv4 address** (`<NEW_PUBLIC_IP>`).

#### 2. SSH In & Install Docker + Docker Compose v2
Connect from your local terminal using the new IP (type `yes` if prompted to trust the new host fingerprint):

```powershell
# Windows PowerShell
ssh -i "<path-to-key.pem>" ubuntu@<NEW_PUBLIC_IP>
```

```bash
# macOS / Linux (run chmod 400 once if permissions are too open)
chmod 400 "<path-to-key.pem>"
ssh -i "<path-to-key.pem>" ubuntu@<NEW_PUBLIC_IP>
```

Once your prompt changes to `ubuntu@ip-...:~$`, install Docker Engine, Docker Compose v2, and Git, then enable non-root Docker access:

```bash
sudo apt-get update && sudo apt-get install -y docker.io docker-compose-v2 git
sudo usermod -aG docker $USER && newgrp docker
docker --version && docker compose version && docker ps
```
*Verification:* Prints Docker + Compose versions and an empty `CONTAINER ID` table with no permission errors. *(If `ssh` times out before you get here, check that your Security Group port `22` rule matches your current IPv4 from Step 1.)*

#### 3. Clone the Repository, Recreate `.env`, and Boot the 7-Container Stack

**Fast Path (Recommended — Automated Script):**
```bash
git clone https://github.com/iahamedalii/aegisops.git
cd aegisops
chmod +x infra/scripts/deploy_ec2.sh
./infra/scripts/deploy_ec2.sh
```
What `deploy_ec2.sh` executes automatically:
1. Creates `.env` from `.env.prod.example` (which already sets `OLLAMA_EMBED_TIMEOUT_SECONDS=120.0`) and generates a strong random `POSTGRES_PASSWORD`.
2. Builds the offline execution sandbox image (`aegisops-sandbox:latest`).
3. Builds and starts all 7 production containers via `docker compose -f docker-compose.prod.yml up -d --build`.
4. Pulls `qwen3:1.7b` and `nomic-embed-text` into the `aegisops-ollama` container.
5. Ingests the built-in runbooks into PostgreSQL (`pgvector` + `pg_trgm`).

<details>
<summary><strong>Manual Step-by-Step Equivalent (if you prefer running each command yourself)</strong></summary>

```bash
git clone https://github.com/iahamedalii/aegisops.git
cd aegisops

# 1. Create .env from the production template and replace the placeholder password
cp .env.prod.example .env
sed -i "s/REPLACE_WITH_STRONG_PASSWORD/$(openssl rand -hex 24)/" .env

# 2. Build the hardened offline Docker sandbox image
docker build -t aegisops-sandbox:latest ./sandbox

# 3. Build and start all 7 production containers
docker compose -f docker-compose.prod.yml up -d --build

# 4. Pull the CPU-friendly chat/coding and embedding models into containerized Ollama
docker exec aegisops-ollama ollama pull qwen3:1.7b
docker exec aegisops-ollama ollama pull nomic-embed-text

# 5. Ingest the sample runbooks into pgvector + pg_trgm
docker exec aegisops-rag-mcp python scripts/ingest_runbooks.py
```

</details>

#### 4. Configuration & IP Check (Do Any Files Need `<NEW_PUBLIC_IP>` Updated?)
**No — zero files or `.env` variables need `<NEW_PUBLIC_IP>` updated before building:**
* **`frontend/nginx.conf`:** Listens on port `80` with `server_name _;` and proxies `/api/` and `/health` internally to `http://backend:8000` over the Docker network.
* **React Frontend:** Uses relative `/api/...` paths on the same origin, so there is no hardcoded backend IP and no frontend rebuild required when your EC2 IP changes.
* **`.env` (`CORS_ORIGINS`):** Defaults to `http://localhost,http://127.0.0.1` because Nginx serves both the UI and API from the exact same origin (`http://<NEW_PUBLIC_IP>`), which does not trigger browser CORS checks. *(Only append `,http://<NEW_PUBLIC_IP>` to `CORS_ORIGINS` and run `docker compose -f docker-compose.prod.yml up -d backend` if you ever call the API cross-origin from another host.)*
* **`.env.prod.example`:** Already sets `OLLAMA_EMBED_TIMEOUT_SECONDS=120.0` so `rag-mcp-server` passes Pydantic validation on first boot.

#### 5. Verify the Live Deployment
Run these two checks on the EC2 host:
```bash
docker compose -f docker-compose.prod.yml ps
curl -sS http://localhost/api/v1/system/overview
```
*Verification:* All **7 containers** (`aegisops-frontend`, `aegisops-backend`, `aegisops-rag-mcp`, `aegisops-ops-mcp`, `aegisops-postgres`, `aegisops-redis`, `aegisops-ollama`) show `Up ... (healthy)`, and the JSON overview shows `"postgres": {"status": "ok"}` and 10 MCP tools.

Open **`http://<NEW_PUBLIC_IP>`** in your browser *(use `http://`, not `https://`)* and confirm the top-right status bar reads **`qwen3:1.7b / pgvector ready / 10 MCP tools`**. Reset the sample demo bug anytime between runs with:
```bash
git checkout -- workspace/
```

#### 6. Restarting & Updating a Stopped EC2 Instance (If Paused Instead of Terminated)
If you stopped the instance instead of terminating it (keeping your EBS volume, Docker images, Postgres data, and pulled Ollama models intact):
1. Start the instance in **AWS Console → EC2 → Instances** and copy its newly assigned **Public IPv4 address** (`<NEW_PUBLIC_IP>`).
2. If your local IPv4 changed, update the Security Group **SSH (port 22)** inbound rule to `<YOUR_CURRENT_IPV4>/32` *(Windows PowerShell: `(Invoke-RestMethod https://api.ipify.org)`)*.
3. SSH in, pull the latest commits, and rebuild changed services:
   ```bash
   ssh -i "<path-to-key.pem>" ubuntu@<NEW_PUBLIC_IP>
   cd ~/aegisops
   git pull
   docker compose -f docker-compose.prod.yml up -d --build
   docker compose -f docker-compose.prod.yml ps
   ```
4. Reset the sample demo bug anytime with `git checkout -- workspace/`.

#### 7. Clean Teardown (Zero Idle Billing Checklist)
When you are done demoing and want to stop **both** EC2 compute and idle EBS storage billing:
1. **Terminate the instance:** Go to **AWS Console → EC2 → Instances** → select `aegisops-prod` → **Instance state → Terminate (delete) instance** → confirm, and wait until **Instance state** reads **`Terminated`**.
2. **Confirm 0 unattached EBS volumes:** Go to **EC2 → Elastic Block Store → Volumes** → verify no volume remains in **`Available`** (unattached) state. If any leftover volume appears, select it → **Actions → Delete volume**.
3. **Confirm 0 unassociated Elastic IPs:** Go to **EC2 → Network & Security → Elastic IPs** → verify no unassociated Elastic IP remains allocated (AWS bills hourly for idle EIPs).
4. **Confirm 0 stray snapshots (optional):** Go to **EC2 → Elastic Block Store → Snapshots** → verify no unused manual snapshots are left behind.
5. **Keep your Key Pair and Security Group:** Leave both in place—they are free and let you relaunch in minutes from Step 1.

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
