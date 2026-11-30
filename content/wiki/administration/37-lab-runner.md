---
title: "Runbook: lab runner"
parent: runbooks
tags: administration,runbooks,lab-runner,ci
---

# Runbook: lab runner (live vSphere tests)

This is done on the server by the platform operator: see `docs/runbooks/lab-runner.md`.

## Purpose

A GitHub Actions workflow ("Lab (live vSphere)") runs a test against the real vCenter: two Students' labs are built, reset, expired, cleaned up and reconciled. GitHub-hosted runners cannot reach the vCenter, so the job runs on a **self-hosted runner inside the lab network**.

This is a development and release-quality tool, not part of running classes. Use it only if you maintain the repository's CI for the site.

## When to use it

- You need proof that lab sessions work against a real vCenter (it is run by hand from the Actions page, "Run workflow").
- The nightly schedule is off until a runner is registered and one manual run has passed. The workflow never runs on push or pull request, because a self-hosted runner executes whatever the workflow checks out and must not run code from forks or unreviewed branches.
- A skipped test counts as a failed job: the test skips itself when a required setting is missing.

## What it needs

- **Network.** Outbound HTTPS only: to GitHub, to the package and container mirrors the workflow names, and to the vCenter. The runner needs no inbound port and no public address.
- **Host.** A dedicated, rebuildable Linux VM on the lab management network (2 vCPU, 4 GB RAM, 30 GB disk), not a hypervisor host and not the platform host. Docker Engine.
- **Account.** A dedicated vCenter service account scoped to the lab cluster, datastore, content library and lab port groups, nothing else. Its credentials are held as repository secrets, never in this wiki or in the repository.

## The phases

In words, in order: a repository administrator opens the self-hosted runner page in GitHub, which gives a short-lived registration token; the operator registers the runner on the VM as an unprivileged user with the label `truenorth-lab` and sets it up to survive reboots; the repository secrets the workflow lists are added (the values come from the site's custodians); and the workflow is run once by hand and its log read for the readiness timings.

## Operating notes

- **Cancelled runs can leak VMs.** The test reconciles leftovers by name at the end; a cancelled or timed-out job never gets there. Look for VMs named after lab range ids in the lab cluster and remove them.
- **Moving the runner or rotating its token:** remove the registration on the old VM, then register again. Registration tokens are single-use and short-lived.
- The runner updates itself. If it is ever suspected of compromise, rebuild the VM rather than patching it.
- If the repository is ever made public, remove the runner first or restrict it with a runner group limited to this workflow.
