---
title: Golden images
parent: first-day
tags: administration,first-day,golden-images,templates
---

# Golden images: promote, pin, port

A range clones golden templates. A build of a golden template is used only after the platform administrator **promotes** it. For how golden templates are authored, see [Golden templates](wiki:authoring/golden-templates).

## Promote a build

1. Build and replicate the template with the template kit (`infra/vsphere/packer/README.md` in the repository). Building it and registering the build in TrueNorth (the kit's **register-back** step) is normally done at the test site. On a fresh site the templates usually arrive already ported; see below.
2. **Admin → Infrastructure → Golden images** tab. The table shows **Image**, **Status**, **Promoted build** and **Checksum**. Images waiting for a promotion come first, marked **Needs promotion**. Filter by **Status** and **Promoted**, or sort by name or status.
3. Press **Builds** on the image. Its builds open under the row, with the hosts that have no copy of each one.
4. Press **Promote** on a build, type the **Reason** (required, kept in the audit log), then press **Promote** in the dialog.
   - A build with no host copy cannot be promoted.
   - Only the platform administrator sees the button.

## Pinning is automatic

Once an image has a promoted build, every new range clones exactly that build. It uses the copy on the target host, checked against the build's stamp. There is no separate pin button. Each VM records which build it got, and the range's **Certification** card shows the promoted build for every VM.

- `tn_template_allow_unpromoted` (default `false`) lets images with **no** promoted build through with a warning. Use it only while moving a site over. An image with a promoted build always uses it.
- A range refuses to build if its image has no promoted build: the template was registered but not promoted.
- Enabling or disabling a catalogue row, and importing the catalogue, are **API only** (`PATCH /golden-images/{id}`, `POST /golden-images/import-catalogue`). See [API-only steps](wiki:administration/api-only-steps).

## Port images from the test site

Golden templates are built and proven at a **test site**, then ported to each site with their build record, so every site clones the same checksummed build. Outline:

1. At the test site, export each template (the golden template itself, not a host-local copy) with its build record and checksums.
2. Carry the export to the site on approved media.
3. At the site: check the checksums, import the template once into the templates folder, replicate it to every range host, and register it with its build record (registering never promotes).
4. Promote it here, as above, with a reason such as "ported from the test site, build <build id>". The build must name a copy on every range host.
5. Prove it: build a small range that uses the image and look at its Certification card.

The template build passwords come from the test site's custodians. They are never in the kit and must already be in this site's vault. A newer build of the same template later repeats the same steps with a new build id; old host copies are pruned automatically once no promoted build uses them.

The exact commands for porting are in `docs/guides/06-operations-runbook.md` (section 4) in the repository. Content such as courses and range templates travels separately: [Content calendar and the review clock](wiki:administration/content-calendar-and-review).

Windows templates carry no product key; activation is applied at deploy from the site's KMS host or MAK. Until that setting exists, Windows range VMs run unactivated: fully functional, with a watermark.
