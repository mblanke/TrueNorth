---
title: Roll call
parent: running-a-class
tags: instructor,class,students
---

## Open it

**Prepare & Operate → Classes**. Classes is one page: a class has no page of its own to click through to. Press **Roll call** on the class's card, and the class's **Roll call**, **Attendance**, **Sessions and ranges** and **Close-out** cards all appear below the list. They are hidden until a class is selected. (The calendar's **Roll call** link on a session opens the same page with the class already selected.)

## Add Students

1. Paste the Students' email addresses into **Paste Students' email addresses** (one per line, or separated by commas), then press **Add**. Or use **upload a CSV** with an `email` column.
2. A summary line says what happened: added, already on it, refused (with the reason), not email addresses, not emailed, or awaiting approval.

**Being on the roll call is the approval.** A Student signs in with their AD account, and their AD email is matched to the roll call, so enter the address on the Student's AD account, not a personal one. They go straight in as a Student of your tenant, enrolled on the course. There is no Request access and no waiting.

## Onboarding emails

A Student with no TrueNorth account yet is emailed "You are on the roll call for {class}" when you add them. If they still haven't signed in, they get one reminder the day before the class starts: "Reminder: {class} starts tomorrow".

- "The day before" is the day on the site's calendar: the site time zone (`tn_site_timezone`, set by the administrator at install), else the host's own zone, else UTC. It can still look a day off if you are in another zone.
- You may send at most 100 such emails a day. Anything over that is listed as "not emailed".
- A Student you **remove and add again** is treated as new: emailed again, and only a notice sent after the re-add can cost them their seat.

> **If email is off** you see: "Email is not configured on this server: no email will be sent to the Students you add. Tell them to sign in to TrueNorth themselves." Do that, and get them signed in **before** the first session. A Student nobody could notify keeps their seat ([The day before](wiki:instructors/day-before)), but they still have to sign in to attend.

## Statuses

| Status | Meaning |
|---|---|
| **Invited** | On the roll call, not signed in yet |
| **Signed in** | Has an account and is admitted |
| **Awaiting approval** | Added after approval when the sessions had no room; an approver decides |
| **Lost seat** | Not signed in by 2 hours after the start |
| **Removed** | Taken off. This includes an addition the approver rejected: the row then says "rejected: {reason}". |

A **Lost seat** row says "not signed in by {time}". A row that says "not notified — seat kept" means the Student was never actually notified, so the seat was not taken. There is no **Ready** status.

## Common refusals

- The address is not in your organisation's roll-call domains.
- It belongs to a deactivated or staff account ("a roll call holds Students only").
- The Student lost their seat ("reinstate them from the roll call instead").

If every add is refused, no domains are set yet: ask your administrator.

## Remove

**Remove** takes a Student off at any time. Their own range is torn down and their seat freed.

## Next

[Students sign the Rules of use](wiki:instructors/rules-of-use), then [book the sessions](wiki:instructors/book-sessions).
