---
title: Administrator's first day
tags: administration,first-day,setup
---

# Administrator's first day

This section is for the administrator of a freshly installed TrueNorth Range site. It starts after the installer has finished and ends when instructors can run classes. Day-to-day upkeep (backups, upgrades, alerts) is in [Day to day](wiki:administration/day-to-day).

Menu paths are written as **sidebar section → item → tab or card → button**.

## The order to work in

Follow the pages in this order. Each one ends with something you can check.

| # | Page | What you do |
|---|---|---|
| 1 | [Roles and the bootstrap administrator](wiki:administration/roles-and-bootstrap-admin) | Know which role you need to be, check who the platform administrator is, sign in |
| 2 | [Publish the Rules of use](wiki:administration/publish-rules-of-use) | Everyone must sign them before doing anything else |
| 3 | [Roll-call email domains](wiki:administration/roll-call-domains) | Let instructors add Students by email |
| 4 | [Capacity policy and maintenance windows](wiki:administration/capacity-and-maintenance) | Over-capacity policy, time zone, maintenance windows |
| 5 | [Golden images](wiki:administration/golden-images) | Promote the builds ranges will clone |
| 6 | [Enclave and result-transfer registry](wiki:administration/result-transfer-registry) | Identify the deployment, enrol trust keys |
| 7 | [Content feeds](wiki:administration/content-feeds) | Turn staleness feeds off, online or bundle |
| 8 | [AD status sync](wiki:administration/ad-status-sync) | Dry run first, then enable |
| 9 | [Email status](wiki:administration/email-status) | Know what stops working without a mail relay |
| 10 | [Tenants, units, instructors and observers](wiki:administration/tenants-units-people) | Give people their roles |
| 11 | [Content calendar and the review clock](wiki:administration/content-calendar-and-review) | Stale content, the Proven chip, porting content |
| 12 | [Approving class sessions](wiki:administration/approving-sessions) | Your daily job |
| 13 | [Moodle (optional)](wiki:administration/moodle-optional) | Only if the site runs Moodle |

Reference pages: [API-only steps](wiki:administration/api-only-steps), [Troubleshooting](wiki:administration/troubleshooting), [Known gaps](wiki:administration/known-gaps), and the [printable checklist](wiki:administration/admin-checklist).

## Where to start

Start with the first page: check who is the platform administrator before anything else, especially on a site that will have more than one tenant. Several steps (publishing the Rules of use, creating tenants, promoting golden images, the over-capacity policy) work only for the platform administrator.

## Things that have no screen yet

Some steps are marked **API only**. You do them with a bearer token; see [API-only steps](wiki:administration/api-only-steps). They are all collected in [Known gaps](wiki:administration/known-gaps).

## Re-run the installer

Several settings are installer variables in the site inventory (`inventory/site.yml`, created by the installer). To change one, edit it there and re-run the installer from `~/truenorth/install` on the TrueNorth server, always with `-i inventory/site.yml`:

```bash
cd ~/truenorth/install
ansible-playbook -i inventory/site.yml site.yml -K --ask-vault-pass
```

`-K` asks for the `tnadmin` sudo password and `--ask-vault-pass` for the vault password. Both come from the site's custodians; this wiki does not hold them. Add `--check` first for a dry run. The re-run re-renders the API's environment file and brings the stack back up, so the change is live when it finishes.

The full list of installer variables is in `install/README.md` in the repository.
