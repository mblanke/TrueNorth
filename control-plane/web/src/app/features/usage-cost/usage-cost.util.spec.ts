// Author: Marc-Andre Blanke
// Created: 2026-11-28T07:00:00Z
import type { RateCard, RateCardIn, UsageInterval } from '@core/services/usage-api.service';
import {
  RateForm, byInstant, cardLabel, diskPerMonth, inForce, sumCost, isBucket, isoToLocal, nextScheduled, period, prefill, rangeGroups, rateCardBody, suggestRates,
  toHourly, toMonthly,
} from './usage-cost.util';

const FIG = {
  vcpu_hours: 0, ram_gb_hours: 0, disk_gb_hours: 0, vm_hours: 0, cost_vcpu: 0, cost_ram: 0, cost_disk: 0, cost_vm: 0,
  cost_total: 0, currency: 'CAD', unpriced_hours: 0,
};
const iv = (over: Partial<UsageInterval>): UsageInterval => ({
  ...FIG, source: 'class_seat', source_id: 's1', range_id: 'r1', course_id: 'c1', class_id: 'k1',
  start: '2026-11-02T09:00:00Z', end: '2026-11-02T16:00:00Z', vcpu: 10, ram_gb: 20, disk_gb: 300, vms: 5,
  approximate: false, open: false, compute: true, range_name: 'seat-fox', course_name: 'Network Defence', class_name: 'Cohort 3',
  ...over,
});

