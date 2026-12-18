---
title: Telemetry and the Ops Center
parent: overview
tags: telemetry,ops-center,search,live
---

# Telemetry and the Ops Center

Two screens under **Prepare & Operate** let staff watch a range: **Telemetry** for searching its events, and the **Ops Center** for running one exercise live.

## Telemetry

**Prepare & Operate → Telemetry** (the page is titled *Telemetry Explorer*). Open to instructors, range operators, observers and administrators; not Students. Range telemetry comes from the scenario injectors (synthetic records), the noise engine and the ingest API. Provisioning installs no sensor on range VMs.

1. Choose a **Range**.
2. Type a **Query** and press **Search**.
3. Read the charts (**Event volume over time**, **Event types**, **Top hosts**) and the table: Time, Type, Host, Src IP, Process, Detail, ATT&CK.
4. Turn on **Live refresh** to re-run the search every 10 seconds; it pauses while the tab is hidden.

A range-metrics event shows CPU, memory and VMs powered on. A figure the hypervisor did not report reads "Not reported", never 0%.

### Search syntax

The box takes a small closed language, not raw Lucene. Every term is ANDed.

| Form | Meaning | Example |
|---|---|---|
| `field:value` | exact value of one field | `event_type:dns_query` |
| `field:"two words"` | quoted value | `hostname:"ws 01"` |
| `field:prefix*` | value starts with (`*` only at the end) | `process_name:power*` |
| `field:*` | the field is present | `mitre_technique:*` |
| free text | words anywhere; `-word` excludes | `powershell -notepad` |

Refused with a reason: `OR` or `NOT` next to field terms, a wildcard anywhere but the end, regular expressions, fuzzy or proximity operators, and field names starting with `_`. Common fields: `event_type`, `hostname`, `username`, `source_ip`, `dest_ip`, `source_port`, `dest_port`, `protocol`, `action`, `severity`, `process_name`, `mitre_technique`.

| Purpose | Query |
|---|---|
| Phishing emails | `event_type:email_phish` |
| PowerShell execution | `event_type:process_exec process_name:powershell*` |
| DNS queries from one host | `event_type:dns_query hostname:ws-01` |
| New admin accounts | `event_type:identity_new_admin_user` |
| Lateral movement over RDP | `event_type:lateral_move dest_port:3389` |
| Events mapped to ATT&CK | `mitre_technique:*` |
| High-severity events, any host | `severity:high` |

Students use the same grammar when they submit detections inside a team exercise. Their queries run against the range's telemetry inside the exercise window and are kept as evidence for you to judge. Ground-truth labels on injected records are stored but cannot be queried.

## Ops Center

**Prepare & Operate → Ops Center** lists exercises; **Open Ops Center** opens one (also **Open in Ops Center** on a running or paused exercise's page). Instructors, range operators, observers and administrators can open it. Only roles that can create exercises (instructors, administrators) can write; the rest watch.

The header shows the exercise's state, **Elapsed** time, **Objectives achieved** and **Live viewers**, the people with the live view open, which is not attendance. **Exercise details** goes back to the exercise page.

### Live class

Above the collaboration tabs, the live class view shows:

- the **inject timeline** across the top;
- **Needs attention** lanes: **Lab or infrastructure** (not the Student's doing, and not counted against them) and **Not seen recently** (no detection or lab heartbeat lately; idle is not counted against anyone). A third lane, **Asked for help**, is empty until the intervention console exists;
- a sortable **Roster** with each Student's status (**Lab fault**, **Lab not ready**, **Not seen recently**, **No flags**) and score;
- a Student drawer: their lab state, objectives, detection submissions and, for a lab in a ready or active state, **Reset lab**, which asks for confirmation first. **Message** and **Extend lab time** are shown but not yet available.

The view refreshes about every 30 seconds.

### Annotations, shared commands and injects

- **Annotations**: add an observation, finding, recommendation or IOC with a severity from Info to Critical.
- **Shared commands**: share a command with an optional host tag.
- **Instructor** tab (writers only): **Send Inject** pushes a simulated event to all analysts. Types: Simulated Execution, DNS Spike, HTTP Burst, Email Phish or Custom, with a description. It is a simulated record; it runs nothing on a host.

Judging objectives is done on the exercise page, not here. See [Exercises](wiki:authoring/exercises) and [Judging team exercises](wiki:instructors/team-exercises-judged).

## 3D topology

A range's page and an exercise page have **Open 3D**, which opens the saved topology in 3D.
