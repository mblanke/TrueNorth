---
title: Editing the wiki
tags: instructor,wiki
---

**Help → Wiki** is the built-in documentation. Staff (instructors, range ops, administrators) can write and edit pages. Administrators create and archive spaces.

## Spaces and who can read them

A **space** is a top-level collection of pages, such as this one. Each space is either:

- **Everyone, including students**; or
- **Staff only**, shown with a **staff only** tag on the Wiki page.

| | Student / Observer | Instructor / Range ops | Admin |
|---|---|---|---|
| Read spaces marked for everyone | yes | yes | yes |
| Read staff-only spaces and draft pages | no | yes | yes |
| Write and edit pages, see and restore history | no | yes | yes |
| Create and archive spaces | no | no | yes |

An administrator creates a space with **New space**: **Name**, **Address** (lowercase letters, numbers and dashes), **Description** and **Who can read it**.

## Find a page

- The **Search the wiki** box on the Wiki page searches every space you may read. Results appear after two characters. If the site has a search engine configured, results are ranked (word endings, "quoted phrases" and `-word` to exclude work); otherwise it matches plain text. Either way you only see pages you are allowed to read.
- In a space, the tree on the left lists the pages. Draft pages show "(draft)".
- Pages show breadcrumbs, their tags, and **In this section** for child pages.

## Write a page

1. Open the space and press **+ New page**, or open a page and press **Add child page**.
2. Fill in **Title** and the **Content (Markdown)**. The editor has a formatting toolbar and a preview you can show or hide.
3. **Sits under** places it in the tree (default **Top level of the space**). **Tags (comma separated)** helps search.
4. **Published (students can read it)**: leave it ticked to publish. Unticked, the page is a draft that only staff see.
5. When editing an existing page, **What changed? (optional)** goes into the history.
6. Press **Save**.

Markdown is cleaned before it is shown: scripts, event handlers, `javascript:` links, iframes, forms and styling attributes are removed.

## Images

Add an image with the **Image** button, by pasting a screenshot, or by dropping a file on the editor. A new page must be saved once first, because an image belongs to a page.

- Accepted: PNG, JPEG, GIF and WebP, up to 5 MB each, 40 megapixels, 100 per page. The type is taken from the file's contents, not its name. SVG and HTML are refused.
- Hidden data is removed on upload: camera and location metadata, comments and anything appended after the image. Phone photos keep their orientation.
- Whoever can read the page can see its image; the link alone grants nothing. Remote images are not loaded.
- **Removing an image:** deleting `![...](...)` from the text does **not** delete the image, because older revisions still point at it. Open **Images on this page** under the editor and press **Remove** to delete it for good. Do this for any sensitive screenshot.
- Generated range pages take no uploads.

## History and restore

Open a page and press **History**. The table lists each revision with its number, what changed, who and when. Press **View** to read one. **Restore** on an older revision creates a **new** revision with that content, so history is never rewritten. History is visible to staff only, because an old revision may predate publication.

## Edit conflicts

Every save carries the revision it started from. If someone saved in between, the editor shows "{name} saved this page while you were editing (now revision N)" and keeps your text. Choose:

- **Save my text over theirs**: theirs stays in History, and their publish setting, tags and position are kept;
- **Discard mine, load theirs**: then start again.

Copy anything you need before choosing.

## Delete and archive

- **Delete page** (on the page) deletes it and everything under it. Its images are hidden.
- **Archive this space** (administrators, under the page tree) hides the space from the wiki list and from Students entirely and makes its pages read-only for staff. Administrators find it with **Show archived** and can **Unarchive** it. Its address stays reserved meanwhile.

## Linking tickets and pages

AI triage on a support ticket suggests wiki pages whose title or tags share words with the subject, so good titles and tags help ([Working support tickets](wiki:instructors/working-support-tickets)).
