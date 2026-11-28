# Runbook: Redis Cache Outage

## Symptoms
- `Redis connection refused`, `ECONNREFUSED ... 6379`, `cache lookup failed`
- Sentinel messages such as `+sdown master` or `-failover-abort-no-good-slave`
- Logins / sessions fail, carts are empty or slow, latency rises because services fall back to the database

## Common causes
- Redis primary crashed or ran out of memory (`maxmemory` reached with no eviction policy)
- No healthy replica, so Sentinel cannot fail over
- Network partition between the application and the cache

## Immediate mitigation
1. Check the node: `redis-cli -h <host> -p 6379 ping` and `redis-cli -h <host> INFO memory`.
2. Check Sentinel: `redis-cli -p 26379 sentinel masters` and `sentinel replicas <master-name>`.
3. Restart the failed node or promote a healthy replica (`redis-cli -p 26379 sentinel failover <master-name>`).
4. Protect the database: rate-limit the slow fallback path so the database does not get overloaded.

## Root-cause fix
- Run at least one replica per primary so failover can happen automatically.
- Set `maxmemory` and an eviction policy (`allkeys-lru` for caches).
- Make session storage resilient (short timeouts, circuit breaker on cache calls).

## Prevention
- Alert on Redis availability, replication lag, memory usage and evictions.
- Regularly test failover in staging.
