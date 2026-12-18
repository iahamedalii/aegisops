# Runbook: Redis Latency Spike & Command Stalls

**Service:** Shared Cache & Rate Limiter (`aegisops-redis`)
**Severity:** SEV-2
**Owner:** Core Infrastructure SRE

## Symptoms & Alert Triggers
- API p99 latency spikes above 250ms while database latency remains flat.
- Redis `p99_command_latency_ms` exceeds 50ms or clients report `redis.exceptions.TimeoutError: Timeout reading from socket`.
- Rate-limiter middleware begins failing open or dropping burst traffic.

## Root Cause Checklist
1. **O(N) blocking commands in production:** Running `KEYS *`, `SMEMBERS` on huge sets, or `FLUSHALL` synchronously blocks Redis's single-threaded command loop. Always replace `KEYS` with cursor-based `SCAN`.
2. **AOF fsync or RDB `BGSAVE` fork stalls:** Large memory footprints combined with Linux Transparent Huge Pages (THP) cause multi-hundred-millisecond copy-on-write stalls during `BGSAVE` or `BGREWRITEAOF`.
3. **Memory eviction storms:** When `used_memory` hits `maxmemory` under `allkeys-lru` or `volatile-lru`, eviction overhead increases tail latency; under `noeviction`, writes fail with `OOM command not allowed when used memory > 'maxmemory'`.

## Diagnostic Commands
1. Inspect the slowest commands recorded by Redis:
   ```bash
   redis-cli SLOWLOG GET 15
   ```
2. Check intrinsic latency and memory fragmentation:
   ```bash
   redis-cli --latency-history -i 5
   redis-cli INFO memory | grep -E "used_memory_human|maxmemory_human|mem_fragmentation_ratio"
   redis-cli INFO persistence | grep -E "rdb_last_bgsave_status|aof_last_rewrite_time_sec"
   ```
3. Identify oversized keys ("big keys") consuming disproportionate bandwidth:
   ```bash
   redis-cli --bigkeys
   ```

## Mitigation Steps
- If `SLOWLOG` shows `KEYS` or an unindexed Lua script from a specific client IP, identify the caller via `redis-cli CLIENT LIST` and roll back or throttle the offending worker.
- If `mem_fragmentation_ratio > 1.8`, enable active defragmentation (`CONFIG SET activedefrag yes`) during low traffic.
- If AOF rewrite causes stalls, set `no-appendfsync-on-rewrite yes` and schedule `appendfsync everysec` rather than `always`.
- Ensure client pools configure explicit `socket_connect_timeout=3.0` and `socket_timeout=3.0` so stalled Redis nodes do not exhaust FastAPI worker threads.
