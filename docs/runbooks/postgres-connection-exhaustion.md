# Runbook: PostgreSQL Connection Pool Exhaustion

**Service:** Core Orders & Billing PostgreSQL Cluster (`orders-db-primary`)
**Severity:** SEV-1 / SEV-2
**Owner:** Platform Data Reliability Team

## Symptoms & Alert Triggers
- Application logs emit `psycopg.OperationalError: FATAL: sorry, too many clients already` or `remaining connection slots are reserved for non-replication superuser connections`.
- FastAPI or worker pods log `PoolTimeout: couldn't get a connection after 30.00 sec`.
- Grafana alert `PostgresActiveConnectionsHigh` fires when active connections exceed 85% of `max_connections` (default 200 on primary).

## Immediate Triage Commands
1. Inspect active connections grouped by application and state:
   ```sql
   SELECT application_name, state, count(*)
   FROM pg_stat_activity
   GROUP BY application_name, state
   ORDER BY count(*) DESC;
   ```
2. Identify long-running `idle in transaction` sessions holding locks or slots for more than 2 minutes:
   ```sql
   SELECT pid, usename, application_name, state, now() - state_change AS idle_duration, left(query, 120)
   FROM pg_stat_activity
   WHERE state = 'idle in transaction'
     AND now() - state_change > interval '2 minutes'
   ORDER BY idle_duration DESC;
   ```
3. Check PgBouncer pool saturation if traffic passes through PgBouncer:
   ```sql
   SHOW POOLS;
   SHOW CLIENTS;
   ```

## Mitigation & Remediation
1. **Terminate stuck idle-in-transaction sessions** older than 5 minutes (safe for stateless API workers):
   ```sql
   SELECT pg_terminate_backend(pid)
   FROM pg_stat_activity
   WHERE state = 'idle in transaction'
     AND now() - state_change > interval '5 minutes'
     AND pid <> pg_backend_pid();
   ```
2. **Verify application pool bounds:** Ensure each backend replica sets `POSTGRES_POOL_MAX_SIZE <= 10` so `replicas * max_size` stays below 75% of PgBouncer `default_pool_size`.
3. **Enforce session timeout guardrails:** Confirm `idle_in_transaction_session_timeout = '60s'` and `statement_timeout = '15s'` are set on the application role.
4. **Enable PgBouncer transaction pooling:** For bursty FastAPI/async workloads, switch PgBouncer `pool_mode = transaction` and disable server-side prepared statements (`prepare_threshold=None` in `psycopg`).

## Escalation & Verification
- Recovery is confirmed when `pg_stat_activity` count drops below 60% of `max_connections` and `/health/ready` returns HTTP 200 across all API replicas for 5 consecutive minutes.
- Escalate to the Primary DBA on-call if `max_connections` must be temporarily raised or if a runaway migration holds an `ACCESS EXCLUSIVE` lock.
