---
title: Notifications and the bell
tags: administration,notifications,bell,email
---

# Notifications and the bell

The **bell** in the toolbar is every signed-in person's inbox. It shows an unread count and the latest notifications. Clicking one marks it read and opens its page; **Mark all read** clears the count. Each person sees only their own, and nobody is told about their own action.

## What notifications exist

| Event | Who is told |
|---|---|
| A new ticket | All staff of the organisation (bell only) |
| A ticket is assigned | The assignee |
| A staff reply, or a status change by someone else | The person who filed it |
| A reply from the person who filed it | The assignee, or all staff if nobody is assigned |
| An internal note | The assignee, while they are still staff. Never the person who filed it |
| A Student is added to a class roll call (the Student already has an account) | That Student: "You are on the roll call for ..." with a link to **My classes** |
| A lab sits idle | The Student: "Your lab closes soon" |
| A class session is approved, rejected or given another proposed time | The session's Instructor and the class's lead Instructor |

A reply from a Student on a ticket that was waiting on them, resolved or closed moves it back to **Open**, so staff see it as work.

## How they arrive

- **Live.** A notification is pushed to the person's open browser the moment the change is saved, over a WebSocket. Nothing is pushed for a change that was rolled back. See [Support and wiki administration](wiki:administration/support-and-wiki-administration) for the relay and `WS_HEARTBEAT`.
- **Polling.** The count is also refreshed on every page change, every minute while the live connection is down and every five minutes while it is up, so the bell works with no live connection at all. A connection that is open but deaf (for example the relay lost Redis) is covered by that five-minute check.
- **Email.** Where the install has a mail server, some events are also emailed (below).

## Email

| Email is sent for | Email is not sent for |
|---|---|
| A ticket assigned to you, a reply, a status change, an internal note (staff) | The "new ticket" broadcast, and a reply to a ticket nobody owns yet: bell only |

Ticket emails carry no ticket content: they name the ticket (such as `TN-12`), say what happened and link to it. Class-session decisions (approved, rejected, another time proposed) are also emailed when the mail server is set, and they carry the session's name and a reason, so read them as ordinary mail.

Without a mail server nothing is emailed, and the bell still works. Admins see a banner while email is off; see [Email status](wiki:administration/email-status).

## What a person can change

Each person has one setting: **Email me about tickets**, a checkbox at the foot of the bell. Turning it off stops the ticket emails above; the bell is unaffected. No row means on. The checkbox is hidden when the install has no mail server, because it would do nothing.

The checkbox governs the ticket emails. There is no per-person setting for the other emails.

## What an administrator can and cannot change

| An administrator can | An administrator cannot |
|---|---|
| Turn email on or off for the whole install (the mail server settings) | Read or change anyone's bell, or mark it read for them |
| Turn live push on or off for the install (`WS_REDIS_RELAY`, `WS_HEARTBEAT`) | Switch a person's email opt-out on or off |
| Give someone a staff role, which makes them a recipient of staff notices | Edit which events create notifications, or who receives them |

The notification text is fixed by the platform. The endpoints behind the bell serve only the caller's own notifications; anyone else's is "not found".

## If someone says they get nothing

1. Is email on? **Admin → Admin → System Health → Email**. Without it, only the bell works.
2. Has the person turned off **Email me about tickets**? Ask them to look at the foot of the bell.
3. Is the person the one who caused the change? Nobody is notified of their own action.
4. Was an email sent for the same ticket in the last five minutes? Only one email per ticket per person per five minutes is sent; the bell still shows each one.
5. Are they staff on the ticket event? "New ticket" goes to staff of the organisation only.

## Related

- [Support and wiki administration](wiki:administration/support-and-wiki-administration)
- [Health and status](wiki:administration/health-and-status)
