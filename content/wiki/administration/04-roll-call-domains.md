---
title: Roll-call email domains
parent: first-day
tags: administration,first-day,roll-call,classes
---

# Roll-call email domains

An instructor adds Students to a roll call by email. TrueNorth accepts only addresses in the tenant's **roll-call domains**.

## Which domains apply

| Setting | Effect |
|---|---|
| Not set (fresh install) | The domains of the tenant's active AD accounts. With no AD accounts yet, **every add is refused**. |
| A list of domains, such as `example.org` | Only those domains. Up to 500 addresses per add. |
| **Any domain** | Any domain. At most 50 addresses per add. |

## Set them

The **Roll-call domains** card is on **Prepare & Operate → Classes**. It is shown to everyone who can create a class; only an admin sees **Change**. Its subtitle says what applies now, for example "Not set by an admin: roll calls accept the domains of your organisation's AD accounts (…)".

1. Press **Change**.
2. Either tick **Any domain (roll calls then add at most 50 at a time)**, or type the **Allowed email domains**, one per line or separated by commas.
3. Press **Save**. An empty list is refused with "Enter at least one domain, or tick "Any domain"."

Each change is audited as `roll_call_domains_set`.

## What instructors see

When nothing is set and the tenant has no AD accounts yet, an instructor's roll-call adds are refused with an error that points to "Classes, roll-call domains": this card. If instructors report that every add is refused, check this card first.

## Related limit

Instructors may also send at most 100 onboarding emails and 100 reminder emails per day each.
