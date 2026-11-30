---
title: "Runbook: break-glass sign-in recovery"
parent: runbooks
tags: administration,runbooks,break-glass,mfa
---

# Runbook: break-glass sign-in recovery

Full procedure: `docs/runbooks/break-glass.md`.

## Purpose

Privileged users (admin, instructor, range ops, observer) sign in with a password and an authenticator-app code. This runbook gets someone back in **without ever turning MFA off**. Every path is audited: Keycloak admin events and a TrueNorth audit row.

## Which path

| Situation | Path |
|---|---|
| A user lost or replaced their authenticator | Reset the second factor |
| The only administrator is locked out | The same reset, run by whoever has shell and sudo access on the TrueNorth server |
| Keycloak is down or the realm is broken | Fix Keycloak first ([Incident](wiki:administration/incident)); urgent work goes through the in-process harness (root and Docker on the server) |
| Everyone is stuck on the Rules of use page | The Rules of use recovery |
| A local account was disabled after 90 days unused | An administrator presses **Re-enable** in **Users** |

## Reset the second factor

Run from the installer checkout on the TrueNorth server. You need the vault password and the sudo password from the custodians.

```bash
cd /srv/truenorth/app/install
ansible-playbook playbooks/breakglass-reset-mfa.yml -K --ask-vault-pass \
  -e tn_breakglass_user=<user's sign-in name> \
  -e tn_breakglass_reason="<why, ticket number>"
```

What it does, in order:

1. Refuses unless both the user and a reason are given.
2. Writes the TrueNorth audit row (`mfa_reset`) **first**. If it cannot, nothing changes.
3. Deletes the user's authenticator (and WebAuthn) credentials.
4. For a **local** account, sets a fresh temporary password that the user must replace at the next sign-in. It is written to a root-only file on the server. Hand it over out of band, then **delete the file**.
5. Requires the user to enrol an authenticator again at next sign-in.
6. Signs the user out of every session.

For an **AD** account the password belongs to AD: reset it in AD at the same time. Until the user re-enrols, anyone who knows their password could enrol an authenticator of their own, so have the user sign in promptly.

Tell the user: sign in, scan the new QR code, type the code. The app may ask for one more code straight away.

## Check it worked

**Admin → Admin → Audit Log** (platform administrator) shows `mfa_reset` for the user. Keycloak's admin events show the credential deletion.

## Rules of use

If a text nobody can agree to blocks everyone, run the recovery script on the server to either let one person through (for example the platform administrator, to fix the text) or supersede the bad version with the shipped default text. Each writes an audit row with the operator and reason. Correct the text afterwards by publishing a new version ([Publish the Rules of use](wiki:administration/publish-rules-of-use)).

## The break-glass account

The local account named by `AD_STATUS_SYNC_BREAK_GLASS` is never disabled by the 90-day rule, so it always works when the directory does not. Every use raises the critical `BreakGlassAccountUsed` alert and writes a `break_glass_sign_in` audit row. When it fires and nobody planned it, treat it as an incident and reset its password with the playbook above.

The Keycloak master-realm administrator is password-only. It is reachable only from the server itself, so using it needs a shell login there (a recorded risk acceptance).
