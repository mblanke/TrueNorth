---
title: Common problems
parent: day-to-day
tags: administration,operations,troubleshooting
---

# Common problems and their fixes

Check the matching row, then read the linked page. First-day problems are in [First-day troubleshooting](wiki:administration/troubleshooting).

## Sign-in and access

| Symptom | Cause | Fix |
|---|---|---|
| The site opens as an empty page; sign-in says `invalid_redirect_uri` | Opened by IP address | Always use `https://<your-site>/`; the workstation must resolve it |
| An AD user cannot sign in | Account disabled, not in the users OU, in a group only through a nested group, or its email is also a local account's | Check AD; Keycloak refuses an email collision |
| Someone lost their authenticator | none | Ask the platform operators (see the break-glass runbook in the repository, `docs/runbooks/break-glass.md`) |
| Everyone is stuck on the Rules of use page | A text nobody can agree to | Ask the platform operators (see the break-glass runbook in the repository, `docs/runbooks/break-glass.md`) |
| `BreakGlassAccountUsed` fires | Someone signed in with the local recovery account | Expected only during planned recovery; otherwise an incident ([Incident](wiki:administration/incident)) |

## Ranges and templates

| Symptom | Cause | Fix |
|---|---|---|
| A range refuses to build: image has no promoted build | The template was registered but not promoted | [Golden images](wiki:administration/golden-images) |
| Every range build fails with 403 | The vCenter role is missing a privilege, or is not assigned | The error names the privilege; fix the role in vCenter, then re-run the installer's vSphere stage (`playbooks/90-vsphere.yml`) |
| "MAC … is already used by …" | Another install, or a stray VM, uses this install's MAC slice | Give each install on a vCenter its own `tn_vsphere_mac_pool` |
| "built but not ready: … not reported by VMware Tools" | The guest never showed its planned address (Tools or cloud-init broken in the template) | Check the template, destroy the range, and make a new build of the template |
| A VM's `template_login` is `accepted` (Not safe) | The template's build password still logs in | Rebuild that range; if it repeats, the template is wrong: report it to the test site |
| A range is stuck `provisioning`; a worker died | Lost task | [Templates and ranges in operation](wiki:administration/templates-and-ranges-in-operation). Never reset state in SQL |

## Platform

| Symptom | Cause | Fix |
|---|---|---|
| Readiness degraded: OpenSearch `yellow` | An index asks for a replica on a one-node cluster | Re-run the installer's telemetry stage (`playbooks/70-telemetry.yml`) |
| Backup exit 3, 5 or 6 | No escrow; telemetry snapshot failed; audit archive does not verify | [Backup and restore](wiki:administration/backup-and-restore). Exit 6 is a security event |
| AI features answer 503 "AI is not configured" | `tn_ai_enabled: false`, by design | Enable AI in the installer if the site wants it; see [AI orchestrator](wiki:administration/ai-orchestrator) |
| AI test answers are empty | A reasoning model used its small `max_tokens` budget on reasoning | Test with `max_tokens` of 200 or more |
| Dashboards read "offline" everywhere | Prometheus is down, not the platform | Check System Health and `dc ps`, then `dc up -d prometheus` |
| A container is `Up` but its port answers nothing | Restarted without its port mapping | `dc up -d --force-recreate <service>` |
| The installer stops: a vault value differs from the persisted one | A first-start password was changed in the vault | Put the old value back (or empty it); to change it, use the installer's secret-rotation playbook ([Key rotation](wiki:administration/key-rotation)) |
| The installer stops: tables but no `alembic_version` | A database built outside migrations | Stop and ask the owner. Never stamp without a decision |
| The installer refuses an older release or a newer database | A downgrade | Intended; see [Upgrade](wiki:administration/upgrade) if you meant it |

## Someone must lose access now

Someone has left, or a live session must stop. What reaches an **open console** (a live screen on a class or lab range) and how fast:

| Act where | When the open console closes |
|---|---|
| Disable the user in **TrueNorth**: **Admin → Users → Delete** (it deactivates; **Re-enable** undoes it) | At the relay's next re-check, within about **10 seconds** |
| Take the Student off the class's roll call, end the session early (**Schedule → Move or resize**), cancel it (**Schedule → Cancel booking**, or **Cancel class** on the class) | Same: within about 10 seconds |
| Disable the user or sign them out in **AD or Keycloak only** | **Not at once.** At the nightly AD sync (02:00 UTC), or, for a console that stays open, at the **8-hour ceiling**, when it is closed and must be reopened |

The relay re-reads the user's account, the roll call and seat, the role and the session window every few seconds, and closes the socket when any of them no longer allows it. The sign-in token is checked only when the console connects, which is why the urgent step is always a TrueNorth-side one. Every class console grant is audited (`range_console_open`). See also [AD status sync](wiki:administration/ad-status-sync).
