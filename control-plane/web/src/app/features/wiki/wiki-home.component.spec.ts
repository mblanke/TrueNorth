// Author: Marc-Andre Blanke
// Created: 2026-11-30T14:54:17Z
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { signal } from '@angular/core';
import { of, throwError } from 'rxjs';
import { AuthService, CurrentUser } from '@core/services/auth.service';
import { NotificationService } from '@core/services/notification.service';
import { WikiApiService, WikiSpace } from '@core/services/wiki-api.service';
import { WikiHomeComponent } from './wiki-home.component';

describe('WikiHomeComponent built-in documentation (#571)', () => {
  let wiki: jasmine.SpyObj<WikiApiService>;
  let notify: jasmine.SpyObj<NotificationService>;
  const user = signal<CurrentUser | null>({ sub: 's', id: 'a', email: 'e', display_name: 'n', role: 'admin' });

  function create() {
    wiki = jasmine.createSpyObj('WikiApiService', ['listSpaces', 'search', 'createSpace', 'loadDocs']);
    notify = jasmine.createSpyObj('NotificationService', ['error', 'success']);
    wiki.listSpaces.and.returnValue(of([]));
    wiki.loadDocs.and.returnValue(of({ created: 40, updated: 0, unchanged: 0, skipped: 0, kept: [] }));
    TestBed.configureTestingModule({
      imports: [WikiHomeComponent],
      providers: [
        provideRouter([]),
        { provide: WikiApiService, useValue: wiki },
        { provide: NotificationService, useValue: notify },
        { provide: AuthService, useValue: { user } },
      ],
    });
    const f = TestBed.createComponent(WikiHomeComponent);
    f.detectChanges();
    return f;
  }
  const text = (f: ReturnType<typeof create>) => (f.nativeElement as HTMLElement).textContent ?? '';

  it('offers administrators the button, and points an empty wiki at it', () => {
    user.set({ sub: 's', id: 'a', email: 'e', display_name: 'n', role: 'admin' });
    const f = create();
    expect(text(f)).toContain('Load built-in documentation');
    expect(text(f)).toContain('Load the built-in documentation, or create a space');
  });

  it('does not offer it to anyone else', () => {
    user.set({ sub: 's', id: 'i', email: 'e', display_name: 'n', role: 'instructor' });
    expect(text(create())).not.toContain('Load built-in documentation');
  });

  it('loads, says what happened and shows the new spaces', () => {
    user.set({ sub: 's', id: 'a', email: 'e', display_name: 'n', role: 'admin' });
    const f = create();
    wiki.listSpaces.and.returnValue(of([{ id: '1', name: 'Start here', slug: 'start-here', visibility: 'all', description: '' } as unknown as WikiSpace]));
    f.componentInstance.loadDocs();
    f.detectChanges();
    expect(notify.success).toHaveBeenCalledWith('Built-in documentation loaded: 40 new, 0 updated');
    expect(text(f)).toContain('Start here');
    expect(f.componentInstance.loadingDocs()).toBeFalse();
  });

  it('says how many edited pages were kept', () => {
    user.set({ sub: 's', id: 'a', email: 'e', display_name: 'n', role: 'admin' });
    const f = create();
    wiki.loadDocs.and.returnValue(of({ created: 0, updated: 2, unchanged: 30, skipped: 2, kept: ['students/faq', 'start-here/roles'] }));
    f.componentInstance.loadDocs();
    expect(notify.success).toHaveBeenCalledWith('Built-in documentation loaded: 0 new, 2 updated. 2 page(s) you edited were kept as they are.');
  });

  it('says it is up to date when nothing changed, and reports a refusal', () => {
    user.set({ sub: 's', id: 'a', email: 'e', display_name: 'n', role: 'admin' });
    const f = create();
    wiki.loadDocs.and.returnValue(of({ created: 0, updated: 0, unchanged: 40, skipped: 0, kept: [] }));
    f.componentInstance.loadDocs();
    expect(notify.success).toHaveBeenCalledWith('The built-in documentation is already up to date');
    wiki.loadDocs.and.returnValue(throwError(() => ({ status: 404, error: { detail: 'This install carries no built-in documentation.' } })));
    f.componentInstance.loadDocs();
    expect(notify.error).toHaveBeenCalledWith('This install carries no built-in documentation.');
    expect(f.componentInstance.loadingDocs()).toBeFalse();
  });
});
