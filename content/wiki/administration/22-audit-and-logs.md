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
| `mfa_reset` | A second-factor reset done by the platform operators (see the platform operators' break-glass runbook in the repository, `docs/runbooks/break-glass.md`) |
| `break_glass_sign_in` | Signing in with the local recovery account |
| `acknowledgement_sign`, `acknowledgement_publish`, `acknowledgement_breakglass` | Signing or publishing the Rules of use, or the platform operators' recovery for them |
| `inprocess_session` | One row per user per run of the in-process recovery harness |
| `range_console_open` | Every class console grant: who, range, machine, VM, why. A Student's console open also counts as attendance evidence |
| `abandon_operation`, `force_release_lease` | Abandoning a range operation, force-releasing a worker lease ([Templates and ranges in operation](wiki:administration/templates-and-ranges-in-operation)) |

Exports of the Rules of use signatures and of Unit readiness are audited too.

The signed audit export is a separate record: a daily export, signed (Ed25519) and hash-chained, kept in the audit archive on the TrueNorth server. Each backup verifies it; if it does not verify, the backup exits 6 and the `AuditArchiveTampered` alert fires. Treat that as a security event; see [Backup and restore](wiki:administration/backup-and-restore) and [Incident](wiki:administration/incident).

## Service logs

Logs are each container's own. The API and workers write JSON lines, and Docker rotates them at 50 MB times 5 files. Reading them is done on the server by the platform operator: see `docs/guides/06-operations-runbook.md`. Tell the operator what to look for:

| What | Ask for |
|---|---|
| The API's recent log | The API's recent log lines |
| The API and the workers | The last 30 minutes of the API, provisioning and scenario workers |
| A range's provisioning | The provisioning worker's log for that range's id, last two hours |
| An exercise's events | The scenario worker's log for that exercise's id, last hour |

## Backup logs

The nightly backup log should end with a success line and no `[ALERT]`, and the off-host copy should have run. The platform operator reads these on the server (see `docs/runbooks/backup-restore.md`); backup alerts also reach the system log.
