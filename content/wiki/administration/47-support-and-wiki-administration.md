---
title: Support and wiki administration
tags: administration,support,wiki,tickets,settings
---

# Support and wiki administration

Everything an administrator sets up for **Support** (trouble tickets) and the **Wiki**. For the daily ticket work see [Working support tickets](wiki:instructors/working-support-tickets); for editing pages see [Editing the wiki](wiki:instructors/editing-the-wiki).

## What only administrators can do

| Task | Where |
|---|---|
| Add, rename, set the default of, delete ticket queues | **Support → Queues** |
| Delete tickets | On the ticket |
| Create and archive wiki spaces, restore archived ones | **Wiki** (**Show archived** on the list) |
| Load the built-in documentation | **Wiki → Load built-in documentation** |
| Reindex wiki search | The API call under *Search* below |

Instructors and Range Ops can read the staff-only wiki spaces, write pages and work tickets; Students file and follow their own tickets.

## Queues and categories

**Queues** decide where tickets land. Students' tickets go to the **default** queue.

1. Open **Support** and press **Queues** (administrators only).
2. **New queue**: enter a **Name** and optional **Description**, then **Add queue**.
3. **Make default** moves the default to another queue. The default itself cannot be unset; make another queue the default instead.
4. **Delete** removes a queue. It is refused while the queue still holds tickets ("Move this queue's tickets elsewhere") and the last queue cannot be deleted. A deleted queue's slug can be reused.

**Categories** are a fixed list that an administrator cannot edit: range or lab, VM console or access, network, account or sign-in, scoring, course content, TrueNorth itself, something else. The person filing picks one; staff can change it. **Labels** are free staff tags, never shown to the person who filed.

## Email notices

Ticket notices appear in the bell for everyone. When the install has an outgoing mail server, the *personal* events are also emailed: assigned to you, a reply, a status change, an internal note (staff). The "new ticket" broadcast stays in the bell only.

- **Set the mail server** with `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY`, `SMTP_USER`, `SMTP_PASSWORD` and `SMTP_FROM`; the installer's `tn_smtp_*` variables render them. Nothing is emailed without a host. See [Email status](wiki:administration/email-status), and **Admin → Admin → System Health → Email** for the current state.
- **Links** in an email use `WEB_BASE_URL`, else the installer's `LTI_WEB_BASE_URL`.
- **No ticket content leaves by email.** A message names the ticket (for example `TN-12`), says what happened and links to it. It carries no subject, details, reply text, internal-note text or person's name.
- **Opt-out.** Each person turns it off with **Email me about tickets** at the foot of the bell. The checkbox is hidden when the install has no mail server. You cannot change it for them.
- **Throttle.** Someone already emailed about a ticket in the last five minutes is not emailed about it again.
- **Best effort.** Each email is tried once after the change is saved. A failed send is logged and never fails the request; a restart in that moment drops the email, and the bell entry is already there.

## Live push to the bell

A new notification appears in the bell at once over a WebSocket (the browser opens its own `/ws/` channel; the server only lets a person open their own). Every part is optional: with no `/ws/` route at the edge, no Redis or a refused token, the bell polls instead.

- **Redis relay.** Production runs several API workers and a person's socket is on one of them, so the push is relayed between workers over Redis. It starts when `REDIS_URL` is set; `WS_REDIS_RELAY=false` turns it off, and an unreachable Redis falls back to the one worker. It keeps retrying, never delays startup and never logs the Redis address.
- **`WS_HEARTBEAT`** (on by default): keep it on. It closes a socket when its token expires or its person is disabled.
- With a socket connected the bell still checks every five minutes; with none, every minute.

## Images in wiki pages

Editors add an image with the **Image** button, by pasting or by dropping a file; a new page must be saved once first. Only PNG, JPEG, GIF and WebP up to 5 MB and 40 megapixels are accepted, at most 100 per page. SVG and HTML are refused. The file's type is read from its bytes, and metadata (location, camera data, comments) and any data after the end of the picture are stripped without changing the pixels.

