---
title: Templates and ranges in operation
parent: day-to-day
tags: administration,operations,ranges,templates,golden-images
---

# Templates and ranges in operation

## Golden templates

Golden templates are built and proven at a test site, ported to each site with their build record, then promoted. When the test site promotes a new build, repeat the port. The steps are in [Golden images](wiki:administration/golden-images); the exact commands are in `docs/guides/06-operations-runbook.md` (section 4).

Content (courses, range templates, scenarios, exercise templates) moves as a signed bundle: [Content calendar and the review clock](wiki:administration/content-calendar-and-review). Other ways in:

| Content | How |
|---|---|
| Range templates, without the proof | The YAML file: Range Designer → **Import YAML** (validated before saving) |
| Courses built with the Course Studio | **Upload release** in the Course Studio |
| The repository's shipped curriculum | Loaded by the installer as drafts when `tn_load_shipped_content: true`; publish what the site uses. Off by default: a production site starts with an empty catalogue |

## A stuck range

A range in `provisioning` for more than 30 minutes (alert `StuckRanges` fires at 15) may have lost its worker. Open the range's page. It shows **Operations** (what was asked of the range and its outcome) and **Worker lease and recovery**.

Each provision, destroy, stop, start and restore holds a **lease** on the range while it acts: one execution at a time. A dead worker's lease expires on its own within `RANGE_LEASE_SECONDS` (default 180 seconds).

1. Check what the worker is doing: `dc exec worker-provision celery -A worker.celery_app inspect active`, and its log: `dc logs --since 2h worker-provision | grep <range-id>`.
2. If the task is still running, wait, or check vCenter for resource limits.
3. If the worker died or the task was lost, press **Abandon** on the in-flight operation (needs the destroy permission; audited as `abandon_operation`). The range becomes `failed`. A new provision is refused for a short time (the message says how long) while the lease lapses.
4. If the range has VMs recorded, or VMs the dead build left exist in vCenter, destroy the range (and remove any unrecorded VMs by hand). Otherwise provision again.
5. **Force-release lease** is offered only when the API can prove nothing is running. It is for a hung worker's abandoned operation, is for admins only, is audited (`force_release_lease`), and requires a reason. Confirm in vCenter that nothing for this range is still running first. If that worker was in fact running, destroy the range before building it again.

Never reset a range's state in the database: it leaves the operation and lease in place, and never purge the queues to fix a stuck range. **Abandon range** (platform administrators only) is for a failed range whose destroy cannot succeed.

**Emergency teardown** (admins) tears a range down now, even during a maintenance window. The reason is audited and recorded on the range's certification record.

The full lease behaviour is in the "Range Leases, Abandon and Recovery" section of `docs/operations.md`.

## The range isolation check

Every range that becomes ready is probed for isolation. The result is on the range's **Certification** card, under "Isolation evidence per zone". `tn_range_isolation_check` decides what a bad result does:

| Mode | Effect |
|---|---|
| `warn` (as installed) | The verdict is recorded on the certification record and lowers it; the range still builds |
| `enforce` | A range not proven isolated fails and is powered off |

It stays `warn` until the network team signs off the isolation model. A zone with no VM able to probe shows "No probe VM": add a small, single-homed `probe: true` VM to that zone of the range template, check it with **Validate** in the template editor, then press **Save Changes**. **Probe again** re-runs the probe. Change to `enforce` in the site inventory and [re-run the installer](wiki:administration/first-day) after the sign-off, and record who signed and when.

## Placement and port mirroring

SOC ranges copy traffic to their sensors with port mirroring. If a sensor sees traffic only from VMs on its own host and the switch cannot turn MAC learning off, place each range on one host: `tn_vsphere_placement: per-range-host` in the site inventory, then re-run the installer.

## Cutting a Student off during a session

See [Common problems](wiki:administration/common-problems).
