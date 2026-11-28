# Runbook: Kubernetes OOMKilled and CrashLoopBackOff

## Symptoms
- `java.lang.OutOfMemoryError: Java heap space` or similar out-of-memory errors
- Pod status `OOMKilled` (exit code 137), then `CrashLoopBackOff`
- Liveness/readiness probe failures, 502 Bad Gateway from the gateway or ingress
- Heap or memory usage that grows steadily, with long GC pauses

## Common causes
- Memory leak in application code (unbounded caches, listeners never removed, large collections)
- Memory limit too low for real workload, or JVM heap (`-Xmx`) larger than the container limit allows
- Traffic spike or a large payload being loaded fully into memory
- A recent release that changed caching or batch sizes

## Immediate mitigation
1. Inspect the pods: `kubectl get pods -n <namespace>` and `kubectl describe pod <pod> -n <namespace>` (check *Last State: OOMKilled*).
2. Read logs from the crashed container: `kubectl logs <pod> --previous -n <namespace>`.
3. Check usage: `kubectl top pods -n <namespace>`.
4. Stabilise: scale out replicas, or temporarily raise the memory limit:
   `kubectl set resources deployment/<service> --limits=memory=3Gi -n <namespace>`
5. If memory growth started after a deployment, roll back: `kubectl rollout undo deployment/<service> -n <namespace>`.

## Root-cause fix
- Capture a heap dump before the kill (`-XX:+HeapDumpOnOutOfMemoryError`) and analyse the dominator tree.
- Keep JVM heap at about 75% of the container limit (`-XX:MaxRAMPercentage=75`).
- Bound caches (max size + TTL) and stream large payloads instead of loading them fully.

## Prevention
- Alert on memory usage > 85% of limit and on container restarts > 3 in 10 minutes.
- Set requests/limits from observed p95 usage plus headroom.
