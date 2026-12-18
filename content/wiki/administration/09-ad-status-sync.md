---
title: AD status sync
parent: first-day
tags: administration,first-day,ad,users
---

# AD status sync: dry run first, then enable

Every night (02:00 UTC) TrueNorth checks Keycloak's view of AD. It deactivates TrueNorth accounts whose AD account is disabled or gone, and local accounts unused for 90 days. It **never writes to AD and never deletes anything**: enrolments, results and audit history stay. A deactivated Student loses their roll-call places; their instructors are emailed (if email is on).

**Where:** **Admin → Users → AD Sync** tab → **Directory status check** card. It shows the mode, the break-glass account and its last use, the last run's counts, and a table with **Account**, **Why**, **Deactivated** and **Seats freed**.

## Steps

1. **Dry run.** The installer starts in dry run (`tn_ad_status_sync_dry_run: true`). Runs record who they *would* deactivate and change nothing. Press **Dry run now** to see a result straight away, then read the results each morning for a few nights (at least three is the recommended minimum; the number is your decision).
2. **Check every name** in the table. Expect only people who really left, or an unused local account. A name you did not expect usually means the AD mapping is wrong (wrong OU, a renamed account): fix the directory first.
3. **Enable it.** Ask the platform operator to set `tn_ad_status_sync_dry_run` to `false` in the site's installer settings; see [Changing installer settings](wiki:administration/first-day). Nothing happens at once: the next night's run is the first one that applies changes.

## Safety rules built in

- An account is deactivated only if an earlier run, 12 to 36 hours before, found the same thing for the same reason.
- If one rule would deactivate more than a quarter of the tenant's accounts (at least 3), it is **held** and changes nothing. After you have checked, **Run now, over the limit** releases it for your tenant.
- The tenant's last active admin is never deactivated.
- The **90-day rule for local accounts runs only when a break-glass account is configured**, which needs AD and `tn_keycloak_local_admin`. The break-glass account itself is never disabled. Signing in with it raises the `BreakGlassAccountUsed` alert.

## Known limits

- Some accounts are created without their AD object id: the bootstrap admin, users added with **Add User**, and demo links. Such an account is **not** deactivated when its AD account is deleted, only when AD disables it, **until it signs in again**: the next sign-in records the id from the token (never over an id already held). An account that never signs in again stays without one.
- **Delete** in Users only deactivates. A deactivated account shows a **Re-enable** button (the person-check icon, tooltip "Re-enable") in the Users list. The 90 days then start again.
- Without email, class leads are not told when their Students are deactivated: read the panel.

More detail is in `docs/identity.md` ("AD status sync") in the repository. To cut someone off at once rather than at the nightly run, see [Common problems](wiki:administration/common-problems).
