---
title: Moodle (optional)
parent: first-day
tags: administration,first-day,moodle
---

# Moodle (optional)

Moodle is off unless the installer was run with `tn_moodle_enabled: true`. It matters for one thing: **self-serve labs start only from a Moodle "Start lab" activity**. A site without Moodle runs classes (booked ranges) but no self-serve labs.

## Check whether it is on

**Learn → Learning → Courses →** a course. The course shows **Open in Moodle** only when the site has Moodle **and** the course has been published to it.

## Turn it on

1. The platform operator sets `tn_moodle_enabled` to `true` in the site's installer settings.
2. The platform operator re-runs the installer; see [Changing installer settings](wiki:administration/first-day).
3. Open TCP 8443 wherever 443 is open (Moodle has its own address and port on purpose, so HTML authored in Moodle does not run where TrueNorth's sign-in lives).
4. Publish a course to it; see [Moodle runbook](wiki:administration/moodle-runbook).

Nothing else on the first-day pages changes.

## Good to know

- Nobody but the platform operators logs in to Moodle directly; Students and staff arrive from TrueNorth through **Open in Moodle**.
- Moodle is part of the nightly backup when it is installed.
- Moodle results (completions and quiz grades) are pulled back into the Student's TrueNorth record.
