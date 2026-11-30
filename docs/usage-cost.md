# Usage and cost per Student (showback)

What each Student's ranges cost to run: **allocated size × time held × rate card**.
Admins only. Instructors, Observers and Students never see it. Code: `control-plane/api/app/usage/`.

## Where the figures come from (S1, derived, read-only)

| Source | Interval | Charged to |
|---|---|---|
| Lab | `provisioning_at` → destroyed (else `ended_at`, else now) | the lab's Student. **Exact**: labs are never stopped and started. A lab started for a class session counts under that class; any other lab is self-serve. |
| Class seat range | `class_ranges.built_at` → `torn_down_at` / now | the roll-call entry's Student. A seat whose range was never built (still `created`, no state event) costs nothing. |
| Class shared range | the same | split evenly over who was on the roll call at each moment (`joined_at` → `removed_at`; pending entries never count) |
| Any other range | `ranges.created_at` → deleted / destroyed / now | **Unattributed**, its own line per tenant, never dropped |

Sizes:
- **Labs:** the lab's own `vcpu`, `ram_mb` and `disk_gb`. The VM count comes from the range's template.
- **Other ranges:** the template's sizes (`range_topology.template_demand`). Every clone is a full copy today, so disk is the full template size.
- **No size.** A template that declares no machines gives a range no size. Its time is counted at zero and the row is marked `size_unknown` ("size not known" on the page, a column in the CSV), so a zero there is not read as free.

**Power history (S2, ADR 0021).** Every change of a range's state appends a row to `range_state_events`. Three writers add rows:
- the worker's `update_range_state`;
- the API's flush hook (`app/usage/ledger.py`);
- an hourly reconciler (`worker/usage_reconcile.py`), which records anything the other two missed.

Class ranges and other ranges are cut by those events:

| State | Pays for |
|---|---|
| provisioning, ready, running, stopping, starting, destroying | compute and disk |
| stopped | disk only |
| created, destroyed | nothing |
| failed | what it paid before the operation that failed (a failed start: disk; a failed stop: compute; a failed build: nothing) |

Some time is still flagged `approximate`:
- time before a range's first event (history from before the ledger), charged all on as in S1;
- time ending at a reconcile event (the missed change happened somewhere in it);
- a range with no events at all.

Labs are not cut by events; their own timestamps are already exact.

**Rebuilt class ranges.** A class range that was rebuilt keeps only its newest `range_id`. The torn-down ranges before it report as unattributed.

## Rate cards

