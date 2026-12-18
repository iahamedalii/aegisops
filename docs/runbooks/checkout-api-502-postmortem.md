# Incident Postmortem: INC-2026-0412 — Checkout API 502 Bad Gateway Outage

**Date:** 2026-04-12
**Duration:** 38 minutes (14:12 UTC to 14:50 UTC)
**Severity:** SEV-1
**Service:** `checkout-api` (FastAPI + Uvicorn behind ALB / Nginx Ingress)

## Executive Summary
Between 14:12 UTC and 14:50 UTC, 24% of POST `/v2/checkout/confirm` requests returned HTTP `502 Bad Gateway`. The incident was triggered by a keep-alive timeout mismatch between the edge load balancer and Uvicorn workers following a container base-image upgrade, amplified by an aggressive client retry storm without exponential backoff.

## Timeline (UTC)
- **14:08** — Deployment `checkout-api:v4.18.0` rolled out to production with default Uvicorn `--timeout-keep-alive 5`.
- **14:12** — Synthetic monitors paged on-call for elevated HTTP 502 responses.
- **14:19** — Nginx access logs revealed `upstream prematurely closed connection while reading response header from upstream`.
- **14:27** — Retry storm from mobile SDK clients tripled RPS from 420 to 1,350, saturating downstream payment gateway pools.
- **14:38** — On-call rolled out hotfix setting Uvicorn `--timeout-keep-alive 75` (exceeding ALB idle timeout of `60s`) and enabled Redis rate-limit circuit breaker.
- **14:50** — 502 error rate returned to 0.00%; incident declared resolved.

## Root Cause Analysis
1. **Keep-Alive Race Condition:** The ALB idle timeout was configured to `60s`, while Uvicorn's default `--timeout-keep-alive` was `5s`. When Uvicorn closed an idle socket at the exact millisecond the ALB reused it for an incoming POST request, the ALB immediately returned `502 Bad Gateway`.
2. **Unbounded Synchronous Retries:** The internal `payment_client.py` retried any `5xx` error 5 times with zero jitter or backoff, multiplying load during partial degradation and causing duplicate timeout failures.

## Action Items & Permanent Fixes
- **AI-1 (Completed):** Pin `--timeout-keep-alive 75` in the `checkout-api` Dockerfile CMD so upstream keep-alive is always strictly greater than the load balancer idle timeout (`60s`).
- **AI-2 (Completed):** Add capped exponential backoff with full jitter (`max_retries=3`, base `0.2s`, cap `2.0s`) and idempotency keys in `payment_client.py`.
- **AI-3 (In Progress):** Add automated CI smoke test verifying `502` rate stays at zero under sustained keep-alive connection reuse.
