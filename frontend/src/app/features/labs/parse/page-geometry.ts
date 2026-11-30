/**
 * Pure helpers for word-level page overlays: which element or chunk a word belongs to, and the
 * reading-order path through the placed words.
 */
import type { ParsedElement, PlacedWord } from '../../../core/api/types';

/** Index of the element whose span contains the offset, or -1 (elements are in text order). */
export function elementAt(elements: readonly ParsedElement[], offset: number): number {
  let low = 0;
  let high = elements.length - 1;
  while (low <= high) {
    const mid = (low + high) >> 1;
    const e = elements[mid];
    if (offset < e.start) high = mid - 1;
    else if (offset >= e.end) low = mid + 1;
    else return mid;
  }
  return -1;
}

/** Index of every span that contains the offset (spans may overlap). */
export function spansAt(
  spans: readonly { start: number; end: number }[],
  offset: number,
): number[] {
  const hits: number[] = [];
  spans.forEach((s, i) => {
    if (s.start <= offset && offset < s.end) hits.push(i);
  });
  return hits;
}

/**
 * The path a reader of the parsed text takes across the page: word centres in text order.
 * A clean parse sweeps line by line; a scrambled one zig-zags.
 */
export function readingPath(words: readonly PlacedWord[]): string {
  return words
    .map((w) => `${((w.x0 + w.x1) / 2).toFixed(1)},${((w.y0 + w.y1) / 2).toFixed(1)}`)
    .join(' ');
}

/**
 * How often the reading path jumps back up the page by more than a line and a half. A clean
 * single-column parse has none; reading a table column by column, or interleaving two text
 * columns, makes many.
 */
export function backwardJumps(words: readonly PlacedWord[]): number {
  let jumps = 0;
  for (let i = 1; i < words.length; i++) {
    const [a, b] = [words[i - 1], words[i]];
    const height = Math.max(a.y1 - a.y0, 1);
    if (b.y0 < a.y0 - 1.5 * height) jumps++;
  }
  return jumps;
}
