import { describe, expect, it } from 'vitest';

import type { ComponentDescription } from '../../../core/api/types';
import { slotSummary } from './compare-summary';

const fixed = {
  meta: { id: 'chunker.fixed', name: 'Fixed-size windows' },
  defaults: { size: 500, overlap: 0, unit: 'characters' },
} as unknown as ComponentDescription;

describe('slotSummary', () => {
  it('names the component and lists only changed parameters', () => {
    expect(slotSummary({ id: 'chunker.fixed', params: { size: 500, overlap: 0 } }, [fixed])).toBe(
      'Fixed-size windows',
    );
    expect(
      slotSummary({ id: 'chunker.fixed', params: { size: 200, unit: 'tokens' } }, [fixed]),
    ).toBe('Fixed-size windows (size 200, unit tokens)');
  });

  it('falls back to the id when the component is unknown', () => {
    expect(slotSummary({ id: 'parser.pypdf', params: {} }, [])).toBe('pypdf');
  });
});
