---
title: Golden templates and the catalogue
parent: overview
tags: golden,images,catalogue
---

# Golden templates and the catalogue

A **golden template** is a machine image built ahead of time. Building a range only clones them, so a range never waits for an install. Administrators manage them; authors need to know what they can name in a template's `os` and how a range chooses a build. Decisions: ADR 0012, amended by ADR 0013.

## The catalogue

`content/catalogue/vm_iso_catalogue.csv` lists every image: its id, OS family, version, role, base ISO and source, licence gate, whether it is `enabled`, and its build status. A catalogue id is what a template's `os` refers to. The Golden images screen is seeded from this file.

Rules from ADR 0012 that still stand:

- Every enabled template is built from the repository with Packer, not by hand. Anything nobody can reproduce cannot be trusted.
- Templates carry no product keys. Test ranges run unactivated; production activation is applied at deploy, never baked in.
- Builds have no internet. Templates are as current as their ISOs and are rebuilt quarterly.
- A copy of each template is kept on every range host, so a clone stays on that host's disk.

Superseded by ADR 0013: the generic build password exists only while a template is being built. It is replaced for every account before a range is ready, and no site-wide default is used. See [Range credentials](wiki:administration/range-credentials).

## What "built" means

An image's status is one of **built**, **building**, **planned**, **failed** or **disabled**. An image counts as built when a test clone takes TrueNorth's customization (the Windows Sysprep name, address and range login, or Linux cloud-init), it is marked built in the golden-image list, and the test clone is deleted.

**Built is not enough to be used.** A range uses only a **promoted** build.

## Promoted builds

Each build records a build id, a checksum, the build date, the ISO checksum and the copy name on each host. The template kit registers a build; a person promotes it.

- **Promotion** is an audited action by the **platform administrator**, with a reason. It needs at least one host copy recorded for the build.
- When a range is provisioned, each image resolves to **one** promoted build. Placement chooses only hosts that hold that build's copy. A missing or mismatched copy on every host that fits fails the build.
- There is no newest-copy selection and no fallback to a plain name. Every VM of one image in a range runs the same verified build, and the certification record says which.
- Promoting replaces the earlier promoted build for new ranges. Ranges already built keep what they have.

**Transition setting.** While `TN_TEMPLATE_ALLOW_UNPROMOTED` allows an image (installer setting `tn_template_allow_unpromoted`; false by default), a built image with no promoted build can still be used, with a warning on the range, and clones the newest copy on the host. The moment an image has a promoted build, that image always uses it whatever the setting says.

## The Golden images screen

**Admin → Infrastructure → Golden images** (instructors, range operators and administrators can read it).

1. The list shows **Image**, **Status**, **Promoted build**, **Checksum** and a **Builds** button. Filters: **Status**, **Promoted**, **Sort by**. "Needs promotion" marks built, enabled images with no promoted build; they sort first by default.
2. **Builds** opens an image's builds: checksum, build date, ISO checksum, host copies, hosts with no copy (placement will not use them), who registered and promoted it, and an audit trail.
3. **Promote** appears for the platform administrator. It asks for a reason and lists what changes. A build that cannot be promoted says why.

## For authors

- Name only images that exist in the catalogue and are enabled. If a template needs an image that does not exist, ask the template builder; do not invent an id.
- A range built from a template whose image has no promoted build may fail to provision (unless the transition setting allows it). Check the Golden images screen first.
- Golden templates are not moved between sites by the content port. See [Content library and review](wiki:authoring/content-library-and-review).
- Building and replicating images is an administrator task: [Golden images](wiki:administration/golden-images).
