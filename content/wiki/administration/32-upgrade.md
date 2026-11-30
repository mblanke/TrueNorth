---
title: "Runbook: upgrade and roll back"
parent: runbooks
tags: administration,runbooks,upgrade,rollback
---

# Runbook: upgrade and roll back

Full procedure: `docs/runbooks/upgrade.md`, and section 2 of `docs/guides/06-operations-runbook.md`.

## Purpose

Move the site to a new release or release candidate, and go back if it goes wrong. An upgrade is the same installer run with the new release; the installer works out the order. A release candidate and a release upgrade the same way. The installer refuses to go **backwards** (an older release, or a database newer than the code) unless told to.

## When to use it

A new release is approved for this site. Do not upgrade on the last day of an on-call shift.

## Before (the day before)

1. Read the release notes and the changelog: new migrations, new required settings, known limitations.
2. Decide the window. In-flight range builds either finish (the default, `drain`, up to an hour for a large range) or are abandoned (`tn_upgrade_inflight=abandon`; interrupted ranges must be rebuilt). Tell instructors.
3. Check last night's backup succeeded and was copied off the server ([Backup and restore](wiki:administration/backup-and-restore)).
4. Optional, for releases with risky migrations, at the test site: the rollback rehearsal. If it fails, a rollback means restoring the pre-upgrade backup, not redeploying the old release.

## Upgrade

1. Fetch the new release into `~/truenorth` on the TrueNorth server and verify its signatures, checksums and that the recorded commit matches the checkout. Stop if anything fails. On an air-gapped site the release arrives as a new transfer kit.
2. Edit two lines of `~/truenorth/install/inventory/site.yml`: `tn_release_version` and `tn_release_dir`.
3. Run the installer:

   ```bash
   cd ~/truenorth/install
   ansible-galaxy collection install -r requirements.yml
   ansible-playbook -i inventory/site.yml site.yml -K --ask-vault-pass -e @smoke.yml
   ```

When the database is behind the release, the installer takes a **pre-upgrade backup** (note its name from the output: it is the rollback point), stops the old application services, migrates, and starts the new release. A smoke test then proves health, readiness and sign-in.

A pre-upgrade backup that exits `6` (the audit archive does not verify) **stops the upgrade** on purpose. Investigate the possibly tampered audit trail first; the full file says how.

## Check afterwards

- Sign in, open a course, build and destroy a small range.
- Check System Health and `dc ps`.
- Update the template kit checkout used for porting golden images to the same release.
- Keep the pre-upgrade backup until the next release is stable.

## Roll back

Always explicit, with `-e tn_allow_downgrade=true`. Two kinds:

| Kind | Use when | What it does |
|---|---|---|
| **Code rollback, schema kept** | The rehearsal passed (migrations are additive) | Check out the previous release, set it in `site.yml`, run the installer with `-e tn_allow_downgrade=true`. Never run `alembic downgrade` for this. |
| **Data rollback** | A migration damaged data, or the rehearsal failed | Restore the pre-upgrade backup, then install the previous release. Everything written since the backup is lost: say so in the incident record. |

Run a schema downgrade only on advice from whoever wrote the migration: one of them unseals stored credentials back to plain text.
