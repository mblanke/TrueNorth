---
title: Roles and what they can do
tags: roles,access,permissions
---

# Roles and what they can do

Every account has one role. The role decides which pages you see in the menu and what you can do on them. The menu hides what your role cannot use; the server also refuses anything your role may not do.

## The five roles

| Role | Who it is | In short |
|---|---|---|
| **Student** | A person taking a class, course or lab | Learns and practises |
| **Observer** | A read-only evaluator or auditor | Looks, never changes |
| **Instructor** | Staff who run training | Builds and runs classes and exercises |
| **Range operator** | Staff who look after the practice networks | Builds and maintains ranges and hosts |
| **Administrator** | Staff who run the site | Everything, including people and settings |

## What each role can do

| Role | Can | Cannot |
|---|---|---|
| **Student** | Attend the classes they are on, **Join** sessions, open consoles on their own machines, start self-serve labs, take courses and quizzes, work on exercises and submit detections, read the report of an exercise they took part in, read the wiki, report a problem | See other Students' records, see staff pages, change content |
| **Observer** | Read ranges, exercises, the schedule and calendar, classes, unit readiness, live telemetry and reports, and the wiki | Change anything, see range logins, file a support ticket |
| **Instructor** | Create and run classes, create ranges and templates and provision ranges, author scenarios and courses and release them, create and run exercises, judge exercise objectives, generate after-action reports, book sessions, read Student records, edit the wiki, work support tickets | Change infrastructure settings, approve access requests, manage users |
| **Range operator** | Create, build, change and remove ranges, manage infrastructure and hosts, create and update templates, approve schedule bookings, edit the wiki, work support tickets | Author scenarios or exercises, see Student records |
| **Administrator** | All of the above, plus approve access requests, manage users, teams, tenants, integrations, usage and cost, maintenance windows, the audit log and the Rules of use | Nothing is held back inside their own organisation |

An administrator's reach stops at their own organisation (tenant). Records of one organisation are never shown to another.

## What each role sees in the menu

| Menu entry | Student | Observer | Instructor | Range operator | Administrator |
|---|---|---|---|---|---|
| Dashboard, Learning, Exercises, Wiki | yes | yes | yes | yes | yes |
| My classes | yes | | | | |
| Student progress | | | yes | | yes |
| Authoring Studio | | | yes | yes | yes |
| Ops Center, Telemetry | | yes | yes | yes | yes |
| Schedule, Calendar | | yes | yes | yes | yes |
| Classes | | yes | yes | | yes |
| Scoring & AAR | yes | yes | yes | | yes |
| Unit readiness | | yes | yes | | yes |
| Students | | | yes | | yes |
| Support | yes | | yes | yes | yes |
| Teams | | | yes | | yes |
| Infrastructure, AI Orchestrator | | | yes | yes | yes |
| Approvals, Maintenance windows, Usage and cost | | | | | yes |
| Integrations, Users, Rules of use, Admin | | | | | yes |

Staff see **Classes** where a Student sees **My classes**. Each entry is described in [Finding your way](wiki:start-here/finding-your-way).

## Who grants roles

- **A Student on a class roll call** is admitted as a Student when they first sign in. Nobody has to approve anything.
- **Anyone else** asks for access (see [Signing in](wiki:start-here/signing-in)). An administrator reviews the request on the **Approvals** page and picks the role.
- **The staff roles** (instructor, range operator, administrator) can only be granted by an administrator. Nobody can grant a role with more authority than their own.
- Being in a directory group only suggests a role. The role on the account is the one the approver chose.

If your role is wrong, ask your administrator. If you need to see a page you do not have, say which one and why when you ask.
