// Author: Marc-Andre Blanke
// Created: 2026-11-28T07:00:00Z
/**
 * The usage and cost page's arithmetic, kept out of the components so it is tested on its
 * own: periods, the drill-down's per-range summary, the rate-card form and its helper.
 * The API prices everything (ADR 0021); nothing here computes a cost.
 */
import type { CardRef, CostRow, RateCard, RateCardIn, UsageInterval } from '@core/services/usage-api.service';

export const HOURS_PER_MONTH = 730;
const HOUR = 3_600_000;

export type PeriodKey = 'month' | 'previous' | 'last7' | 'six';
export const PERIOD_LABELS: Record<PeriodKey, string> = {
  month: 'This month', previous: 'Last month', last7: 'Last 7 days', six: 'Last 6 months',
};

/** A period as ISO instants: calendar months in the browser's zone, ending now at the latest.
 *  The last 6 months are this month and the five before it, with the start of each month
 *  inside the period, where the API splits it month by month. */
export function period(key: PeriodKey, now = new Date()): { from: string; to: string; monthStarts?: string[] } {
  const startOf = (y: number, m: number) => new Date(y, m, 1, 0, 0, 0, 0);
  if (key === 'six') {
    const y = now.getFullYear(), m = now.getMonth();
    const monthStarts = [4, 3, 2, 1, 0].map(back => startOf(y, m - back))
      .filter(d => d.getTime() < now.getTime()).map(d => d.toISOString());
    return { from: startOf(y, m - 5).toISOString(), to: now.toISOString(), monthStarts };
  }
  if (key === 'previous') {
    return { from: startOf(now.getFullYear(), now.getMonth() - 1).toISOString(), to: startOf(now.getFullYear(), now.getMonth()).toISOString() };
  }
  if (key === 'last7') return { from: new Date(now.getTime() - 7 * 24 * HOUR).toISOString(), to: now.toISOString() };
  return { from: startOf(now.getFullYear(), now.getMonth()).toISOString(), to: now.toISOString() };
}

/** A row with no single Student, course or class behind it (unattributed, self-serve, ...). */
export function isBucket(row: Pick<CostRow, 'key'>): boolean {
  return row.key.includes(':');
}

export function money(n: number, currency = 'CAD'): string {
  const code = /^[A-Z]{3}$/.test(currency) ? currency : 'CAD';
  const text = new Intl.NumberFormat('en-CA', { style: 'currency', currency: code, currencyDisplay: 'narrowSymbol' }).format(n);
  return currency === 'mixed' ? `${text} (mixed currencies)` : text;
}

/** A rate as stored (up to 6 decimal places), trimmed to `digits`. */
export function rate(v: string | number, digits = 4): string {
  return Number(v).toFixed(digits);
}

