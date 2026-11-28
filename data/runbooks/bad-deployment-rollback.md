# Runbook: Errors After a Deployment (Bad Release Rollback)

## Symptoms
- Error rate jumps within minutes of a deployment, release or feature-flag change
- New exception types that did not exist before (`NullPointerException`, `TypeError`, `KeyError`, unhandled exception)
- HTTP 500 Internal Server Error on the endpoints touched by the release

## How to confirm
1. Compare the first error timestamp with the deployment timestamp (`kubectl rollout history deployment/<service> -n <namespace>`).
2. Check whether the stack trace points at code changed in the release (`git log <previous-tag>..<new-tag> -- <file>`).
3. Check whether a feature flag was switched on in the same window.

## Immediate mitigation
1. **Roll back first, debug later:** `kubectl rollout undo deployment/<service> -n <namespace>`
2. Or switch off the feature flag that introduced the code path.
3. Watch the error rate for 10 minutes to confirm recovery.

## Root-cause fix
- Reproduce with the failing input and add a test for it.
- Add null checks / input validation on the new code path.
- Ship the fix behind the feature flag and enable it gradually (canary 5% → 25% → 100%).

## Prevention
- Canary releases with automatic rollback on error-rate increase.
- Release annotations on dashboards so changes are visible next to error graphs.
- Require tests for new code paths behind feature flags.
