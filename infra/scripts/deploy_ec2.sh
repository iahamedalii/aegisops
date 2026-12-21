#!/usr/bin/env bash
# Idempotent one-command deployment script for AWS EC2 (Ubuntu 24.04 + Docker Compose)
set -euo pipefail

echo "==> [1/6] Preparing production .env..."
if [ ! -f .env ]; then
  cp .env.prod.example .env
  RAND_PW="$(openssl rand -hex 16)"
  sed -i "s/REPLACE_WITH_STRONG_PASSWORD/${RAND_PW}/g" .env
  echo "    Created .env from .env.prod.example with generated POSTGRES_PASSWORD."
fi

set -a
source .env
set +a

CHAT_MODEL="${OLLAMA_CHAT_MODEL:-qwen3:1.7b}"
EMBED_MODEL="${OLLAMA_EMBED_MODEL:-nomic-embed-text}"

echo "==> [2/6] Building isolated Docker code-execution sandbox image..."
docker build -t "${SANDBOX_IMAGE:-aegisops-sandbox:latest}" ./sandbox

echo "==> [3/6] Building and starting production stack (docker-compose.prod.yml)..."
docker compose -f docker-compose.prod.yml up -d --build

echo "==> [4/6] Pulling local Ollama models (${CHAT_MODEL}, ${EMBED_MODEL})..."
docker exec aegisops-ollama ollama pull "${CHAT_MODEL}"
docker exec aegisops-ollama ollama pull "${EMBED_MODEL}"

echo "==> [5/6] Ingesting internal engineering runbooks into pgvector..."
docker exec aegisops-rag-mcp python -m rag_mcp.ingest --docs-dir /docs/runbooks

echo "==> [6/6] Verifying live stack health..."
docker compose -f docker-compose.prod.yml ps
curl -fsS http://127.0.0.1/health/ready | python3 -m json.tool
echo ""
echo "AegisOps is live on port 80!"
