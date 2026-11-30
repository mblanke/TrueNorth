---
title: Health and status
parent: day-to-day
tags: administration,operations,health,alerts
---

# Health and status

## In the app

**Admin → Admin → System Health** shows three tiles: **API Status**, **Database** (Connected or Down) and **Version**, plus the **Email** card ([Email status](wiki:administration/email-status)). The **Services** tab opens the external consoles the site has configured; a console with no configured address is not shown.

The tab does not list every service. For a per-dependency view, use the checks below.

## Checks beyond the app

The platform operator runs these on the server; the commands are in `docs/guides/06-operations-runbook.md`.

| Check | What it tells you |
|---|---|
| Containers | Nothing `unhealthy`, `restarting` or `exited` |
| Per-dependency health | `https://<your-site>/api/health/deep` names each dependency's state |
| Readiness | `https://<your-site>/api/health/ready` names the failing dependency |
| Disk (below 80 percent) | The TrueNorth data disk has room |
| Certificate expiry (weekly) | The site's certificate is not close to expiry |

If a container is `Up` but its port answers nothing, it was restarted without its port mapping. Tell the platform operator; the fix is in `docs/guides/06-operations-runbook.md`.

## Alerts

Prometheus scrapes the services and Alertmanager routes what fires. **Out of the box, Alertmanager sends every alert to a null receiver**, so nobody is told. The installer's validation report warns about it ("ALERTS ARE NOT DELIVERED"). Until delivery is set up, ask the platform operator to read the firing alerts on the server (see `docs/guides/06-operations-runbook.md`). No firing alerts is good.

Delivery by email is turned on in the site's installer settings by the platform operator with `tn_alert_email_enabled` set to `true`, the recipient (`tn_alert_email_to`), sender (`tn_alert_email_from`), the relay (`tn_alert_smtp_host`, port 587, STARTTLS required) and the relay account (held by the site's custodians). Criticals are mailed at once and hourly while they fire; warnings are batched. After any change, the platform operator proves delivery with the installer's alert test: `SENT` means the relay accepted the message, so confirm that the FIRING and, about five minutes later, the RESOLVED message arrived.

### The alerts that matter most

| Alert | Severity | Fires when |
|---|---|---|
| `ApiHighErrorRate` | critical | API 5xx above 5 percent for 5 minutes |
| `CeleryDeadWorkers` | critical | a worker offline for 2 minutes |
| `StuckRanges` | critical | a range provisioning for more than 15 minutes |
| `OpenSearchClusterRed` | critical | cluster health red for 2 minutes |
| `OpenSearchClusterYellow` | warning | yellow for 15 minutes; ask the platform operator to re-run the installer's telemetry stage |
| `BackupFailed`, `BackupStale` | critical | no backup kept, or none good for more than 26 hours |
| `BackupIncomplete` | warning | backup kept data but exited 3, 5 or 6 |
| `AuditArchiveTampered` | critical | the signed audit archive does not verify: a security event |
| `BreakGlassAccountUsed` | critical | the local recovery account signed in. Expected only during planned recovery; otherwise an incident ([Incident](wiki:administration/incident)) |
| `DiskSpaceHigh` | warning | a filesystem above 80 percent for 10 minutes |
| `MoodleDown` | critical | the Moodle container is not running or unhealthy for 10 minutes |

For what to do on each alert, see the "Alert Response Procedures" in `docs/operations.md` in the repository, and the [Incident](wiki:administration/incident) runbook for the process around it. There is no WebSocket-connection alert: watch WebSocket trouble in the logs ([Audit and logs](wiki:administration/audit-and-logs)).

## Dashboards read "offline" everywhere

Prometheus is down, not the platform. Check the platform directly (System Health), then ask the platform operator to bring Prometheus back (see `docs/guides/06-operations-runbook.md`).
