# Runbook: Slow Database Queries (Missing Index)

## Symptoms
- PostgreSQL `slow query` / `duration: ... ms` warnings, `Seq Scan` on large tables
- `Database query timeout` errors, 504 Gateway Timeout on read endpoints
- Problems start right after a schema migration or table rebuild

## How to confirm
1. Find the slowest queries: `SELECT query, calls, mean_exec_time FROM pg_stat_statements ORDER BY mean_exec_time DESC LIMIT 10;`
2. Explain the query: `EXPLAIN (ANALYZE, BUFFERS) SELECT ... ;` and look for `Seq Scan` on a big table.
3. List indexes on the table: `\d orders` or `SELECT indexname, indexdef FROM pg_indexes WHERE tablename = 'orders';`

## Immediate mitigation
1. Recreate the missing index without locking writes:
   `CREATE INDEX CONCURRENTLY idx_orders_customer_created ON orders (customer_id, created_at DESC);`
2. Run `ANALYZE orders;` so the planner has fresh statistics.
3. If the migration is the cause and the index cannot be built quickly, roll back the migration.

## Root-cause fix
- Make migrations that drop or recreate tables also recreate every index (review with a schema diff).
- Add a check in CI that compares indexes before and after migrations.

## Prevention
- Alert on p95 query time and on new sequential scans of large tables.
- Test migrations on a production-sized copy of the data.
