---
title: Close-out (pass, fail or incomplete)
parent: running-a-class
tags: instructor,class,close-out
---

## The Close-out card

**Classes → {class} → Close-out**. Every Student on the roll call, plus those who lost their seat, has a row:

- **Student**, **Attended**, **Course work**;
- **Detections**: not shown on **Unclassified** sites. Whether scores appear at all depends on the site's classification level (`tn_classification_level`, set at install);
- **Suggested**, **Result**, **Comment** (up to 1000 characters).

**Suggested** is pre-filled:

- **Incomplete:** no session was held, attendance (present plus excused) is below 80%, or graded course work isn't done;
- **Fail:** a graded module is below its pass mark;
- otherwise **Pass**.

## Close the class

1. Set **Result** for every Student (**Pass**, **Fail** or **Incomplete**). Add a **Comment**.
2. **Close the class**. There is no confirmation. It is refused while a session is building or under way.

What closing does:

- **Pass** completes the Student's enrolment, and so counts toward their qualification.
- **Fail** marks it failed.
- **Incomplete** leaves it open.
- The class becomes read-only. Unstarted sessions are cancelled and ranges torn down.

On **Unclassified** sites: "Unclassified: pass or fail only, no scores." Comments are still allowed.

## Export

**Export CSV** downloads attendance and results. Any staff member on the class can, observers included.

## Reopen

Reopening needs an administrator, with a reason (**Why reopen** then **Reopen**). Results stay. Cancelled sessions and torn-down ranges do not come back.

## Unit readiness

For you, observers and admins: **Review → Unit readiness** shows every class of your organisation in a date range:

- the Students' enrolment;
- recorded attendance (counts of present, excused and absent, never a percentage);
- the result (Pass, Fail, Incomplete or "Awaiting result", with your comment);
- the qualification a pass earned.

Filter with **From**, **To** and **Unit** (the free-text unit on the Student's user record). Export with **CSV** or **PDF**, or **Print**. It is read-only and shows your own tenant only. Each export is audited.

A qualification counts as earned only for a closed class whose Student passed and whose enrolment completed. A pass for someone with no account or no enrolment stays on the class only.
