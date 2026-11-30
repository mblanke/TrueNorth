---
title: "Runbook: on-call"
parent: runbooks
tags: administration,runbooks,on-call
---

# Runbook: on-call

Full procedure: `docs/runbooks/on-call.md`.

## Purpose

Say who is responsible for the platform at any hour, what counts as a page, and what the person on shift does at the start, during and at the end.

## The rota

- One primary and one secondary, weekly, handover Monday 09:00 local. Keep the rota where the team keeps its calendar, with names and contact numbers there, not in the repository.
- The primary acknowledges pages within 15 minutes (SEV1) or 1 hour (SEV2). The secondary takes over if the primary has not acknowledged in that time.
- After 30 minutes without progress on a SEV1, escalate to the platform lead, then the product owner.

## What pages

| Signal | Severity |
|---|---|
| API readiness failing for more than 5 minutes | SEV1 |
| PostgreSQL down (no alert ships for this: check `dc ps postgres`); OpenSearch red (`OpenSearchClusterRed`) | SEV1 or SEV2 |
| A backup exits non-zero, or no new backup in 26 hours (`BackupFailed`, `BackupStale`) | SEV3; SEV2 if two nights running; SEV1 if a datastore is degraded |
| The nightly backup drill in CI failed | SEV3 (the scripts or compose file changed under them) |
| Disk above 80 percent on `/srv/truenorth` | SEV2 |

Alertmanager routes everything to a null receiver out of the box: wire it into your paging, or nobody is paged ([Health and status](wiki:administration/health-and-status)).

## Start of shift

1. Read the previous handover note and any open incident.
2. Check last night's backup exists and that the alert count in `/srv/truenorth/logs/backup.log` did not grow.
3. Look at the Grafana "TrueNorth Range - Overview": error rate, queue depth, disk.
4. Confirm you can reach the server, the vault (installer secrets) and the escrow key custodian.

## During the shift

- Follow [Incident](wiki:administration/incident) for anything paged.
- Planned changes go through [Upgrade](wiki:administration/upgrade).
- Do not run the backup drill script on the production server; it is for CI and workstations.

## Communication

- **Users:** the platform banner or course announcement channel. SEV1: within 15 minutes, then every 30. Say what is affected, what Students and instructors should do, and the next update time.
- **Team:** the incident channel, one thread per incident; the incident commander posts the timeline.
- **Planned work:** announce 2 working days ahead with the window and what is unavailable.

## Handover

Write: open incidents and their state, anything changed during the shift (with times), any backup that did not complete, and anything the next person must do or watch.
