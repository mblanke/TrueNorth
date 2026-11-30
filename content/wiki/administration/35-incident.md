---
title: "Runbook: incident response"
parent: runbooks
tags: administration,runbooks,incident
---

# Runbook: incident response

Full procedure: `docs/runbooks/incident.md`. Alert-specific steps are in `docs/operations.md`, "Alert Response Procedures".

## Purpose

The process around an alert or an outage: classify, look before fixing, stabilise, communicate, recover, review.

## Severity

| Sev | Meaning | Examples | Response |
|---|---|---|---|
| SEV1 | Training stopped for everyone, or data at risk | API down; PostgreSQL down or corrupt; secrets exposed; backups failing and a datastore degraded | Page now, all hands, updates every 30 minutes |
| SEV2 | A major function down, workaround exists | Provisioning failing; Keycloak login failing for one group; telemetry or scoring stalled | Page in hours, updates hourly |
| SEV3 | Degraded, few users | One worker queue backed up; a dashboard broken; a nightly backup failed once | Next business day |

When in doubt, pick the higher severity and lower it later.

## The first 15 minutes

1. **Acknowledge** and open an incident record (date, severity, incident commander = you).
2. **Look, do not fix yet** (use the `dc` helper from [Day to day](wiki:administration/day-to-day)):

   ```bash
   dc ps                                     # anything restarting/unhealthy?
   curl -fsS https://<your-site>/api/health/deep # per-dependency status
   dc logs --since 30m api worker-provision worker-scenario | tail -200
   df -h /srv/truenorth                      # full data disk is a common root cause
   journalctl -t truenorth-backup --since -2d
   ```

3. **Stabilise** with the smallest reversible action (restart one service, take the edge out of the pool with `dc stop nginx`). Write every action and its time in the record.
4. **Protect data before risky actions.** Before anything that touches a datastore, take a backup if PostgreSQL is still readable.
5. **Communicate** ([On-call](wiki:administration/on-call)).

## Common decisions

| Situation | Action |
|---|---|
| Data loss or corruption | Stop the writers (`dc stop api worker-provision worker-scenario worker-telemetry`), pick the last good backup, restore ([Backup and restore](wiki:administration/backup-and-restore)). State the data-loss window in the record. |
| Bad release | Code rollback first; data rollback only if a migration damaged data ([Upgrade](wiki:administration/upgrade)) |
| Secret exposed | SEV1. Rotate ([Key rotation](wiki:administration/key-rotation)), check documents and backups for copies, record who could have seen it |
| Stuck jobs or inconsistent state | The lease procedure in [Templates and ranges in operation](wiki:administration/templates-and-ranges-in-operation) |

## Close

1. Confirm recovery: deep health green, a small range provisions, a Student can sign in and open a course, the next backup succeeds.
2. Within 5 working days, hold a blameless review: timeline, impact (who, how long, data lost), root cause, what made it worse, actions with owners. Fix a wrong runbook step in the same week.
