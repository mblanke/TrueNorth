---
title: Working support tickets
tags: instructor,support,tickets
---

**Help → Support** is the built-in ticket system. People report problems; staff (instructors, range ops, administrators) triage and answer them. For where to send people first, see [Getting help](wiki:start-here/getting-help).

## Who sees what

| | Student | Observer | Instructor / Range ops | Admin |
|---|---|---|---|---|
| File tickets | yes | no (Support explains this) | yes | yes |
| See tickets | only their own | no | everyone's in your organisation | everyone's |
| Internal notes | never see them | no | read and write | read and write |
| Triage, assign, the board | no | no | yes | yes |
| Queues, delete tickets | no | no | no | yes |

A reporter can edit their ticket's subject and details ("Edit subject and details"), close it once resolved, and reopen it. A reporter's reply to a ticket that is waiting on them, resolved or closed moves it back to **Open**, because no staff view lists finished tickets as work.

## The list

**Help → Support** shows the tabs **Assigned to me**, **All open**, **Reported by me** and **Resolved & closed**, a **Search or TN-number** box, and filters **About** (the category) and **Label**. The buttons at the top are **Board**, **Queues** (administrators) and **Report a problem**.

- Open work is ordered by priority first, then tickets nobody has taken before assigned ones.
- Each ticket has a key such as `TN-12`, numbered per organisation.
- Your last tab is remembered for the session.

## Statuses

**Open**, **In progress**, **Waiting on reporter**, **Resolved**, **Closed**.

## The board

**Board** (from Support) has one column per status. Drag a card to another column to change its status, or within a column to reorder. You can filter by **Queue** (default **All queues**) and by assignee (**Anyone** or **Me**), and press **New ticket**. The closed column shows the 50 most recent.

## Working a ticket

Open a ticket to see the description, attachments, the **Conversation** and the **History**. The sidebar holds what staff can change:

| Field | Notes |
|---|---|
| **Status** | The five statuses above |
| **Priority** | low, medium, high, critical. A person filing a ticket sees "Low", "Normal", "High" and "Blocking my exercise" |
| **Assignee** | Any staff member, or **Unassigned** |
| **Type** | "Something's broken", **Request**, **Task**, **Bug** |
| **About** | The category: range or lab, VM console or access, network, account or sign-in, scoring, course content, TrueNorth itself, something else |
| **Labels** | Staff triage tags (below) |
| **Queue** | Where it sits |

Every change to status, priority, type, assignee, queue, subject, details, the range or exercise link, and every attachment is recorded in the ticket's history. Staff can remove a linked range or exercise with **remove** beside it. "Report a problem" on the Exercises list, the exercise page and the Ranges list files a ticket with that exercise and its range already filled in.

### Reply or add an internal note

Write in the **Reply** box (Markdown works) and press **Send**. Tick **Internal note (staff only)** first to leave a note that the reporter never sees. Notes are tagged **Internal note**.

### Labels

Labels are lowercase, up to 10 per ticket, each up to 30 characters from `a-z 0-9 . _ : / -`. Add them in the **Add a label** box (suggestions come from labels already in use) and remove them with the x on the chip. They filter the list and show on board cards. A reporter never sees them.

### Attachments

**+ Attach files** adds screenshots or logs: up to 25 MB each and 10 files per upload. They are always downloaded as files and never shown in the browser.

## Queues

Administrators manage queues at **Support → Queues**: add one, choose the default (students' tickets go to the default queue), delete one. The last queue cannot be deleted.

## Notifications

The bell in the toolbar shows your unread count and your latest notifications. Clicking one marks it read and opens the ticket. Nobody is told about their own action.

| Event | Who is told |
|---|---|
| New ticket | every staff member of the organisation |
| Ticket assigned | the assignee |
| Staff reply, or status change by someone else | the reporter |
| Reporter reply | the assignee, or every staff member if unassigned |
| Internal note | the assignee (never the reporter) |

- **Live.** New notifications are pushed to your open browser, so the bell updates at once. If the live connection is not available at your site, the bell updates when you change page and polls every minute or so instead.
- **Email.** When the site has outgoing mail, the personal events (assigned to you, a reply, a status change, an internal note) are also emailed. The "new ticket" broadcast and a reporter's reply to an unassigned ticket stay in the bell only. An email names the ticket (`TN-12`), says what happened and links to it. It never contains the subject, details, reply text, note text or anyone's name. Someone emailed about a ticket in the last five minutes is not emailed about it again. Turn your own email off with **Email me about tickets** at the foot of the bell (the box is hidden when the site has no mail server).

## AI triage

On a ticket, staff may see **AI triage** in the sidebar. It appears only when an administrator has turned it on (`TICKET_AI_TRIAGE`) and a real AI backend is set up.

- It only **suggests**. Press **Suggest triage** and it offers a summary, a category, a priority, up to four labels, a hint for your reply and related wiki pages. Nothing changes until you press **Apply** (category, priority) or **Add** (labels) beside a suggestion.
- It runs only when you ask: there is no automatic triage, and Students never see it.
- What is sent to the site's AI backend: the ticket's type, subject, description (first 3,000 characters), current category and priority, and the last three public replies. Not names or emails, not internal notes, not attachments. Nothing is stored; the audit log records who asked about which ticket, never the text.
- You can make at most 6 requests a minute.
- The reply hint is for you to read. Nothing posts it. Check suggestions before you rely on them.
- Turning it on or off is an administrator's decision for the whole platform, not a setting you can change.
