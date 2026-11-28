# Runbook: Disk Space Exhaustion

## Symptoms
- `No space left on device`, `ENOSPC`, `could not extend file`, `could not write to file pg_wal`
- Database writes fail (PostgreSQL SQLSTATE 53100), APIs return 500 on write paths
- Node or volume disk usage above 95%

## Common causes
- Log rotation broken, so application or database logs grow without limit
- PostgreSQL WAL piling up because of an inactive replication slot or failing archiving
- Temporary files, core dumps or old backups left on the volume
- Legitimate data growth without capacity planning

## Immediate mitigation
1. Find what is using space: `df -h` then `du -xh /var --max-depth=2 | sort -rh | head -20`.
2. Free space safely: compress or delete *rotated* logs (`*.log.1`, `*.gz`) and temp files.
   **Never delete files inside the PostgreSQL data directory or `pg_wal` by hand.**
3. For WAL growth, check replication slots:
   `SELECT slot_name, active, pg_size_pretty(pg_wal_lsn_diff(pg_current_wal_lsn(), restart_lsn)) FROM pg_replication_slots;`
   Drop a confirmed-dead slot: `SELECT pg_drop_replication_slot('<slot>');`
4. Expand the persistent volume if the storage class allows it.

## Root-cause fix
- Repair logrotate (`logrotate -d /etc/logrotate.conf` to dry-run) and ship logs off the node.
- Fix WAL archiving or remove unused replication slots.

## Prevention
- Alert at 80% and 90% usage, plus a "disk full in 4 hours" prediction alert.
- Set retention policies for logs, backups and temp files.
