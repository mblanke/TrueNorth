// Author: Marc-Andre Blanke
// Created: 2026-11-30T03:00:00Z
import { Component, computed, input } from '@angular/core';
import { DatePipe } from '@angular/common';
import type { CardRef, CostMonth, CostReport, Figures } from '@core/services/usage-api.service';
import type { Tenant } from '@core/models';
import { money, sumCost } from './usage-cost.util';

const W = 760, H = 280, LEFT = 56, RIGHT = 12, TOP = 30, BOTTOM = 34;
const PLOT = H - TOP - BOTTOM;

interface Bar {
  month: CostMonth; x: number; w: number; compute: number; disk: number;
  yCompute: number; hCompute: number; yDisk: number; hDisk: number; title: string;
}
interface Marker { x: number; label: string }
interface Column { key: string; label: string }

/** Compute: everything a running range pays beyond its disk. */
function compute(f: Figures): number {
  return f.cost_vcpu + f.cost_ram + f.cost_vm;
}

/** A round top for the axis: 1, 2 or 5 times a power of ten, at or above the highest bar. */
export function niceMax(n: number): number {
  if (n <= 0) return 1;
  const p = 10 ** Math.floor(Math.log10(n));
  return ([1, 2, 5, 10].map(k => k * p).find(v => v >= n) ?? 10 * p);
}

/** Gridlines on round steps up to a niceMax top: 1 → fifths, 2 → halves of one, 5 → ones. */
export function axisTicks(max: number): number[] {
  const p = 10 ** Math.floor(Math.log10(max));
  const lead = Math.round(max / p);
  const step = (lead === 2 ? 0.5 : lead === 5 ? 1 : 0.2) * p;
  return Array.from({ length: Math.round(max / step) + 1 }, (_, i) => Math.round(i * step * 1e6) / 1e6);
}

export function tickLabel(v: number): string {
  return v >= 1000 ? `${Math.round(v / 100) / 10}k` : `${v}`;
}

/**
 * The period month by month (#566): one stacked bar per month (compute, disk) with a marker
 * where a rate card in the caller's scope starts, and each organisation's cost per month.
 * The API prices everything; this only draws it. The organisations and the unattributed
 * column add up to the month's total.
 */
