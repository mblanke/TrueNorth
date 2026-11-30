---
title: Capacity policy and maintenance windows
parent: first-day
tags: administration,first-day,capacity,schedule,maintenance
---

# Capacity policy and maintenance windows

## Over-capacity policy

**Prepare & Operate → Schedule → Over-capacity policy**:

- **Block** (the default): a booking or approval that does not fit is refused, for everyone.
- **Warn**: it goes through, with the reasons shown and logged.

Only the platform administrator can change it; other admins see the choices greyed out. Self-serve labs ignore **Warn**: a lab that does not fit is always refused.

## Site time zone

Times the app says in words ("Labs are busy, next free at 14:00") and the day-before roll-call reminder use the site's time zone. It is `tn_site_timezone` in the installer: an IANA name such as `America/Toronto`. Left empty, it is the host's own zone, else UTC. A change needs an installer re-run ([how](wiki:administration/first-day)). The API shows it as `site_timezone` in `GET /schedule/settings`.

## Maintenance windows

**Admin → Maintenance windows** (admins) → **New window**:

| Field | Meaning |
|---|---|
| **Reason (shown in every refusal)** | Text people see when something is refused |
| **Starts**, **Ends** | The period |
| **Covers** | **All ranges**, **Specific ranges** or **Ranges with tags** |
| **Every organisation (platform-wide)** | Platform administrator only |

Press **Save**. The table offers **Edit** and **Delete**.

### What happens during a window

| Refused (409) | Deferred until it ends | Always runs |
|---|---|---|
| Someone's provision, reset, restore or normal destroy | Scheduled builds; class range teardowns | Emergency teardown; a booking ending; the canary; Student lab cleanup |

Booking still works, and the window shows as **grey stripes** on **Calendar → Events**. An approver cannot propose a time inside a window.

To tear a range down during a window, an administrator uses **Emergency teardown** on the range's page; see [Templates and ranges in operation](wiki:administration/templates-and-ranges-in-operation).
