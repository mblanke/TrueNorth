---
title: Capacity and labs
parent: day-to-day
tags: administration,operations,capacity,labs,schedule
---

# Capacity and labs

## The cluster this week

For range ops, **Prepare & Operate → Schedule** opens **Cluster this week**:

- **Load by hour** is a heat table of the percentage of the tightest resource, per day and hour. Load is committed by bookings, build and teardown time included, and running ranges count too, booked or not.
- **Bookings** lists the week's bookings; use the arrows to move week by week.
- **Awaiting approval** is where you decide class sessions ([Approving class sessions](wiki:administration/approving-sessions)).
- **Scheduler clock** lists the next builds and teardowns. A chip says whether each is kept.
- The page states its supply. When it says the totals are the environment fallback, host discovery has not yet reported capacity.

**Admin → Infrastructure → Overview** shows CPU, Memory and Storage gauges for the cluster and how many hosts are reporting.

## What to do when it does not fit

The **Over-capacity policy** decides: under **Block** a booking or approval that does not fit is refused for everyone; under **Warn** it goes through with the reasons shown and logged. Only the platform administrator changes it. See [Capacity policy and maintenance windows](wiki:administration/capacity-and-maintenance).

When a session does not fit, the approval panel shows the reasons and the next free slot. You can use **Propose time** to offer another slot, or the instructor can pick a smaller range.

## Labs

- Self-serve labs start only from a Moodle "Start lab" activity ([Moodle (optional)](wiki:administration/moodle-optional)).
- A lab that does not fit is always refused, whatever the over-capacity policy.
- During a maintenance window, Student lab cleanup still runs.
- For class ranges that are stuck or need tearing down, see [Templates and ranges in operation](wiki:administration/templates-and-ranges-in-operation).

## Usage and cost

For who used what, and what it cost, see [Usage and cost](wiki:administration/usage-and-cost). To look at hosts, datastores and networks, see [Infrastructure](wiki:administration/infrastructure).

## Disk on the TrueNorth server

Keep the TrueNorth data disk below 80 percent. When it grows, the platform operator finds what grew, lowers `tn_backup_max_total_gb` (set in the site's installer settings) or copies old pre-upgrade backups off and removes them, and removes the images of releases no longer installed. If it stays high, the VM's disk is grown. This is done on the server by the platform operator: see `docs/runbooks/backup-restore.md` and `docs/runbooks/upgrade.md`.
