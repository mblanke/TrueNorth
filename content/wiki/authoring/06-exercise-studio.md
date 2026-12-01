---
title: Exercise Studio (planned)
parent: overview
tags: exercises,generator,planned
---

# Exercise Studio (planned)

**Exercise Studio is a design, not a feature you can use.** There is no menu entry, tab or screen for it in the app today. ADR 0016 (accepted as a proposal, 2026-10-28) and `docs/exercise-studio.md` describe it; the plan lists it as work after general availability. This page says what is planned so you know what not to look for.

## The idea

Exercise Studio would do for collective exercises what the ARC² Course Studio does for courses: you describe what you want, it drafts everything in stages, checks it, proves it runs, and an administrator decides. It would never touch courses or individual labs.

## The planned flow

1. **Ask.** Free text, plus how many people take part in each role (for example analysts, red team, blue team, intel). Missing or unfitting numbers would stop the run at **Needs input** and ask.
2. **Check the outline.** Objectives, teams, roles, sizing and phases. Accept it or send feedback.
3. **Read the capacity report.** How many VMs, vCPU, RAM and disk the exercise needs, and whether the site can fit it.
4. **Dry run.** The Studio would draft the scenario, event list, injects, scoring notes, instructor pack and debrief template, build a small copy of the range, play the injects with simulated players, and tear it down. Three failures hand the run to an administrator.
5. **Promote.** An administrator accepts the preview, then promotes. Nothing is created before promotion, and promotion books and starts nothing.

Live attack injects would need a second administrator's approval, would be built only from a reviewed library of pre-approved actions, and would run only on a range certified isolated. Live would be off by default.

## What already exists

The parts the Studio would build on are in the app now:

- **Exercise templates** with teams, participant roles and sizing rules. See [Exercises](wiki:authoring/exercises). The template records only that roles and scaling rules are consistent; the sizing engine that reads them is part of the planned Studio.
- **Range certification** as the evidence a range is isolated. See [Range certification](wiki:authoring/range-certification).
- The **Proven** chip and signed content export. See [Content library and review](wiki:authoring/content-library-and-review).
- The ARC² Course Studio, which is the model for the staged flow. See [Course tools](wiki:authoring/course-studio-and-authoring).

## Rules that already hold

- Exercises are collective training and courses are individual training. An exercise template is never attached to a course.
- Instructors judge team exercises; there is no automatic credit and no answer key. See [Judging team exercises](wiki:instructors/team-exercises-judged).

Until the Studio exists, build an exercise by hand: a scenario, a range template, an exercise template, then **Create exercise**.
