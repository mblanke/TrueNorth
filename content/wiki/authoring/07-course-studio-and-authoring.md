---
title: Course tools
parent: overview
tags: courses,arc2,cmi5,curriculum
---

# Course tools

Courses are individual training. Three tools make them, and a fourth releases and publishes them. Do not confuse their names: **Authoring Studio** is the hub, **Course Studio** is one tab in it, and **Courses** is a different tab.

| Tool | Where | What it does |
|---|---|---|
| ARC² Course Studio | **Authoring Studio → Course Studio** | Turns a free-text request into a staged, checked course draft and a cmi5 package |
| Courses | **Authoring Studio → Courses** | Uploads, accepts and publishes course releases |
| Curriculum Forge | **Learn → Learning → Curriculum** | Drafts a course or quiz from uploaded courseware |
| Course administration | **Learn → Learning → Admin** | Instructor-side course management |

## ARC² Course Studio

The **Course Studio** tab is shown only where the server has ARC² enabled (administrators: the installer setting `tn_arc2_enabled`, `ARC2_STUDIO_ENABLED` on the API). Otherwise the tab is hidden, and opening the page says it is not enabled. Needs `course:author` (instructors, administrators). A project belongs to your tenant; another tenant's is not found.

**Data leaves the host.** With the installer defaults, every request, all feedback and the generated content go to the model provider's API (or the gateway set by `tn_arc2_anthropic_base_url`). Use it only where sending course material there is acceptable.

The screen has three parts: projects on the left, the pipeline chat in the middle, and a workspace on the right. A bar at the bottom shows the stage and its agents.

1. **+ New Project**, name it, and describe the course in the chat: audience, length, level, topic and limits. **Send** starts stage 1.
2. The run writes an outline and **stops for your review**. Read it on the **Outline** tab, then **Accept Outline**, or type feedback.
3. It generates the content, quizzes, lab and checks. QA retries a bounded number of times (the **To-do** tab shows the cycle as "of 3"), then hands over to a person.
4. At the second review, read the **Preview** tab, then **Approve & Package**, or type feedback.
5. The package is ready: **Download cmi5 ZIP**.

Workspace tabs: **Files** (the run's files), **Outline**, **Quiz Bank**, **Preview**, **Code** (read-only), **Lab** (inject timeline, range and noise floor) and **To-do**. The To-do list groups open actions as **Decide**, **Supply** or **Confirm**, and marks each as blocking promotion or advisory. A run with open actions is a package candidate, not an approved release.

A run says "Nothing has picked this up yet" when no runner is working. A project marked **TEST CONTENT** was accepted automatically on a test host. Nobody reviewed it; never give it to Students.

ARC² never commits, provisions, imports live or publishes. It makes the package; people promote it.

## From a package to a course

1. Build a release from an accepted run with the release tool (`python -m arc2.release build`; see `docs/arc2-course-studio.md`, section 14).
2. **Authoring Studio → Courses → Upload release** (`course:author`). The API recomputes every digest and refuses a mismatch.
3. **Accept** on the candidate (`course:release`), acknowledging each open action. Its content becomes the course's; earlier Students keep their attempts.
4. **Publish** to a registered Moodle. The course is built hidden, checked, then made live. A failed publication shows **Retry**. **Instructor pack** downloads the staff-only material. If **Publish** is disabled, register a Moodle under Integrations first.

## Curriculum Forge

**Learn → Learning → Curriculum** (instructors, administrators). Create a curriculum, then add sources: **Upload files** (PDF, DOCX, PPTX, MD, TXT, HTML) or a page URL. **Knowledge check** searches what was ingested. **Draft course with AI** takes a difficulty, a number of modules and an optional focus. **Generate quiz with AI** takes a topic, a question count and a difficulty. Quizzes can be published and exported as GIFT or Moodle XML. **Open Exercise Forge (curriculum mode)** drafts a range exercise from the learning objectives.

Drafts are not releases; review them in **Learning → Courses**.

## cmi5

cmi5 is the interoperable package format. A cmi5 ZIP on its own does not prove a destination supports launch, assessment and completion; test against the LMS you use. The Studio writes framework identifiers into a sidecar, outside the Student package.

## Related

- Where mapping and review show up: [Content library and review](wiki:authoring/content-library-and-review).
- Range exercises are separate: [Exercises](wiki:authoring/exercises).
