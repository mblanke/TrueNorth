---
title: Health and status
parent: day-to-day
tags: administration,operations,health,alerts
---

# Health and status

## In the app

**Admin → Admin → System Health** shows three tiles: **API Status**, **Database** (Connected or Down) and **Version**, plus the **Email** card ([Email status](wiki:administration/email-status)). The **Services** tab opens the external consoles the site has configured; a console with no configured address is not shown.

The tab does not list every service. For a per-dependency view, use the commands below.

## On the TrueNorth server

Use the `dc` helper from [Day to day](wiki:administration/day-to-day).

| Check | Command |
|---|---|
| Containers: nothing `unhealthy`, `restarting` or `exited` | `dc ps` |
| Per-dependency health | `curl -fsS https://<your-site>/api/health/deep` |
| Readiness names the failing dependency | `curl -s https://<your-site>/api/health/ready` |
| Disk (below 80 percent) | `df -h / /srv/truenorth` |
| Certificate expiry (weekly) | `openssl x509 -enddate -noout -in /srv/truenorth/tls/truenorth.crt` |

If a container is `Up` but its port answers nothing, it was restarted without its port mapping: `dc up -d --force-recreate <service>`.

## Alerts

Prometheus scrapes the services and Alertmanager routes what fires. **Out of the box, Alertmanager sends every alert to a null receiver**, so nobody is told. The installer's validation report warns about it ("ALERTS ARE NOT DELIVERED"). Until delivery is set up, read firing alerts on the server:

```bash
docker exec tn-alertmanager amtool --alertmanager.url=http://localhost:9093 alert query
```

Empty output is good.

Delivery by email is turned on in the installer with `tn_alert_email_enabled: true`, the recipient (`tn_alert_email_to`), sender (`tn_alert_email_from`), the relay (`tn_alert_smtp_host`, port 587, STARTTLS required) and the relay account in the vault. Criticals are mailed at once and hourly while they fire; warnings are batched. After any change, prove delivery with the installer's alert-test playbook (`playbooks/alert-test.yml`): `SENT` means the relay accepted the message, so confirm that the FIRING and, about five minutes later, the RESOLVED message arrived.

### The alerts that matter most

| Alert | Severity | Fires when |
|---|---|---|
| `ApiHighErrorRate` | critical | API 5xx above 5 percent for 5 minutes |
| `CeleryDeadWorkers` | critical | a worker offline for 2 minutes |
| `StuckRanges` | critical | a range provisioning for more than 15 minutes |
| `OpenSearchClusterRed` | critical | cluster health red for 2 minutes |
| `OpenSearchClusterYellow` | warning | yellow for 15 minutes; re-run the installer's telemetry stage (`playbooks/70-telemetry.yml`) |
| `BackupFailed`, `BackupStale` | critical | no backup kept, or none good for more than 26 hours |
| `BackupIncomplete` | warning | backup kept data but exited 3, 5 or 6 |
| `AuditArchiveTampered` | critical | the signed audit archive does not verify: a security event |
| `BreakGlassAccountUsed` | critical | the local break-glass account signed in. Expected only during planned recovery; otherwise an incident ([Incident](wiki:administration/incident)) |
| `DiskSpaceHigh` | warning | a filesystem above 80 percent for 10 minutes |
| `MoodleDown` | critical | the Moodle container is not running or unhealthy for 10 minutes |

For what to do on each alert, see the "Alert Response Procedures" in `docs/operations.md` in the repository, and the [Incident](wiki:administration/incident) runbook for the process around it. There is no WebSocket-connection alert: watch WebSocket trouble in the logs ([Audit and logs](wiki:administration/audit-and-logs)).

## Dashboards read "offline" everywhere

Prometheus is down, not the platform. Check the platform directly (System Health, `dc ps`), then `dc up -d prometheus`.
