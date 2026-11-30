// Author: Marc-Andre Blanke
// Created: 2026-11-30T15:00:00Z
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideNoopAnimations } from '@angular/platform-browser/animations';
import { ActivatedRoute, convertToParamMap, provideRouter } from '@angular/router';
import { HarnessLoader } from '@angular/cdk/testing';
import { TestbedHarnessEnvironment } from '@angular/cdk/testing/testbed';
import { MatMenuHarness } from '@angular/material/menu/testing';
import { throwError } from 'rxjs';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { ApiService } from '@core/services/api.service';
import { RangeDesignerComponent } from './range-designer.component';

/**
 * The designer's toolbar keeps the primary actions on the bar and the rest in two
 * menus, so it fits the centre column without wrapping labels or clipping buttons.
 */
describe('RangeDesignerComponent toolbar', () => {
  let fixture: ComponentFixture<RangeDesignerComponent>;
  let loader: HarnessLoader;

  beforeEach(async () => {
    // Every API call fails: the designer's start-up handlers all have an error path,
    // and the toolbar must render whatever the data.
    const api = new Proxy({}, { get: () => () => throwError(() => new Error('offline')) });
    TestBed.configureTestingModule({
      imports: [RangeDesignerComponent],
      providers: [
        provideNoopAnimations(),
        provideRouter([]),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: ApiService, useValue: api },
        { provide: ActivatedRoute, useValue: { snapshot: { queryParamMap: convertToParamMap({ range: 'r1' }) } } },
      ],
    });
    fixture = TestBed.createComponent(RangeDesignerComponent);
    loader = TestbedHarnessEnvironment.loader(fixture);
    fixture.detectChanges();
    await fixture.whenStable();
  });

  afterEach(() => fixture.destroy());

  function toolbarButtons(): HTMLElement[] {
    return Array.from(fixture.nativeElement.querySelectorAll('.canvas-toolbar button'));
  }

  function text(el: Element): string {
    return (el.textContent ?? '').replace(/\s+/g, ' ').trim();
  }

  it('keeps Save and Save topology on the bar and moves the rest into menus', () => {
    const labels = toolbarButtons().map(text);
    expect(labels.some(l => l.includes('Save topology'))).toBeTrue();
    expect(labels).toContain('save Save');
    for (const moved of ['Auto Layout', 'View in 3D', 'Export YAML', 'Export JSON', 'Import YAML', 'Import Nmap']) {
      expect(labels.some(l => l.includes(moved))).withContext(moved).toBeFalse();
    }
  });

  it('gives Save topology a label colour that differs from its fill', () => {
    // In the app theme the filled button's fill is the accent, so an accent label on it
    // is invisible. The label must keep the filled button's own label colour.
    const root: HTMLElement = fixture.nativeElement;
    root.style.setProperty('--accent', 'rgb(200, 0, 40)');
    root.style.setProperty('--mat-button-filled-label-text-color', 'rgb(255, 255, 255)');
    const btn = toolbarButtons().find(b => text(b).includes('Save topology'))!;
    expect(getComputedStyle(btn).color).toBe('rgb(255, 255, 255)');
  });

  it('lists Import YAML and Import Nmap in the Import menu and runs the YAML import', async () => {
    const spy = spyOn(fixture.componentInstance, 'importYaml');
    const menu = await loader.getHarness(MatMenuHarness.with({ triggerText: /Import/ }));
    await menu.open();
    const items = await menu.getItems();
    expect(await Promise.all(items.map(i => i.getText()))).toEqual(
      [jasmine.stringContaining('Import YAML'), jasmine.stringContaining('Import Nmap')]);
    await items[0].click();
    expect(spy).toHaveBeenCalled();
  });

  it('lists layout, 3D and exports in the More menu and runs the YAML export', async () => {
    const spy = spyOn(fixture.componentInstance, 'exportTopology');
    const menu = await loader.getHarness(MatMenuHarness.with({ triggerText: /More/ }));
    await menu.open();
    const texts = await Promise.all((await menu.getItems()).map(i => i.getText()));
    expect(texts).toEqual([
      jasmine.stringContaining('Auto Layout'),
      jasmine.stringContaining('View in 3D'),
      jasmine.stringContaining('Export YAML'),
      jasmine.stringContaining('Export JSON'),
    ]);
    await menu.clickItem({ text: /Export YAML/ });
    expect(spy).toHaveBeenCalledWith('yaml');
  });
});
