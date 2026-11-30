---
title: Day to day
tags: administration,operations,routine
---

# Day to day

This section is for whoever runs TrueNorth after it is installed: the platform administrator and the range operators who look after the TrueNorth server, vCenter and the network. It assumes the site was installed with the install guide, with the installer checkout in `~/truenorth` on the TrueNorth server and the site inventory in `~/truenorth/install/inventory/site.yml`.

## The `dc` helper

Commands on these pages use `dc`, a shell helper on the TrueNorth server:

```bash
dc() { docker compose -f /srv/truenorth/app/infra/platform/docker/compose.prod.yml \
                      --env-file /srv/truenorth/config/.env.production "$@"; }
```

Never stop processes by matching a pattern against command lines: the pattern also matches your own shell and whatever else has it in its command line. Stop a service with `dc stop <service>`, a process by its PID.

## Daily (about five minutes)

| Check | Where |
|---|---|
| The system is healthy | **Admin → Admin → System Health**, and `dc ps`: [Health and status](wiki:administration/health-and-status) |
| No alert is firing | Read alerts on the server: [Health and status](wiki:administration/health-and-status) |
| Last night's backup succeeded and was copied off the host | [Backup and restore](wiki:administration/backup-and-restore) |
| Session approvals | **Awaiting approval**: [Approving class sessions](wiki:administration/approving-sessions) |

## Weekly

| Check | Where |
|---|---|
| Disk below 80 percent; certificate expiry | [Health and status](wiki:administration/health-and-status) |
| AD status sync: last night's run and what it found | **Admin → Users → AD Sync**: [AD status sync](wiki:administration/ad-status-sync) |
| Feeds: each source's last pull or import, no error | **Calendar → Content → Feeds**: [Content feeds](wiki:administration/content-feeds) |
| Stale content | [Content calendar and the review clock](wiki:administration/content-calendar-and-review) |

Containers restart on their own after a server reboot. After any reboot, still check `dc ps` and System Health.

## Quarterly and per release

| When | Do | Page |
|---|---|---|
| Quarterly | The restore drill; confirm the escrow key custodians and that the vault password is still held | [Backup and restore](wiki:administration/backup-and-restore) |
| Each release | Upgrade, with a rollback plan | [Upgrade](wiki:administration/upgrade) |

## The pages in this section

- [Health and status](wiki:administration/health-and-status): System Health, alerts, disk and certificates.
- [Audit and logs](wiki:administration/audit-and-logs): the audit log and where service logs are.
- [Capacity and labs](wiki:administration/capacity-and-labs): the cluster load, bookings and labs.
- [Templates and ranges in operation](wiki:administration/templates-and-ranges-in-operation): golden images, stuck ranges, the isolation check.
- [Common problems](wiki:administration/common-problems): symptom, cause, fix.
- [Runbooks](wiki:administration/runbooks): backup, upgrade, key rotation, break-glass, incident, on-call.

## Quick checklist

**Daily:** System Health green; no firing alert; `dc ps` clean; backup log clean and the off-host copy log ends with `done`.
**Weekly:** disk below 80 percent and the certificate expiry date noted; AD Sync panel read; Feeds panel without errors.
**Quarterly:** restore drill done and failed back; escrow custodians and vault password confirmed.
**Each upgrade:** release notes read; window agreed; last backup off the host.
