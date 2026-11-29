import { describe, expect, it } from 'vitest';

import type { Chunk, ParsedDocument } from '../../../core/api/types';
import {
  elementChunks,
  embedRelation,
  overlaySegments,
  rangeLabel,
  sortEnrichers,
  tokenHistogram,
} from './chunk-model';

function chunk(index: number, start: number, end: number, text = '', embed = text): Chunk {
  return {
    id: `chunk-${String(index).padStart(5, '0')}`,
    index,
    text,
    embed_text: embed,
    start,
    end,
    pages: [1],
    section_path: [],
    meta: {},
  };
}

describe('overlaySegments', () => {
  it('cuts at every boundary and records overlaps and gaps', () => {
    const segments = overlaySegments('abcdefghij', [chunk(0, 0, 6), chunk(1, 4, 8)]);
    expect(segments.map((s) => [s.text, s.chunks])).toEqual([
      ['abcd', [0]],
      ['ef', [0, 1]],
      ['gh', [1]],
      ['ij', []],
    ]);
  });
});

describe('tokenHistogram', () => {
  it('puts the limit on a bin edge so bars are wholly in or over', () => {
    const bins = tokenHistogram([10, 100, 250, 300, 700], 512);
    expect(bins.some((b) => b.from === 512)).toBe(true);
    expect(bins.reduce((n, b) => n + b.count, 0)).toBe(5);
    expect(bins.filter((b) => b.over).reduce((n, b) => n + b.count, 0)).toBe(1);
  });

  it('copes with all counts far below the limit', () => {
    const bins = tokenHistogram([5, 6], 8192);
    expect(bins.length).toBeGreaterThan(0);
    expect(bins.reduce((n, b) => n + b.count, 0)).toBe(2);
  });
});

describe('elementChunks', () => {
  it('marks elements no single chunk contains as split', () => {
    const doc = {
      elements: [
        { start: 0, end: 4 },
        { start: 6, end: 12 },
      ],
    } as unknown as ParsedDocument;
    const result = elementChunks(doc, [chunk(0, 0, 8), chunk(1, 8, 14)]);
    expect(result[0]).toEqual({ chunks: [0], split: false });
    expect(result[1]).toEqual({ chunks: [0, 1], split: true });
  });
});

describe('embedRelation', () => {
  it('distinguishes enrichment, small-to-big windows and rewrites', () => {
    expect(embedRelation({ text: 'a', embed_text: 'a' })).toEqual({ kind: 'same' });
    expect(embedRelation({ text: 'body', embed_text: 'Doc > Sec\n\nbody\nQ?' })).toEqual({
      kind: 'enriched',
      prefix: 'Doc > Sec\n\n',
      suffix: '\nQ?',
    });
    expect(embedRelation({ text: 'one two three', embed_text: 'two' })).toEqual({
      kind: 'window',
      before: 'one ',
      after: ' three',
    });
    expect(embedRelation({ text: 'x', embed_text: 'y' })).toEqual({ kind: 'different' });
  });
});

describe('helpers', () => {
  it('formats index ranges and orders enrichers', () => {
    expect(rangeLabel([0, 3, 4, 5, 9])).toBe('0, 3–5, 9');
    expect(
      sortEnrichers([
        { id: 'enricher.questions', params: {} },
        { id: 'enricher.breadcrumb', params: {} },
      ]).map((s) => s.id),
    ).toEqual(['enricher.breadcrumb', 'enricher.questions']);
  });
});
