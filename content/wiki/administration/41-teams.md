---
title: Teams
tags: administration,teams,exercises
---

# Teams

**Admin → Teams** is the screen titled **Team membership**. It shows who is on each team and, for those allowed, changes it. Creating and editing the teams themselves (name, type, size, colour) is done by administrators on **Admin → Users → Teams**.

## Who may use it

| Role | What they get |
|---|---|
| Admin | Every team of the organisation: add and remove people, and manage the teams on the **Users** screen |
| Instructor | Read access to every team. They create teams for exercises they run (upcoming or running sessions) and put Students on those; every other team is read-only for them |
| Range Ops, Observer, Student | No **Teams** entry in the menu |

The API enforces this too: changing a team needs the administrator's right, or the instructor's right limited to a team of an exercise they run. A completed or cancelled exercise's team is frozen, administrators included.

## What the screen shows

A list of teams on the left, each with its colour. Pick one to see its people: name, email, **Team role**, joined date, and (if you may change the team) a **Remove** button. Above the table it shows how many people are on the team, the maximum if one is set, and the team type.

## Add a person to a team

1. Open **Admin → Teams** and select the team.
2. In **Person**, choose someone. The list offers active people not already on the team. An Instructor sees Students only.
3. Optionally type a **Team role** (it defaults to `member`).
4. Press **Add**.

When the team has reached its maximum the form says **The team is full** and **Add** is disabled.

## Remove a person

Press **Remove** on their row and confirm. The person leaves the team; their account and their own records (progress, scores) are not changed. The removal is audited.

## Create a team for an exercise (Instructors)

An Instructor who runs exercises also sees **Exercise you run**, **Team name** and **Create team**. The new team belongs to that exercise and is not persistent. An Administrator creates standing teams on **Admin → Users → Teams**:

| Field | Notes |
|---|---|
| **Team Name** | Required |
| **Type** | Red, Blue, White, Green, Purple or Custom |
| **Description** | Optional |
| **Max Members** | Optional limit on the number of people |
| **Color Hex** | For example `#FF0000` |

Each card on that tab shows **Persistent** or **Temporary**, and has **Edit** and **Delete**.

## Related

- [Users and access](wiki:administration/users-and-access)
- [Running a class](wiki:instructors/running-a-class)
