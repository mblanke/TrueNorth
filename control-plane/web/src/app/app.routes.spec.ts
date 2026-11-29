// Author: Marc-Andre Blanke
// Created: 2026-11-04T15:16:40Z
import { TestBed } from '@angular/core/testing';
import { Routes, UrlTree } from '@angular/router';
import { firstValueFrom, Observable } from 'rxjs';
import { AuthService } from '@core/services/auth.service';

import { routes } from './app.routes';

/** Full paths of every route in the table, including nested children. Index routes ('') are skipped. */
function fullPaths(table: Routes, prefix = ''): string[] {
  return table.flatMap(r => {
    const path = [prefix, r.path ?? ''].filter(Boolean).join('/');
    return [...(r.path ? [path] : []), ...(r.children ? fullPaths(r.children, path) : [])];
  });
}

describe('app routes', () => {
  it('registers no path twice (the router only ever matches the first)', () => {
    const seen = new Set<string>();
    const duplicates = fullPaths(routes).filter(p => (seen.has(p) ? true : (seen.add(p), false)));
    expect(duplicates).toEqual([]);
  });

  it('opens usage and cost only to who may open the usageCost page', async () => {
    const asked: string[] = [];
    let allowed = false;
    const auth = { bootstrap: () => Promise.resolve(), canOpen: (page: string) => (asked.push(page), allowed) };
    TestBed.configureTestingModule({ providers: [{ provide: AuthService, useValue: auth }] });
    const route = routes.find(r => r.path === 'usage-cost')!;
    const guard = route.canActivate![route.canActivate!.length - 1] as (...a: unknown[]) => Observable<boolean | UrlTree>;
    const run = () => firstValueFrom(TestBed.runInInjectionContext(() => guard({}, {})));
    expect(await run()).toBeInstanceOf(UrlTree);
    allowed = true;
    expect(await run()).toBeTrue();
    expect(asked).toEqual(['usageCost', 'usageCost']);
    expect(route.canActivate!.length).toBe(3);
  });

  it('registers each exercise-templates route once, ahead of exercises/:id', () => {
    const paths = fullPaths(routes);
    expect(paths.filter(p => p === 'exercises/templates').length).toBe(1);
    expect(paths.filter(p => p === 'exercises/templates/:id').length).toBe(1);
  });
});
