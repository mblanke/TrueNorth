---
title: Content feeds
parent: first-day
tags: administration,first-day,feeds,content
---

# Content feeds: on or off

The feeds flag golden templates **stale** when a new release, an end-of-life date or a known-exploited vulnerability affects them. The flag flows down: golden image, then the range templates using it, scenarios, modules and courses. Flags appear on **Calendar → Content**, where **Mark reviewed** clears one.

The mode is set by `tn_feeds_mode`. It is **off** unless the site's installer settings set it, so check the value on **Calendar → Content → Feeds** (below) before assuming either.

| `tn_feeds_mode` | What happens |
|---|---|
| `off` | Nothing is pulled. Time-based review dates still work. |
| `online` | The worker with internet egress pulls endoflife.date, CISA KEV and the NVD daily at 04:10 UTC. Requests are GETs that name public products and carry no site data. |
| `bundle` | Air-gapped: the platform administrator imports a signed feed bundle. Set its public key in `tn_feeds_bundle_public_key`. |

Optional settings for `online`: `tn_feeds_http_proxy` (the site proxy), `tn_feeds_nvd_api_key` (raises the NVD rate limit; the key is held by the site's custodians, not in this wiki) and `tn_feeds_nvd_min_cvss` (default 9.0).

These are changed in the site's installer settings by the platform operator; see [Changing installer settings](wiki:administration/first-day).

## Check it

**Prepare & Operate → Calendar → Content → Feeds**. It shows **Off**, **Online** or **Signed bundles**, the last pull or import, and any errors. In online mode it also warns about any product-map entry that matched nothing. Look at it weekly; see [Day to day](wiki:administration/day-to-day).

## Air-gapped: signed bundles

The signing key is made once on a connected machine that has a checkout of the running release. Its public key goes into `tn_feeds_bundle_public_key`, and `tn_feeds_mode: bundle` is set. The private key stays on the connected machine (and its backup), never at the site. Each time (for example weekly) a bundle is built there and carried in.

At the site, the platform administrator imports it with **Import bundle** on the Feeds panel; the button appears once `tn_feeds_mode: bundle` is set and the installer has re-run. TrueNorth refuses, and records, a bundle that is unsigned, signed by another key, changed after signing, dated more than a day ahead, or older than the last import. Each bundle replaces the last: to undo a bad one, import a newer, correct one.

The commands to build a bundle are in `docs/guides/06-operations-runbook.md` (section 7) in the repository.
