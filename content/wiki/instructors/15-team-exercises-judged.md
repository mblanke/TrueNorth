---
title: Team exercises are judged by you
tags: instructor,exercise,scoring,judging
---

In a team exercise there is **no answer key and no automatic credit**. What counts as the team doing an objective is a judgement about what the team did, and an instructor (the white cell) makes it. This page says what that means on the screens.

## The rule

- An objective of an exercise, of any kind, is achieved only when an instructor **acknowledges** it. Nothing else marks it achieved: not a Student's detection, not a validator, not a simulated run.
- The exercise's score is the sum of the points of the objectives instructors acknowledged. A Student cannot earn or lose team credit.
- Lab sessions and course releases are different: they keep their own automatic checks. This page is about exercises.

## Who can judge

Instructors and administrators. Observers and Students see objectives but cannot award them. Range ops do not hold this permission.

## Judge an objective

1. **Review → Scoring & AAR**, then pick the exercise under **Select Exercise**.
2. The exercise's state, score and a progress bar show at the top. Each objective is a card showing its kind and points.
3. While the exercise is **running** or **paused**, each card has **Acknowledge**. Press it.
4. Write a note in **Note: what the team did**. It is saved with the judgement (up to 4000 characters).
5. For a detection objective you also see **Detections to cite** (optional, up to 20): the Students' recorded submissions on this objective in this run, each with the time, who, how many events it matched and the query. Tick the ones you relied on.
6. Press **Acknowledge** to save, or **Cancel**.

The card then shows **Achieved** with the time and your evidence, and the score is re-totalled. The judgement records who made it, your note and any detections you cited.

If the submissions cannot be loaded, the form says so and you can still judge with a note. If the exercise has closed or someone else judged first, the page reloads to show the current state.

## Withdraw a judgement

While the exercise is still running or paused, an achieved objective shows **Withdraw**. A confirmation asks "Withdraw the judgement on {objective}?": the objective goes back to not achieved and the score is re-totalled. Detections it cited go back to recorded. Both acknowledging and withdrawing are audited.

Once the exercise has ended, judgements can no longer be changed here.

## What Students do

On the exercise page a Student with a detection objective sees **Submit detection**. They type a query and the server checks it:

- only participants may submit;
- the query must use the closed search language ([Exercises, scoring and the AAR](wiki:instructors/exercises-scoring-aar)), and ground-truth labels are refused;
- it runs only inside the exercise's window.

The server records the query and how many in-window events it matched, and nothing more: no verdict, no credit. The Student sees "Recorded: your query matched N events. Your instructor judges the objective." They can submit at most 20 times per objective per run, and they see only their own submissions. You see everyone's on the objective you are judging. If the event store is down the submission fails and is not recorded. Submissions you cited show to the Student as "Cited by your instructor".

## Instructor guidance, not an answer key

A scenario's objective may carry a query. It is guidance on what to look for. It is never compared with anything, never earns credit, and stays staff-only. You can run it yourself in **Prepare & Operate → Telemetry**.

## Simulated runs

A simulated run (**Provision & Run (simulated)**) no longer achieves its objectives either. Like a real run, it stays running after its timeline until an instructor completes it, or its duration runs out.

## In the report

The after-action report shows each judgement as "Judged by {you}: {note} (cites N detections)". See [Exercises, scoring and the AAR](wiki:instructors/exercises-scoring-aar).

## Known limits

- The scenario's duration still completes an exercise when it runs out, and judging closes with it. Finish your judgements before the duration ends.
- A withdrawn judgement's xAPI "passed" statements stay in the learning record store; there is no way to void them yet.
- The cite checklist names Students by the first characters of their user id, not by name.