- Whoever can see the page can see its image. A staff-only space, an unpublished page, an archived space or another organisation gives "not found".
- Taking the image out of the text does **not** delete it, because older revisions still point at it. Open **Images on this page** in the editor and press **Remove** to delete one for good. Do this for a sensitive screenshot.
- Deleting a page hides its images; the files stay in the wiki storage bucket until each is removed.
- **The edge limit.** The upload address `wiki/pages/<id>/images` must be in the edge's multipart upload location (50 MB). Other API requests are capped at 10 MB there. If you change the edge configuration, keep that address in the list.

## Search

Wiki search ranks through OpenSearch when `OPENSEARCH_URL` is set and `SEARCH_BACKEND` is not `null`. `WIKI_OPENSEARCH=false` switches it off; `true` forces it on. It supports stemming, phrases (`"lab reset"`), `-` and `NOT`, and title and tag boosts.

- **The database decides who may see a page.** OpenSearch returns only page ids, restricted to the organisation; the page is then loaded under the usual rules. A wrong or stale index cannot show anyone a page they may not read.
- **It falls back.** With no OpenSearch, a down one or one slower than 3 seconds, search is the plain text match.
- **Reindex.** Saves, restores, publishes, moves and deletes update the index after they commit. For pages that predate it, an administrator calls `POST /wiki/search/reindex` once after turning it on, and again after restoring the index from scratch. It covers one organisation, is safe to repeat and answers 409 if indexing is not enabled.

## AI triage of tickets

Staff see **AI triage** on a ticket when an AI backend is set up; **Suggest triage** returns a category, priority, up to four labels, a one-line summary and a reply hint, and related wiki pages. It only suggests: nothing changes until staff press **Apply** or **Add**.

- **Off until `TICKET_AI_TRIAGE=true`**, and unavailable when no real backend is primary (the mock engine only echoes the prompt). `TICKET_TRIAGE_MODEL` picks the model.
- **It uses the platform-wide primary backend** chosen under [AI Orchestrator](wiki:administration/ai-orchestrator), shared by every organisation. Turning it on is a platform decision.
- **What is sent:** the ticket's type, subject, description (first 3,000 characters), current category and priority, and the last three public replies (500 characters each). Not names or email addresses, not internal notes, not attachments. Nothing is stored; the audit log records who asked about which ticket, never the text.
- **Staff only, on request.** No automatic triage. Students never see it.
- **A person can make at most 6 requests a minute**; a request can occupy a worker for up to 45 seconds.

## The built-in documentation

These pages ship with the platform and are loaded into every organisation when the API starts.

- **Loading.** At start, each organisation gets the spaces and pages it lacks. A space or page that already exists, and was never edited, is refreshed to the shipped text; each refresh is a new revision, so history keeps the old text. `WIKI_DOCS_SEED=false` turns this off. The files are found at `TN_WIKI_DOCS_DIR`, else in the API image.
- **An organisation created later.** An administrator presses **Load built-in documentation** on the **Wiki** page (it calls `POST /wiki/docs/load`). It loads the caller's own organisation only, is safe to repeat and answers with counts of pages created, updated, unchanged and skipped.
- **A page someone edited is never overwritten.** Once a person saves a page, it is theirs.
- **A page or space someone deleted is not recreated**, and an archived space is left alone.
- **A name already in use.** If an organisation already has a space of the same address, the documentation goes to a second address ending in `-docs`.
- **Getting the latest text for an edited page.** The loader will not replace it, and deleting it does not bring it back. Copy what you want from the shipped text, or change the built-in source file in the repository (`content/wiki/`), which new organisations and pages nobody has edited receive.

## Related

- [Notifications and the bell](wiki:administration/notifications-and-the-bell)
- [Users and access](wiki:administration/users-and-access)
