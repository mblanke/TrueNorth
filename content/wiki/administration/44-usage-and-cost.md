---
title: Usage and cost
tags: administration,usage,cost,rate-card
---

# Usage and cost

**Admin → Usage and cost** answers one question: what does each Student cost to run on the range? It is for administrators only (never Instructors, Observers or Students). An administrator sees their own organisation; the platform administrator also sees every organisation and can pick one.

It has two tabs: **Cost** and **Rate cards**.

## How the figures are made

- **Cost is the allocated size, not measured use.** A range is charged for the vCPU, RAM and VMs it was built with while its VMs run, and for disk while they exist. Measured load is not billed.
- **The ledger records time, not money.** Every change of a range's state is written to an append-only history. Prices are applied when the report is read, from the rate card in force at each moment, so changing a price never rewrites a past month.
- **What each state pays for:**

| Range state | Pays for |
|---|---|
| Provisioning, ready, running, stopping, starting, destroying | Compute and disk |
| Stopped | Disk only |
| Created, destroyed | Nothing |
| Failed | What it paid in its last settled state before the failed operation; nothing if it failed out of a build |

- **Disk** is the template's full size, because every clone is a full copy.
- **Who is charged** is decided when the report is read:
  - A self-serve lab: its Student.
  - A class range with one seat per Student: that Student.
  - A shared class range: split evenly over the roll call at each moment.
  - Anything else (bookings, exercises, ranges built by hand): an **Unattributed** line per organisation. It is never dropped.

## The Cost tab

The top panel shows the period's total, the number of Students, and a split of **Compute** and **Disk**. Depending on the grouping it may add **Unattributed**, **Highest Student**, **Per Student**, **Busiest month**, and **No rate card** with the hours that could not be priced.

Controls:

| Control | Choices |
|---|---|
| **Group by** | **Student**, **Course**, **Class**; the platform administrator also gets **Organisation** |
| **Period** | **This month**, **Last month**, **Last 7 days**, **Last 6 months** |
| **Organisation** | Platform administrator only: one organisation or **All organisations** |
| **Download CSV** | The table as currently grouped and dated |

**Last 6 months** adds **Cost per month** (a bar per month, compute and disk, with a marker where a rate card begins) and **Per organisation, per month**.

The table has **VM-hours**, **Compute**, **Disk** and **Total**, sortable by clicking a heading. Unattributed and similar lines sort last. Tags on a row:

| Tag | Meaning |
|---|---|
| **≈ approx.** | Part of the time predates the usage ledger, when a range is counted as running throughout, or a change was caught late by the hourly check. The rest is exact |
| **open** | A range is still built: its cost runs to now |
| **unpriced** | Hours with no rate card, counted but not priced |
| **size not known** | A range whose template declares no size is counted at 0 |

### Student drill-down

When grouped by Student, press a name to open a panel with that Student's cost, range by range: size, dates, **Running** hours, **Stopped, disk only** hours, which card priced it, and the range total. **Show every stretch** lists each interval with its dates and cost. **Close** hides the panel.

## The Rate cards tab

A **rate card** holds the prices: per vCPU-hour, per GB-RAM-hour, per GB-disk-month, per VM-hour (for licences; 0 if none), and a currency. The tab lists the platform default and each organisation's own cards, newest first, with **in force** on the current one.

**A card is never edited.** A new card takes over from its date. Cost already reported keeps the rates it was priced with: an interval that crosses a card's date is split, and each side pays its own card. An organisation's card replaces the platform default for that organisation.

1. **Rate cards → New rate card**. This needs the right to change prices (administrators).
2. Platform administrator only: choose **Applies to**, the platform default or one organisation. Other administrators price their own organisation.
3. Set **In force from**. For an administrator it must be now or later, so reported cost never changes. The platform administrator may choose a past date, which reprices reported cost from that date on.
4. Enter the four rates and the **Currency**, and a **Notes** line saying why they changed.
5. **Save rate card**. Adding a card is written to the audit log.

The optional **Work out rates from the hardware** helper turns hardware cost, years, running costs, expected use and capacities into suggested rates (**Use these rates**). It stores nothing.

### A scheduled card

A card dated in the future is shown as **scheduled**. To cancel one, press **Cancel** on its row. To put an organisation back on the platform default, use **Return to the platform default**: from the date you choose, it pays the default again, and its earlier cards and reported cost stay as they are. Without any platform default, time is counted but not priced and shows as **unpriced**.

## Related

- [Capacity and labs](wiki:administration/capacity-and-labs)
- [Audit and logs](wiki:administration/audit-and-logs)
