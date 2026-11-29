import { describe, expect, it } from 'vitest';

import type { ParsedDocument } from '../../../core/api/types';
import {
  lineDiff,
  pageTexts,
  percent,
  seconds,
  shortId,
  toMarkdown,
  withContext,
} from './parse-model';

const DOC: ParsedDocument = {
  parser_id: 'parser.test',
  filename: 'x.pdf',
  canonical_text: 'Header\n\nReport\n\nRevenue grew.\n\nSecond page',
  pages: [
    { number: 1, start: 0, end: 29, char_count: 29, has_text_layer: true },
    { number: 2, start: 31, end: 42, char_count: 11, has_text_layer: false },
  ],
  elements: [
    { type: 'header', text: 'Header', page: 1, start: 0, end: 6, source: 'text_layer' },
    { type: 'title', text: 'Report', page: 1, start: 8, end: 14, source: 'text_layer' },
    {
      type: 'section_header',
      text: 'Results',
      page: 1,
      start: 0,
      end: 0,
      level: 3,
      source: 'text_layer',
    },
    { type: 'list_item', text: 'one', page: 1, start: 0, end: 0, source: 'text_layer' },
    { type: 'paragraph', text: 'Revenue grew.', page: 1, start: 16, end: 29, source: 'text_layer' },
    { type: 'footnote', text: '¹ Restated', page: 2, start: 0, end: 0, source: 'text_layer' },
  ],
};

describe('parse model', () => {
  it('rebuilds Markdown from typed elements', () => {
    expect(toMarkdown(DOC)).toBe(
      '# Report\n\n### Results\n\n- one\n\nRevenue grew.\n\n*¹ Restated*',
    );
    expect(toMarkdown(DOC, true)).toContain('<!-- header: Header -->');
  });

  it('slices canonical text by page', () => {
    const pages = pageTexts(DOC);
    expect(pages[0].text).toBe('Header\n\nReport\n\nRevenue grew.');
    expect(pages[1]).toEqual({ number: 2, text: 'Second page', hasTextLayer: false });
  });

  it('diffs lines, ignoring whitespace-only changes', () => {
    const diff = lineDiff('a\nb  c\nd', 'a\nb c\nX\nd');
    expect(diff.lines.map((l) => `${l.op}:${l.text}`)).toEqual([
      'same:a',
      'same:b c',
      'add:X',
      'same:d',
    ]);
    expect([diff.added, diff.removed]).toEqual([1, 0]);
    const swapped = lineDiff('Cloud 6.1%\nIndustrial 18.4%', 'Cloud 18.4%\nIndustrial 15.2%');
    expect([swapped.added, swapped.removed]).toEqual([2, 2]);
  });

  it('collapses unchanged runs to context', () => {
    const lines = lineDiff('1\n2\n3\n4\n5\n6\n7', '1\n2\n3\n4\n5\n6\nX').lines;
    const shown = withContext(lines, 1);
    expect(shown[0]).toEqual({ op: 'gap', count: 5 });
    expect(shown.slice(1).map((l) => ('text' in l ? l.text : '…'))).toEqual(['6', '7', 'X']);
  });

  it('formats numbers', () => {
    expect(percent(0.875)).toBe('88%');
    expect(percent(null)).toBe('–');
    expect(seconds(0.107)).toBe('107 ms');
    expect(seconds(2.34)).toBe('2.3 s');
    expect(shortId('parser.pdfplumber')).toBe('pdfplumber');
  });
});