@Component({
  selector: 'tn-usage-months',
  imports: [DatePipe],
  template: `
    @if (report(); as r) {
      <section class="panel">
        <h2>Cost per month</h2>
        <div class="legend small">
          <span><i class="sw compute"></i>Compute (vCPU, RAM, VMs while running)</span>
          <span><i class="sw disk"></i>Disk (built ranges, running or stopped)</span>
        </div>
        <svg [attr.viewBox]="'0 0 ' + width + ' ' + height" role="img"
             [attr.aria-label]="'Cost per month, ' + months().length + ' months, compute and disk. The table below has the figures.'">
          @for (t of ticks(); track t.v) {
            <line [attr.x1]="left" [attr.x2]="width - right" [attr.y1]="t.y" [attr.y2]="t.y" class="grid" />
            <text [attr.x]="left - 8" [attr.y]="t.y + 4" text-anchor="end" class="ax">{{ t.label }}</text>
          }
          @for (m of markers(); track $index) {
            <line [attr.x1]="m.x" [attr.x2]="m.x" [attr.y1]="top - 8" [attr.y2]="top + plot" class="mark" />
            <text [attr.x]="m.x + 4" [attr.y]="top - 12" class="ax">{{ m.label }}</text>
          }
          @for (b of bars(); track b.month.period_from) {
            <g class="bar"><title>{{ b.title }}</title>
              @if (b.hCompute > 0) { <rect [attr.x]="b.x" [attr.y]="b.yCompute" [attr.width]="b.w" [attr.height]="b.hCompute" class="compute" /> }
              @if (b.hDisk > 0) { <rect [attr.x]="b.x" [attr.y]="b.yDisk" [attr.width]="b.w" [attr.height]="b.hDisk" rx="3" class="disk" /> }
              <text [attr.x]="b.x + b.w / 2" [attr.y]="b.yDisk - 8" text-anchor="middle" class="val">{{ money(b.month.totals.cost_total, b.month.totals.currency) }}</text>
              <text [attr.x]="b.x + b.w / 2" [attr.y]="height - 12" text-anchor="middle" class="ax">{{ b.month.period_from | date:'MMM' }}</text>
            </g>
          }
        </svg>
      </section>

      <section class="panel table-wrap">
        <h2>Per organisation, per month</h2>
        <table class="uc">
          <caption class="sr-only">Cost per organisation and month</caption>
          <thead><tr>
            <th scope="col">Month</th>
            @for (c of columns(); track c.key) { <th scope="col" class="num">{{ c.label }}</th> }
            <th scope="col" class="num">Unattributed</th>
            <th scope="col" class="num">Total</th>
            <th scope="col" class="num">Students</th>
            <th scope="col" class="num">Per Student</th>
          </tr></thead>
          <tbody>
            @for (m of months(); track m.period_from) {
              <tr>
                <td>{{ m.period_from | date:'MMM y' }}</td>
                @for (c of columns(); track c.key) { <td class="num">{{ cell(m, c.key) }}</td> }
                <td class="num">{{ m.unattributed.cost_total ? money(m.unattributed.cost_total, m.unattributed.currency) : '—' }}</td>
                <td class="num"><strong>{{ money(m.totals.cost_total, m.totals.currency) }}</strong></td>
                <td class="num">{{ m.students }}</td>
                <td class="num">{{ perStudent(m.totals.cost_total - m.unattributed.cost_total, m.students, m.totals.currency) }}</td>
              </tr>
            }
          </tbody>
          <tfoot><tr>
            <td>{{ months().length }} months</td>
            @for (c of columns(); track c.key) { <td class="num">{{ columnTotal(c.key) }}</td> }
            <td class="num">{{ unattributed().total ? money(unattributed().total, unattributed().currency) : '—' }}</td>
            <td class="num">{{ money(r.totals.cost_total, r.totals.currency) }}</td>
            <td class="num">{{ r.students ?? '—' }}</td>
            <td class="num">{{ perStudent(r.totals.cost_total - unattributed().total, r.students ?? 0, r.totals.currency) }}</td>
          </tr></tfoot>
        </table>
        <p class="small muted foot">Students: each one once in the total row, however many months they used the range.
          Unattributed: ranges with no Student, such as exercises and bookings.
          @if (r.card_changes?.length) { A month split by a rate card is priced on each side at its own card. }</p>
      </section>
    }
  `,
  styles: [`
    :host { display:grid; gap:16px; margin-bottom:16px; }
    .panel { background:#fff; border:1px solid var(--tn-line); border-radius:10px; padding:18px; min-width:0; }
    h2 { font-size:17px; font-weight:600; margin:0 0 10px; }
    .small { font-size:12px; } .muted { color:var(--tn-muted); }
    .legend { display:flex; gap:18px; color:var(--tn-muted); margin-bottom:4px; }
    .sw { display:inline-block; width:10px; height:10px; border-radius:2px; margin-right:6px; vertical-align:-1px; }
    .sw.compute, rect.compute { background:#b5122b; fill:#b5122b; }
    .sw.disk, rect.disk { background:#2f6fae; fill:#2f6fae; }
    svg { width:100%; height:auto; display:block; }
    .grid { stroke:#efe4e6; } .ax { fill:var(--tn-muted); font-size:11px; } .val { fill:var(--tn-ink); font-size:11px; font-weight:600; }
    .mark { stroke:var(--tn-muted); stroke-dasharray:3 3; }
    .bar:hover rect { opacity:.85; }
    .table-wrap { overflow-x:auto; }
    table.uc { width:100%; border-collapse:collapse; font-size:13px; }
    .uc th, .uc td { padding:8px 10px; border-bottom:1px solid var(--tn-line); text-align:left; white-space:nowrap; }
    .uc th { font-size:12px; color:var(--tn-muted); font-weight:600; }
    .uc .num { text-align:right; font-variant-numeric:tabular-nums; }
    .uc tfoot td { font-weight:600; border-bottom:0; }
    .foot { margin:10px 0 0; }
    .sr-only { position:absolute; width:1px; height:1px; overflow:hidden; clip:rect(0 0 0 0); }
  `],
})
export class UsageMonthsComponent {
  readonly report = input.required<CostReport>();
  /** For naming an organisation's own rate card on the chart. */
  readonly tenants = input<Tenant[]>([]);

