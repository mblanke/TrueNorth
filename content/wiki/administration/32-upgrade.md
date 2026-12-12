---
title: "Runbook: upgrade and roll back"
parent: runbooks
tags: administration,runbooks,upgrade,rollback
---

# Runbook: upgrade and roll back

This is done on the server by the platform operator: see `docs/runbooks/upgrade.md`, and section 2 of `docs/guides/06-operations-runbook.md`.

## Purpose

Move the site to a new release or release candidate, and go back if it goes wrong. An upgrade is the same installer run with the new release; the installer works out the order. A release candidate and a release upgrade the same way. The installer refuses to go **backwards** (an older release, or a database newer than the code) unless told to.

## When to use it

A new release is approved for this site. Do not upgrade on the last day of an on-call shift.

## Before (the day before)

1. Read the release notes and the changelog: new migrations, new required settings, known limitations.
2. Decide the window. In-flight range builds either finish (the default, up to an hour for a large range) or are abandoned (interrupted ranges must be rebuilt). Tell instructors.
3. Check last night's backup succeeded and was copied off the server ([Backup and restore](wiki:administration/backup-and-restore)).
4. Optional, for releases with risky migrations, at the test site: the rollback rehearsal. If it fails, a rollback means restoring the pre-upgrade backup, not redeploying the old release.

## The phases of an upgrade

In words, in order: the platform operator fetches the new release and verifies its signatures and checksums (on an air-gapped site it arrives as a new transfer kit); points the site's installer settings at the new release; and runs the installer. When the database is behind the release, the installer takes a **pre-upgrade backup** (its name is the rollback point), stops the old application services, migrates, and starts the new release. A smoke test then proves health, readiness and sign-in.

A pre-upgrade backup whose audit archive does not verify **stops the upgrade** on purpose. Investigate the possibly tampered audit trail first.

## Check afterwards

- Sign in, open a course, build and destroy a small range.
- Check **System Health** and ask the platform operator to confirm the services are healthy.
- Update the template kit used for porting golden images to the same release.
- Keep the pre-upgrade backup until the next release is stable.

## Roll back

A rollback is always explicit; the installer will not do it unprompted. Two kinds:

| Kind | Use when | What it does |
|---|---|---|
| **Code rollback, schema kept** | The rehearsal passed (migrations are additive) | The previous release is installed again; the database is left as it is. |
| **Data rollback** | A migration damaged data, or the rehearsal failed | The pre-upgrade backup is restored, then the previous release is installed. Everything written since the backup is lost: say so in the incident record. |

A schema downgrade is run only on advice from whoever wrote the migration: one of them unseals stored credentials back to plain text.
