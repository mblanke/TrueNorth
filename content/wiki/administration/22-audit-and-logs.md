---
title: Audit and logs
parent: day-to-day
tags: administration,operations,audit,logs
---

# Audit and logs

## The audit log in the app

**Admin → Admin → Audit Log** lists actions on tenants, users and content. Columns: **Time**, **Action**, **Resource**, **Resource ID** and **User ID** (both shortened to eight characters) and **Detail**. **Refresh** reloads it. Every change an administrator makes is audited under their name.

Things you will see there, and what raises them:

| Audit action | Raised by |
|---|---|
| `roll_call_domains_set` | Changing the roll-call domains |
| `mfa_reset` | The break-glass second-factor reset ([Break-glass](wiki:administration/break-glass)) |
| `break_glass_sign_in` | Signing in with the local break-glass account |
| `acknowledgement_sign`, `acknowledgement_publish`, `acknowledgement_breakglass` | Signing or publishing the Rules of use, or the recovery path for them |
| `inprocess_session` | One row per user per run of the in-process recovery harness |
| `range_console_open` | Every class console grant: who, range, machine, VM, why. A Student's console open also counts as attendance evidence |
| `abandon_operation`, `force_release_lease` | Abandoning a range operation, force-releasing a worker lease ([Templates and ranges in operation](wiki:administration/templates-and-ranges-in-operation)) |

Exports of the Rules of use signatures and of Unit readiness are audited too.

The signed audit export is a separate record: a daily export, signed (Ed25519) and hash-chained, kept in the audit archive on the TrueNorth server. Each backup verifies it; if it does not verify, the backup exits 6 and the `AuditArchiveTampered` alert fires. Treat that as a security event; see [Backup and restore](wiki:administration/backup-and-restore) and [Incident](wiki:administration/incident).

## Service logs

Logs are each container's own. The API and workers write JSON lines. Docker rotates them at 50 MB times 5 files. Use the `dc` helper from [Day to day](wiki:administration/day-to-day).

| What | Command |
|---|---|
| The API's recent log | `dc logs --tail 200 api` |
| The API and the workers, last 30 minutes | `dc logs --since 30m api worker-provision worker-scenario \| tail -200` |
| A range's provisioning, last two hours | `dc logs --since 2h worker-provision \| grep <range-id>` |
| An exercise's events | `dc logs --since 1h worker-scenario \| grep <exercise-id>` |

## Backup logs

- The nightly backup log: `tail -n 20 /srv/truenorth/logs/backup.log` should end with a success line and no `[ALERT]`.
- Backup alerts also go to the system log with the tag `truenorth-backup`: `journalctl -t truenorth-backup --since -2d`.
- The off-host copy log: `sudo tail -n 5 /var/log/tn-offhost-copy.log`.
