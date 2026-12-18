# Runbook: Container OOMKilled (Exit Code 137) Triage

**Service:** Containerized Python Workers & Inference Services
**Severity:** SEV-2
**Owner:** Compute & Runtime Platform Team

## Symptoms & Alert Triggers
- Containers terminate abruptly with `OOMKilled` (`Exit Code 137`, SIGKILL from the Linux kernel OOM killer).
- Docker or Kubernetes restart loops (`CrashLoopBackOff`) occur during large file uploads, PDF ingestion, or batch embedding jobs.
- Memory utilization graph shows a sawtooth climb right up to the container `memory.limit` before dropping to zero.

## Immediate Investigation
1. Confirm OOMKill event and memory limit on Kubernetes or Docker:
   ```bash
   kubectl describe pod <pod-name> | grep -A 6 "Last State"
   docker inspect <container-name> --format '{{.State.OOMKilled}} {{.State.ExitCode}}'
   ```
2. Correlate the crash timestamp with application structured logs (`request_id`, batch size, document size):
   ```bash
   kubectl logs <pod-name> --previous --tail=100
   ```
3. Check for common Python container memory pitfalls:
   - Loading entire multi-hundred-MB files into memory instead of streaming chunks.
   - Unbounded in-memory caches (`@lru_cache` without `maxsize` or global lists never cleared).
   - High worker concurrency (`--workers 4` in a 512 MB container multiplies RSS memory by 4x).

## Remediation & Prevention
1. **Bound batch and buffer sizes:** Process document embeddings and PDF pages in small fixed batches (for example, `batch_size=16`) and explicitly release temporary buffers.
2. **Right-size container limits:** Set container memory requests to observed p95 steady-state RSS plus 30% headroom, and limits to at least 1.5x peak batch RSS.
3. **Profile leaks safely in staging:** Enable Python `tracemalloc` snapshots on a debug endpoint or capture heap diffs across 500 requests to pinpoint growing allocations.
4. **Rollback fast:** If OOMKills started right after a deployment, roll back to the previous known-good image tag before tuning memory limits upward.
