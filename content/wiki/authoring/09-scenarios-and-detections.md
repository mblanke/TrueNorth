---
title: Scenarios, MESL, detections and threat intel
parent: overview
tags: scenarios,detections,sigma,threat-intel,forge
---

# Scenarios, MESL, detections and threat intel

These tabs of **Authoring Studio** write the content an exercise runs on. Scenario and MESL work needs exercise or scenario authoring rights (instructors, administrators). Detections and Threat intel need `range:update`, so range operators see them too.

## Scenarios

**Authoring Studio → Scenarios** ("Author the timeline and objectives an exercise runs on"). Needs `scenario:create`.

A scenario is YAML: a name, a version, the **range template** it runs on, a **timeline** and **objectives**. The editor has **Metadata**, **Timeline**, **Objectives** and a **YAML** preview.

- **Timeline**: each event has a time (`M:SS` or `HH:MM`), an **Action** (the injector) and its parameters. Events run in list order; the time positions them in exercise time. There are no dependencies or conditions: give a later event a later time. Placeholders like `{{ name }}` render only in an objective's query and username, not in timeline parameters.
- **Injectors**: all but the last build synthetic records and touch no host: `email_phish`, `dns_spike`, `http_burst`, `simulated_execution`, `identity_new_admin_user`, `network_scan`, `file_operation`, `c2_beacon`, `ad_attack`, and `greyspace_breadcrumb` (which plants or removes breadcrumbs in the range's Greyspace).
- **Objectives**: an **Id**, a **Type** (`detection`, `response` or `deliverable`), a **Validator** and **Points**. Common validators are `opensearch_query`, `manual_ack`, `deliverable_check`, `user_disabled` and `greyspace_breadcrumb`. Three validators are refused: `firewall_rule`, `process_killed`, `network_isolated`.

Buttons: **Validate** (schema problems are listed), **Save**, and a **Public** toggle ("visible to every tenant"). **Draft with AI** takes up to ten objectives, a difficulty and a duration, and validates the draft before showing it. A scenario that uses a feature the editor cannot round-trip opens **Read-only**; Save is off so nothing is dropped.

In a team exercise an instructor judges every objective, whatever the validator. A `detection` objective's query is the instructor's look-for guidance, not an answer key and not automatic credit. Only an `opensearch_query` with `require_observed: true` is scored by the engine, and then from observed telemetry only; fewer matches than the threshold leave it **unscored**, never failed. See [Exercises](wiki:authoring/exercises) and [Judging team exercises](wiki:instructors/team-exercises-judged).

The full schema, parameters and a walkthrough are in `docs/scenarios.md`. Six scenarios ship under `content/scenarios/`.

## MESL

**Authoring Studio → MESL**, titled *Collective Exercises*. Each exercise shows its objective and serial counts and an **Open MESL** button. It is covered in [Exercises](wiki:authoring/exercises).

## Forge

**Authoring Studio → Forge** (*Exercise Forge*) is a four-step wizard: **Source**, **Configure**, **Preview**, **Result**.

1. **Source**: **From Feed** (a threat intelligence feed), **Manual Indicators** (type, value, severity: IPv4, domain, SHA-256, URL, email or CVE) or **From Curriculum** (a ready curriculum plus learning objectives, one per line).
2. **Configure**: a preset, **Difficulty**, **Duration**, **Objectives Count**, a **Range Template**, an optional **Range**, **Focus Areas** (detection, analysis, containment, eradication, recovery) and an optional name.
3. **Preview** shows the model used, indicators used, ATT&CK techniques and the scenario YAML. **Accept & Create Exercise** makes the exercise.
4. **Result** links to **Open Exercise** and **Open in Scenario Studio**.

It makes a one-shot scenario and exercise. Nothing reviews it and it produces no instructor material, so read the YAML and check it against your range template before you run it. A forge history panel lists earlier runs.

## Detections

**Authoring Studio → Detections** is the *Detection Rule Editor*: Sigma-compatible rules. List filters: search titles, **Status** (draft, testing, stable, deprecated) and **Level** (informational to critical). A rule has a title, level, status, description, Sigma ID, logsource category, product and service, ATT&CK techniques, false positives, tags and the **Sigma YAML**. **Validate YAML** (the check icon) reports errors and warnings. **Draft with AI** takes an ATT&CK technique id such as `T1059.001`, a data source (Sysmon, Zeek or Suricata) and a format (Sigma, OpenSearch or Suricata). Review any drafted rule before relying on it.

## Threat intel

**Authoring Studio → Threat intel** lists indicator feeds for your tenant. Add one with a **Feed name** and optionally a **CSV URL**. A feed with a URL has **Pull now**; any feed has **Upload CSV**. Columns: `type`, `value`, `first_seen`, `mitre_technique`. After a pull the screen shows created, updated, deactivated and rejected counts and the first rejected rows, so you can fix the feed. Forge uses these feeds as a source. They are not the release and vulnerability feeds of the content clock; see [Content library and review](wiki:authoring/content-library-and-review).
