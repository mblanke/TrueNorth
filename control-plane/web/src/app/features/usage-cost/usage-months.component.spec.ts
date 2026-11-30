// Author: Marc-Andre Blanke
// Created: 2026-11-30T03:00:00Z
import { ComponentFixture, TestBed } from '@angular/core/testing';
import type { CostMonth, CostReport } from '@core/services/usage-api.service';
import { UsageMonthsComponent, axisTicks, niceMax, tickLabel } from './usage-months.component';
import { money } from './usage-cost.util';

const FIG = {
  vcpu_hours: 0, ram_gb_hours: 0, disk_gb_hours: 0, vm_hours: 0, cost_vcpu: 0, cost_ram: 0, cost_disk: 0, cost_vm: 0,
  cost_total: 0, currency: 'CAD', unpriced_hours: 0,
};
const fig = (compute: number, disk: number) => ({ ...FIG, cost_vcpu: compute, cost_disk: disk, cost_total: compute + disk });

const MONTHS: CostMonth[] = [
  {
    period_from: '2026-06-01T04:00:00Z', period_to: '2026-07-01T04:00:00Z', totals: fig(600, 400), students: 14,
    tenants: [{ ...fig(600, 400), tenant_id: 'ta', label: 'Organisation A' }], unattributed: fig(0, 0),
  },
  {
    period_from: '2026-07-01T04:00:00Z', period_to: '2026-08-01T04:00:00Z', totals: fig(1300, 700), students: 0,
    tenants: [{ ...fig(1000, 500), tenant_id: 'tb', label: 'Organisation B' }], unattributed: fig(300, 200),
  },
  {
    period_from: '2026-08-01T04:00:00Z', period_to: '2026-08-20T14:00:00Z', totals: fig(200, 100), students: 5,
    tenants: [
      { ...fig(100, 50), tenant_id: 'ta', label: 'Organisation A' },
      { ...fig(100, 50), tenant_id: 'tb', label: 'Organisation B' },
    ],
    unattributed: fig(0, 0),
  },
];
const REPORT: CostReport = {
  period_from: MONTHS[0].period_from, period_to: MONTHS[2].period_to, group_by: 'student', rows: [],
  totals: fig(2100, 1200), students: 17, months: MONTHS,
  card_changes: [
    { effective_from: '2026-07-16T04:00:00Z', tenant_id: null },
    { effective_from: '2026-08-05T04:00:00Z', tenant_id: 'tb' },
    { effective_from: '2026-08-10T04:00:00Z', tenant_id: 'tb', use_default: true },
    { effective_from: '2026-05-01T04:00:00Z', tenant_id: null }, // outside every month: not drawn
  ],
};

