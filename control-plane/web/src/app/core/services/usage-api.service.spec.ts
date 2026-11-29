// Author: Marc-Andre Blanke
// Created: 2026-11-28T23:50:00Z
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { environment } from '@env/environment';
import { UsageApiService } from './usage-api.service';

describe('UsageApiService', () => {
  let svc: UsageApiService;
  let http: HttpTestingController;
  const base = `${environment.apiUrl}/usage`;
  const q = { from: '2026-11-01T04:00:00.000Z', to: '2026-11-28T10:00:00.000Z' };

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    svc = TestBed.inject(UsageApiService);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  it('asks for the report with the period and grouping, and a tenant only when one is picked', () => {
    svc.cost({ ...q, groupBy: 'class' }).subscribe();
    const all = http.expectOne(r => r.url === `${base}/cost`);
    expect(all.request.params.get('from')).toBe(q.from);
    expect(all.request.params.get('to')).toBe(q.to);
    expect(all.request.params.get('group_by')).toBe('class');
    expect(all.request.params.has('tenant_id')).toBeFalse();
    all.flush({});

    svc.cost({ ...q, groupBy: 'tenant', tenantId: 't2' }).subscribe();
    const one = http.expectOne(r => r.url === `${base}/cost`);
    expect(one.request.params.get('tenant_id')).toBe('t2');
    one.flush({});
  });

  it('fetches the CSV with the same query, as a blob', () => {
    svc.costCsv({ ...q, groupBy: 'student', tenantId: null }).subscribe();
    const req = http.expectOne(r => r.url === `${base}/cost.csv`);
    expect(req.request.responseType).toBe('blob');
    expect(req.request.params.get('group_by')).toBe('student');
    expect(req.request.params.get('from')).toBe(q.from);
    expect(req.request.params.has('tenant_id')).toBeFalse();
    req.flush(new Blob(['key']));
  });

  it("asks for one Student's drill-down over the period, with no grouping", () => {
    svc.student('u-1', q.from, q.to).subscribe();
    const req = http.expectOne(r => r.url === `${base}/cost/students/u-1`);
    expect(req.request.params.get('to')).toBe(q.to);
    expect(req.request.params.has('group_by')).toBeFalse();
    req.flush({});
  });

  it('lists and adds rate cards', () => {
    svc.rateCards().subscribe();
    http.expectOne(`${base}/rate-cards`).flush([]);
    const body = { effective_from: q.to, platform_wide: false } as Parameters<UsageApiService['createRateCard']>[0];
    svc.createRateCard(body).subscribe();
    const req = http.expectOne(`${base}/rate-cards`);
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual(body);
    req.flush({});
  });
});
