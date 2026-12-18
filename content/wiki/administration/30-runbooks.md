---
title: Runbooks
tags: administration,runbooks,operations
---

# Runbooks

A runbook is a procedure for a task that must be done the same way every time, usually under pressure. These pages are short summaries: purpose, when to use it, the steps in order, and what to check afterwards. The full procedure, with every command, is in the repository file each page names. Read the full file before you act.

These pages are for understanding and for knowing what to ask. Anything that runs on the TrueNorth server is done by the platform operator, with the commands in the repository files named below. See also [Day to day](wiki:administration/day-to-day).

## Which runbook

| Situation | Runbook | Repository file |
|---|---|---|
| Set up or check backups; rebuild after losing the server; quarterly drill | [Backup and restore](wiki:administration/backup-and-restore) | `docs/runbooks/backup-restore.md` |
| A new release is approved for this site; a rollback | [Upgrade](wiki:administration/upgrade) | `docs/runbooks/upgrade.md` |
| A secret or signing key must be changed, or may have leaked | [Key rotation](wiki:administration/key-rotation) | `docs/runbooks/key-rotation.md` |
| Someone lost their authenticator; the only administrator is locked out; Keycloak is down; the Rules of use block everyone | Sign-in recovery is a platform-operator procedure; there is no page for it here | `docs/runbooks/break-glass.md` |
| Something is down or wrong and you are on the page | [Incident](wiki:administration/incident) | `docs/runbooks/incident.md` |
| Rota, what pages, shift start, handover | [On-call](wiki:administration/on-call) | `docs/runbooks/on-call.md` |
| Live vSphere tests from GitHub Actions need a runner | [Lab runner](wiki:administration/lab-runner) | `docs/runbooks/lab-runner.md` |
| Install Moodle, publish a course, check results | [Moodle runbook](wiki:administration/moodle-runbook) | `docs/runbooks/moodle.md` |
| Prove an installed host works, module by module | [Staging acceptance](wiki:administration/staging-acceptance) | `docs/runbooks/staging-acceptance.md` |

## The install acceptance protocol

A separate document, `docs/guides/clean-room-install.md`, is the test of the install guides: someone other than the person who wrote them goes from the signed release to a running class using only the documents. It matters to an administrator in three places:

- It runs in two phases: Phase A with a simulated provisioner (no vCenter and no golden templates needed), Phase B with a real vCenter and ported templates.
- Its run order puts "Admin first day" (stage 8) after the first sign-in and before the first class. The same pages are in this wiki: [Administrator's first day](wiki:administration/first-day).
- Passing includes a backup and restore drill that restored a working system, an upgrade from the previous release candidate, and a real class of 12 to 15 Students run end to end.

## Rules that apply to all of them

- Take a backup before any step that touches a datastore, if PostgreSQL is still readable.
- Change one thing at a time and record each action with its time.
- Secrets are held by the site's custodians. No runbook page here states them.
- Stop a service by name, or a process by its PID, never with a pattern kill.
