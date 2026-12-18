# Agent work log

## 2026-11-30 — Mac — built-in wiki documentation (#571)

- **Done:** the wiki now starts with 89 pages in five spaces (Start here and For Students for
  everyone; Running classes, Administration and operations, Ranges exercises and content for staff).
  Source `content/wiki/`, loaded into every tenant at API start by `app/wiki_seed.py`
  (`WIKI_DOCS_SEED=false` off; `TN_WIKI_DOCS_DIR`), and `POST /wiki/docs/load` plus a **Load built-in
  documentation** button on the wiki page for a tenant created later. Never overwrites a page a person
  edited, never recreates one they deleted; updates are new revisions. Image ships the pages (Dockerfile COPY).
- **Rules the tests enforce** (`tests/api/test_wiki_content.py`): Student spaces name no host, address,
  environment variable or repo path; no page states a credential; **no host-level operating detail in any
  page** (server paths, shell/installer commands, vault names, break-glass): every instructor and range
  operator reads the staff spaces and there is no administrator-only space, so those stay in `docs/runbooks`;
  pages for everyone never link to staff spaces; one paragraph is one source line (the viewer breaks on
  every newline). The adversarial review found the host-level detail, the dead Student links, CRLF and
  deleted-slug failures; all fixed.
- **Open question for the owner:** "range default credentials can be in the repo". Main has none: ADR 0013
  §3 gives every range unique generated passwords, shown on the Credentials panel (audited), and says no
  credentials in wiki pages; no literal range password exists in the repo. The pages describe that. If the
  owner wants fixed documented defaults instead, that reverses ADR 0013 §3 (a provisioning change with its
  own issue and ADR), not a wiki edit.
- **Known drift:** `docs/guides/04-instructor-guide.md` §12 still says a Student's detection can earn
  credit automatically; ADR 0020 and the code say instructors judge. The wiki pages follow the ADR.
- **Next step:** PR for #571 after the gate; then the owner's answer on credentials.

## 2026-11-16 — Mac — last-mile plan, rc20 failed, rc21 published

- **Done:** audit #443 fixes merged (#482, #489-#496); rc20 tagged but its Release failed on a
  Trivy HIGH (musl, CVE-2026-107891, moodle image). Fixed in #497; opentelemetry CVE-2026-126360
  fixed in #498. **rc21 is published and signed** (run 43756198315, 16 assets). rc20 has no release.
- **Written:** `docs/last-mile-plan.md` (v1.1): the tiered plan to GA ~2026-11-24.
- **In progress:** Tier 0 (green main, land the 14 ready PRs), Tier 1 (clean-room doc blockers), rc22.
- **Next step:** diagnose `test_f30_companion_an_independent_request_is_not_starved_behind_the_lrs_proxy`
  (failed 2 of 3 CI runs, including main) and the `ad` lane; then land PRs small-first after merging main.
- **Blocked / unknown:** golden-image and template state at the work site is UNKNOWN (owner has not
  looked); the audit on site is the first on-site job. Upgrade drill baseline is rc19 (rc20 never
  published); rc19 to rc21 has no Alembic migration.
- **Owner decisions today:** credential rotation deferred until pre-prod or production; owner is
  the author (headers and git identity, item 1.10; name only, empty email, set for new commits);
  versioning for docs now, in-app content history after GA.

## 2026-09-26 — navigation proposal and model toolkit

- Reviewed navigation for learners, instructors, and administrators. Created an
  interactive proposal in the task visualization directory; application UI source
  was not changed.
- Added 15 canonical `SKILLS/tn-*/SKILL.md` workflows and 15 corresponding
  `.claude/agents/tn-*.md` roles. Retained the four existing agents and corrected
  stale baseline guidance in `test-engineer.md`.
- Added 30 relative discovery links under `.agents/skills` and `.claude/skills`,
  a root `AGENTS.md` entrypoint, toolkit index, and dated Taz model recommendation.
- Kept model selection inherited and existing host policy intact. No model weights
  downloaded, no Taz service changes, no application deployment.
- Validation: bundled `quick_validate.validate_skill` passed for all 15 skills;
  YAML, role/skill references, source pointers, documentation links, and discovery
  symlinks passed local checks. `git diff --check` passed.
- Prototype validation: Playwright with isolated Chrome passed workspace switching,
  instructor Prepare/Run/Review, learner continuation, administration tabs, and
  1024/736/390/320px overflow checks with no page errors. Desktop screenshot inspected.
- `bash scripts/dod.sh` blocked before tests: it reports Ruff unavailable, but
  `.venv/bin/python -m ruff --version` gives an executable-format error. `file
  .venv/bin/python` identifies a Linux ELF executable in this Mac checkout.
  Full application verification remains pending a compatible environment.
- Existing Compose changes, untracked nginx Dockerfile, and agent patches were
  present before this work and were left intact.

## 2026-11-04 — console relay test flake (Mac)

