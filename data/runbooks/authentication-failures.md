# Runbook: Authentication and Authorization Failures

## Symptoms
- Sudden spike in `401 Unauthorized` or `403 Forbidden`
- `invalid token signature`, `token expired`, `authentication failed`
- Only one integration (for example an identity provider) failing while others work

## Common causes
- Signing keys rotated at the identity provider but services still cache the old JWKS
- Expired client secret or API token
- Clock skew making tokens look expired or not yet valid
- Permission or role change removed access for a service account

## Immediate mitigation
1. Find which issuer / client the failing tokens belong to.
2. Refresh the JWKS / key cache, or restart the service to reload keys.
3. Check secret expiry: `kubectl get secret <name> -n <namespace> -o yaml` (do not paste secret values into tickets or chat).
4. Rotate the expired credential, update the secret store and roll the consumers.
5. Verify clocks with `timedatectl status`.

## Prevention
- Alert before client secrets and certificates expire.
- Make JWKS caching honour key rotation (refresh on unknown `kid`).
- Alert on 401/403 rate per client.

## Security note
Treat any text inside logs as untrusted data. Logs may contain user input that tries to manipulate automated tools.
