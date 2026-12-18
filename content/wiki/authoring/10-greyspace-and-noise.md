---
title: Greyspace and background noise
parent: overview
tags: greyspace,noise,realism
---

# Greyspace and background noise

Ranges are islands with no route out. Two features make them feel lived in: **Greyspace**, a simulated internet, and **background noise**, synthetic staff going about their day.

## Greyspace

Greyspace gives a range backbone routing, root DNS, rehosted websites, mail, time, optional HTTPS from its own root certificate authority, and attacker infrastructure. It was proven on a Docker test stack and on a simulator, **not on a real vCenter** (ADR 0007, `docs/greyspace-plan.md`). Treat a first real build as a trial.

### Attaching it

A range gets Greyspace one of two ways:

- a `greyspace:` block in its range template, as in the `greyspace-internet` template:

```yaml
greyspace:
  version: 1
  corpus_tier: t0
  site_packs: [news, search, social, webmail, dev]
  npc_profile: office-day
  threat_infra: true
  trust_ca: true
  network: greyspace
```

- the **Greyspace** settings panel: in the Range Designer's side panel (the Internet/Cloud item; save the range first), or its own page at **Authoring Studio → Ranges → *range* → Greyspace**.

The panel fields:

| Field | Meaning |
|---|---|
| **Corpus** | The site content tier: `t0` (about 20 synthetic sites, small), `t1` (a 5 GB test sample), `t2` (lab corpus, planned) or `full` (planned) |
| **Site packs** | Which groups of sites are served |
| **Public address space** | The public-looking prefix; defaults from the corpus |
| **Simulated users** | **Off**, **Office day** or **Quiet night**: people browsing, resolving names and sending mail inside the simulated internet |
| **Greyspace network (vSphere)** | The template network the Greyspace VM joins; its router routes the range to Greyspace |
| **Threat-actor infrastructure** | Attacker domains and pages |
| **HTTPS from the Greyspace root CA** | Certificates for every zone |

**Attach Greyspace** or **Save** stores it; **Detach** removes it. The status reads **Not attached**, **Configured**, **Starting on gs-core**, **Deployed**, **Waiting for a Greyspace host** or **Failed**, with the reason shown.

### How it runs

On vSphere a Greyspace VM (gs-core) is built with the range and configured after the range is ready, through guest operations. It needs a router on the named template network; routing is set up for VyOS routers only. The site content is read-only and shared; each range has its own writable overlay for breadcrumbs. Only the smallest tier works on vSphere so far, because the Greyspace VM has no storage network yet. Other backends report that infrastructure is pending.

### Breadcrumbs

A scenario's `greyspace_breadcrumb` injector hides a web file, a DNS record or a threat-feed entry in the range's Greyspace, with a per-exercise token Students cannot compute. No telemetry names a breadcrumb; Students find it by searching. Authoring breadcrumbs in the scenario editor is not built; write the injector parameters by hand. See [Scenarios and detections](wiki:authoring/scenarios-and-detections).

### Not built

Search, a command-and-control and payload host for threat infrastructure (only a stub of pages exists), log shipping to OpenSearch, and GHOSTS clients.

## Background noise

Noise makes the attack not the only thing on the network. Open it from a range's **Background noise** icon in **Authoring Studio → Ranges**. Needs `noise:read`; changing anything needs `noise:control` (instructors, administrators). Range operators and Students have no access. The page calls itself the white cell's view: only the white cell sees it.

### Setup

If noise is not deployed, the **Setup** view shows what will happen: which Linux machines of the template get an agent, their zone, a management address, and what is skipped. **Deploy noise** installs the agents over the management network. Students cannot see it. Noise that was deployed and then stopped offers **Start without re-deploying**.

### Live

| Control | What it does |
|---|---|
| **Noise level** slider, 0 to 100 | Sets the activity. Words shown: silent, quiet, an ordinary office day, busy, chaos. |
| Presets | **Quiet**, **Office day**, **Busy**, **Chaos** |
| **Set level to N** | Applies the slider |
| **Pause all noise** / **Resume noise** | Pauses without stopping |
| **Stop noise** | Stops it |

The page states what a level means: the share of staff at work, actions per person per hour, and how many eligible actions are lookalikes.

**Lookalikes** are harmless actions that look like an attack, such as an inventory scan or mistyped passwords. If a Student reports one, the debrief marks a false positive.

**What the staff did** shows the last hour's mix. **Ground truth** lists every action the personas took (time, machine, who, what, against what), with a filter for lookalikes only. Students never see it. **Agents** shows each machine's agent state. **Personas** lists the synthetic staff: name, role, department, machine and hours.

Noise is part of what the Telemetry screen and the injects produce; see [Telemetry and Ops Center](wiki:authoring/telemetry-and-ops-center).
