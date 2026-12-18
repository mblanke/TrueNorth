---
title: Known gaps
parent: first-day
tags: administration,first-day,known-gaps,api
---

# Known gaps

Things an administrator needs that have no screen yet, or that behave in a way worth knowing.

| Gap | Workaround |
|---|---|
| Trust keys (result transfer): no screen | The `/result-transfer/trust-keys` routes. See [Enclave and result-transfer registry](wiki:administration/result-transfer-registry). |
| Golden-image catalogue import and enable or disable: no screen | The `/golden-images/...` routes. See [Golden images](wiki:administration/golden-images). |
| Review cycles and themes: no screen | `/content-review/cycles`, `/content-review/themes`. See [Content calendar and review](wiki:administration/content-calendar-and-review). |
| Bulk CSV roster of people who must exist before they sign in: no screen | `POST /users/import-csv`. |
| Approving a request into a different tenant: no screen | `tenant_id` on `POST /registration/requests/{id}/approve` (platform administrator). |
| Observer consoles on class sessions are off until you turn them on | `tn_class_observer_consoles: true` in the installer inventory, then re-run the installer. |
| An open console outlives its sign-in token: the token is checked when the console connects, not while it is open | To cut someone off now, act in TrueNorth, not the directory. See [Common problems](wiki:administration/common-problems). |

How to call the API: [API-only steps](wiki:administration/api-only-steps).
