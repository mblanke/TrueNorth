---
title: "Runbook: backup and restore"
parent: runbooks
tags: administration,runbooks,backup,restore
---

# Runbook: backup and restore

This is done on the server by the platform operator: see `docs/runbooks/backup-restore.md`, and section 3 of `docs/guides/06-operations-runbook.md` (the off-host copy, disaster recovery and the drill).

## Purpose

Protect the site against loss of the TrueNorth server or damaged data. Targets: RPO 24 hours (nightly backups, so anything written after the last good one is lost) and RTO 4 hours (rebuild, restore, verify). The drill measures your real figure.

## What a backup holds

A backup runs every night and keeps daily, weekly and monthly copies (7, 4 and 12).

| In the backup | Protection |
|---|---|
| Every PostgreSQL database (TrueNorth, Keycloak, LRS) | Checksummed; **not encrypted** |
| Every MinIO bucket | Checksummed; **not encrypted** |
| The platform's settings and persisted secrets | **Encrypted** to the site's backup escrow key |
| The signed audit export archive | Copied, signatures verified |
| OpenSearch telemetry | A snapshot kept separately (both are copied) |
| Moodle files, ARC² Studio runs | Only when those are installed |

Not backed up: Redis (a transient broker), and the installer's own site files, which the platform operator keeps a copy of off the server because a rebuild needs them. The escrow **private** key is never on the server: the site's custodians hold it.

Protect every copy of a backup like the live system: the data is not encrypted.

## When to use it

- Nightly: check it ran (every day).
- Before anything risky: the platform operator runs one by hand.
- After losing the server or corrupting data: restore.
- Quarterly: the restore drill.

## Who does what

The platform operator runs backups and restores. An in-app administrator's part is to ask, each morning, whether last night's backup succeeded and was copied off the host, and to watch for the `BackupFailed`, `BackupStale` and `BackupIncomplete` alerts ([Health and status](wiki:administration/health-and-status)).

## The phases of a rebuild after host loss

In words, in order:

1. Declare it, note the time, and make sure the old server is powered off. Two TrueNorth servers must never run at once.
2. Build the new server as at install, with the same name, address and certificate.
3. Restore the installer's site files and the release from the off-host copy.
4. Choose the newest backup (or, for data corruption, the last one before it).
5. Restore the secrets first, with the escrow key brought in only for this step and taken away afterwards.
6. Run the installer, which brings up an empty stack.
7. Restore the backup: it verifies checksums, stops the application services, restores the databases, buckets, audit archive and telemetry, and starts the services again.
8. Verify, record the times, and re-create the off-host copy.

The custodians supply the secrets this needs; no page here states them.

## Backup results

The operator reports a backup's result as an exit code:

| Exit | Meaning |
|---|---|
| 1 | Failed; nothing kept |
| 3 | Data kept but no escrow: a restore would lose sealed credentials |
| 4 | Off-site upload failed |
| 5 | Telemetry snapshot failed (everything else kept) |
| 6 | Everything kept but the audit archive does **not** verify: treat as a security event |

## After a restore

Check counts of users and ranges, that recent classes and results are there, that Infrastructure discovers vCenter, and the deep health check. Everyone signs in again. A trust key enrolled or retired after the backup must be enrolled or retired again ([Enclave and result-transfer registry](wiki:administration/result-transfer-registry)). Restore a backup only into the **same enclave**: the same enclave id and classification level.

## The quarterly drill

Do the rebuild for real on the second management host in a maintenance window with no Students, then fail back to the original server. Never run a second copy beside production. Record the measured time against the 4-hour RTO.
