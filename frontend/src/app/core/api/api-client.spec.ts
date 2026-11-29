import { HttpErrorResponse } from '@angular/common/http';

import { contentUrl, errorMessage } from './api-client';

describe('api helpers', () => {
  it('builds content URLs, encoding each segment but keeping slashes', () => {
    expect(contentUrl('stages/chunk')).toBe('/api/content/stages/chunk');
    expect(contentUrl('notes/a b?')).toBe('/api/content/notes/a%20b%3F');
  });

  it('explains an unreachable backend', () => {
    expect(errorMessage(new HttpErrorResponse({ status: 0 }))).toContain(
      'Cannot reach the backend',
    );
  });

  it('uses FastAPI detail strings and validation lists', () => {
    expect(
      errorMessage(new HttpErrorResponse({ status: 400, error: { detail: 'Arrives in Phase 2' } })),
    ).toBe('Arrives in Phase 2');
    const validation = new HttpErrorResponse({
      status: 422,
      error: { detail: [{ loc: ['body', 'params', 'stages'], msg: 'too large' }] },
    });
    expect(errorMessage(validation)).toBe('params.stages: too large');
  });

  it('falls back to the error message for other errors', () => {
    expect(errorMessage(new Error('boom'))).toBe('boom');
    expect(errorMessage('plain')).toBe('plain');
  });
});
