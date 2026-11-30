---
title: Range certification
parent: overview
tags: certification,isolation,evidence
---

# Range certification

Each build of a range has a **Range Certification Record**: an append-only record that answers "is this range safe, ready and certified for Students?". It is opened each time the range is provisioned. Decisions: ADR 0013 section 6. Code: `control-plane/api/app/range_certification/`.

## Where to see it

Open a range's page (**Authoring Studio → Ranges**, click the range's name). The **Certification** card shows the verdict, why, and a table of sections. Staff with `range:certification_read` see it: instructors, range operators and administrators. Buttons on the card:

- **Record evidence** appends the evidence TrueNorth holds now. Nothing recorded is ever changed.
- **Export JSON** is the signed copy that verifies. **Export PDF** is a readable copy that names the record's `record_sha256`.
- **Probe again** re-runs the isolation probes from every zone of a ready range. It never changes the range's state.
- **History** shows earlier entries; **Archived certifications** lists earlier builds.

## The verdicts

| Verdict | When |
|---|---|
| **Certified for Students** | Every required section is present and passing, and isolation is Isolated. |
| **Ready, not certified** | The range works, but evidence is missing or weaker than required. The reasons are listed. |
| **Not safe** | A check failed outright, for example a zone reachable outside its exceptions, a build password that still works, or a pinned build that does not match. |

The verdict is the API's; the screen never computes it. A single failure anywhere gives **Not safe**; a missing or incomplete required section gives **Ready, not certified**.

## The sections

| Section | Required | Records |
|---|---|---|
| Template provenance | yes | The promoted build id and checksum each VM got |
| Network allocation | yes | VLANs, CIDRs and MACs, and collision checks |
| Guest readiness | yes | That each machine's guest network came up |
| Credential state | yes | That the template password is invalidated and rotation is done |
| Isolation | yes | Per-zone probe results |
| Drift | no | Changes against the record over the range's life |
| Teardown | no | Verification that everything TrueNorth created is gone |
| Approvals, overrides and forces | no | Who did what; never changes the verdict |

## Isolation evidence

A probe runs in every security zone (one per range network) through the hypervisor's guest operations. Each check has one result:

| Result | Meaning |
|---|---|
| proven unreachable | The probe timed out and the zone's own self-test passed. |
| reachable | The target answered. |
| inconclusive | The self-test failed, the guest operation failed, or the zone has no probe. |
| connect failed only | A refused connect. It is not counted as proof. |

The verdict is **Isolated** only if every zone has a probe and every check outside the permitted exceptions is proven unreachable. The card shows the mode: in `warn` mode weak results are recorded but do not block a build; in `enforce` a range that is not proven isolated fails its build. The setting is `RANGE_ISOLATION_CHECK`, and it stays at `warn` until the network team decides the isolation model.

Read the evidence as "measured from this VM using this kind of account". Whoever controls a guest can fake its probes, so a later re-probe from VMs Students may control does not raise a verdict.

## Exporting and verifying

Exports are signed JSON in the format `truenorth.range-certification.v1`, with an Ed25519 signature. Do not trust the key inside an export on its own: fetch the platform's keys from `/range-certification/signing-keys`, record the current `key_id` out of band, and accept an export only if it verifies against a key you trust. A Python check is in `docs/range-certification.md`.

Records of earlier builds are purged `RANGE_CERT_RETENTION_MONTHS` months after they were opened (installer variable `tn_range_cert_retention_months`; default 12, `0` keeps them forever). A range's newest record is never purged. Export one before its `purge_after` date to keep it.

## Where it is used

- The **Proven** chip on templates and exercise templates needs a range built from the template, as it is now, to reach **Certified for Students**. See [Content library and review](wiki:authoring/content-library-and-review).
- **Drift and teardown**: the range page also shows drift warnings and teardown verification. Teardown deletes only items whose recorded ids match; anything else that merely carries the range's mark is reported as unidentified, not deleted, and an administrator confirms it by id.
