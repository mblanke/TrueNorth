---
title: Users and access
tags: administration,users,roles,approvals,registration
---

# Users and access

**Admin → Users** (administrators only) is the screen titled **Users & Directory**. It lists the people of your organisation, turns access requests into accounts and shows the directory settings. For tenants, units and how Instructors and Observers are set up, see [Tenants, units, instructors and observers](wiki:administration/tenants-units-people). For the roles themselves, see [Roles](wiki:start-here/roles).

## The tabs

| Tab | What it holds |
|---|---|
| **Personnel** | The list of people, search, **Add User**, edit, delete, re-enable |
| **Approvals** | The same queue as **Admin → Approvals** (below) |
| **Teams** | Standing teams: see [Teams](wiki:administration/teams) |
| **Nations**, **Coalitions** | Reference lists shown for information |
| **Directory** | Organisational units and security groups |
| **AD Sync** | The directory status check: see [AD status sync](wiki:administration/ad-status-sync) |
| **Auth Zones** | The auth zone policies, each with an edit button |

## Personnel

The table shows name, email, role, **Onboarding**, clearance and source. **Onboarding** reads **Not started**, **In progress** or **Done**: a Student stuck at **Not started** has an account but has not finished first run. Search matches name, email and callsign.

- **Add User** asks for email, display name, role (Student, Instructor, Observer, Range Ops, Admin), clearance level and the optional rank, branch, nation, unit and callsign. Use it for accounts that must exist before the person signs in. People normally arrive through a request (below) or a class roll call.
- **Edit** (the pencil) changes everything except the email address, which comes from the directory.
- **Delete** (the bin) **deactivates** the account. The confirmation says it cannot be undone; the account is not removed and an administrator can bring it back (below).

## Roles and who may grant which

The five roles are Student, Observer, Instructor, Range Ops and Admin.

Two rules apply when someone is **approved** into a role. Both must hold, and the API enforces them whatever the screen shows:

1. **Staff roles (Admin, Instructor, Range Ops) are granted by an administrator only.**
2. **Nobody grants a role carrying permissions they do not hold themselves.**

The approval queue offers only the roles the signed-in approver may grant. Today only administrators hold the right to approve, so an administrator sees all five. The two rules are written for any role that is later given that right: an Instructor in that position could offer Student and Observer only.

To change an existing person's role, use **Personnel → Edit**. The API refuses to demote or deactivate the tenant's **last active administrator** (409); make someone else an administrator first.

## Registration and approvals

A person who signs in with a directory account and has no TrueNorth account is shown **Request access**. They fill in what the directory does not hold (rank, branch, unit, callsign, nation, time zone, the qualification and cohort they are joining, and an optional note for the approver) and press **Submit request**. They have an account only after an administrator approves.

**Admin → Approvals** (titled **Registration approvals**) is the queue. Filter by **Status** (**Pending**, **Approved**, **Rejected**, **All**) and by **Cohort**.

1. Open **Admin → Approvals**.
2. Read the row: name, email, unit, the directory groups, the **Suggested** role and the cohort.
3. Choose the **Role**. The picker starts on the suggestion, but a suggestion is never a grant: you decide.
4. Press **Approve**. This creates the account with that role.

To approve a cohort at once, tick the rows, choose **Role to assign** and press **Approve N**. Everyone ticked gets the same role. One failing row does not stop the others; the message says how many were approved and how many failed.

To refuse, press **Decline**. You must give a reason (cancel the prompt and nothing happens), and the applicant sees it.

Things to know:

- Only administrators see the queue. Instructors do not: their Students come in through the class roll call, and being on the roll call is the approval.
- Approving into a different tenant is an API-only step (`tenant_id` on the approve call, platform administrator).
- Leaving a directory group does not change a TrueNorth role. To remove access, change the role or deactivate the account.
- If a queue cannot be loaded the screen says so rather than showing **Nothing waiting**.

## Deactivating and re-enabling

Deactivated people show a **Deactivated** badge on **Personnel** and cannot sign in. Their records, enrolments and history stay.

1. To deactivate: **Delete** on the person's row, then confirm.
2. To bring the person back: **Re-enable** (the person-check icon) on the same row.

The nightly directory check can also deactivate accounts; it never touches the tenant's last active administrator. See [AD status sync](wiki:administration/ad-status-sync) for its safeguards and dry-run mode.

## Related

- [Roles and the bootstrap administrator](wiki:administration/roles-and-bootstrap-admin)
- [Audit and logs](wiki:administration/audit-and-logs)
