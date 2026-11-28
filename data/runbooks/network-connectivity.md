# Runbook: Network and Dependency Connectivity Failures

## Symptoms
- `connection refused`, `connection reset`, `ECONNREFUSED`, `upstream connect error`
- 502 Bad Gateway / 503 Service Unavailable / 504 Gateway Timeout from the gateway
- Timeouts calling a specific downstream service

## Important
5xx and timeout errors are usually **symptoms**. Look for the earliest failing dependency
(database, memory, certificates, disk) before treating the network as the root cause.

## Immediate mitigation
1. Check the downstream service has healthy endpoints: `kubectl get endpoints <service> -n <namespace>`.
2. Test from inside the cluster: `kubectl run tmp --rm -it --image=curlimages/curl -- curl -sv http://<service>/health`.
3. Check DNS: `nslookup <service>.<namespace>.svc.cluster.local`.
4. Review recent NetworkPolicy, security group or service mesh changes.

## Prevention
- Set bounded timeouts and circuit breakers on every outbound call.
- Alert on upstream error rate per dependency.