describe('usage cost helpers', () => {
  it('runs a period from the start of the month (local) to now', () => {
    const now = new Date(2026, 10, 28, 10, 0);
    expect(period('month', now)).toEqual({ from: new Date(2026, 10, 1).toISOString(), to: now.toISOString() });
    expect(period('previous', now)).toEqual({ from: new Date(2026, 9, 1).toISOString(), to: new Date(2026, 10, 1).toISOString() });
    // January's previous month is last year's December.
    expect(period('previous', new Date(2027, 0, 5)).from).toBe(new Date(2026, 11, 1).toISOString());
  });

  it('runs the last 6 months from five months back, with each month start inside the period', () => {
    const now = new Date(2026, 10, 28, 10, 0);
    const six = period('six', now);
    expect(six.from).toBe(new Date(2026, 5, 1).toISOString());
    expect(six.to).toBe(now.toISOString());
    expect(six.monthStarts).toEqual([6, 7, 8, 9, 10].map(m => new Date(2026, m, 1).toISOString()));
    // Across a new year, and at the very start of a month (not inside the period: left out).
    const jan = period('six', new Date(2027, 0, 1, 0, 0, 0, 0));
    expect(jan.from).toBe(new Date(2026, 7, 1).toISOString());
    expect(jan.monthStarts).toEqual([8, 9, 10, 11].map(m => new Date(2026, m, 1).toISOString()));
    expect(period('month', now).monthStarts).toBeUndefined();
  });

  it('names the cards that priced a range, each once and oldest first', () => {
    const def = { effective_from: '2026-06-01T04:00:00Z', tenant_id: null };
    const own = { effective_from: '2026-09-01T04:00:00Z', tenant_id: 't1' };
    const [g] = rangeGroups([iv({ start: '2026-08-30T09:00:00Z', priced_by: [def, own] }), iv({ priced_by: [own, def] })]);
    expect(g.pricedBy).toEqual([def, own, def]); // back on the default: named again, never twice in a row
    expect(cardLabel(def)).toMatch(/^platform default from /);
    expect(cardLabel(own, 'its own rate card')).toMatch(/^its own rate card from /);
    expect(rangeGroups([iv({})])[0].pricedBy).toEqual([]); // an older API: no cards
  });

  it('sums costs in their currency, and says mixed when there is more than one', () => {
    expect(sumCost([{ cost_total: 1, currency: 'CAD' }, { cost_total: 2, currency: 'CAD' }])).toEqual({ total: 3, currency: 'CAD' });
    expect(sumCost([{ cost_total: 1, currency: 'CAD' }, { cost_total: 2, currency: 'USD' }]).currency).toBe('mixed');
    expect(sumCost([{ cost_total: 1, currency: 'mixed' }]).currency).toBe('mixed');
    expect(sumCost([{ cost_total: 0, currency: '' }, { cost_total: 2, currency: 'USD' }]).currency).toBe('USD');
  });

  it('knows a bucket row from a named one', () => {
    expect(isBucket({ key: 'unattributed:t1' })).toBeTrue();
    expect(isBucket({ key: '6f1c9d1e-0000-4000-8000-000000000000' })).toBeFalse();
  });

  it('sums one range into running, stopped and approximate time', () => {
    const groups = rangeGroups([
      iv({ start: '2026-11-02T16:00:00Z', end: '2026-11-03T09:00:00Z', compute: false, cost_total: 0.5 }),
      iv({ cost_total: 2 }),
      iv({ start: '2026-11-01T09:00:00Z', end: '2026-11-02T09:00:00Z', approximate: true, cost_total: 6 }),
      iv({ range_id: 'r2', source: 'lab', class_id: null, range_name: null, class_name: null, start: '2026-11-05T10:00:00Z', end: '2026-11-05T12:00:00Z', cost_total: 1, vms: 1 }),
    ]);
    expect(groups.map(g => g.key)).toEqual(['r1', 'r2']);
    const [seat, lab] = groups;
    expect(seat.title).toBe('Seat range · seat-fox');
    expect(seat.context).toBe('Network Defence · Cohort 3');
    expect(seat.running).toEqual({ hours: 7, cost: 2 });
    expect(seat.stopped).toEqual({ hours: 17, cost: 0.5 });
    expect(seat.approx).toEqual({ hours: 24, cost: 6 });
    expect(seat.total).toBe(8.5);
    expect(seat.start).toBe('2026-11-01T09:00:00Z');
    expect(lab.title).toBe('Self-serve lab');
    expect(lab.size.startsWith('1 VM,')).toBeTrue();
  });

  it('builds a rate card: disk per month stored per hour, the time as an instant', () => {
    const now = new Date('2026-11-28T10:00:00Z');
    const f: RateForm = { effectiveFrom: isoToLocal('2026-12-01T05:00:00Z'), currency: 'CAD', vcpu: '0.018', ram: '0.0045',
      diskMonth: '0.1095', vm: '0', notes: ' storage ', platformWide: true };
    const body = rateCardBody(f, now);
    expect(typeof body).toBe('object');
    const b = body as Exclude<typeof body, string>;
    expect(b.effective_from).toBe('2026-12-01T05:00:00.000Z');
    expect(b.per_gb_disk_hour).toBe(toHourly(0.1095));
    expect(b.per_gb_disk_hour).toBe('0.0001500000');
    expect(b.per_vcpu_hour).toBe('0.018000');
    expect(b.notes).toBe('storage');
    expect(b.platform_wide).toBeTrue();
  });

  it('refuses a card in the past, a negative rate and a bad currency, in words', () => {
    const now = new Date('2026-11-28T10:00:00Z');
    const f: RateForm = { effectiveFrom: isoToLocal('2026-12-01T00:00:00Z'), currency: 'CAD', vcpu: '1', ram: '1',
      diskMonth: '1', vm: '0', notes: '', platformWide: false };
    expect(rateCardBody({ ...f, effectiveFrom: isoToLocal('2026-11-01T00:00:00Z') }, now)).toContain('never changes');
    expect(rateCardBody({ ...f, vcpu: '-1' }, now)).toContain('0 or more');
    expect(rateCardBody({ ...f, ram: '' }, now)).toContain('0 or more');
    expect(rateCardBody({ ...f, currency: 'cad' }, now)).toContain('3-letter');
    expect(rateCardBody({ ...f, effectiveFrom: '' }, now)).toContain('takes over');
  });

  it('keeps a small disk rate: 0.02 a GB-month is not stored 1.5% low, and none becomes 0', () => {
    expect(Number(toHourly(0.02)) * 730).toBeCloseTo(0.02, 6);
    expect(Number(toHourly(0.0003))).toBeGreaterThan(0);
    expect(toMonthly(toHourly(0.02))).toBe('0.02');
    const now = new Date('2026-11-28T10:00:00Z');
    const f: RateForm = { effectiveFrom: isoToLocal('2026-12-01T00:00:00Z'), currency: 'CAD', vcpu: '0', ram: '0',
      diskMonth: '0.00000001', vm: '0', notes: '', platformWide: false };
    expect(rateCardBody(f, now)).toContain('too small to store');
  });

  it('lets only the platform administrator start a card in the past', () => {
    const now = new Date('2026-11-28T10:00:00Z');
    const f: RateForm = { effectiveFrom: isoToLocal('2026-11-01T00:00:00Z'), currency: 'CAD', vcpu: '1', ram: '1',
      diskMonth: '1', vm: '0', notes: '', platformWide: true };
    expect(rateCardBody(f, now)).toContain('never changes');
    expect(typeof rateCardBody(f, now, true)).toBe('object');
  });

  it('starts a new card from the rates of the scope it is for, never another scope', () => {
    const at = new Date('2026-11-28T10:00:00Z');
    const card = (tenant: string | null, vcpu: string) => ({
      id: `c-${tenant}`, tenant_id: tenant, effective_from: '2026-11-01T00:00:00Z', currency: tenant ? 'USD' : 'CAD',
      per_vcpu_hour: vcpu, per_gb_ram_hour: '0.004500', per_gb_disk_hour: '0.0000273973', per_vm_hour: '0.000000',
    } as RateCard);
    const cards = [card(null, '0.018000'), card('t1', '0.012000')];
    expect(prefill(cards, null, at)).toEqual({ currency: 'CAD', vcpu: '0.018', ram: '0.0045', diskMonth: '0.02', vm: '0' });
    expect(prefill(cards, 't1', at).vcpu).toBe('0.012');
    expect(prefill(cards, 't1', at).currency).toBe('USD');
    // an organisation with no card, or one that returned to the default, starts from the default it pays
    expect(prefill(cards, 't9', at).vcpu).toBe('0.018');
    const back = { ...card('t1', '0.000000'), id: 'back', effective_from: '2026-11-20T00:00:00Z', use_default: true } as RateCard;
    expect(prefill([...cards, back], 't1', at)).toEqual(prefill(cards, null, at));
    expect(prefill([], 't1', at)).toEqual({ currency: 'CAD', vcpu: '0', ram: '0', diskMonth: '0', vm: '0' });
  });

  it('takes the card added later when two start at the same instant, whatever order they arrive in', () => {
    const at = new Date('2026-11-28T10:00:00Z');
    const c = (id: string, created: string, use_default = false) => ({
      id, tenant_id: 't1', effective_from: '2026-11-20T00:00:00Z', created_at: created, use_default,
    } as RateCard);
    const first = c('first', '2026-11-19T10:00:00Z'), back = c('back', '2026-11-19T11:00:00Z', true);
    expect(inForce([first, back], 't1', at)!.id).toBe('back');
    expect(inForce([back, first], 't1', at)!.id).toBe('back');
  });

  it('shows the disk rate as the form would, and never 0 for a rate that is not 0', () => {
    expect(diskPerMonth('0.0001369863')).toBe('0.1'); // 0.10 a GB-month
    expect(diskPerMonth('0.0000005479')).toBe(toMonthly('0.0000005479')); // 0.0004 a GB-month: was 0.000
    expect(Number(diskPerMonth('0.0000005479'))).toBeGreaterThan(0);
    expect(diskPerMonth('0.0000000001')).toBe('under 0.000001');
    expect(diskPerMonth('0.0000000000')).toBe('0');
  });

  it('finds the scheduled card that would take effect next, unless a later card cancels it', () => {
    const now = new Date('2026-11-28T10:00:00Z');
    const c = (id: string, from: string, created: string, use_default = false) => ({
      id, tenant_id: 't1', effective_from: from, created_at: created, use_default,
    } as RateCard);
    const soon = c('soon', '2026-12-01T00:00:30Z', '2026-11-20T00:00:00Z');
    const later = c('later', '2027-01-01T00:00:00Z', '2026-11-21T00:00:00Z');
    expect(nextScheduled([later, soon], 't1', now)!.id).toBe('soon');
    expect(nextScheduled([soon], 't2', now)).toBeNull();
    const back = c('back', soon.effective_from, '2026-11-22T00:00:00Z', true);
    expect(nextScheduled([soon, back], 't1', now)).toBeNull(); // cancelled at its own instant
    expect(nextScheduled([soon, back, later], 't1', now)!.id).toBe('later');
    expect(nextScheduled([c('old', '2026-11-01T00:00:00Z', '2026-10-01T00:00:00Z')], 't1', now)).toBeNull();
  });

  it('sends the exact instant the form was opened for, until the date is changed', () => {
    const exactFrom = '2026-12-01T00:00:30.123456Z'; // microseconds, as the API returns them
    const f: RateForm = {
      effectiveFrom: isoToLocal(exactFrom), exactFrom, currency: 'CAD', vcpu: '0', ram: '0', diskMonth: '0', vm: '0',
      notes: '', platformWide: false, tenantId: 't1', useDefault: true,
    };
    const now = new Date('2026-11-28T10:00:00Z');
    expect((rateCardBody(f, now) as RateCardIn).effective_from).toBe(exactFrom);
    const moved = { ...f, effectiveFrom: '2026-12-02T09:00' };
    expect((rateCardBody(moved, now) as RateCardIn).effective_from).toBe(new Date('2026-12-02T09:00').toISOString());
  });

  it('orders instants as the API writes them: a dropped zero fraction, and microseconds', () => {
    expect(byInstant('2026-12-01T00:00:30Z', '2026-12-01T00:00:30.500000Z')).toBeLessThan(0); // as strings: the other way
    expect(byInstant('2026-12-01T00:00:30.123456Z', '2026-12-01T00:00:30.123Z')).toBeGreaterThan(0);
    expect(byInstant('2026-12-01T00:00:30.123000Z', '2026-12-01T00:00:30.123Z')).toBe(0);
    const c = (id: string, from: string) => ({ id, tenant_id: 't1', effective_from: from, created_at: '2026-11-01T00:00:00Z' } as RateCard);
    const cards = [c('whole', '2026-11-20T00:00:30Z'), c('half', '2026-11-20T00:00:30.500000Z')];
    expect(inForce(cards, 't1', new Date('2026-11-28T00:00:00Z'))!.id).toBe('half');
  });

  it('names the organisation a card is for, and builds a return to the default with no rates', () => {
    const now = new Date('2026-11-28T10:00:00Z');
    const f: RateForm = { effectiveFrom: isoToLocal('2026-12-01T00:00:00Z'), currency: 'CAD', vcpu: '1', ram: '1',
      diskMonth: '1', vm: '0', notes: '', platformWide: false, tenantId: 't2' };
    const other = rateCardBody(f, now) as Exclude<ReturnType<typeof rateCardBody>, string>;
    expect(other.tenant_id).toBe('t2');
    expect(other.platform_wide).toBeFalse();
    expect((rateCardBody({ ...f, platformWide: true }, now) as typeof other).tenant_id).toBeNull();
    const back = rateCardBody({ ...f, useDefault: true, vcpu: 'not a number' }, now) as typeof other;
    expect(back.use_default).toBeTrue();
    expect(back.tenant_id).toBe('t2');
    expect(back.per_vcpu_hour).toBe('0');
    expect(rateCardBody({ ...f, useDefault: true, platformWide: true }, now)).toContain('cannot return to itself');
    expect(rateCardBody({ ...f, useDefault: true, effectiveFrom: isoToLocal('2026-11-01T00:00:00Z') }, now)).toContain('never changes');
  });

  it("formats a range group in its intervals' currency, and says when the size is not known", () => {
    const [g] = rangeGroups([iv({ currency: 'USD', size_unknown: true, vcpu: 0, ram_gb: 0, disk_gb: 0, vms: 0 })]);
    expect(g.currency).toBe('USD');
    expect(g.sizeUnknown).toBeTrue();
    expect(g.size).toBe('Size not known');
    expect(rangeGroups([iv({ source: 'lab', class_id: 'k1', range_name: null })])[0].title).toBe('Class lab');
    expect(rangeGroups([iv({ source: 'lab', class_id: null, range_name: null })])[0].title).toBe('Self-serve lab');
  });

  it('finds the card in force for a scope', () => {
    const card = (id: string, tenant: string | null, from: string) => ({ id, tenant_id: tenant, effective_from: from } as RateCard);
    const cards = [card('a', null, '2026-10-01T00:00:00Z'), card('b', null, '2026-11-15T00:00:00Z'),
      card('c', null, '2026-12-15T00:00:00Z'), card('d', 't1', '2026-11-01T00:00:00Z')];
    const at = new Date('2026-11-28T00:00:00Z');
    expect(inForce(cards, null, at)?.id).toBe('b');
    expect(inForce(cards, 't1', at)?.id).toBe('d');
    expect(inForce(cards, 't2', at)).toBeNull();
  });

  it('works out rates from the hardware, and nothing from an empty capacity', () => {
    const s = suggestRates({ hardware: 1_800_000, years: 5, monthly: 9000, use: 60, vcpu: 3000, ramGb: 24000, diskTb: 600, shareCpu: 50, shareRam: 35 });
    expect(s).not.toBeNull();
    const cost = (1_800_000 / 60 + 9000) / 730;
    expect(s!.perHour).toBeCloseTo(cost / 0.6, 6);
    expect(s!.vcpu).toBeCloseTo((cost / 0.6) * 0.5 / 3000, 9);
    expect(s!.diskMonth).toBeCloseTo(cost * 0.15 / (600 * 1024) * 730, 9);
    expect(suggestRates({ hardware: 1, years: 5, monthly: 0, use: 60, vcpu: 0, ramGb: 1, diskTb: 1, shareCpu: 50, shareRam: 35 })).toBeNull();
  });
});
