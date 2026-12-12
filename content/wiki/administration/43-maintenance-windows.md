---
title: Maintenance windows
tags: administration,maintenance,ranges,schedule
---

# Maintenance windows

A **maintenance window** is a period in which TrueNorth refuses to build, reset or destroy the ranges it covers, so you can upgrade the hypervisor or storage underneath them without a range changing state halfway. The policy side (what the over-capacity setting does, how bookings behave) is in [Capacity policy and maintenance windows](wiki:administration/capacity-and-maintenance). This page is about the **Admin → Maintenance windows** screen.

## Who can open it

Administrators only. The menu entry needs both the right to read the schedule and the administrator's range right, and the same right is needed to create, change or delete a window. Anyone else who can see ranges meets a window only as a banner on **Ranges** and **Schedule**, and as the refusal message.

## What a window holds back

While a window is **In effect**, for the ranges it covers:

| Refused (409, with the window's reason and end time) | Never refused |
|---|---|
| Provisioning (every build: ranges, batches, exercises, the scheduler clock, labs) | Automated cleanup |
| Resetting a lab, and restoring a snapshot | A booking's teardown when the booking ends |
| A person's normal destroy | The nightly canary tearing down its own range |
| | An emergency teardown by an administrator |
| | Cleanup of a failed build and Student lab teardown |

The refusal names the window's reason and when it ends, and tells the caller an administrator can tear a range down in an emergency. A booking made across a window is still accepted, with a warning; the range is not built while the window is in effect and is built at the scheduler's first tick after it ends, if the session has not ended.

## The list

Columns: **When** (start to end, in your browser's time zone, shown in the subtitle), **Reason**, **Covers**, **Status** and, for windows you may change, **Edit** and **Delete**. **Status** is **Upcoming**, **In effect** or **Ended**. Ended windows are hidden until you tick **Show windows that have ended**. The list shows your organisation's windows and any platform-wide ones.

## Create a window

1. **Admin → Maintenance windows → New window**.
2. **Reason (shown in every refusal)**: at least 3 characters, up to 500. Write what a Student or Instructor needs to read, for example the work being done.
3. **Starts** and **Ends**: the end must be after the start. The form starts on the next hour with a two-hour length.
4. **Covers**: **All ranges**, **Specific ranges** (choose at least one) or **Ranges with tags** (comma-separated; they match the top-level tags of a range template, not a VM's own tags).
5. Press **Save**.

At most 50 windows that have not ended may exist for one organisation at once; delete or shorten one first. Every create, change and delete is written to the audit log with what the window was.

## Scope

| Covers | Effect |
|---|---|
| **All ranges** | Every range of the organisation, and it also holds back a lab that has no range yet |
| **Specific ranges** | Only the ranges you chose |
| **Ranges with tags** | Ranges whose template declares one of the tags |

A window set for **Specific ranges** or **Ranges with tags** does not hold back a range that does not exist yet.

## The platform-wide window

The platform administrator also sees **Every organisation (platform-wide)** on the new-window form. A platform-wide window covers every organisation's ranges. Two limits:

- Only the platform administrator can create, edit or delete one; other administrators see it listed (marked **all organisations**) without edit buttons.
- Whether a window is platform-wide is fixed when it is created. To change it, delete the window and make another.

## Bypass: emergency teardown

A range that must come down during a window is torn down with **Emergency teardown** on the range's own page (administrators only). It asks for a mandatory reason, repeats the range's identity as a confirmation, is audited, and is written to the range's certification record as an override. A range that belongs to a Student's lab session cannot be torn down this way: end the lab session instead, which always runs.

## Related

- [Capacity policy and maintenance windows](wiki:administration/capacity-and-maintenance)
- [Templates and ranges in operation](wiki:administration/templates-and-ranges-in-operation)
- [Infrastructure](wiki:administration/infrastructure)