describe('UsageMonthsComponent', () => {
  let fixture: ComponentFixture<UsageMonthsComponent>;
  let el: HTMLElement;

  async function setup(report: CostReport = REPORT) {
    await TestBed.configureTestingModule({ imports: [UsageMonthsComponent] }).compileComponents();
    fixture = TestBed.createComponent(UsageMonthsComponent);
    fixture.componentRef.setInput('report', report);
    fixture.componentRef.setInput('tenants', [{ id: 'tb', name: 'Organisation B' }]);
    el = fixture.nativeElement;
    fixture.detectChanges();
  }

  it('draws one stacked bar per month, compute under disk, with its total', async () => {
    await setup();
    const bars = [...el.querySelectorAll('g.bar')];
    expect(bars.length).toBe(3);
    expect(bars[1].querySelector('rect.compute')).not.toBeNull();
    expect(bars[1].querySelector('rect.disk')).not.toBeNull();
    expect(bars[1].textContent).toContain(money(2000));
    expect(bars[1].querySelector('title')!.textContent).toContain(`compute ${money(1300)}, disk ${money(700)}`);
    // the highest bar sits under a round top (2,000 → 2,000), and is the tallest
    const h = (b: Element) => bars.indexOf(b) >= 0 ? Number(b.querySelector('rect.compute')!.getAttribute('height')) : 0;
    expect(h(bars[1])).toBeGreaterThan(h(bars[0]));
  });

  it('marks each rate card that starts inside a month, named, and none outside', async () => {
    await setup();
    const marks = [...el.querySelectorAll('line.mark')];
    expect(marks.length).toBe(3);
    expect(el.querySelector('svg')!.textContent).toContain('New platform default from');
    expect(el.querySelector('svg')!.textContent).toContain("Organisation B's own rate from");
    expect(el.querySelector('svg')!.textContent).toContain('Organisation B back on the platform default from');
    // half-way through July: half-way through July's slot
    const c = fixture.componentInstance;
    const slot = (760 - 56 - 12) / 3;
    const mid = 56 + slot + (Date.parse('2026-07-16T04:00:00Z') - Date.parse(MONTHS[1].period_from))
      / (Date.parse(MONTHS[1].period_to) - Date.parse(MONTHS[1].period_from)) * slot;
    expect(c.markers()[0].x).toBeCloseTo(mid, 3);
  });

  it('tables each organisation per month, the costliest first, with a dash for nothing', async () => {
    await setup();
    const head = [...el.querySelectorAll('thead th')].map(t => t.textContent!.trim());
    expect(head).toEqual(['Month', 'Organisation B', 'Organisation A', 'Unattributed', 'Total', 'Students', 'Per Student']);
    const row = (i: number) => [...el.querySelectorAll('tbody tr')[i].querySelectorAll('td')].map(t => t.textContent!.trim());
    expect(row(0).slice(1)).toEqual(['—', money(1000), '—', money(1000), '14', money(1000 / 14)]);
    // no Students that month: no per-Student cost, and unattributed left out of it
    expect(row(1).slice(1)).toEqual([money(1500), '—', money(500), money(2000), '0', '—']);
    const foot = [...el.querySelectorAll('tfoot td')].map(t => t.textContent!.trim());
    // the period's own total and Students (each once), not sums of the months' counts
    expect(foot).toEqual(['3 months', money(1650), money(1150), money(500), money(3300), '17', money((3300 - 500) / 17)]);
  });

  it('says mixed for a total over months in more than one currency', async () => {
    const usd = { ...MONTHS[2], tenants: MONTHS[2].tenants.map(t => t.tenant_id === 'ta' ? { ...t, currency: 'USD' } : t) };
    await setup({ ...REPORT, months: [MONTHS[0], MONTHS[1], usd] });
    const foot = [...el.querySelectorAll('tfoot td')].map(t => t.textContent!.trim());
    expect(foot[2]).toContain('mixed'); // Organisation A: CAD, then USD
    expect(foot[1]).not.toContain('mixed'); // Organisation B: CAD throughout
  });

  it('rounds the axis to 1, 2 or 5 times a power of ten', () => {
    expect(niceMax(0)).toBe(1);
    expect(niceMax(4389)).toBe(5000);
    expect(niceMax(2000)).toBe(2000);
    expect(niceMax(2001)).toBe(5000);
    expect(niceMax(73)).toBe(100);
  });

  it('puts the gridlines on round steps and labels them as they are', async () => {
    expect(axisTicks(5000)).toEqual([0, 1000, 2000, 3000, 4000, 5000]);
    expect(axisTicks(2000)).toEqual([0, 500, 1000, 1500, 2000]);
    expect(axisTicks(1000)).toEqual([0, 200, 400, 600, 800, 1000]);
    expect(axisTicks(1)).toEqual([0, 0.2, 0.4, 0.6, 0.8, 1]);
    expect([0, 500, 1000, 1500, 20000].map(tickLabel)).toEqual(['0', '500', '1k', '1.5k', '20k']);
    await setup(); // highest month 2,000: lines at 0, 500 ... 2,000, the top line at the plot's top
    const labels = [...el.querySelectorAll('svg text.ax')].map(t => t.textContent!.trim()).filter(t => /^[\d.]+k?$/.test(t));
    expect(labels).toEqual(['0', '500', '1k', '1.5k', '2k']);
  });

  it('draws nothing for a report not split by month', async () => {
    await setup({ ...REPORT, months: null, card_changes: [] });
    expect(el.querySelectorAll('g.bar').length).toBe(0);
    expect(el.querySelectorAll('tbody tr').length).toBe(0);
  });
});
