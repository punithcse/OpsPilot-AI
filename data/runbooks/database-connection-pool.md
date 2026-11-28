# Runbook: Database Connection Pool Exhaustion

## Symptoms
- `HikariPool - Connection is not available, request timed out` or `pool exhausted` errors
- `Database connection timeout` while executing queries
- Upstream services return 503 / 504; checkout or API latency spikes above SLO
- Pool stats show `active` equal to `total` and a growing `waiting` count

## Common causes
- Connection leak: code opens a connection/transaction and does not close it (missing try/finally or `with` block)
- A new release added slow queries or long-running transactions that hold connections
- Pool size too small for current traffic, or more app replicas than the database `max_connections` allows
- Database is slow (locks, missing index), so connections are held longer

## Immediate mitigation
1. Confirm saturation: check pool metrics (active / idle / waiting) for each instance.
2. Check what the database is doing:
   `SELECT state, count(*) FROM pg_stat_activity GROUP BY state;`
   `SELECT pid, now() - query_start AS age, state, query FROM pg_stat_activity WHERE state <> 'idle' ORDER BY age DESC LIMIT 20;`
3. If many sessions are `idle in transaction` for minutes, terminate them carefully:
   `SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE state = 'idle in transaction' AND now() - state_change > interval '5 minutes';`
4. Do a rolling restart of the affected service to release leaked connections:
   `kubectl rollout restart deployment/<service> -n <namespace>`
5. If the issue began right after a deployment, roll back: `kubectl rollout undo deployment/<service>`.

## Root-cause fix
- Enable leak detection (HikariCP `leakDetectionThreshold=20000`) and fix the reported code path.
- Set statement and transaction timeouts (`statement_timeout`, `idle_in_transaction_session_timeout`).
- Size the pool: `replicas x pool_size` must stay below database `max_connections` minus headroom. Consider PgBouncer.

## Prevention
- Alert when pool utilisation > 80% for 2 minutes and when `waiting > 0` persists.
- Load-test new releases for connection usage.
- Add a dashboard for pool active/idle/waiting per instance.
