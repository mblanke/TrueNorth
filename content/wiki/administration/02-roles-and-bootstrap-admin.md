---
title: Roles and the bootstrap administrator
parent: first-day
tags: administration,first-day,roles,sign-in
---

# Roles and the bootstrap administrator

## The roles

| Role | What they do | Who grants it |
|---|---|---|
| **Admin** | Everything, inside their own tenant | An admin |
| **Instructor** | Classes, roll calls, bookings, exercises, courses, close-out | An admin |
| **Range Ops** | Infrastructure, provisioning, **approving class sessions** | An admin |
| **Observer** | Read-only: classes, calendar, Live Class, results; never range passwords | An admin or instructor |
| **Student** | Takes classes and self-serve labs | An instructor's roll call, or an approved access request |

For a longer description of what each role sees, read [Roles](wiki:start-here/roles).

## The platform administrator

The **platform administrator** is an Admin of the platform tenant. Only they can:

- publish the Rules of use;
- create tenants;
- set the over-capacity policy;
- promote golden images;
- import feed bundles;
- manage the result-transfer trust keys;
- send a test email;
- edit the shared content themes and review cycles.

### Check this first on a multi-tenant site

Who counts as platform administrator comes from the setting `PLATFORM_TENANT_ID`. The installer passes it to the API from `tn_platform_tenant_id`.

- Empty means the bootstrap tenant. The first run records it and never re-picks it.
- While the site has **one** tenant, every Admin of it is the platform administrator.
- An id that is not a UUID, or that names no tenant, makes **nobody** the platform administrator. The API logs an error at startup that names the installer variable.
- A Kubernetes (Helm) install is not run by the installer: set `config.platformTenantId` there before a second tenant exists.

If **Publish**, **Promote** or **New Tenant** fail with 403 after a second tenant was created, nobody is platform administrator: fix this setting.

## Sign in as the bootstrap administrator

The installer created one account, the **bootstrap administrator**, from `tn_bootstrap_admin_upn`. It will not install without one, and there is no built-in default login in production.

| Site setup | The bootstrap administrator is | You sign in with |
|---|---|---|
| AD on, `tn_keycloak_local_admin: true` | A **local** Keycloak account, never an AD account | The generated secret `bootstrap_admin_password` in the installer's secrets directory on the TrueNorth server (ask the site custodian), not a domain password |
| AD on, `tn_keycloak_local_admin: false` | An AD account (the local account is disabled) | That account's domain password; there is then no sign-in that works without the directory |
| No AD | A local Keycloak account | The same `bootstrap_admin_password` |

With the first setup, this is the **break-glass** account: it still works when AD, the bind account or LDAPS is down. Its recovery is in the platform operators' break-glass runbook in the repository (`docs/runbooks/break-glass.md`).

### Steps

1. Browse to `https://<your-site>/`. Press **Sign in with SSO**.
2. Sign in on the Keycloak page.
3. **MFA.** Admins, instructors, range ops and observers need a second factor by default (`tn_mfa_roles`). On the first sign-in Keycloak shows **Mobile Authenticator Setup**: enrol an authenticator app. If the app later says **Multi-factor sign-in required**, sign out and back in with the code.
4. You land on the **Dashboard**. On a fresh install nobody is asked to sign the Rules of use until you publish them ([next step](wiki:administration/publish-rules-of-use)).

### No admin menu?

Two usual causes, in order:

1. You are the first **AD** administrator (not the break-glass account), and your registration has not been approved with the role **Admin** yet, or you have not signed out and back in since the approval.
2. You signed in as the bootstrap administrator and still see no admin menu: compare the UPN you signed in with against `tn_bootstrap_admin_upn` in the installer variables.