- **Rates.** Each card sets a price per vCPU-hour, per GB-RAM-hour, per GB-disk-hour (shown as GB-month = ×730) and per VM-hour (licences). It also has a currency and an `effective_from`. Rates keep 6 decimal places; the disk rate keeps 10, because it is entered per month and divided by 730.
- **Scope.** A card is either one tenant's or the platform default (`tenant_id` null). A tenant with no card of its own in force uses the platform default.
- **Changing a price.** Add a new card with a later `effective_from`. Cards are never edited, and a tenant admin's card starts now or later, so a past month keeps the price it ran at. An interval that crosses a price change is split there.
- **Back-dating.** Only the platform administrator can add a card that starts in the past, for any tenant or as the platform default: to price history on a new install, or to correct it. Such a card reprices cost already reported from its date on. It is audit-logged like every card. (Decided by the owner, 2026-11-28, #554.)
- **Another tenant's card.** The platform administrator can add a card for any tenant (`tenant_id` in the request). A tenant admin can only price their own. The audit entry is filed under the tenant the card prices.
- **An inactive tenant.** A tenant marked inactive can only be given a price that starts in the past, to correct its history (409 otherwise). Its own admin cannot back-date, so only the platform administrator can price it. A card added this way stays in force like any other, until a later one. Ending its price (`use_default`) is allowed from any date. Nothing in TrueNorth marks a tenant inactive today. The tenant list (`GET /tenants`) carries `is_active`: the page leaves inactive organisations out of "Applies to" and offers an inactive organisation's own admin no new card. A back-dated correction for one is made through the API.
- **Retiring a card.** A tenant's card is ended by a later one marked `use_default` ("Return to the platform default" on the page): from its date on the tenant pays the platform default again. It carries no rates, follows the same back-dating rule, and nothing is edited or deleted. A card that is only scheduled is cancelled the same way: a return to the default at that card's own start, where the card added later wins. With no platform default in force, that time is unpriced.
- **No card in force.** Time with no card in force is counted but not costed. It shows as `unpriced_hours`.
- **Who can add cards.** Adding a card needs `usage:admin` and is audit-logged. A platform-wide card needs the platform administrator (`PLATFORM_TENANT_ID`).

Working a rate out from hardware, as an example:
1. A $400k cluster over 5 years is $80k a year.
2. Add power and licences: $20k a year, for $100k a year in total.
3. At 60% target use of 2,000 vCPU that is about 10,500 vCPU-hours a year per $1k, which works out to about $0.0095 per vCPU-hour.

Split RAM and disk out the same way if you want them priced separately.

## API

| Endpoint | Permission |
|---|---|
| `GET /usage/cost?from&to&group_by=student\|course\|class\|tenant[&tenant_id][&month_start...]` | `usage:read` |
| `GET /usage/cost.csv` (same query) | `usage:read` |
| `GET /usage/cost/students/{user_id}` (interval drill-down) | `usage:read` |
| `GET /usage/rate-cards`, `POST /usage/rate-cards` | `usage:read`, `usage:admin` |

- **Defaults.** The period defaults to the start of this month (UTC) up to now.
- **Who sees what.** A tenant admin sees their own tenant. The platform administrator sees every tenant, or one tenant with `tenant_id`.
- **Deleted Students.** A deleted Student's history stays in the report, labelled "Deleted Student".
- **Month by month.** With `month_start` (repeated: each calendar month's start inside the period, in the caller's own time zone, with an offset, in order, at most 24) the report adds `months`. Each month carries its totals, each organisation's cost with a Student behind it, the unattributed cost on its own (the two add up to the month), and its Students. The usage is derived once and each interval is cut at the month starts, so a month equals the report of that month alone. `students` counts each Student once over the whole period. `card_changes` lists the rate cards in the caller's scope (the platform default and their own; every tenant's for the platform administrator) that start inside the period. A bad `month_start` is a 422; without it the report is as before. The CSV gets a `month` column first, one line per row per month, when the period spans more than one month.
- **The drill-down.** Each interval names its range, course and class, and the rate cards that priced it (`priced_by`: two or more when a price changed during it). To a tenant admin, another tenant's Student and an id that is nobody's both answer 404.
- **A range with no tenant** (legacy rows) is its own line, "No organisation", when grouped by tenant.

## The page (S3)

**Admin → Usage and cost** (`/usage-cost`). Only roles holding `usage:read` see the menu item, which today means administrators. Mockup: `docs/mockups/usage-cost.html`.

- **Cost tab.**
  - The top shows the period's total, split into compute and disk. Grouped by Student, it also shows the unattributed amount and the highest-cost Student.
  - The table groups by Student, course or class; the platform administrator also gets Organisation and can pick one organisation.
  - Periods: this month, last month, the last 7 days, or the last 6 months (this month and the five before it). Months follow the browser's time zone.
  - Over the last 6 months the page also shows the busiest month, a cost-per-month chart (compute and disk, with a marker where a rate card starts) and a table of each organisation's cost per month, with unattributed, Students and the cost per Student. The table's last row takes the period's own total and counts each Student once.
  - Rows are sortable. Named rows come first; unattributed, self-serve and "no class" rows come last.
  - Clicking a Student opens their drill-down: one block per range, with running, stopped (disk only) and approximate hours, the rate card it was priced at, and every stretch on demand.
  - "Download CSV" fetches the same rows through the API client, so the sign-in token goes with it.
- **Rate cards tab.**
  - Lists the platform default and each organisation's cards, newest first, marked "in force" or "scheduled".
  - "New rate card" needs `usage:admin`. Only the platform administrator can choose the platform default, another organisation, or a start in the past.
  - "Return to the platform default" shows on an organisation that has its own card in force, or only a scheduled one, to its own admin and to the platform administrator. For a scheduled card the form opens on that card's start; the card then shows as "cancelled" (or "replaced", when another price took its place at the same instant).
  - Each scheduled card with a price of its own has a "Cancel" link on its row, which opens the same form at that card's start. A return dated before a scheduled card does not stop it, and the form says so: with a card in force, "Return to the platform default" starts tomorrow, so a card scheduled after that is cancelled from its own row.
  - The list shows the disk rate per GB-month as the form does, to six places.
  - The form starts from the rates of the card in force for whoever the new card is for; changing "Applies to" starts it again from that scope's rates.
  - The disk rate is entered per GB-month and stored per GB-hour (÷ 730, 10 decimal places).
  - A helper works out rates from hardware cost, the years it is paid off over, monthly running cost, expected use and capacity. It stores nothing.

## Next

- Sizes from what was actually provisioned, once linked clones land. Today every clone is a full copy.
- A rule for charging booking and exercise ranges to Students. Today they are unattributed.
