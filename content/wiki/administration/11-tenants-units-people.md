---
title: Tenants, units, instructors and observers
parent: first-day
tags: administration,first-day,tenants,users,roles
---

# Tenants, units, instructors and observers

## Tenants

**Admin → Admin → Tenants → New Tenant**: enter a **Name** and **Slug**, then press **Create**. Only the platform administrator sees **New Tenant**; other admins see "Only the platform administrator creates tenants…" instead (they can rename their own). A name already taken is refused as a conflict.

Before creating a second tenant, read the warning in [Roles and the bootstrap administrator](wiki:administration/roles-and-bootstrap-admin): the platform tenant setting must be right first.

## Units

A Student's **unit** is the free-text **Unit** on their user record. It is filled from AD, from Request access, or by an admin in **Users → Personnel → Edit**. The unit readiness page filters by it, so fill in units for your Students first.

**Users → Directory → Organizational Units** groups teams and security groups, not people.

- The **New OU** type list offers Country, Branch, Division, Unit, Section and Custom (default Custom).
- **Security Groups** offer Access, Distribution, Training and Role-based (default Access).

## Instructors and observers

**Someone with no account yet.** They sign in once and fill in **Request access**. You approve them in **Admin → Approvals** (also **Users → Approvals**). Their AD groups suggest a role and tenant; the role picker shows the suggestion, and you decide.

- **Filter by Cohort**, tick several, choose **Role to assign**, then **Approve N** to approve a group at once.
- **Decline** asks for a reason, which the applicant sees.
- **Only an administrator approves Request access.** Instructors do not have **Approvals** on their menu; their Students come in through a class roll call.

**Someone with an account.** **Admin → Users → Personnel →** the pencil (**Edit**) → **Role**: Student, Instructor, Observer, Range Ops or Admin.

**On a class.** The lead instructor, assistant instructors and observers are chosen when the class is created (**Prepare & Operate → Classes → New class**). Changing them later (**Edit**), handing a class to another lead (**Hand over**) and cancelling it (**Cancel class**) are buttons on the class's row, for its lead or an admin while it is open.

**Observer consoles** are off by default: observers see live status only. To let observers open a class's consoles (read-only), set `tn_class_observer_consoles: true` in the installer inventory and [re-run the installer](wiki:administration/first-day); the API reads it at start.

Approving someone into a **different** tenant is **API only** (see [API-only steps](wiki:administration/api-only-steps)).

Students on a roll call need no approval: being on the roll call is the approval.

## People who must exist before they sign in (API only)

Upload a CSV roster with `POST /users/import-csv` (`?dry_run=true` checks it first). When such a person later signs in and is approved, TrueNorth **adopts** their row instead of making a duplicate. For classes, use the roll call instead.

## Unit readiness (observers)

**Review → Unit readiness**, for observers, instructors and admins (not range ops, not Students). It shows the classes of your tenant, with each Student's enrolment, recorded attendance, result (Pass, Fail, Incomplete or "Awaiting result", with the instructor's comment) and the qualifications earned, filtered by **From**, **To** and **Unit**, with **CSV**, **PDF** and **Print**. It is read-only and never shows scores. Each CSV or PDF export is audited.

More on accounts and access: [Users and access](wiki:administration/users-and-access).
