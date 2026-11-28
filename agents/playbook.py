"""Built-in SRE knowledge used by the deterministic fallback path (no LLM key,
LLM outage, or invalid model output). Keeps the product working in every demo."""
from __future__ import annotations

PLAYBOOK: dict[str, dict] = {
    "database": {
        "label": "Database / connection pool",
        "cause": "Database bottleneck: database connections or queries are exhausted or too slow (for example a leaking connection pool or slow queries), so requests time out waiting on the database.",
        "fixes": [
            ("Relieve pool pressure now", "Restart or scale out the affected service instances to release leaked connections; temporarily raise the pool size only if the database has spare connection capacity.", ["kubectl rollout restart deployment/<service>", "SELECT count(*), state FROM pg_stat_activity GROUP BY state;"], "medium", "immediate"),
            ("Find the connection leak", "Enable pool leak detection and look for code paths that open connections without closing them (missing try/finally, long transactions).", ["# HikariCP: leakDetectionThreshold=20000"], "low", "short-term"),
            ("Kill long-running queries", "Identify and terminate idle-in-transaction or long-running queries that pin connections.", ["SELECT pid, now()-query_start AS age, query FROM pg_stat_activity WHERE state <> 'idle' ORDER BY age DESC;"], "medium", "immediate"),
            ("Add pool saturation alerting", "Alert when active connections exceed 80% of the pool for more than 2 minutes.", [], "low", "long-term"),
        ],
    },
    "memory": {
        "label": "Memory exhaustion / OOM",
        "cause": "Memory exhaustion: the service's memory grows until it exceeds its container limit and is OOM-killed, causing restarts and failed requests.",
        "fixes": [
            ("Stabilise the service", "Temporarily raise the memory limit or scale out replicas so pods stop crash-looping.", ["kubectl top pods -n <namespace>", "kubectl describe pod <pod> | grep -i -A3 'last state'"], "medium", "immediate"),
            ("Roll back recent change", "If memory growth started after a deployment, roll back to the previous version.", ["kubectl rollout undo deployment/<service>"], "medium", "immediate"),
            ("Capture a heap profile", "Take a heap dump / memory profile from a healthy-but-growing pod to locate the leak.", ["jcmd <pid> GC.heap_dump /tmp/heap.hprof"], "low", "short-term"),
            ("Right-size limits", "Set requests/limits from observed p95 usage and add memory-growth alerts.", [], "low", "long-term"),
        ],
    },
    "disk": {
        "label": "Disk space exhaustion",
        "cause": "Disk space exhaustion: a volume filled up (often logs or database WAL), so services can no longer write and start failing.",
        "fixes": [
            ("Free disk space safely", "Identify the largest directories and remove or compress rotated logs and temp files; never delete live database files.", ["df -h", "du -xh / --max-depth=2 | sort -rh | head -20"], "medium", "immediate"),
            ("Fix log rotation", "Repair logrotate configuration so logs are rotated and compressed.", ["logrotate -d /etc/logrotate.conf"], "low", "short-term"),
            ("Expand the volume", "Increase the persistent volume size if usage growth is legitimate.", [], "medium", "short-term"),
            ("Alert on disk usage", "Alert at 80% and 90% disk usage with growth-rate prediction.", [], "low", "long-term"),
        ],
    },
    "tls_certificate": {
        "label": "TLS certificate expiry",
        "cause": "Expired or invalid TLS certificate: clients fail the TLS handshake, so calls to the affected endpoint fail with x509 / handshake errors.",
        "fixes": [
            ("Confirm the expired certificate", "Check the certificate's validity dates on the failing endpoint.", ["openssl s_client -connect <host>:443 -servername <host> </dev/null 2>/dev/null | openssl x509 -noout -dates"], "low", "immediate"),
            ("Renew and deploy the certificate", "Renew via cert-manager / ACME or your CA, then reload the ingress or load balancer.", ["kubectl get certificates -A", "kubectl describe certificate <name> -n <ns>"], "medium", "immediate"),
            ("Automate renewal", "Use cert-manager or ACME auto-renewal and make sure renewals are monitored.", [], "low", "short-term"),
            ("Alert before expiry", "Alert 30, 14 and 7 days before any certificate expires.", [], "low", "long-term"),
        ],
    },
    "cache": {
        "label": "Cache (Redis) outage",
        "cause": "Cache outage: the Redis cache became unreachable and no replica could take over, so session and cart lookups fail or fall back to slow paths.",
        "fixes": [
            ("Restore the cache node", "Check the Redis primary and Sentinel state; restart the failed node or promote a healthy replica.", ["redis-cli -h <host> -p 6379 ping", "redis-cli -p 26379 sentinel masters"], "medium", "immediate"),
            ("Protect the database from fallback load", "Rate-limit or shed traffic on the slow fallback path so the database is not overloaded.", [], "low", "immediate"),
            ("Add a replica for failover", "Run at least one healthy replica so Sentinel can fail over automatically.", [], "low", "short-term"),
            ("Alert on cache health", "Alert on Redis availability, replication status and memory usage.", [], "low", "long-term"),
        ],
    },
    "rate_limit": {
        "label": "Upstream rate limiting",
        "cause": "Upstream rate limiting: the service exceeds a dependency's request quota (HTTP 429), and aggressive retries amplify the load.",
        "fixes": [
            ("Back off retries", "Switch retries to exponential backoff with jitter and honour Retry-After headers.", [], "low", "immediate"),
            ("Enable a circuit breaker", "Open a circuit breaker on the rate-limited dependency to stop retry storms.", [], "medium", "immediate"),
            ("Cache and batch calls", "Cache repeated responses and batch requests to reduce call volume.", [], "low", "short-term"),
            ("Request a quota increase", "Review usage with the provider and raise limits if growth is expected.", [], "low", "long-term"),
        ],
    },
    "auth": {
        "label": "Authentication / authorization",
        "cause": "Authentication failures: credentials or tokens used by the service are invalid, expired or lack permissions, so requests are rejected with 401/403.",
        "fixes": [
            ("Verify credentials", "Check whether the service token, secret or key expired or was rotated without updating the service.", ["kubectl get secret <name> -n <ns> -o yaml"], "medium", "immediate"),
            ("Rotate and redeploy secrets", "Issue new credentials, update the secret store and restart consumers.", [], "medium", "immediate"),
            ("Add expiry monitoring", "Alert before tokens and credentials expire.", [], "low", "long-term"),
        ],
    },
    "network": {
        "label": "Network / dependency connectivity",
        "cause": "Dependency connectivity failure: calls to a downstream service are refused or time out, causing cascading 5xx errors.",
        "fixes": [
            ("Check the dependency's health", "Verify the downstream service is running and its endpoints are healthy.", ["kubectl get endpoints <service> -n <ns>", "curl -sv http://<service>/health"], "low", "immediate"),
            ("Check DNS and network policy", "Confirm DNS resolution and that no recent network policy or security group change blocks traffic.", ["nslookup <service>"], "low", "immediate"),
            ("Add timeouts and circuit breakers", "Bound call timeouts and fail fast to prevent cascading failures.", [], "low", "short-term"),
        ],
    },
    "kubernetes": {
        "label": "Kubernetes workload instability",
        "cause": "Pods are crash-looping or failing health probes, reducing available capacity for the service.",
        "fixes": [
            ("Inspect failing pods", "Read the previous container logs and events for the restarting pods.", ["kubectl get pods -n <ns>", "kubectl logs <pod> --previous", "kubectl get events -n <ns> --sort-by=.lastTimestamp"], "low", "immediate"),
            ("Roll back if recently deployed", "Undo the latest rollout if failures began after a deploy.", ["kubectl rollout undo deployment/<service>"], "medium", "immediate"),
            ("Tune probes", "Make sure liveness probe timeouts and initial delays fit real startup times.", [], "low", "short-term"),
        ],
    },
    "performance": {
        "label": "Performance degradation",
        "cause": "Performance degradation: latency rose above thresholds, most likely due to resource saturation or a slow dependency.",
        "fixes": [
            ("Find the saturated resource", "Check CPU, memory, thread pools and dependency latency for the slow service.", ["kubectl top pods -n <ns>"], "low", "immediate"),
            ("Scale out", "Add replicas to absorb load while investigating.", ["kubectl scale deployment/<service> --replicas=<n>"], "low", "immediate"),
        ],
    },
    "application": {
        "label": "Application error",
        "cause": "An unhandled application exception in a recent code path is failing requests.",
        "fixes": [
            ("Identify the failing code path", "Use the stack trace to locate the failing function and the release that introduced it.", [], "low", "immediate"),
            ("Roll back or hotfix", "Roll back the release or ship a guarded hotfix.", [], "medium", "short-term"),
        ],
    },
    "deployment": {
        "label": "Bad deployment / config change",
        "cause": "A recent deployment or configuration change introduced the failure.",
        "fixes": [
            ("Roll back", "Roll back to the last known-good release.", ["kubectl rollout undo deployment/<service>"], "medium", "immediate"),
        ],
    },
    "other": {
        "label": "Unclassified",
        "cause": "The logs show errors that do not match a known failure pattern; manual investigation is required.",
        "fixes": [
            ("Investigate the top error signature", "Start from the highest-volume error signature and its first occurrence.", [], "low", "immediate"),
        ],
    },
}


def playbook_for(category: str | None) -> dict:
    return PLAYBOOK.get(category or "other", PLAYBOOK["other"])