/** An instant as a datetime-local value in the browser's zone. */
export function isoToLocal(iso: string): string {
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function hours(n: number): string {
  return `${n.toLocaleString('en-CA', { maximumFractionDigits: n < 10 ? 1 : 0 })} h`;
}

export const SOURCE_LABELS: Record<string, string> = {
  lab: 'Self-serve lab', class_seat: 'Seat range', class_shared: 'Shared class range', unattributed: 'Range',
};

/** A lab started for a class session is that class's, not self-serve. */
function sourceLabel(iv: UsageInterval): string {
  return iv.source === 'lab' && iv.class_id ? 'Class lab' : SOURCE_LABELS[iv.source] ?? 'Range';
}

export interface Part { hours: number; cost: number }
export interface RangeGroup {
  key: string;
  title: string;
  context: string;
  size: string;
  sizeUnknown: boolean;
  currency: string;
  start: string;
  end: string;
  open: boolean;
  running: Part;
  stopped: Part;
  approx: Part;
  total: number;
  intervals: UsageInterval[];
  /** The rate cards that priced it, in order: more than one when a price changed during it. */
  pricedBy: CardRef[];
}

/** One Student's intervals, one group per range: running, stopped (disk only) and approximate
 *  time (charged as running: before the ledger, or a change caught late). Wall-clock hours;
 *  the cost is the Student's share. */
export function rangeGroups(intervals: UsageInterval[]): RangeGroup[] {
  const by = new Map<string, UsageInterval[]>();
  for (const iv of intervals) {
    const key = iv.range_id ?? iv.source_id;
    by.set(key, [...(by.get(key) ?? []), iv]);
  }
  const groups = [...by.entries()].map(([key, ivs]) => {
    ivs.sort((a, b) => a.start.localeCompare(b.start));
    const first = ivs[0];
    const part = (pick: (iv: UsageInterval) => boolean): Part => ivs.filter(pick).reduce(
      (p, iv) => ({ hours: p.hours + (Date.parse(iv.end) - Date.parse(iv.start)) / HOUR, cost: p.cost + iv.cost_total }),
      { hours: 0, cost: 0 });
    const g: RangeGroup = {
      key,
      title: `${sourceLabel(first)}${first.range_name ? ` · ${first.range_name}` : ''}`,
      context: [first.course_name, first.class_name].filter(Boolean).join(' · '),
      size: first.size_unknown ? 'Size not known'
        : `${plural(first.vms, 'VM')}, ${first.vcpu} vCPU, ${round(first.ram_gb)} GB RAM, ${round(first.disk_gb).toLocaleString('en-CA')} GB disk`,
      sizeUnknown: !!first.size_unknown,
      currency: ivs.find(iv => iv.currency)?.currency ?? '',
      start: first.start,
      end: ivs[ivs.length - 1].end,
      open: ivs.some(iv => iv.open),
      running: part(iv => iv.compute && !iv.approximate),
      stopped: part(iv => !iv.compute),
      approx: part(iv => iv.compute && iv.approximate),
      total: ivs.reduce((s, iv) => s + iv.cost_total, 0),
      intervals: ivs,
      pricedBy: cardsOf(ivs),
    };
    return g;
  });
  return groups.sort((a, b) => a.start.localeCompare(b.start));
}

/** The cards in the order they priced the range (its intervals are in time order), each
 *  named again when the price goes back to it, never twice in a row. */
function cardsOf(ivs: UsageInterval[]): CardRef[] {
  const out: CardRef[] = [];
  const same = (a: CardRef, b: CardRef) => (a.tenant_id ?? '') === (b.tenant_id ?? '') && byInstant(a.effective_from, b.effective_from) === 0;
  for (const c of ivs.flatMap(iv => iv.priced_by ?? [])) if (!out.length || !same(out[out.length - 1], c)) out.push(c);
  return out;
}

/** A sum of figures, in their currency, or 'mixed' when they are in more than one. */
export function sumCost(items: { cost_total: number; currency: string }[]): { total: number; currency: string } {
  const currencies = new Set(items.filter(i => i.cost_total && i.currency).map(i => i.currency));
  return {
    total: items.reduce((s, i) => s + i.cost_total, 0),
    currency: currencies.size > 1 || currencies.has('mixed') ? 'mixed' : [...currencies][0] ?? 'CAD',
  };
}

/** A card in words: whose it is and when it started, e.g. "platform default from 1 Sep 2026". */
export function cardLabel(c: CardRef, ownName = 'own rate card'): string {
  const from = new Date(c.effective_from).toLocaleDateString('en-CA', { day: 'numeric', month: 'short', year: 'numeric' });
  return `${c.tenant_id ? ownName : 'platform default'} from ${from}`;
}

function round(n: number): number {
  return Math.round(n * 10) / 10;
}

function plural(n: number, word: string): string {
  return `${round(n)} ${word}${n === 1 ? '' : 's'}`;
}

// ── Rate cards ───────────────────────────────────────────────────────────────

export interface RateForm {
  effectiveFrom: string; // datetime-local, the browser's zone
  currency: string;
  vcpu: string;          // per vCPU-hour
  ram: string;           // per GB-RAM-hour
  diskMonth: string;     // per GB-disk-month (stored per hour: / 730)
  vm: string;            // per running VM-hour
  notes: string;
  platformWide: boolean;
  /** The organisation the card is for; unset: the caller's own. Another one: the platform administrator only. */
  tenantId?: string | null;
  /** No rates of its own: from the date on, the organisation pays the platform default again. */
  useDefault?: boolean;
  /** The instant the form was opened for, as the API gave it (it keeps microseconds). The
   *  date field keeps minutes only; while it still shows this instant, this string is sent
   *  unchanged, so a card meant to start with another one starts at its exact instant and
   *  not a moment before it. */
  exactFrom?: string;
}

/** The API keeps 10 decimal places of the disk rate (6 of the others): per month / 730
 *  needs them, or a common rate is stored over 1% low and a small one as 0. */
export function toHourly(perMonth: number): string {
  return (perMonth / HOURS_PER_MONTH).toFixed(10);
}

/** The disk rate per GB-month that a stored per GB-hour rate shows as. */
export function toMonthly(perHour: string | number): string {
  return String(+(Number(perHour) * HOURS_PER_MONTH).toFixed(6));
}

/** The disk rate per GB-month as the list shows it: the figure the form would show, and never
 *  0 for a rate that is not 0. */
export function diskPerMonth(perHour: string | number): string {
  const shown = toMonthly(perHour);
  return Number(perHour) > 0 && Number(shown) === 0 ? 'under 0.000001' : shown;
}

/** The rates a new card starts from: what the scope it is for (a tenant id, or null for the
 *  platform default) pays today. That is its own card in force, or the platform default when
 *  it has none or has returned to it; never another organisation's. */
export function prefill(cards: RateCard[], scope: string | null, at = new Date()): Pick<RateForm, 'currency' | 'vcpu' | 'ram' | 'diskMonth' | 'vm'> {
  const own = inForce(cards, scope, at);
  const base = own && !own.use_default ? own : inForce(cards, null, at);
  return {
    currency: base?.currency ?? 'CAD',
    vcpu: base ? String(+base.per_vcpu_hour) : '0',
    ram: base ? String(+base.per_gb_ram_hour) : '0',
    diskMonth: base ? toMonthly(base.per_gb_disk_hour) : '0',
    vm: base ? String(+base.per_vm_hour) : '0',
  };
}

/** The request body for the form, or why it cannot be sent yet. `allowPast`: the platform
 *  administrator, who alone may add a card that starts in the past (the API enforces it). */
/** The instant a form sends, as an ISO string: its exact instant while the date field still
 *  shows it (a Date would drop the microseconds), else the date typed. Null while the field is
 *  empty or half-typed. */
export function formInstant(f: RateForm): string | null {
  if (!f.effectiveFrom) return null;
  if (f.exactFrom && isoToLocal(f.exactFrom) === f.effectiveFrom) return f.exactFrom;
  const t = Date.parse(f.effectiveFrom);
  return Number.isNaN(t) ? null : new Date(t).toISOString();
}

export function rateCardBody(f: RateForm, now = new Date(), allowPast = false): RateCardIn | string {
  const effective_from = formInstant(f);
  if (!effective_from) return 'Set when the card takes over.';
  const from = new Date(effective_from);
  if (!allowPast && from.getTime() < now.getTime() - 60_000) return 'A card starts now or later: cost already reported never changes.';
  const scope = { platform_wide: f.platformWide, tenant_id: f.platformWide ? null : f.tenantId ?? null };
  if (f.useDefault) {
    if (f.platformWide) return 'The platform default cannot return to itself.';
    return {
      effective_from, currency: /^[A-Z]{3}$/.test(f.currency) ? f.currency : 'CAD',
      per_vcpu_hour: '0', per_gb_ram_hour: '0', per_gb_disk_hour: '0', per_vm_hour: '0',
      notes: f.notes.trim(), use_default: true, ...scope,
    };
  }
  const nums = { vcpu: f.vcpu, ram: f.ram, diskMonth: f.diskMonth, vm: f.vm };
  for (const [k, v] of Object.entries(nums)) {
    const n = Number(v);
    if (v.trim() === '' || !Number.isFinite(n) || n < 0) return `Give a rate of 0 or more (${k}).`;
  }
  if (!/^[A-Z]{3}$/.test(f.currency)) return 'The currency is a 3-letter code, e.g. CAD.';
  if (Number(f.diskMonth) > 0 && Number(toHourly(Number(f.diskMonth))) === 0) return 'That disk rate is too small to store: it would be saved as 0.';
  return {
    effective_from,
    currency: f.currency,
    per_vcpu_hour: Number(f.vcpu).toFixed(6),
    per_gb_ram_hour: Number(f.ram).toFixed(6),
    per_gb_disk_hour: toHourly(Number(f.diskMonth)),
    per_vm_hour: Number(f.vm).toFixed(6),
    notes: f.notes.trim(),
    use_default: false,
    ...scope,
  };
}

/** Two instants as the API writes them, earliest first. Not a string comparison: the API
 *  drops a zero fraction ("…30Z" beside "…30.500000Z"), and a Date keeps milliseconds only. */
export function byInstant(a: string, b: string): number {
  const micros = (iso: string) => (/\.(\d+)/.exec(iso)?.[1] ?? '').padEnd(9, '0').slice(3);
  return Date.parse(a) - Date.parse(b) || micros(a).localeCompare(micros(b));
}

/** The card in force at `at` for one scope (tenant id, or null for the platform default). */
export function inForce(cards: RateCard[], scope: string | null, at = new Date()): RateCard | null {
  return cards
    .filter(c => c.tenant_id === scope && Date.parse(c.effective_from) <= at.getTime())
    // Two cards from the same instant: the one added later wins, as the API prices it.
    .sort((a, b) => byInstant(b.effective_from, a.effective_from) || byInstant(b.created_at ?? '', a.created_at ?? ''))[0] ?? null;
}

/** The organisation's scheduled card whose price would be the next to take effect: its own
 *  card (not a return to the default) that starts after `at` and is the one in force at its
 *  own start. Null when it has none, or when one is already cancelled by a later card. */
export function nextScheduled(cards: RateCard[], scope: string, at = new Date()): RateCard | null {
  const later = cards
    .filter(c => c.tenant_id === scope && Date.parse(c.effective_from) > at.getTime())
    .sort((a, b) => byInstant(a.effective_from, b.effective_from));
  return later.find(c => !c.use_default && inForce(cards, scope, new Date(c.effective_from))?.id === c.id) ?? null;
}

export interface Helper {
  hardware: number;     // purchase cost
  years: number;        // paid off over
  monthly: number;      // power, cooling, support per month
  use: number;          // expected average use, %
  vcpu: number;         // capacity
  ramGb: number;
  diskTb: number;
  shareCpu: number;     // % of the cost carried by CPU
  shareRam: number;     // % by RAM; disk carries the rest
}

/** Rates that recover the hardware's cost at the expected use. A helper: it stores nothing.
 *  Disk is paid all the time a range exists, so its rate is not raised for idle capacity. */
export function suggestRates(h: Helper): { perHour: number; vcpu: number; ram: number; diskMonth: number } | null {
  if (h.years <= 0 || h.use <= 0 || h.vcpu <= 0 || h.ramGb <= 0 || h.diskTb <= 0) return null;
  const shareDisk = Math.max(0, 100 - h.shareCpu - h.shareRam);
  const cost = (h.hardware / (h.years * 12) + h.monthly) / HOURS_PER_MONTH;
  const perHour = cost / (h.use / 100);
  return {
    perHour,
    vcpu: (perHour * h.shareCpu) / 100 / h.vcpu,
    ram: (perHour * h.shareRam) / 100 / h.ramGb,
    diskMonth: ((cost * shareDisk) / 100 / (h.diskTb * 1024)) * HOURS_PER_MONTH,
  };
}
