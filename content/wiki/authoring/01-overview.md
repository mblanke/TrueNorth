---
title: Authoring overview
tags: authoring,tools,overview
---

# Authoring overview

This space explains how staff build and run ranges, exercises and content. It covers the tools under **Create → Authoring Studio**, plus the pages you use to run what you built. Who may open what depends on your role; see [Roles](wiki:start-here/roles). The API checks every action, so a hidden menu entry or a refused button is never a bug in your account.

## How the pieces fit

1. A **range template** describes machines, networks and accounts. It is the design. See [Range templates](wiki:authoring/range-templates).
2. A **range** is one running copy built from a template. Ranges clone **golden templates**, prebuilt machine images. See [Golden templates](wiki:authoring/golden-templates).
3. A **scenario** is a timeline of injects and a list of objectives, written against a range template.
4. An **exercise template** bundles teams, roles, objectives, the MESL (the ordered list of events), a scenario and a range template. An **exercise** is one run of it on a range. See [Exercises](wiki:authoring/exercises).
5. A **course** is individual training and is built in the course tools. Exercises are collective training. They are kept apart on purpose: an exercise template is never attached to a course.
6. A **class** books sessions on the calendar and brings Students to a range. Running one is covered in [Running a class](wiki:instructors/running-a-class).

## The tools

| Tool | Menu entry | Who sees it | What it produces |
|---|---|---|---|
| Ranges | Create → Authoring Studio → **Ranges** | Instructors, range operators, administrators | Ranges built from templates; open one for its operations, snapshots, certification and accounts |
| Range Designer | Ranges → **Open Designer** | Same as Ranges | A drawn topology saved as a range's template, or exported as YAML |
| Content | Authoring Studio → **Content** | Instructors, range operators, administrators | The library of range templates |
| Scenarios | Authoring Studio → **Scenarios** | Instructors, administrators | Scenario YAML: timeline and objectives |
| Detections | Authoring Studio → **Detections** | Instructors, range operators, administrators | Sigma-compatible detection rules |
| Threat intel | Authoring Studio → **Threat intel** | Same as Detections | Indicator feeds |
| MESL | Authoring Studio → **MESL** | Instructors, administrators | Collective exercises with objectives and event serials |
| Forge | Authoring Studio → **Forge** | Instructors, administrators | A generated scenario and exercise |
| Courses | Authoring Studio → **Courses** | Instructors, administrators | Course releases to accept and publish |
| Course Studio (ARC²) | Authoring Studio → **Course Studio** | Instructors, administrators, only where the server has it enabled | A staged course draft and a cmi5 package |
| Curriculum Forge | **Learn → Learning → Curriculum** tab | Instructors, administrators | Courses and quizzes drafted from uploaded courseware |
| Exercises and templates | **Prepare & Operate → Exercises**, then **Templates** | Exercises: everyone signed in. Templates: instructors, administrators | Exercises and exercise templates |
| Greyspace | Range Designer's Internet/Cloud item, or a range's own Greyspace page | Same as Ranges | A simulated internet attached to a range |
| Background noise | A range's **Background noise** icon in the Ranges list | Instructors, administrators | Synthetic staff activity |
| Telemetry | **Prepare & Operate → Telemetry** | Instructors, range operators, observers, administrators | Search and charts over a range's events |
| Ops Center | **Prepare & Operate → Ops Center** | Instructors, range operators, observers, administrators | The live view of one running exercise |
| Calendar → Content | **Prepare & Operate → Calendar**, **Content** view | Instructors, range operators, administrators | The review clock for all content |
| Golden images | **Admin → Infrastructure**, **Golden images** tab | Instructors, range operators, administrators read; the platform administrator promotes | Promoted builds |

Observers and Students get none of the Authoring Studio.

## Not built yet

**Exercise Studio**, a staged generator for collective exercises, is a design only. It has no menu entry or screen. See [Exercise Studio](wiki:authoring/exercise-studio).

## Pages in this space

- [Range templates](wiki:authoring/range-templates), [Golden templates](wiki:authoring/golden-templates), [Range certification](wiki:authoring/range-certification)
- [Exercises](wiki:authoring/exercises), [Exercise Studio](wiki:authoring/exercise-studio)
- [Course tools](wiki:authoring/course-studio-and-authoring), [Content library and review](wiki:authoring/content-library-and-review)
- [Scenarios and detections](wiki:authoring/scenarios-and-detections), [Greyspace and noise](wiki:authoring/greyspace-and-noise), [Telemetry and Ops Center](wiki:authoring/telemetry-and-ops-center)
- For range logins: [Range credentials](wiki:administration/range-credentials)
