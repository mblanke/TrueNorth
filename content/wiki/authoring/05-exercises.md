---
title: Exercises and exercise templates
parent: overview
tags: exercises,templates,objectives,mesl
---

# Exercises and exercise templates

An **exercise** is one run of collective training (teams, roles, a shared range) with objectives and a score. **Prepare & Operate → Exercises** lists them. Exercises are collective training; courses are individual training and are built elsewhere (ADR 0017).

## Creating an exercise

There are three ways to make one:

1. **Exercises → New Exercise**: a **Name**, a **Range** and a **Scenario**, then **Create**. Needs `exercise:create` (instructors, administrators).
2. **Authoring Studio → MESL** (the page is titled *Collective Exercises*) **→ New Exercise**: a name, a range and, optionally, the first objectives, each with a reference, text and a measure of effectiveness. Open it with **Open MESL** to manage its serials.
3. **From an exercise template**, below.

**Authoring Studio → Forge** generates a scenario and an exercise; see [Scenarios and detections](wiki:authoring/scenarios-and-detections).

## The MESL

A **MESL** (Master Event Sequence List) is the ordered list of serials that drives a collective exercise. On the MESL page you can **Import objectives** and **Import MESL** from CSV, **Generate MESL** (which replaces every serial on the exercise) or edit a serial. A serial has a title, description, phase, scenario time (for example `D1 0800`), delivery method (`cyber`, `white_cell`, `email`, `radio`, `physical` or `opfor`), status (`planned`, `staged`, `delivered`, `responded` or `skipped`), an objective reference, an ATT&CK technique, from-cell, to-participant, expected action and measure of effectiveness. Click a status chip to cycle it.

A serial is not an inject. Injects are delivered by software; a serial may be delivered by a person.

## Running an exercise

States: `pending`, `running`, `paused`, `completed`, `cancelled`.

| In the Exercises list | When |
|---|---|
| **Start** | `pending` |
| **Pause**, **Resume** | `running`, `paused` |
| **Complete** | `running` or `paused` |
| **Rename**, **Save as template** | Rename while `pending` |
| **Generate AAR**, **Download AAR PDF** | `completed` |

The exercise page (click its name) shows the **Objectives**, an **Attack Timeline**, the **Inject log**, and the **Range Topology** with its notes, accounts and **Open 3D**. Staff also get **Provision & Run (simulated)** and, while it runs, **Open in Ops Center**. Injects write synthetic telemetry; they run no real attack. See [Telemetry and Ops Center](wiki:authoring/telemetry-and-ops-center).

## Objectives and scoring

In a team exercise **the instructor judges every objective**. Nothing marks one achieved automatically: not a Student's detection, not a validator, not a simulated run (ADR 0020).

- On the exercise page, while it is running or paused, **Acknowledge** on an objective opens **Note: what the team did**. For a detection objective you may cite up to a few Student detections as evidence. **Withdraw** takes a judgement back while the exercise is open.
- Students' submitted detections are recorded as evidence only.
- The score is points earned out of points available. **Scoring & AAR** (under Review) shows objectives, evidence and the after-action report.

How to judge in a live session: [Judging team exercises](wiki:instructors/team-exercises-judged). Running the class around it: [Running a class](wiki:instructors/running-a-class).

## Exercise templates

**Exercises → Templates** (instructors, administrators) lists the reusable part of a collective exercise: **Template**, **Contents** (objectives and serials), **Proven**. The editor holds:

- name, description, tags, **Scenario**, **Range template**, **Instructor notes**;
- **Teams**: name, side, **Min Students**, **Max** (0 means any);
- **Roles**: how many Students may take each role (min, max, default) and the machines each one gets, as a node type of the range template and a count;
- **Scaling rules** for shared machines: per network segment, per N participants (optionally of one role), or fixed;
- **Objectives** (reference, text, measure of effectiveness) and **MESL serials**.

The API checks that minimum is not above default, default not above maximum, names are unique and every team and role named exists. The MESL and notes are the exercise-control plan, so every endpoint, reads included, needs `exercise:create`.

Using one:

1. **Create exercise** on a template row: an **Exercise name** and a **Range** built from the template's range template.
2. The exercise gets a copy of the objectives and serials and remembers the template and its revision.
3. Editing a template never changes exercises already made. Deleting a template that exercises were made from is refused; retire it on the content clock instead.

**Save as template** on an exercise's row works the other way; an individual exercise is refused. A template shared by another tenant shows **Shared**: you can read it and create exercises from it, not change it. Shared templates are made by the platform administrator.

## Proven

The **Proven** chip is computed, never stored. It is **Proven** when a range built from the template's range template, as it is now, reached Certified; an exercise made from the template's current revision completed with a passing score (70%); and it is not stale on the content clock. Otherwise it reads **Not proven** and lists the reasons. See [Content library and review](wiki:authoring/content-library-and-review) and [Range certification](wiki:authoring/range-certification).
