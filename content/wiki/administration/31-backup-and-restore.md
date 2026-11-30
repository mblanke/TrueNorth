---
title: "Runbook: backup and restore"
parent: runbooks
tags: administration,runbooks,backup,restore
---

# Runbook: backup and restore

Full procedure: `docs/runbooks/backup-restore.md`, and section 3 of `docs/guides/06-operations-runbook.md` (the off-host copy, disaster recovery and the drill).

## Purpose

Protect the site against loss of the TrueNorth server or damaged data. Targets: RPO 24 hours (nightly backups, so anything written after the last good one is lost) and RTO 4 hours (rebuild, restore, verify). The drill measures your real figure.

## What a backup holds

The installer schedules a nightly backup at 02:17. It keeps daily, weekly and monthly copies (7, 4 and 12).

| In the backup | Protection |
|---|---|
| Every PostgreSQL database (TrueNorth, Keycloak, LRS) | Checksummed; **not encrypted** |
| Every MinIO bucket | Checksummed; **not encrypted** |
| The env file and every persisted secret | **Encrypted** to the backup escrow public key |
| The signed audit export archive | Copied, signatures verified |
| OpenSearch telemetry | A snapshot kept in a separate directory (copy both) |
| Moodle files, ARC² Studio runs | Only when those are installed |

Not backed up: Redis (a transient broker), and the installer's own site files. Keep a copy of the site files off the server; a rebuild needs them. The escrow **private** key is never on the server: it is held by its custodians.

Protect every copy of a backup like the live system: the data is not encrypted.

## When to use it

- Nightly: check it ran (every day).
- Before anything risky: run one by hand.
- After losing the server or corrupting data: restore.
- Quarterly: the restore drill.

## Steps

**Check last night's backup.** `tail -n 20 /srv/truenorth/logs/backup.log` ends with a success line and no `[ALERT]`, and the off-host copy ran.

**Run one by hand:**

```bash
cd /srv/truenorth/app
set -a; . /srv/truenorth/config/backup.env; set +a
scripts/backup/cron-backup.sh
```

**Rebuild after host loss (summary):**

1. Declare it, note the time, and make sure the old server is powered off. Two TrueNorth servers must never run at once.
2. Build the new server as at install, with the same name, address and certificate.
3. Restore the installer's site files and the release from the off-host copy.
4. Bring back the newest backup (or, for data corruption, the last one before it).
5. Restore the secrets first, with the escrow private key brought in only for this step, then take the key away.
6. Run the installer, which brings up an empty stack.
7. Run `scripts/backup/restore.sh <backup>` from `/srv/truenorth/app` with `backup.env` loaded. It verifies checksums, stops the application services, restores the databases, buckets, audit archive and telemetry, and starts the services.
8. Verify, record the times, and re-create the off-host copy.

You need before you start: the vault password, the escrow private key and the sudo password, all from the custodians.

## Exit codes

| Exit | Meaning |
|---|---|
| 1 | Failed; nothing kept |
| 3 | Data kept but no escrow: a restore would lose sealed credentials |
| 4 | Off-site upload failed |
| 5 | Telemetry snapshot failed (everything else kept) |
| 6 | Everything kept but the audit archive does **not** verify: treat as a security event |

## After a restore

Check counts of users and ranges, that recent classes and results are there, that Infrastructure discovers vCenter, and the deep health check. Everyone signs in again. A trust key enrolled or retired after the backup must be enrolled or retired again ([Enclave and result-transfer registry](wiki:administration/result-transfer-registry)). Restore a backup only into the **same enclave**: the same `tn_enclave_id` and classification level.

## The quarterly drill

Do the rebuild for real on the second management host in a maintenance window with no Students, then fail back to the original server. Never run a second copy beside production. Record the measured time against the 4-hour RTO.
