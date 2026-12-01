---
title: Content calendar and the review clock
parent: first-day
tags: administration,first-day,content,calendar,review
---

# Content calendar and the review clock

All content has a review date: courses, modules, labs, scenarios, range templates and golden images.

- An item becomes **stale** when its review is overdue (90 days by default).
- It also becomes stale when a feed flags something it is built from. The flag flows down the chain: golden image, then the range templates using it, then the courses using those. See [Content feeds](wiki:administration/content-feeds).

## The Content view

**Prepare & Operate → Calendar → Content**:

- Items sit on their review-due dates in **Week** or **Month** view, coloured by theme. The theme chips filter them.
- **Stale now** lists everything stale, with its reason.
- On an item:
  - **Mark reviewed** resets its clock and clears what it caused downstream.
  - **Assign reviewer** sets who reviews it.
  - **Retire** (admins only) takes it off the calendar.

Instructors see this calendar read-only, except for items they own or have been assigned. Range ops can see it.

## The Proven chip

The selected item on the Content view, a course's page, each range template card in **Create → Authoring Studio → Content**, and the scenario studio show a chip for staff who can read the content clock: **Proven**, or **Not proven: <reasons>**. **Why** lists the three conditions and their evidence:

1. a range built from the template as it is now reached Certified;
2. it was used with passing evidence (a closed class with a passing Student, or a completed exercise at 70% or more);
3. the content clock does not call it stale.

It is worked out each time it is shown. An item ported here from another site reads "Ported here … It must be proven on this site too."

## Port content (platform administrator)

Beside the Content calendar, a **Port content** panel moves **proven** courses, range templates, scenarios and exercise templates between sites as a signed bundle. Golden templates travel separately ([Golden images](wiki:administration/golden-images)).

**Export**

1. **Choose content to export**, tick what to move (anything not proven is greyed with its reason).
2. **Export proven content**. If anything selected, or anything it needs, is not proven, nothing is exported and the panel lists each item with its reasons.

**Import**

1. At the importing site, set `tn_content_port_trusted_keys` to the exporting site's public key and [re-run the installer](wiki:administration/first-day). The key is shown under **This site's key → Show** on the exporting site's panel. With none set, the importing site refuses every bundle.
2. Port the golden templates the bundle names that this site lacks; the preview lists them as "Port this golden template first".
3. Optionally tick **Land as shared content** (unticked by default; it lands the import as content every tenant can read). Press **Preview a bundle**. The preview shows each item as New, Update, Unchanged, Conflict, Refused or Skipped, with a diff.
4. Tick **Replace what is here** on each conflict you accept, then press **Import**. A bundle can be imported once.

Everything lands not yet proven here; courses land unpublished. Every account password in a range template is removed in the bundle: set the scenario passwords again on the new site before building from it (see [Range credentials](wiki:administration/range-credentials)).

## API only

Setting a content type's review cycle (90 to 120 days), adding or renaming themes, and setting an item's owner, themes or own cycle are **API only**: `/content-review/cycles`, `/content-review/themes` and `PATCH /content-review/items/{id}`. Shared themes and cycles need the platform administrator. See [API-only steps](wiki:administration/api-only-steps).

Details and the offline command line are in `docs/content-port.md` in the repository.
