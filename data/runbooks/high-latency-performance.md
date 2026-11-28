# Runbook: High Latency and Performance Degradation

## Symptoms
- `latency ... exceeded ... SLO`, rising p95/p99 response times
- Thread pool or queue saturation, high CPU, long GC pauses

## Investigation
1. Find the slowest hop: compare gateway latency with each service's own latency.
2. Check saturation: `kubectl top pods -n <namespace>`, thread pools, connection pools, queues.
3. Check dependencies: database slow-query log, cache hit rate, third-party API latency.
4. Correlate with changes: deployments, config changes, traffic spikes.

## Mitigation
- Scale out the saturated service: `kubectl scale deployment/<service> --replicas=<n> -n <namespace>`.
- Shed non-critical load (feature flags, rate limits on bulk endpoints).
- Roll back the release if latency started right after it.

## Prevention
- SLO-based alerting (burn rate) instead of static thresholds.
- Load tests in CI for critical endpoints.
