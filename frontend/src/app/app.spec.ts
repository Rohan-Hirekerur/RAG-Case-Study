import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';

import { App } from './app';

describe('App shell', () => {
  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [App],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
  });

  it('lists all 12 stages in the navigation and in the pipeline strip', async () => {
    const fixture = TestBed.createComponent(App);
    await fixture.whenStable();
    const element = fixture.nativeElement as HTMLElement;

    expect(element.querySelectorAll('.nav__stage').length).toBe(12);
    expect(element.querySelectorAll('.strip__chip').length).toBe(12);
    expect(element.querySelector('.brand__name')?.textContent).toContain('RAG Playground');

    fixture.destroy();
  });

  it('polls the backend status and shows dependency health', async () => {
    const fixture = TestBed.createComponent(App);
    const http = TestBed.inject(HttpTestingController);
    await fixture.whenStable();

    http.expectOne('/api/status').flush({
      app: 'RAG Playground',
      version: '0.1.0',
      environment: 'test',
      privacy_mode: true,
      time: new Date().toISOString(),
      components: 1,
      checks: [
        { name: 'database', ok: true, detail: 'SQLite' },
        { name: 'chroma', ok: true, detail: 'Heartbeat OK' },
        { name: 'ollama', ok: false, detail: 'Cannot connect' },
      ],
    });
    // Let the store's awaited request resolve, then let change detection run.
    await new Promise((resolve) => setTimeout(resolve));
    await fixture.whenStable();

    const element = fixture.nativeElement as HTMLElement;
    const states = Array.from(element.querySelectorAll('.dep')).map((dep) =>
      dep.getAttribute('data-ok'),
    );
    expect(states).toEqual(['true', 'true', 'false']);
    expect(element.querySelector('.privacy')?.textContent).toContain('Privacy mode');

    fixture.destroy();
  });
});
