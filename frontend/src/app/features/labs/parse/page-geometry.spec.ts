import { describe, expect, it } from 'vitest';

import type { ParsedElement, PlacedWord } from '../../../core/api/types';
import { backwardJumps, elementAt, readingPath, spansAt } from './page-geometry';

const el = (start: number, end: number) => ({ start, end }) as ParsedElement;
const w = (x: number, y: number): PlacedWord => ({
  x0: x,
  y0: y,
  x1: x + 10,
  y1: y + 10,
  start: 0,
  end: 1,
  confidence: 'high',
});

describe('page geometry helpers', () => {
  it('finds the element containing an offset', () => {
    const elements = [el(0, 5), el(7, 12), el(14, 20)];
    expect([elementAt(elements, 0), elementAt(elements, 8), elementAt(elements, 6)]).toEqual([
      0, 1, -1,
    ]);
  });

  it('lists every overlapping span at an offset', () => {
    expect(spansAt([el(0, 10), el(5, 15), el(20, 30)], 7)).toEqual([0, 1]);
  });

  it('traces the reading path and counts jumps back up the page', () => {
    expect(readingPath([w(0, 0), w(20, 0)])).toBe('5.0,5.0 25.0,5.0');
    expect(backwardJumps([w(0, 0), w(0, 20), w(0, 40)])).toBe(0);
    expect(backwardJumps([w(0, 0), w(0, 40), w(50, 0), w(50, 40)])).toBe(1);
  });
});