  readonly money = money;
  readonly width = W;
  readonly height = H;
  readonly left = LEFT;
  readonly right = RIGHT;
  readonly top = TOP;
  readonly plot = PLOT;

  readonly months = computed(() => this.report().months ?? []);

  /** Organisations, the costliest over the period first. */
  readonly columns = computed<Column[]>(() => {
    const sum = new Map<string, { label: string; cost: number }>();
    for (const m of this.months()) {
      for (const t of m.tenants) {
        const key = t.tenant_id ?? '';
        const s = sum.get(key) ?? { label: t.label, cost: 0 };
        sum.set(key, { label: s.label, cost: s.cost + t.cost_total });
      }
    }
    return [...sum.entries()].sort((a, b) => b[1].cost - a[1].cost || a[1].label.localeCompare(b[1].label))
      .map(([key, s]) => ({ key, label: s.label }));
  });

  readonly unattributed = computed(() => sumCost(this.months().map(m => m.unattributed)));

  private readonly yMax = computed(() => niceMax(Math.max(0, ...this.months().map(m => m.totals.cost_total))));

  readonly ticks = computed(() => axisTicks(this.yMax()).map(v => ({
    v, y: TOP + PLOT - v / this.yMax() * PLOT, label: tickLabel(v),
  })));

  private readonly slot = computed(() => (W - LEFT - RIGHT) / Math.max(1, this.months().length));

  readonly bars = computed<Bar[]>(() => {
    const slot = this.slot(), max = this.yMax(), w = Math.min(64, slot * 0.6);
    return this.months().map((m, i) => {
      const c = compute(m.totals), d = m.totals.cost_disk;
      const hCompute = c / max * PLOT, hDisk = d / max * PLOT;
      const x = LEFT + i * slot + (slot - w) / 2;
      const yCompute = TOP + PLOT - hCompute;
      const gap = hCompute > 0 && hDisk > 0 ? 2 : 0; // a 2px surface gap between the two fills
      const cur = m.totals.currency;
      return {
        month: m, x, w, compute: c, disk: d, yCompute, hCompute, hDisk: Math.max(0, hDisk - gap),
        yDisk: yCompute - hDisk,
        title: `${new Date(m.period_from).toLocaleDateString('en-CA', { month: 'long', year: 'numeric' })}: `
          + `compute ${money(c, cur)}, disk ${money(d, cur)}, total ${money(m.totals.cost_total, cur)}`,
      };
    });
  });

  /** Where a rate card starts, placed by time inside its month's slot. */
  readonly markers = computed<Marker[]>(() => {
    const slot = this.slot();
    return (this.report().card_changes ?? []).flatMap(c => {
      const at = Date.parse(c.effective_from);
      const i = this.months().findIndex(m => Date.parse(m.period_from) <= at && at < Date.parse(m.period_to));
      if (i < 0) return [];
      const m = this.months()[i];
      const f = (at - Date.parse(m.period_from)) / (Date.parse(m.period_to) - Date.parse(m.period_from));
      return [{ x: LEFT + i * slot + f * slot, label: this.cardName(c) }];
    });
  });

  cardName(c: CardRef): string {
    const day = new Date(c.effective_from).toLocaleDateString('en-CA', { day: 'numeric', month: 'short' });
    const org = this.tenants().find(t => t.id === c.tenant_id)?.name ?? 'An organisation';
    if (!c.tenant_id) return `New platform default from ${day}`;
    return c.use_default ? `${org} back on the platform default from ${day}` : `${org}'s own rate from ${day}`;
  }

  cell(m: CostMonth, key: string): string {
    const t = m.tenants.find(x => (x.tenant_id ?? '') === key);
    return t && t.cost_total ? money(t.cost_total, t.currency) : '—';
  }

  columnTotal(key: string): string {
    const sum = sumCost(this.months().flatMap(m => m.tenants.filter(t => (t.tenant_id ?? '') === key)));
    return sum.total ? money(sum.total, sum.currency) : '—';
  }

  perStudent(cost: number, students: number, currency: string): string {
    return students > 0 ? money(cost / students, currency) : '—';
  }
}
