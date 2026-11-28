# Runbook: Third-Party API Rate Limiting (HTTP 429)

## Symptoms
- `429 Too Many Requests`, `rate limit exceeded`, `quota exceeded`, `Retry-After` headers
- Immediate retries and a growing send/work queue backlog
- Dependent flows (for example order confirmation emails) time out

## Common causes
- A traffic burst such as a marketing campaign or batch job exceeding the provider's quota
- Retry logic without backoff creating a retry storm that multiplies traffic
- Several services sharing one API key and quota

## Immediate mitigation
1. Pause or throttle the job that caused the burst (campaign, batch import).
2. Switch retries to exponential backoff with jitter and honour `Retry-After`.
3. Open a circuit breaker for the provider so critical paths fail fast instead of piling up.
4. Prioritise transactional traffic (order confirmations) over bulk traffic (marketing) with separate queues.

## Root-cause fix
- Add a client-side rate limiter (token bucket) set below the provider quota.
- Split bulk and transactional sending onto separate keys or quotas.
- Cache and batch API calls where possible.

## Prevention
- Alert on 429 rate > 1% and on queue backlog growth.
- Load-test campaign volumes before launch; request quota increases in advance.
