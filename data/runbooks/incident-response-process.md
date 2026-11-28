# Incident Response Process and Severity Matrix

## Severity levels
- **P1 - Critical:** customer-facing outage, data loss risk or revenue impact. Page on-call immediately, incident commander required, updates every 30 minutes.
- **P2 - High:** major degradation of a key service or a workaround is needed. Respond within 30 minutes.
- **P3 - Medium:** partial or minor impact, limited users affected. Respond within business hours.
- **P4 - Low:** no user impact; track as a normal ticket.

## Roles
- **Incident commander:** coordinates, decides, owns communication.
- **Operations lead:** runs the technical investigation and mitigation.
- **Communications lead:** posts stakeholder and status-page updates.

## Process
1. Detect and declare the incident; open a Jira ticket and a Slack incident channel.
2. Mitigate first (stop customer impact), then fix the root cause.
3. Record a timeline with evidence while you work.
4. Verify recovery against SLOs for at least 15 minutes before closing.
5. Hold a blameless post-incident review within 5 business days and track the action items.

## Safety rules
- Get a second engineer's approval before destructive actions (deleting data, dropping slots, force restarts of databases).
- Never paste secrets, tokens or customer personal data into tickets or chat.
