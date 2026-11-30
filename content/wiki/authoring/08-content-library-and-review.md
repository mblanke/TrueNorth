---
title: Content library and review
parent: overview
tags: content,review,calendar,port,proven
---

# Content library and review

TrueNorth keeps its training content under `content/` in the repository and loads it through the API: range templates, scenarios, detection rules, inject packs, datasets and course files. Of these, the app shows range templates (**Content**), scenarios, detections and courses. This page covers the library, the review clock that keeps it current, and how content moves between sites.

## The Content tab

**Authoring Studio → Content** is the range template library, not a general catalogue. Each card shows a template's name, version, **Public** or **Private**, its host count, a **Validated** result and a **Proven** chip. Actions: **Edit**, **Validate**, **Use Template** (opens the Range Designer) and **Delete**. **New Template** opens the editor. Details: [Range templates](wiki:authoring/range-templates).

Shipped course files are drafts. Imports are always unpublished, and a course reaches Students only through a release. See [Course tools](wiki:authoring/course-studio-and-authoring).

## The review clock

**Prepare & Operate → Calendar → Content** (instructors, range operators, administrators; never observers or Students) shows all content on its review-due date: courses, modules, labs, scenarios, range templates and golden images. Items are coloured by theme and can be filtered by theme. Week and month views are available; the **Events** link beside it is the class calendar.

An item becomes due or stale three ways (ADR 0014, sections 22 to 24):

| Cause | Rule |
|---|---|
| Time | A review at least every 90 to 120 days. The default is 90; an administrator can set up to 120 per content type. |
| Releases | A new ISO or distribution release, or an end-of-life date, for anything the item is built from. |
| Vulnerabilities | A known-exploited vulnerability or an NVD entry, for software in its golden images or a technique it teaches. |

Staleness flows down: golden image, then the range templates that use it, then the courses and modules that use those ranges. An overdue review marks only the item itself.

Select an item to see its **Review cycle**, **Last review**, **Due**, **Owner**, **Reviewer**, what it **Depends on** and what it is **Used by**. A **STALE** item lists each reason and what raised it, and appears in **Stale now**. Buttons:

- **Mark reviewed** resets the clock and clears the item's own reasons (and what they caused downstream).
- **Assign reviewer**.
- **Retire** needs a reason and is for administrators.

Changing an exercise template's scenario, range template, roles or scaling rules flags it stale until it is reviewed again.

## Feeds

Release, end-of-life and vulnerability data (endoflife.date, CISA KEV, the NVD) flag golden templates stale through a product map (`content/catalogue/feed_products.yaml`). Where the site has internet and `tn_feeds_mode` is `online`, they are pulled daily. On an air-gapped site, a platform administrator imports a **feed bundle**, signed and verified against the site's configured key. Feeds are off on a fresh install. The **Feeds** panel appears for administrators. These are not the threat intel feeds used for exercises; see [Scenarios and detections](wiki:authoring/scenarios-and-detections).

## Proven

**Proven** is computed each time it is shown, never stored. It needs all three:

1. **Range certified**: a range built from the template **as it is now** reached *Certified for Students*. The record's plan hash must equal the SHA-256 of the template's current YAML, so editing a template makes it unproven until a range built from the new version is certified.
2. **Used with passing evidence**: a closed class with at least one Student who passed, or a completed exercise at 70% of its maximum. For an exercise template, an exercise made from it.
3. **Not stale** on the content clock.

A dependency this site cannot read leaves the item not proven. Anyone with `content_review:read` can read the chip.

## Port content

Courses, range templates, scenarios and exercise templates move to a new site only once proven (owner decision 2026-10-27). Only the platform administrator exports. In **Calendar → Content**, the **Port content** panel:

1. Select items; their dependencies come along.
2. **Export proven content**. If anything is not proven, nothing is exported and the refusal lists each reason.
3. The result is a signed JSON bundle.

On the new site, set `tn_content_port_trusted_keys` to the origin's public key first (with none set, nothing imports). **Preview** verifies the signature and shows each item's action and diff; **Import** creates or updates them. Everything lands **not yet proven here** and courses land unpublished.

A bundle never carries Students, enrolments, progress, results, names, credentials, tenant ids, media or the golden images themselves. Every account password is removed from a range template. Scenario passwords must be set again on the new site before a range is built. Golden templates move by their own procedure; a bundle only names the builds it needs. Exercises are one-offs and are not ported; exercise templates are.

## Career path, competency and pathways

These are viewer screens under **Learn → Learning**, not authoring tools:

- **Career path** shows the rank ladder and specialty streams, each stage with its courses and objectives. **Refresh** refetches after a crosswalk import, content import or path generation. An empty map means no programme data has been imported.
- **Competency** shows the NICE framework mapping, skill assessment and gap analysis.
- Specialist pathways and leadership and technical streams toward the later development periods (ADR 0018 and 0019) are a test fixture. They load as unpublished catalogue rows with no qualification claim. No authoring screen for them was found. Do not promise them to Students.

## Adding content

Content comes in by branch and pull request: put it in its section directory, validate it, dry-run it, and submit it with its ATT&CK mapping (`docs/content-library.md`).
