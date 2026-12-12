---
title: Exercises, scoring and the AAR
parent: running-a-class
tags: instructor,exercise,scoring,aar,telemetry
---

Reference for the exercise side of a collective session. How objectives are credited is on its own page: [Team exercises are judged by you](wiki:instructors/team-exercises-judged).

## Exercise states

`pending` then `running` and `paused` (back and forth) then `completed`, or `cancelled` before it starts. Paused time still counts towards the scenario's duration.

- **Create:** **Exercises → New Exercise**, with **Name**, **Range** and **Scenario**.
- **Run:** **Start**, **Pause**, **Resume** and **Complete** in the Exercises list, or **Provision & Run (simulated)** on the exercise's page. The exercise completes on its own when the scenario's duration has passed. Achieving every objective doesn't end it.
- **Injects:** every injector except the Greyspace breadcrumb writes **synthetic telemetry**, not real activity.

## Scoring

There is one score per exercise: points earned out of points available. There are no rating bands and no team scores. Objectives are credited by an instructor in **Review → Scoring & AAR**: see [Team exercises are judged by you](wiki:instructors/team-exercises-judged).

## The after-action report (AAR)

- **Generate AAR** after the exercise ends, from the Exercises list or from **Scoring & AAR** (it reads **Regenerate AAR** once one exists). **Download AAR PDF** is in the Exercises list. The report covers the exercise, scores, objectives with evidence, injects, timeline and participants.
- On **Scoring & AAR**, **View report** shows it on the page and **Download PDF** saves it.
- While the exercise is still running the page says the report can be generated once the exercise ends.
- The AI analysis is optional, API only (`POST /exercises/{id}/aar/ai-enhance`), and needs an AI engine set up.

## Telemetry

**Prepare & Operate → Telemetry** (staff and observers; not Students). Pick the range, then search. Range telemetry comes from the scenario injectors (synthetic), the noise engine and the ingest API. Provisioning installs no sensor on range VMs.

### Search syntax

The search box takes a small, closed language, not raw Lucene. Every term is ANDed:

| Form | Meaning | Example |
|---|---|---|
| `field:value` | exact value of one field | `event_type:dns_query` |
| `field:"two words"` | quoted value | `hostname:"ws 01"` |
| `field:prefix*` | value starts with (`*` only at the end) | `process_name:power*` |
| `field:*` | the field is present | `mitre_technique:*` |
| free text | words anywhere; `-word` excludes | `powershell -notepad` |

Refused (422): `OR` or `NOT` next to field terms, wildcards anywhere but at the end (`*.example.local`, `10.*.1`), regular expressions, fuzzy or proximity operators, and field names starting with `_`.

Common fields: `event_type`, `hostname`, `username`, `source_ip`, `dest_ip`, `source_port`, `dest_port`, `protocol`, `action`, `severity`, `process_name`, `mitre_technique`.

### Common queries

| Purpose | Query |
|---|---|
| Phishing emails | `event_type:email_phish` |
| PowerShell execution | `event_type:process_exec process_name:powershell*` |
| DNS queries from one host | `event_type:dns_query hostname:ws-01` |
| New admin accounts | `event_type:identity_new_admin_user` |
| Brute-force sign-in attempts | `event_type:login_attempt` |
| Lateral movement over RDP | `event_type:lateral_move dest_port:3389` |
| Outbound HTTPS from one host | `event_type:http_request hostname:ws-01 dest_port:443` |
| Events mapped to ATT&CK | `mitre_technique:*` |
| High-severity events, any host | `severity:high` |
| Free text, excluding a word | `powershell -notepad` |

## Exercise templates

An exercise template holds the reusable part of a **collective** exercise: objectives, MESL, teams, participant roles, sizing rules, your notes, and the scenario and range template it runs on. Editing a template never changes exercises already made from it.

- **Exercises → Templates** lists them (**Template**, **Contents**, **Proven**), with **Open** and **Create exercise** on each row, and **New template**. A shared template shows a **Shared** chip.
- **Create exercise** asks for an **Exercise name** and the **Range**, which must be built from the template's range template. It makes a normal collective exercise with the objectives and MESL copied in.
- To start from an exercise you already ran, use the **Save exercise as template** icon on its row in the Exercises list, then **Save as template**. An individual exercise is refused.
- Deleting a template that exercises were made from is refused.
- **Proven** reads "Proven" or "Not proven: {reasons}". A template is proven when a range from its range template reached Certified as it is now, an exercise made from its current revision completed with a passing score, and the content clock does not call it stale. Only the platform administrator can port a proven template to another site.
- Exercise templates are not attached to courses, which are individual training.

For range templates themselves, see [Range templates](wiki:authoring/range-templates).

## Bookings without a class

A plain booking (no **Session of a class**) is still self-service and needs no approval. While your own such booking is upcoming or running, you can manage its Students and teams yourself:

- enrol and withdraw Students in **Learn → Student progress**;
- build the exercise's teams in **Admin → Teams** → **Exercise you run**.

Use a class instead whenever there is a named group of Students.
