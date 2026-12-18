---
title: Self-serve labs and "Labs are busy"
parent: running-a-class
tags: instructor,labs,capacity
---

Self-serve modules have labs that a Student starts on demand, without a booking. They start from the course's activity on the site's Moodle: one **Start lab: {module title}** activity per lab module, created when the course is published to Moodle. There is no Start lab button in TrueNorth itself.

> **Moodle is optional.** It is installed only when the installer's `tn_moodle_enabled` is true (false by default), and a course reaches it only when the course's accepted release is published to the site's Moodle. Until both, the course page has no **Open in Moodle** button and the Student has no Start lab to press. Ask your administrator whether the site has Moodle and whether the course has been published to it.

## Why a Student sees "Labs are busy"

Self-serve labs only use the **capacity left over** after approved classes (your class's whole span included) plus everything running now. When a lab doesn't fit, the Student sees:

> **Labs are busy, next free at HH:MM**

The time is in the site's time zone (`tn_site_timezone` at install; the host's zone if empty, else UTC). A day is added when it isn't today. Common causes:

- an approved class (yours or another's) holds the capacity the lab would need;
- labs already running are counted until their maximum lifetime;
- the Student already has a lab running (one at a time), or other labs are queued first.

A pending booking holds nothing, so approving your class can make labs busy that weren't before.

## Labs inside your class

A lab of your course can draw on a session's capacity instead of the leftover, and then ends with your class. This needs a **collective session with no range template and no range** for the class's course.

The Schedule form can't create one (it requires a template). The API can, and the class's **lead** may send it themselves (an administrator can too). It is the same booking the form makes, so it waits for approval like any class session:

    POST /api/schedule/events
    {
      "name": "C201-26-03 lab window",
      "start_time": "2026-11-10T13:00:00Z",
      "end_time": "2026-11-10T17:00:00Z",
      "class_id": "<the class's id; GET /api/classes lists yours>",
      "range_mode": "collective",
      "vcpu_total": 32,
      "ram_mb_total": 131072,
      "disk_gb_total": 500
    }

Send no `template_id`, `range_id`, `exercise_id` or `scenario_id`: a collective session needs none of them (only an individual session needs a template). The typed totals are the capacity the session holds for the course's labs.

The session holds that capacity from when it is approved. A lab can draw on it only from shortly before the session's window starts (within the scheduler's provisioning lead, the `SCHEDULER_PROVISION_LEAD_MIN` setting on the API container, 30 minutes by default) until the window ends, only within what the session sized, and only for the class's own course.

## Idle labs

Idle labs close after **4 hours** without use, with an in-app warning 15 minutes before. Students who only use Moodle don't see that warning. No lab lasts more than 7 days.
