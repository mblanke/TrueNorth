---
title: Administrator first-day checklist
parent: first-day
tags: administration,first-day,checklist
---

# Administrator first-day checklist

Print this page and keep it with the site record. Fill in the blanks as you go.

```
Site: ____________________   Date: __________   Admin: ____________________

[ ] Signed in as the bootstrap admin (Sign in with SSO); MFA enrolled
[ ] Platform tenant checked: tn_platform_tenant_id empty (bootstrap tenant) or the operator's tenant id
[ ] Rules of use: Admin → Rules of use → draft selected → edited → Save draft → Publish
    [ ] "Sessions may be observed" section kept
    [ ] Signed it myself (I agree)
[ ] Roll-call email domains set (Classes → Roll-call domains → Change): ____________________
[ ] Site time zone set (tn_site_timezone), or UTC accepted
[ ] Over-capacity policy checked (Schedule → Over-capacity policy): Block / Warn
[ ] Maintenance windows entered (Admin → Maintenance windows)
[ ] Golden images: each needed image has a promoted build
    (Infrastructure → Golden images → Promote, reason given)
[ ] Images ported from the test site, if any
[ ] tn_enclave_id = ______________   classification = ______________
[ ] Trust keys enrolled, if this site transfers results
[ ] Feeds: off / online / bundle; checked on Calendar → Content → Feeds
[ ] AD status sync: dry run read (Users → AD Sync → Dry run now)
    [ ] every name checked     [ ] tn_ad_status_sync_dry_run: false after ___ nights
[ ] Email: Configured / Not configured (banner explained to instructors)
[ ] Tenants and units checked; instructors, range ops and observers given their roles
[ ] Approval queue checked (Calendar → Events → Awaiting approval)
[ ] Content calendar opened; Stale now list reviewed
```

Each line points to a page: start at [Administrator's first day](wiki:administration/first-day). When this is done, move on to [Day to day](wiki:administration/day-to-day).
