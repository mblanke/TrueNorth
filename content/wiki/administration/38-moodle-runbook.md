---
title: "Runbook: Moodle"
parent: runbooks
tags: administration,runbooks,moodle,lms
---

# Runbook: Moodle

The installer-side steps are done on the server by the platform operator: see `docs/runbooks/moodle.md`. Overview of the option: [Moodle (optional)](wiki:administration/moodle-optional).

## Purpose

Install TrueNorth's optional Moodle, publish a course into it, and check that a Student's results come back to TrueNorth.

## What gets installed

When the site's installer settings turn Moodle on (`tn_moodle_enabled`), the installer adds a Moodle node with its own database in the platform's PostgreSQL, its own files, and its own address on a separate port (default 8443) behind the platform's certificate. The two trust each other through TrueNorth's LTI key; TrueNorth stores no Moodle token and Moodle calls nothing. Its generated credentials are kept with the platform's other secrets and are escrowed with every backup. Nobody logs in to Moodle directly except the platform operators; Students and staff arrive from TrueNorth.

## Steps

**1. Install.** The platform operator turns Moodle on in the site's installer settings and re-runs the installer ([how](wiki:administration/first-day)); TCP 8443 must be reachable wherever 443 is. A first install creates Moodle's tables, which takes a few minutes, and ends with three checks. The release must include the Moodle image.

**2. Publish a course release** (instructor or admin).

1. In the **Course Studio**, **Upload release**: the archive built from an accepted ARC² run.
2. **Accept** it. Its content becomes the course's.
3. **Publish**, and choose the Moodle platform. The chip goes `Moodle: requested`, `staging`, `verifying`, `activating`, then `published`. A failure shows its reason on the chip, with **Retry**.

Students keep the previous release until the new one is live.

**3. Take it as a Student.** The Student needs an account and an enrolment in the TrueNorth course. Signed in to TrueNorth, they open the course under **Learning → Courses** and click **Open in Moodle**. A new tab opens the Moodle course, already signed in.

**4. Results come back.** Completions and quiz grades are pulled into the Student's TrueNorth record every 10 minutes. An admin can pull now. The course page shows one of four sync states:

| State | Means |
|---|---|
| Synced | The last pull succeeded within two intervals |
| May be out of date: last synced `<time>` | No successful pull for more than two intervals |
| May be out of date: the last sync failed | The latest pull failed (Moodle down, or its answer refused) |
| Not synced yet | No pull has succeeded yet |

A result Moodle holds while a pull fails is not lost: the next successful pull records it once.

## Check afterwards

- **Integrations** shows the Moodle platform and its **Test** button reaches it.
- A person's click-through on the installed host: sign in as an enrolled Student, **Open in Moodle**, open a page, take the quiz (including leaving and resuming), wait for the pull, then confirm the grade on the course page. A Student who is not enrolled must get "You are not enrolled in this course".

## Backup, upgrade, removal

- The nightly backup holds Moodle's database and files when Moodle is installed; a restore brings them back with the platform.
- An upgrade that brings a new Moodle image recreates the node, and Moodle upgrades its own database on start.
- Turning `tn_moodle_enabled` off stops managing Moodle but does not remove it. To remove it, mark the platform inactive in **Integrations**, then ask the platform operator to remove the node, its database and its files.

## When something is wrong

| Symptom | Look at |
|---|---|
| The stage times out bringing the node up | Ask the platform operator to read the node's log: the first install, a database error, or a missing TrueNorth public key |
| Moodle redirects to another address | Its configured site address must be exactly the address browsers use, port included |
| **Open in Moodle** does nothing | The web app's content security policy allows forms to this host only; a Moodle on another host needs that host added |
| The `MoodleDown` alert fires | A first install or upgrade can stay `starting` for up to 20 minutes; that is not down |
