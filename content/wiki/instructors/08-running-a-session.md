---
title: Running a session
parent: running-a-class
tags: instructor,class,session,console
---

## Before it starts

Check that **Sessions and ranges** shows the ranges **Ready** ([Ranges and teams](wiki:instructors/ranges-and-teams)). Tell the Students to open **My classes** and press **Join** during the session.

## What Students get

**Join** shows a Student their own range's accounts (or the shared range's, only while a collective session is under way).

- **Console.** On **My classes** each class has a **Console** button beside **Join**. It lists **Your machines**, only the machines the Student is handed accounts on. Pressing a machine opens that machine's console on the page: a live picture of its screen, with the Student's keyboard and mouse. The picture is relayed through TrueNorth. The Student's browser never connects to the range's hosts, so the site needs no firewall route from Students to them.
- Consoles open **during the session, from shortly before it starts** (the same lead time as the range build), not before. A shared range opens only once the session is under way.
- Opening a console is recorded and counts for attendance like pressing **Join**.
- A Student on a collective session reaches the shared range's Student machines, the same as every other Student there. Teams have no machines of their own.
- A Student's range shows **paused** on My classes while its machines are stopped, stopping or starting. Staff pages still say **ready**. Join waits until it is running again. To power the machines back on, use **Create → Authoring Studio → Ranges**, the **Start** icon on the range's row (it appears once the machines are stopped; the row then says **starting** until they run, and the Student can Join). Instructors may also call the API's `POST /ranges/{id}/stop` and `/start`.

## Your view of a range

Open it from **Create → Authoring Studio → Ranges** (click the range name). **Credentials → Show accounts** lists every account. Each password stays masked until you reveal it, and every reveal is audited. The same page has the range's operations, recovery and snapshots. Observers never see passwords. For how range accounts are handled, see [Range credentials](wiki:administration/range-credentials).

## Live Class

**Prepare & Operate → Ops Center**, or **Calendar → Events → {session} → Live Class**. It works per **exercise**, so you get it for collective sessions that run one. On the Calendar the **Live Class** button appears on every class session's details. On a session with no exercise it opens an Ops Center page asking you to select an exercise instead.

- It shows **Needs attention**, the **Roster** and a Student drawer with **Reset lab...**.
- **Message** and **Extend lab time** are not available yet.
- Individual sessions have no exercise, so no Live Class: use **Sessions and ranges** and the range pages.

## Live view of a session

For you, assistants, observers and admins. On **Classes → {class} → Sessions and ranges** each session row has a **Live** link, and so does the session's details on **Calendar → Events**. It lists every Student on the roll call with their machines (or their team and the shared range), the range's state, and **Last opened** ("Not yet" until they open it). It refreshes itself every 30 seconds. It is a status grid, not screenshots.

- **Lead, assistants and admins** get a button per machine, for **any** machine of the session's ranges. The button opens the machine's console on the page (the same console Students get) and works only while the session is under way (or in the lead time before it). Every console opened this way is audited (who, which machine, and whether it was opened as a Student, observer or staff console). Staff consoles never count as the Student's attendance.
- **Observers** (the class's own observer list, not every observer in the tenant) see the same grid. **By default they get the live status only**: the page says "Observers see the live status only: consoles are off for observers on this site". Your administrator can turn observer consoles on with the installer variable `tn_class_observer_consoles` (it sets `CLASS_OBSERVER_CONSOLES` on the API container). Where it is on, an observer may open consoles on the **Students' machines only**, and their console is view-only: keys, mouse and clipboard are not passed on.
- Observers never see range passwords.

Observers also see the calendar, roll call, sessions and ranges, attendance, close-out and Live Class, all read-only.

## Next

[Attendance](wiki:instructors/attendance).
