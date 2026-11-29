/**
 * Pure helpers for the Load & Parse lab: element styling, views of a parsed document,
 * and the line diff behind the A/B comparison.
 */
import type { ParsedDocument, ParsedElement, Slot } from '../../../core/api/types';

export type ElementType = ParsedElement['type'];

/** One colour per element type (CSS colours that read in light and dark mode). */
export const ELEMENT_STYLES: Record<ElementType, { label: string; color: string }> = {
  title: { label: 'Title', color: '#d81b60' },
  section_header: { label: 'Heading', color: '#8e24aa' },
  paragraph: { label: 'Paragraph', color: '#1e88e5' },
  list_item: { label: 'List item', color: '#00897b' },
  table: { label: 'Table', color: '#f4511e' },
  figure: { label: 'Figure', color: '#6d4c41' },
  caption: { label: 'Caption', color: '#c0ca33' },
  footnote: { label: 'Footnote', color: '#fb8c00' },
  header: { label: 'Header', color: '#757575' },
  footer: { label: 'Footer', color: '#9e9e9e' },
  formula: { label: 'Formula', color: '#3949ab' },
};

export const SOURCE_LABELS: Record<string, string> = {
  text_layer: 'Text layer',
  ocr: 'OCR',
  vlm: 'Vision LLM',
};

export interface ParseConfig {
  parser: Slot;
  transforms: Slot[];
}

export const DEFAULT_PARSE_CONFIG: ParseConfig = {
  parser: { id: 'parser.pypdf', params: {} },
  transforms: [],
};

/** The transforms the lab offers, in the order they are applied. */
export const TRANSFORM_ORDER = [
  'transform.header_footer',
  'transform.figures',
  'transform.table_format',
] as const;

export function elementsOnPage(doc: ParsedDocument, page: number): ParsedElement[] {
  return doc.elements.filter((e) => e.page === page);
}

/** The document as Markdown, rebuilt from typed elements (what a structure-aware chunker sees). */
export function toMarkdown(doc: ParsedDocument, includeRunning = false): string {
  const parts: string[] = [];
  for (const element of doc.elements) {
    const text = element.text.trim();
    switch (element.type) {
      case 'title':
        parts.push(`# ${oneLine(text)}`);
        break;
      case 'section_header':
        parts.push(`${'#'.repeat(Math.min(Math.max(element.level ?? 2, 2), 6))} ${oneLine(text)}`);
        break;
      case 'list_item':
        parts.push(/^([-*•]|\d+[.)])\s/.test(text) ? text : `- ${text}`);
        break;
      case 'header':
      case 'footer':
        if (includeRunning) {
          parts.push(`<!-- ${element.type}: ${oneLine(text)} -->`);
        }
        break;
      case 'caption':
      case 'footnote':
        parts.push(`*${oneLine(text)}*`);
        break;
      default:
        parts.push(text);
    }
  }
  return parts.join('\n\n');
}

function oneLine(text: string): string {
  return text.replace(/\s+/g, ' ').trim();
}

export interface PageText {
  number: number;
  text: string;
  hasTextLayer: boolean;
}

export function pageTexts(doc: ParsedDocument): PageText[] {
  return doc.pages.map((p) => ({
    number: p.number,
    text: doc.canonical_text.slice(p.start, p.end),
    hasTextLayer: p.has_text_layer ?? true,
  }));
}

export type DiffOp = 'same' | 'add' | 'del';

export interface DiffLine {
  op: DiffOp;
  text: string;
}

export interface DiffResult {
  lines: DiffLine[];
  added: number;
  removed: number;
  /** True when the inputs were too large and the diff fell back to listing both sides. */
  truncated: boolean;
}

const MAX_DIFF_CELLS = 4_000_000;

/** Line diff (longest common subsequence). Blank lines are ignored. */
export function lineDiff(a: string, b: string): DiffResult {
  const left = a.split('\n').filter((l) => l.trim());
  const right = b.split('\n').filter((l) => l.trim());
  const n = left.length;
  const m = right.length;
  if (n * m > MAX_DIFF_CELLS) {
    return {
      lines: [
        ...left.map((text) => ({ op: 'del' as const, text })),
        ...right.map((text) => ({ op: 'add' as const, text })),
      ],
      added: m,
      removed: n,
      truncated: true,
    };
  }
  // lcs[i][j] = length of the LCS of left[i:] and right[j:]
  const lcs: Uint32Array[] = Array.from({ length: n + 1 }, () => new Uint32Array(m + 1));
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) {
      lcs[i][j] =
        normalized(left[i]) === normalized(right[j])
          ? lcs[i + 1][j + 1] + 1
          : Math.max(lcs[i + 1][j], lcs[i][j + 1]);
    }
  }
  const lines: DiffLine[] = [];
  let i = 0;
  let j = 0;
  while (i < n && j < m) {
    if (normalized(left[i]) === normalized(right[j])) {
      lines.push({ op: 'same', text: right[j] });
      i++;
      j++;
    } else if (lcs[i + 1][j] >= lcs[i][j + 1]) {
      lines.push({ op: 'del', text: left[i++] });
    } else {
      lines.push({ op: 'add', text: right[j++] });
    }
  }
  while (i < n) lines.push({ op: 'del', text: left[i++] });
  while (j < m) lines.push({ op: 'add', text: right[j++] });
  return {
    lines,
    added: lines.filter((l) => l.op === 'add').length,
    removed: lines.filter((l) => l.op === 'del').length,
    truncated: false,
  };
}

function normalized(line: string): string {
  return line.replace(/\s+/g, ' ').trim();
}

/** Collapse long runs of unchanged lines to a few lines of context around each change. */
export function withContext(
  lines: DiffLine[],
  context = 2,
): (DiffLine | { op: 'gap'; count: number })[] {
  const keep = new Set<number>();
  lines.forEach((line, index) => {
    if (line.op !== 'same') {
      for (let k = index - context; k <= index + context; k++) keep.add(k);
    }
  });
  const out: (DiffLine | { op: 'gap'; count: number })[] = [];
  let gap = 0;
  lines.forEach((line, index) => {
    if (keep.has(index)) {
      if (gap) out.push({ op: 'gap', count: gap });
      gap = 0;
      out.push(line);
    } else {
      gap++;
    }
  });
  if (gap) out.push({ op: 'gap', count: gap });
  return out;
}

export function percent(rate: number | null | undefined): string {
  return rate == null ? '–' : `${Math.round(rate * 100)}%`;
}

export function seconds(value: number): string {
  if (value < 1) return `${Math.round(value * 1000)} ms`;
  return value < 10 ? `${value.toFixed(1)} s` : `${Math.round(value)} s`;
}

/** Short name of a component id for compact labels: "parser.pdfplumber" → "pdfplumber". */
export function shortId(id: string): string {
  return id.split('.').slice(1).join('.') || id;
}
