---
title: "Runbook: post-install acceptance"
parent: runbooks
tags: administration,runbooks,acceptance,staging
---

# Runbook: post-install acceptance (staging)

This is done on the server by the platform operator: see `docs/runbooks/staging-acceptance.md`.

## Purpose

Prove that each module's key flow works end to end on an **installed host**. The suite has one check group per module, each going through the API's own routes, permission checks and validation, with the installed stack's real services behind them. Nothing is mocked.

## When to use it

After an install or upgrade, to show the host works. The platform operator runs it with their own host access; nobody else needs the Keycloak administrator's password.

## How it runs, in words

The operator starts the suite from the installer. It runs in a one-off API container as the bootstrap administrator, keeps its reports on the host (a text table and a JSON copy), prints the table, and **fails** if any check fails or the suite cannot start. The suite takes about a minute. Test data is named `acceptance-...` and is removed afterwards. It can be limited to some modules, and a strict option makes any skip that is not on the permitted list for the profile a failure.

## What it checks

Infrastructure and health; platform core (roles, tenant scoping, the append-only audit log and its signed export); the web shell per role; content; curriculum; the LMS (quizzes, cmi5, the Moodle loop); the scenario engine; telemetry; detection; reporting and the after-action report; AI and ARC²; ranges and labs; provisioners; scheduling; the noise engine; Greyspace; and the wiki and help desk.

## Reading the result

The table has module, check, status and detail, then `N passed, N failed, N skipped`.

| Exit code | Meaning |
|---|---|
| 0 | Nothing failed |
| 1 | At least one check failed |
| 2 | The suite could not start (for example the administrator was not found) |

A skip always states its reason. A **declared** skip is a facility the suite cannot check on any staging host (the lab build, noise agents, Security Onion setup). A **found** skip is something the run discovered missing: on a host that should have it, that is a finding, so read it.

## What it cannot verify

- Building anything on a real hypervisor: the suite never provisions, so the provisioning worker is not exercised.
- The browser and sign-in through Keycloak. Run the **MFA drill** by hand with the platform operators: an instructor enrols an authenticator, signs in with a code, the operators reset the second factor, and the next sign-in shows enrolment again. Check the `mfa_reset` audit row ([Audit and logs](wiki:administration/audit-and-logs)).
- The Moodle loop in a browser: use the click-through in the [Moodle runbook](wiki:administration/moodle-runbook).

## When a check fails

The repository file has a section per known failure. Two worth knowing: an audit export "behind" on a host that has never exported yet is expected for 26 hours after the API starts, and a signature or hash mismatch in the audit archive is an **integrity incident** ([Incident](wiki:administration/incident)).