- `test_failed_dials_do_not_spend_a_grants_connections` (CI shard 4/5) was test isolation,
  not a product defect: failed dials never touch `dials` (only `service.record_dial` does).
  The relay's shielded `finally` clean-up keeps running on a worker thread after the
  TestClient has cancelled the app; under `isolated_db` its savepoint and the next socket's
  share one SQLite connection and release each other ("no such savepoint" →
  PendingRollbackError, then the next test's setup fails on `tenants.slug`).
- The serialization itself landed first in #430 (`_ONE_STATEMENT_AT_A_TIME`); PR #431,
  merged onto it, adds a deterministic regression test (holds the clean-up's savepoint open;
  fails without the lock) and puts the 4409 test's post-socket read under the lock.
- Next: merge the PR once CI is green.

## 2026-11-23 — installer renders Security Onion's install login (Mac)

- Site finding: env.production.j2 never wrote `VSPHERE_SO_INSTALL_USER` / `_PASSWORD`, so SOC
  ranges failed "no install login" on an installed host (hand-added on site; an upgrade drops them).
- Branch `fix/installer-so-install-login` off github/main (rc22): `tn_vsphere_so_install_user`
  (default `soadmin`, the API's name) / `tn_vsphere_so_install_password`
  (`vault_vsphere_so_install_password`, else `vault_template_linux_password`); preflight quote
  guard + vSphere warning; docs, CHANGELOG, tests. Adversarial review done (default changed from
  the Linux user to `soadmin` on its finding). Draft PR, not merged.
- Next: owner confirms the SO template's installer user is `soadmin` with the generic build
  password; on site, move the hand-added values into the inventory before the next upgrade.
## 2026-11-23 — #526 Windows Sysprep time zone (Mac, agent)

- Branch `fix/526-windows-customize-timezone` off github/main (rc22). Worker no longer
  hard-codes `timeZone=85`; `VSPHERE_WINDOWS_TIMEZONE` / `tn_vsphere_windows_timezone`
  (decimal Microsoft index, empty = none = index 0 on the wire) sets one. test-clone.sh
  takes `--tz N` (decimal) and passes hex to govc. Draft PR only.
- Open owner decision: the site's govc `-tz 85` was hex (index 133, invalid); decimal 85 was
  never tried. Site checks: `govc vm.customize -type Windows ... -tz 55` (= 85), and
  `tzutil /g` on a clone customized without a time zone (expect Dateline Standard Time?).
  If 85 works, set `tn_vsphere_windows_timezone: 85` or change the default.
- Update 2026-11-23: owner decided the default is 35 (Eastern Standard Time). Worker,
  installer (`tn_vsphere_windows_timezone: 35`), compose and test-clone.sh (`-tz 23`) now
  default to it. Acceptance on site: `scripts/lab/test-clone.sh srv2022` is accepted, and
  `tzutil /g` in the clone says "Eastern Standard Time".
## 2026-11-23 — depot mirrors and role media (Mac)

- Branch `fix/depot-mirrors-and-role-media` from github/main 5520dbe0 (rc22), draft PR.
- Part A (security/Parrot acng remaps) dropped here: PR #530 carries them; this PR merges after #530.
- B (designed tonight, NOT proven on site): Docker apt repo + Alpine via acng HTTPS-backend
  remaps; Nexus `quay-proxy` on 8084; greyspace-host pulls every pinned image by digest from
  the depot proxies (login as tn-build-read), re-tags on the containerd image store, checks
  each exact reference, seals daemon.json; Dockerfiles get APK_MIRROR; prefetch warms images
  (registry_prefetch.py), Docker Engine debs and apk packages. Tested locally with
  docker:29-dind, registry:2 pull-through and a real apt-cacher-ng with the rendered config.
- C: Microsoft role prerequisites downloaded to ~/.truenorth-work/role-installers (Mac only,
  not in the repo): MANIFEST.tsv + UPLOAD.md. MANUAL: mecm adk.zip, adkwinpe.zip
  (adksetup /layout on Windows), configmgr-prereqs.zip.
- Next (site, 08:30): re-run depot.yml (creates quay-proxy, widens tn-build-read), prefetch.yml,
  upload role installers per UPLOAD.md, build greyspace-host. The site capture shows
  `Offlinemode: 0` on the running depot: check it is meant to be online.

## 2026-11-23 — Mac — #527 Golden images: promote in place, sort and filter

- Branch `feat/527-golden-images-promote-ui` off github/main (rc22). The Golden images tab
  (Infrastructure page) already had builds + Promote since #240, but the builds opened in a
  section below the whole table and the reason was an optional field at its foot, so on a
  long list nothing visible happened. Now: builds open under the image row; Promote opens a
  dialog that requires a reason (≤500, kept in the audit entry); refusals shown under the
  image in plain words; status / promoted filters; default sort puts built-but-unpromoted
  images first with a "Needs promotion" flag. No API change.
- Tests: Karma specs (component + dialog); browser journey
  `test_admin_promotes_a_golden_image_build_with_a_reason` (real API, asserts the audit reason).
- Not verified: why `can_promote` hid the button at the work site, if it did. It is true only
  for an admin of PLATFORM_TENANT_ID (or a single-tenant install); check that on TN-MGMT01.
- Next: owner reviews the draft PR.

## 2026-11-23 — work-site golden-image kit fixes ported (Mac)

- Branch `fix/golden-image-kit-site-2026-11-23` off github/main (v1.2.0-rc22), one draft PR.
  Ports the day's TN-MGMT01 template-kit edits (captured in ~/.truenorth-work/
  site-capture-20261123/, reasons in its template-kit-server-edits.log) with tests:
  cloud-init re-enable/apt update/Kali mirror, Rocky marker, Debian use_mirror + cdrom
  source removal (cleanup.sh), srv2025 NVMe, srv2019 index 2, pfSense lsilogic-sas +
  pkgs.lock + SRV-following resolve, VyOS ethernet-node removal, build record 0644,
  "Host copies/<host>" folders, test-clone no -tz (#526) + IP slots, kali-gui and parrot
  variants, depot remaps (tnubusec, tnparrot), promote stopgap (#527), clear-unstamped
  (hooked into build-phase after a build) and friendly-tags, isos.conf filled.
- Not proven on site: pfSense controller, VyOS clones (still no Tools), parrot, srv2019.
- Not ported (separate decision): the site build dashboard (tn_build_dashboard.py).
- Follow-ups: drop the vsphere-iso.parrot source / build.sh ORDER entry; worker
  timeZone=85 (#526); Promote button (#527).
- Next: CI on the draft PR; adversarial-reviewer (provisioning change); then on site, rebuild
  pfsense and vyos with these files.
- Same day, after adversarial review of PR #530 (second commit): clear-unstamped-copies.sh
  fails closed on any govc read error and refuses (without --force) while
  TN_TEMPLATE_ALLOW_UNPROMOTED lets ranges use the copies; parrot no longer uses
  [trusted=yes]: Parrot's key (B711822346552E4D92DA02DF7A8286AF0E81EE4A, checked on
  parrotsec.org's key-verification page and deb.parrot.sh/parrot/misc/parrotsec.gpg) is
  committed in the script, signed-by only, nothing in trusted.gpg.d. Also: SRV targets limited
  to *.netgate.com/*.pfsense.org:443, explicit test-IP slots for every variant, promote
  script dry-run by default (--yes) and calls out an older promoted build, catalogue parrot
  version "7 (echo, rolling)". Not done: pfSense packagesite signature check.

## 2026-11-23 — work site: rc22 install and golden-image builds (Mac, on site)

- vCenter was down at arrival (esx01 off; owner restarted it). rc22 installed on TN-MGMT01 from rc13.
- Built golden images from a staged rc22 kit on TN-MGMT01; 13 built, tested on esx02-04 and promoted
  (record: docs/lab-checks/audit-2026-11-23.md). Promote UI is missing in rc22 (#527); Windows
  customization timeZone is rejected by vCenter 8.0.3 (#526).
- Server-side kit edits captured to the Mac at ~/.truenorth-work/site-capture-20261123 and being ported
  tonight as draft PRs (kit fixes, #526, #527, installer SO login, depot mirrors + role installers).
- Overnight on the host: srv2019, parrot, vyos -> pfsense, Windows roles, srv2022/win11 rebuilds.
  Dashboard: http://10.30.30.20:8099 (office network).
- Next (on site 2026-11-24 08:30): read overnight results; vyos console session; win10 watched boot;
  upload role installers to the depot; greyspace mirrors; promote what passed; set depot caches offline.

## 2026-11-24 to 11-26 — work site day 2, then the merge run from home (Mac)

- On site 11-24: srv2022, win11-24h2 and pfsense promoted on the owner's word; 16 of 27 images
  built and tested. Record: docs/lab-checks/audit-2026-11-23.md, "Follow-up on site, 2026-11-24".
- Open on site: parrot (fifth run, result UNKNOWN), srv2019 and win10-22h2 (VMware Tools never
  installs in the guest; cause not found), vyos, role installers, greyspace mirrors.
  ubuntu-webstack passed; promotion approved by the owner, not done (lab unreachable from home).
- Merged on the owner's word, each on full CI green against main, squashed: #532, #515, #533,
  #529, #516, #534, #518, #530, #519, #521, #523, #524, #525, #535. Every open site PR appended to this
  file, so the entries of #534, #529 and #530 were moved into this PR (it merges last).
- #530 also carries the 11-24 site fixes (pfSense installer hotkeys; Parrot http sources and
  apt retries). The Parrot part is not proven end to end, and was never run against that
  branch's pinned-key checks.
- #535: the Golden Images promote journey reopened the status filter while its panel was still
  closing; main's journeys lane failed on it three times. Two other intermittent journey
  failures on main are not diagnosed: the helpdesk assignee journey ("CSRF token missing or
  invalid", twice) and the Moodle cmi5 journey (browser closed, once).
- Faster range builds (plan of 2026-11-25): every range VM is a full clone today and nothing
  timed a build. #536 records seconds per build phase; linked clones, class-range reset by
  snapshot revert and pod masters follow, decided on the first timed builds.
- Next on site: one timed build each of medium-enterprise and soc-training (read `timings` in
  the range's provisioner output); the parrot5 result; promote ubuntu-webstack; srv2019/win10
  Tools diagnosis from the guest console; delete the leftover vyos test clones; the depot
  apt-cacher-ng watchdog.

## 2026-11-26 — CSRF fix and rc23 (Mac, from home)

- #538 merged on the owner's word (issue #537): the API issued a new CSRF cookie on every
  read, so a write whose header was read before a read landed got 403. That was the
  intermittent helpdesk journey failure. Now the cookie is issued once and the web app reads
  it at send time. The Moodle cmi5 "browser closed" failure is possibly the same; not shown.
- #539 opened: the CSRF cookie's `Secure` flag is probably not set behind nginx (inferred
  from code). First step is on the work host: read the Set-Cookie header through nginx.
- rc23 cut on the owner's word. Upgrade notes: docs/release-notes/v1.2.0-rc23.md. Before
  upgrading TN-MGMT01 from rc22: put the Security Onion install login (hand-added to
  `.env.production` on 2026-11-23) into the inventory or vault, or the installer replaces it.
- Next on site: install rc23, then the list in the entry above. `journeys` as a required
  check (#197) waits for about five green runs on main and is the owner's setting to change.


## 2026-11-27 — rc23 verified, air-gapped signature check fixed, next-visit page (Mac, from home)

- rc23 release verified from the published assets: signed manifest and SHA256SUMS (online and
  with a trusted-root file), 21 of 21 checksums, 6 of 6 image signatures and SBOM
  attestations, tags match digests, a changed manifest and a wrong identity are refused.
  Done with Homebrew cosign v3.1.3, not the installer's pinned binary.
- #542 merged on the owner's word (issue #541): the installer's air-gapped check no longer
  passes cosign's deprecated `--offline`. It is on main after the rc23 tag, so it ships with
  the next rc. Not done: the installer itself run with `tn_release_trusted_root` on a host
  with no route out.
- Main is green at 7b1c5fc7. No open PRs.
- Staged on the Mac for the visit: the rc23 install checkout and the verified release files
  with `trusted_root.json` (paths in docs/lab-checks/next-visit-rc23.md).
- Waiting on the owner: `approvals.yml` (draft, not in the repo); Qwen names still in the
  write-gate allowlist against the no-Chinese-models rule; `journeys` as a required check (#197).
- Next on site: docs/lab-checks/next-visit-rc23.md, top to bottom.

## 2026-11-27 — Usage and cost S1: per-Student cost report and rate cards (Mac)

- Branch `feat/usage-cost-s1` off github/main 48da4326. Plan of record:
  `~/.claude/plans/come-up-with-a-wild-scroll-of-5e96f448-19c1-4195-96f1-6a9422fad448.md`.
- Owner decisions: cost in dollars via a rate card; admins only, per Student rolled up per
  course, class and tenant, with CSV.
- New section `control-plane/api/app/usage/`:
  - a `rate_cards` table (migration e7a9c1b3d5f6);
  - intervals derived read-only from lab_sessions, class_ranges and ranges;
  - `/usage/cost`, `/usage/cost.csv`, `/usage/cost/students/{id}`, `/usage/rate-cards`;
  - permissions `usage:read` and `usage:admin` (admin only), mirrored in the web.
  - Docs: docs/usage-cost.md.
- Tests:
  - tests/api/test_usage_cost.py and test_usage_tenant_scoping.py pass;
  - the populated-upgrade migration test passes on Postgres 16.
- Local `main` and the main checkout (`~/Documents/Projects/TrueNorth`) were fast-forwarded
  to github/main on the owner's word. The checkout was on codex/truenorth-10x-control-pack,
  288 behind with no commits of its own.
- Next:
  - S2: ADR 0021 and `range_state_events` written in worker `update_range_state` and
    `guarded_range_update`, for exact power history; class ranges are approximate until then.
  - S3: the admin page, mockup first.
- S2 is built on `feat/usage-cost-s2`, stacked on S1:
  - ADR 0021;
  - the `range_state_events` table (migration f8b0d2c4e6a7), written by the worker's
    `update_range_state`, the API's flush hook (app/usage/ledger.py) and an hourly
    reconciler (worker/usage_reconcile.py);
  - the report now cuts class ranges and other ranges into compute and disk-only time.


## 2026-11-27 — 150-Student demo cohort for the local dev stack (Mac)

- Branch `feat/demo-cohort-150` off github/main 48da4326. New `make seed-demo-cohort`
  (`scripts/seed_demo_cohort.py`, plan in `scripts/demo_cohort_roster.py`, tests in
  `tests/scripts/test_demo_cohort_roster.py`, docs in docs/development.md "A demo cohort").
- 150 fictional Students: Cyber Command 120, Fleet Cyber East / West and Cyber Mission
  Assurance 10 each (`users.unit`), novice..expert; NICE assertions; six classes of 25
  (3 closed, 2 in progress, 1 scheduled). Owner direction: no logins, no passwords. DB rows
  only; browse with the no-login dev web build (`ng serve --port 4300`).
- Runs in the api image through `_inprocess_api.py`; refuses unless TN_ENV development and
  AUTH_DISABLED. Two backdated steps (past-session approval clock, roll-call `joined_at`),
  because the approver refuses sessions already over and the clock lapses them.
- Verified on a fresh dev DB: 353 present + 47 absent = 16 held sessions x 25; 56 pass,
  18 fail, 1 incomplete, 56 ALJQ earned; per-unit filter works; rerun makes nothing.
- Found, not fixed: (1) `make import-content` trips the dev API's 100/min rate limit on a
  fresh DB; (2) the dev API's workers race `create_all` on an empty DB and restart once.
- Not done: module-level progress (Student progress shows 0/0 scores); dates of enrolment
  and completion read the seed day; no admin page shows one Student's competency (the
  Competency page reads only the signed-in user's own); no test drives the Seeder's API
  half against the app. Kanzo was unreachable: the two bugs above are not on the board yet.
- Heatmap fixed on the owner's word: rows are the 7 NICE categories, columns are formations
  (`users.unit`, most people first; "You" in the individual view); a competency's category
  comes from its code prefix (`nice_category`), so the importer's "and" spellings, its
  SP-RSK-* under Analyze, and the crosswalk's "work_role" all land right; empty cells are
  left out, not 0; tooltip names how many were assessed; colour keyed to the score. NICE
  import gains four Operate and Maintain roles (OM-ADM/NET/ANA/STS-001; 22 roles).
- Students page (owner asked for an instructor/admin view of Student progress): Review >
  Students, `GET /students` and `GET /students/{id}` (app/classes/student_progress*.py).
  Every Student with formation, proficiency level, attendance counts, results and NQuals;
  a Student's record has level per NICE category and every class. Numbers come from
  `readiness.build`, so they equal the readiness page's. readiness:read +
  learning_record:read (admins, instructors); tenant-only; non-Student or foreign id 404.
  Adversarial review: nothing blocking; fixed its two cheap notes (classes up to a year
  ahead now show; latest click wins). Not done: paging, and every request rebuilds the
  tenant's readiness (fine at demo scale).
- ARC² on the dev stack (Mac, 2026-11-27): Course Studio on (scratch compose override,
  ARC2_STUDIO_ENABLED + ARC2_RUNS_DIR=build/arc2). Owner wanted no token copy-paste, so the
  runner runs `ARC2_MODE=local` on Mac Ollama `qwen3.6:35b-a3b` (owner: "qwen can be used"),
  seatbelt sandbox. Two runner fixes, both needed for any confined job on this Mac:
  `CLAUDE_CODE_TMPDIR` in the job home (Claude Code 2.1.x scratch under /private/tmp/claude-501
  was refused: every Bash call EPERM), and `git_dirs`: a worktree job may read the main
  checkout's `.git` read-only (else "not a git repository"); hardened per adversarial review
  (needs objects/, never the home, never a dir containing the repo). Verified: run
  `arc2-phishing-basics` reached the outline gate on Qwen. Not done: later stages untested on
  Qwen; no in-sandbox probe test pins the two fixes (review note 2). The runner is a
  background process of this session; restart with
  `ARC2_RUNS_DIR=$PWD/build/arc2 ARC2_MODE=local ARC2_LOCAL_URL=http://127.0.0.1:11434 ARC2_LOCAL_MODEL=qwen3.6:35b-a3b make arc2-runner`.

## 2026-11-28 — Mac (guapo) — ARC² resume found no run
- A resumed job (`/arc2 --resume <slug> accept`) was told "write $RUN as the absolute run directory" but never given it; Qwen guessed the main checkout's `build/arc2`, found nothing in this worktree and quit after 72 s. The runner now puts the run's absolute path and manifest in the job guidance (`guidance_for`); test added.
- `arc2-phishing-basics` then ran stages 2–6 on Qwen 3.6; QA cycle 1 failed on a column-shifted `catalogue_row.csv` and sent it back to stage 1 (the designed rework loop).
- Next: accept the preview when it is ready, import the package on the dev stack per its PROMOTE.md.

## 2026-11-28 — closing pass on the docs issues and Taz cards (Mac, from home)

- Re-checked every open docs issue (#387-#416) and Taz card (#433-#478) against main at
  48da4326. Closed 43 with evidence in a comment; left 26 open, each with a note on what
  remains.
- #551 (open, CI green): Taz coverage rounds A to F, 55 test files that were delivered on
  2026-11-08 and never applied. Closes #459-#461, #463-#465.
- #553 (open, CI green): guide gaps found by the re-check, and Taz corrections 437-r2 and
  439-r2. Closes #387, #389, #394, #403, #408, #414, #415.
- New issue #552: the site CA is not trusted in the API and worker containers, so vSphere
  TLS verification must stay off.
- Held for the owner: Taz 453-r2 (corrected UI literal counter) raises the baseline 701 to
  704 (#476). The four PRs opened by other sessions (#544, #545, #547, #548) are untouched.
- Kanzo was unreachable from the Mac all session: the board does not reflect any of this.
  The seven truenorth review cards (#88-#93, #134) are for issues already closed on GitHub.
- Next: owner's word on #551 and #553; then #410 (guide 01, 8 items), #479 (alerting).

## 2026-11-28 — merge run: #551, #553, #547, #544, #545, #548 (Mac, from home)

- All six merged on the owner's word, each squashed at a head with full CI green (32 pass,
  `taz-guard` skipped). Main is at e0b7b879.
- #547: brought up to date with main first, so CI ran against the #551 tests. #444 closed
  by hand (the PR did not close it).
- #544: `AGENT_LOG.md` conflict only; both entries kept. CI was green before #547 landed;
  after it, its tests and the classes tests were run together locally, not in CI.
- #545: had no adversarial review, so one was run. No cross-tenant read and no access hole,
  but the tests stayed green with a tenant filter removed. Twelve tests added
  (`tests/api/test_usage_cost.py`), each mutation-checked. The other findings are #554; one
  needs the owner (a tenant admin can zero their own tenant's past cost with a back-dated card).
- #548: the new #545 head merged in, retargeted to main, then main merged with `-s ours`
  (main's tree equalled the #545 head already in the branch) to start a full CI run.
- Worktrees for `feat/demo-cohort-150`, `feat/usage-cost-s1`, `-s2` and
  `claude/audit-classes-fixes-444` are behind their remotes; the branches are merged.
- Open: #550 (usage S3) is stacked on the old S2 head and needs main merged in. The held
  UI-literal counter correction (#476) still waits for the owner. Kanzo was unreachable all
  day; the board is not updated.

- S3 is built on `feat/usage-cost-s3`, stacked on S2 (Mac, 2026-11-28):
  - mockup `docs/mockups/usage-cost.html` (renders in docs/mockups/renders/), approved;
  - the page `/usage-cost` (features/usage-cost/), menu "Usage and cost" for `usage:read`:
    the Cost tab (group by Student, course, class, organisation; period; CSV; a Student's
    drill-down) and the Rate cards tab (list, new card, hardware helper);
  - the drill-down API now names the range, course and class (`range_name`, `course_name`,
    `class_name`); OpenAPI and web types regenerated.
  - Not checked in a running app with real data; Karma and `ng build` only.
  - Not done: a drill-down for unattributed, class and course rows (the API has none),
    the course/class column in the Student view. Issue #549: the API accepts a back-dated
    rate card.
  - Next: merge #545, then #548, then the S3 PR; look at the page on TN-MGMT01.

## 2026-11-28 — #555 and #550 merged; usage review fixes for #554 and #556 (Mac, from home)

- Merged on the owner's word: #555 (log entry) and #550 (usage S3). #550 was stacked on an
  old S2 head; it was rebuilt as main plus its one commit before CI. Main CI green at 150af23f.
- #556 filed: the adversarial review's findings on S3.
- Branch `fix/usage-review-554-556`: the fixes for #554 and #556.
  - Owner decision (2026-11-28): a tenant admin still prices their own tenant, but only the
    platform administrator adds a rate card that starts in the past. The API enforces it
    (403); the page lets only the platform administrator pick a past date.
  - API: `group_by=tenant` no longer fails on a range with no tenant; a seat whose range was
    never built costs nothing; a template with no size is marked `size_unknown` (row, interval,
    CSV column); another tenant's Student and nobody both answer 404; a lab started for a
    class session counts under that class; the name lookups carry their own tenant filter;
    the CSV formula guard looks past leading spaces; torn-down seats and deleted ranges from
    before the period are not loaded.
  - Disk rate: `rate_cards.per_gb_disk_hour` is NUMERIC(18, 10) (migration `a9c1e3f5b7d8`).
  - Page: a new card starts from the rates of the scope it is for; the drill-down uses the
    intervals' currency; a slow answer to an earlier question is ignored.
- Left open in #554: a rate card cannot be retired; labs have no lower time bound in the
  derivation; the report still derives the whole scope for one Student's drill-down.
- Not checked: a running app, Postgres outside CI. Kanzo was unreachable; the board is not updated.
- Next: the owner's word on the PR.

## 2026-11-28 — #557 merged; the rest of #554 (Mac, from home)

- Merged on the owner's word: #557 (usage review fixes). Main CI green at 31f8b912. It
  adds migration `a9c1e3f5b7d8`, so the next release candidate is not a plain image bump.
- Branch `fix/usage-554-rest`: what #557 left open in #554, on the owner's "fix the rest".
  - A rate card can be retired: a later card marked `use_default` returns the tenant to the
    platform default from its date (migration `b1d3f5a7c9e0`, one boolean column). Nothing
    is edited or deleted. The page has "Return to the platform default".
  - The platform administrator can add a card for any tenant (`tenant_id`), so another
    tenant's history can be corrected. A tenant admin naming another tenant gets 403.
  - Labs that ended before the period are no longer loaded, and one Student's drill-down
    reads their own labs and classes instead of the whole scope.
  - Traced for #554: every path that links a roll-call entry to a user requires the user's
    tenant to be the class's (`forfeit.counting_account`, `forfeit.sign_in`, the roll-call
    admission in `onboarding.py`).
- Not checked: a running app, Postgres outside CI. Kanzo was unreachable; the board is not updated.
- Next: the owner's word on the PR.

## 2026-11-29 — #558 merged, #554 closed (Mac, from home)

- Merged on the owner's word: #558 (retire a rate card, price another tenant, bound the
  derivation). Main CI green at a0e8389d (run 46265179931, helm-kind too). #554 is closed.
- The owner's merge was also the yes to the platform administrator pricing any tenant.
- Main now carries two migrations since rc23 (`a9c1e3f5b7d8`, `b1d3f5a7c9e0`), so the next
  release candidate is not a plain image bump.
- Filed, not started: #559 (a scheduled-only card cannot be retired from the page), #560
  (an inactive tenant can be given a card; needs a rule first), #561 (the rate cards list
  shows the disk rate to three places).
- Not checked: a running app, the migrations on Postgres outside CI. Kanzo was unreachable
  all session; the board is not updated.
- Still waiting on the owner: `approvals.yml`, `journeys` as a required check (#197), #363,
  #480, the UI-literal counter correction on #476.
- Next: on-site work at the office (rc23 is the published candidate).

## 2026-11-29 (later) — #562 and #563 merged, #564 open (Mac, from home)

- Merged on the owner's word: #562 (the log entry above) and #563 (cancel a scheduled-only
  rate card, inactive tenants, the disk rate in the list). Main CI and helm-kind green at
  00304bd3. #559 and #561 are closed.
- #560 stays open: the merge closed it by mistake and it was reopened. The API half is in
  (409 for a fresh price for an inactive tenant; ending its price is always allowed). The
  page half needs the inactive flag on the tenant list, a line in `schemas.py`, whose count
  is ratcheted (ADR 0003): the owner's call.
- The #560 rule came from my recommendation in the issue; the owner's merge accepted it.
- Opened #564: a Cancel link on each scheduled rate card, for an organisation that has a
  card in force and a later one scheduled. Reviewed, gate run (only this Mac's usual five
  failures), all web specs pass. Waiting on the owner's word to merge.
- Not checked: a running app. Kanzo was unreachable; the board is not updated.
- Still waiting on the owner: `approvals.yml`, `journeys` as a required check (#197), #363,
  #480, the UI-literal counter correction on #476, the #560 ratchet line.
- Next: the owner's word on #564; then on-site work at the office (rc23 is the published
  candidate; main now carries two migrations since rc23).

## 2026-11-30 — #566: usage and cost over the last 6 months (Mac, from home)

- Merged on the owner's word: #564 (a Cancel link on each scheduled rate card) and #565
  (log). Main CI and helm-kind green at 9dabc6df.
- Filed #566 from the owner's 6-month billing mockups, then built it on the owner's
  "build 566" (branch `feat/usage-six-months`). The owner said to merge it when green.
  - API: `month_start` on `/usage/cost` and `/usage/cost.csv`; `months`, `students` and
    `card_changes` in the report; `priced_by` in the Student drill-down. OpenAPI and the
    Angular types regenerated.
  - Page: "Last 6 months", per Student and busiest month in the headline, a cost-per-month
    chart with rate-card markers, and a per-organisation table.
  - Adversarial review: nothing blocking. Fixed: the chart's axis labels (also seen on the
    rendered page), a mixed-currency total, a card named again when the price goes back to
    it, the headline's per-Student cost, a test of a shared range across a month start.
- Not checked: a running app against a real API, and Postgres timing at about 150 Students
  (the review's benchmark of the month split alone: about 1 s for 50k intervals).
- `tests/api/test_usage_cost.py::test_labs_that_ended_before_the_period_are_not_loaded`
  failed once in about 15 runs on this Mac and passed alone; not looked into yet.
- Next: on-site work at the office.

## 2026-11-30 (later) — at the office: #569 merged, rc24, three range builds (Mac, wired)

- #568 merged (flaky lab test: a counter for the activity id); main green.
- #569 merged on the owner's word: the tenant list carries `is_active`, and the rate-card page
  leaves inactive organisations out of "Applies to" (#560 page half). The tenant schemas moved
  out of `schemas.py`, so the MOSA line count went down (1573 to 1559) and no ratchet was raised.
- rc24 cut on the owner's word: `docs/release-notes/v1.2.0-rc24.md` (four additive migrations
  for usage and cost, no new setting). rc23 had no usage and cost page.
- Work host: rc23 installed over rc22. The Security Onion install login was carried from the
  host's `.env.production` into the work inventory and vault first (backups kept beside them).
  The demo class's range was a mock; the owner asked to remove the demo.
- Next: install rc24, then build soc-training, small-enterprise and medium-enterprise in
  parallel to certify them and start proving their 60 courses.

## 2026-11-30 (Mac) — Windows 11 Administrator and domain members (branch fix/win11-admin-and-domain-join)

- Two provisioning bugs from the office builds:
  - Windows client clones now log on once as Administrator, with run-once commands. Before
    this, the built-in Administrator stayed disabled and gave `vix (1,0)`.
  - Plain Windows members (file servers, workstations) now join the range forest after the DC.
    New module: `worker/provisioners/vsphere_domain_join.py`.
- PR opened, not merged. Not run on hardware.
- Open:
  - a failed join records the range `ready`, as a failed role already does (build_outcome);
  - members the range firewall keeps from their DC are not joined (`ad_join_blocked`, a range
    warning). Large-enterprise and red-team now carry AD rules to their DC zone (owner, 2026-11-30),
    so no shipped member is blocked. Site templates are not reloaded (#573): paste the new
    firewall_rules into both templates on TN-MGMT01 by hand;
  - joined members lose non-AD DNS (no forwarder on the DC);
  - the on-site Windows 11 checklist is in runbook §7.4.
- Next: at the office, build medium-enterprise and run the runbook §7.4 checks.

## 2026-11-30 (afternoon) — on site: real ranges, why none certify yet, VLANs fixed (Mac, wired)

- Released and installed: rc24 (usage and cost) and rc25 (guide re-read, #574; course order
  on the progress page, #572). rc25 is on the work host with the range uplink to the depot on
  (owner approved). Range VLAN pool narrowed to 100-156 (work inventory and the host).
- Site range templates were stale (6 of 8 from 2026-10-14); updated by hand (#573).
- Real builds on the hardware, first timings: Linux-only 5-VM range about 5 min; small and
  medium enterprise about 51 min, of which about 31 min is the AD role; teardown 30 s.
- No range certifies yet. Causes, with evidence, on the site wiki ("Work site: open issues for
  range builds (2026-11-30)") and in issues #573, #576, #577:
  - AD forest promotion completes but the build times out and never reboots (fix PR in
    progress); Windows 11 built-in Administrator disabled after Sysprep; Windows members never
    joined to the domain (fix PR in progress);
  - isolation probes get no time in a long build, and no template marks `probe: true` nodes;
  - Security Onion image has no cloud-init (#576); software catalogue gaps.
- Fixed on site: range VLANs did not cross between ESXi hosts. UniFi carries only VLANs that
  exist as networks: created VLAN-only networks 100-156 (the gateway caps networks at 64).
- VIGILANT MAPLE (Medium Enterprise) repaired by hand and running on one host: DC promoted
  (one reboot), member server and both workstations joined. Wiki page "VIGILANT MAPLE: Active
  Directory repair (2026-11-30)".
- In progress: a small-enterprise build on rc25 with the uplink; install-procedure docs PR;
  AD and Windows-join worker PRs.
- Next: land the worker fixes, add staff-only probe nodes to the templates, rebuild, certify,
  then run the course labs (runner and brief kept on the host in ~tnadmin/prove).

## 2026-11-30 (evening) — software catalogue gaps from the range builds (Mac)

- Branch `fix/software-catalogue-gaps` off github/main; PR open, not merged.
- `active_directory`, `dfs` (and every other Windows Server role name on a Windows Server
  node) are now left to the role step, silently. `php` (php-fpm, php-cli) and `dovecot`
  (dovecot-imapd, dovecot-pop3d) are catalogue entries. `opensearch`, `filebeat` and ~100
  other names are in a new `not_installed` list whose warning gives the reason.
- New contract test: every `services` name in a shipped template is accounted for.
- On site: a depot prefetch window must cache php-fpm, php-cli, dovecot-imapd, dovecot-pop3d
  before deploying medium/large-enterprise, red-team, red-vs-blue, soc-training; until then
  those installs fail and the range is partial.
- Next: the SIEM node (OpenSearch + log shippers) needs its own image or deploy-time setup;
  not started.

## 2026-12-01 — forest promotion loses the guest login (Mac, agent worktree)

- Branch `fix/vsphere-forest-auth-lost`, PR opened, not merged. `Install-ADDSForest` converts the
  local SAM; guest ops then fail with "vix error codes = (1, 0)" until a reboot, so ad-ds timed out
  on every DC (site, 2026-11-30). Now: a 600 s streak of login faults is taken as that, the guest is
  rebooted, and ad-ds is ok only when DomainRole is 4 or 5. A settle window cut short by the budget
  fails ad-ds without a reboot.
- Not run on hardware. On site: time from the login drop to dcpromo.log completion (sizes
  `FOREST_AUTH_LOST_SETTLE`), and whether `runtime.bootTime` moves on a guest restart.

## 2026-11-30 (evening) — #610: a failed range build ends failed and opens a ticket (Mac)

- Branch `fix/610-failed-build-ticket` off github/main. Worker: a role that failed (or could not
  run: no guest login, budget spent) or a domain join not `ok` now fails the build, VMs kept
  (`range_alloc.blocking_failures`). API: `app/range_build_tickets.py` opens one ticket per failed
  deployment from the periodic range-operation pass (not inside `reconcile`: lock order).
- Tests: `tests/api/test_range_build_tickets.py`, `..._postgres.py` (ran against a scratch
  Postgres 16 container), `tests/worker/test_build_outcome_blocking_610.py`.
- Not run on hardware. Owner decided labs: a failed Student lab is torn down AND gets a ticket (keyed on
  the session). Open: "the range" across a rebuild = same name and template; warn-mode template password.
- Next: owner review of the PR; merge only on the owner's word.

## 2026-12-07 (Mac) — Windows ping (#622) rebased on main after #618/#619/#620

- #618 (isolation probes, gateway-resolver DNS check, mirror-only exclusion, OT conduit,
  OT course texts) is merged. #622 rebased on main: only the runbook checklist conflicted
  (both items kept); main's #609/#618/#620 behaviour unchanged.
- #622: range Windows VMs answer ICMPv4 echo (one echo-only inbound rule: build login,
  client run-once backstop, late-Sysprep reconcile). Not run on hardware.
- Noted, not touched: main's AGENT_LOG.md carries four stray "||||||| parent of" lines
  from earlier rebases (around lines 471-523).
- Next, on site: rebuild small-enterprise, ping ws-01..03 from the jump host; press
  "Probe again" and check "as measured from" names tn-probe-mgmt/srv/user.


## 2026-12-01 (Mac) — small-enterprise range fixes for #621 (branch fix/621-small-enterprise-range)

- Items 1-3 and 5-9 of #621 (item 4, Windows ping, is the probe-node PR). PR opened, not merged.
  Not run on hardware.
- New: `worker/provisioners/vsphere_domain_setup.py` (domain users from accounts declared on the
  forest-root DC, w32tm reliable + LocalClockDispersion 0, DNS query/Analytical logging, forwarder
  to a pfSense gateway, lockout 5/15/15 as a PSO on the TrueNorth Students group, ADR 0022 §6); `accounts[].groups`
  (Linux, API + schema + cloud-init); catalogue `post: [capture_group]`; node `time_source: true`
  (timesyncd, pfSense ntpd); pfSense logs template rules, unbound `local-zone "." static`, quiet
  block of its own DNS; members reboot before the join when their clock is off the host's
  (RealTimeIsUniversal); Student consoles for a proven domain user go to the joined workstations.
- small-enterprise template: `student`, `student2` domain users on dc-01, analyst groups,
  jump-box tools, 3268/3269, dc-01 `time_source: true`. Site templates are not reloaded (#573): paste
  the template on TN-MGMT01 by hand; re-run the depot prefetch for the new apt packages.
- Open / site checks: runbook §7.5. ADR 0022 generic Student login: follow-up PR (credential
  service, wiki, record-my-password, no Student rotation); console change awaits owner approval.
  Not done: a read-only Student login on fw-01, a WinRM/PowerShell client on jump-box.
- Overlaps: #615 (catalogue, vsphere_api), #617 (pfsense_config), #618 (template), #620
  (vsphere_roles, vsphere_api, vsphere_guest).

## 2026-12-01 evening (Mac) — PR #623 after the owner's decisions (ADR 0022, PR #624)

- Lockout moved out of the Default Domain Policy: a fine-grained password policy on the group
  `TrueNorth Students` (Student-visible `role: user` domain users only; the group may read it).
  Administrators and staff accounts can never lock. Courses that read the default domain
  policy see 0 and need rewording to the Student's resultant policy (owner question on #623).
- ADR 0022's generic Student login (credential service, wiki, record-my-password, no Student
  rotation) is a follow-up PR; #623 keeps generated passwords until then. How one generic
  login covers `student` and `student2` is an open owner question.
- Owner answers (later the same evening): consoles approved; course steps in C102, C105, C203,
  up-cti-03 (C557), up-gov-02 (C502) reworded to read the Student's own policy. up-ir-05 has the
  same steps and was not listed: ask the owner.
- Next: the follow-up PR for ADR 0022; site checks in runbook §7.5.


## 2026-12-15 (Mac) — rc27 installed on the work host; forest-promotion fix #632; rc28 pending
- Merged #630 (forest promotion counts login faults unless Tools reads down), cut and installed
  v1.2.0-rc27 on the work host (release verified offline: sums + cosign).
- C211 rebuild on rc27: during Install-ADDSForest the DC stopped VMware Tools while powered on, so
  #630 still left the faults uncounted; vCenter also refuses a guest restart with Tools down. A
  manual hard reset recovered it and that build ended ready, so it is not evidence and is not
  certified.
- #632 merged: count unless the VM is powered off; reset the VM when the guest restart is refused
  with Tools down (forest step only). Adversarial review drove the reset fallback. #633 = rc28 notes.
- Main CI on #633's merge failed only on a GitHub API rate limit in packer init; re-run pending.
- Next: tag rc28 once main CI is green, then at the office install rc28, destroy the rc27 C211
  range, rebuild, certify (owner's local checklist NEXT-VISIT-rc28.md). Issue #629 still open.
