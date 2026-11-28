# Runbook: TLS Certificate Expiry

## Symptoms
- `x509: certificate has expired or is not yet valid`
- `TLS handshake failed`, `SSL handshake error`, `CERT_HAS_EXPIRED`
- Calls to one external or internal endpoint fail together; downstream 502 errors and retries

## Common causes
- Certificate auto-renewal (cert-manager / ACME) failed silently
- Manually managed certificate was not renewed in time
- Client trust store is missing a new intermediate CA after renewal
- Server clock skew makes a valid certificate look expired

## Immediate mitigation
1. Confirm the dates on the failing endpoint:
   `openssl s_client -connect <host>:443 -servername <host> </dev/null 2>/dev/null | openssl x509 -noout -dates -subject -issuer`
2. If the certificate is yours, renew it. With cert-manager:
   `kubectl get certificates -A` and `kubectl describe certificate <name> -n <namespace>`
   Force renewal: `cmctl renew <name> -n <namespace>`
3. Reload the ingress / load balancer so it serves the new certificate.
4. If the certificate belongs to a partner, contact them immediately and fail over to a backup provider if one exists.
5. Check the system clock: `timedatectl status`.

## Root-cause fix
- Repair the renewal pipeline (DNS/HTTP challenge, issuer credentials, rate limits).
- Make sure the full chain (leaf + intermediates) is deployed.

## Prevention
- Alert 30, 14 and 7 days before any certificate expires (including third-party endpoints you depend on).
- Keep an inventory of certificates, their owners and their renewal method.
