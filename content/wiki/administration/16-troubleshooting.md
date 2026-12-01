---
title: First-day troubleshooting
parent: first-day
tags: administration,first-day,troubleshooting
---

# First-day troubleshooting

Problems that show up while you work through the first-day pages. For problems once the site is running, see [Common problems](wiki:administration/common-problems).

| Symptom | Cause and fix |
|---|---|
| I sign in and land back on the login page | The API is unreachable. Check `https://<your-site>/api/health`. |
| Everyone's access request shows no suggested role | The sign-in token carries no `groups` claim. Fix Keycloak, then ask the platform operator to re-run the Keycloak stage of the installer (see `docs/guides/06-operations-runbook.md`). The claim contract is described in `docs/identity.md` in the repository. |
| An approval failed: a user with that email "already exists from source ad" | Two identity subjects share one address. A person must sort it out; TrueNorth will not re-point an account. |
| Instructor: every roll-call add is refused | No roll-call domains are set and the tenant has no AD accounts yet. See [Roll-call email domains](wiki:administration/roll-call-domains). |
| After a second tenant exists, Publish, Promote or New Tenant say Failed or 403 | Nobody is platform administrator. See [Roles and the bootstrap administrator](wiki:administration/roles-and-bootstrap-admin). |
| No admin menu after signing in | See "No admin menu?" on the same page. |
| The site opens as an empty page and sign-in says `invalid_redirect_uri` | The site was opened by IP address. Always use the site's name (`https://<your-site>/`); the workstation must resolve it. |
| Everyone is stuck on the Rules of use page | See [Publish the Rules of use](wiki:administration/publish-rules-of-use) and the platform operators' break-glass runbook in the repository (`docs/runbooks/break-glass.md`). |
| A range refuses to build: image has no promoted build | The template was registered but not promoted. See [Golden images](wiki:administration/golden-images). |
| The red email banner will not go away | Email is not configured. See [Email status](wiki:administration/email-status). |
