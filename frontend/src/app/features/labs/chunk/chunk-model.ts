/**
 * Pure helpers for the Chunking lab: configuration, chunk overlays on the text and the page,
 * the token histogram, and the text-versus-embed_text comparison.
 */
import type { Chunk, ParsedDocument, Slot } from '../../../core/api/types';

export interface ChunkConfig {
  parser: Slot;
  transforms: Slot[];
  chunker: Slot;
  enrichers: Slot[];
  tokenizer: string;
}

export const DEFAULT_CHUNK_CONFIG: ChunkConfig = {
  parser: { id: 'parser.pdfplumber', params: {} },
  transforms: [],
  chunker: { id: 'chunker.fixed', params: {} },
  enrichers: [],
  tokenizer: 'bge-small',
};

/** The Compare tab's starting pair: the demo of a table cut by fixed windows. */
export const DEFAULT_COMPARE: [ChunkConfig, ChunkConfig] = [
  { ...DEFAULT_CHUNK_CONFIG, chunker: { id: 'chunker.fixed', params: { size: 200 } } },
  { ...DEFAULT_CHUNK_CONFIG, chunker: { id: 'chunker.structure', params: {} } },
];

/** Enrichers in the order they are applied. */
export const ENRICHER_ORDER = [
  'enricher.breadcrumb',
  'enricher.contextual',
  'enricher.questions',
] as const;

export function sortEnrichers(slots: Slot[]): Slot[] {
  const order = (id: string) => ENRICHER_ORDER.indexOf(id as (typeof ENRICHER_ORDER)[number]);
  return [...slots].sort((a, b) => order(a.id) - order(b.id));
}

/** Chunks alternate between this many tints; the number label carries identity. */
export const CHUNK_TINTS = 4;

export interface Segment {
  start: number;
  end: number;
  text: string;
  /** Indexes of the chunks whose span covers this piece of text (more than one = overlap). */
  chunks: number[];
}

/** The text cut at every chunk boundary, each piece knowing which chunks cover it. */
export function overlaySegments(text: string, chunks: readonly Chunk[]): Segment[] {
  const cuts = new Set<number>([0, text.length]);
  for (const c of chunks) {
    cuts.add(Math.max(0, Math.min(c.start, text.length)));
    cuts.add(Math.max(0, Math.min(c.end, text.length)));
  }
  const edges = [...cuts].sort((a, b) => a - b);
  const segments: Segment[] = [];
  for (let i = 0; i < edges.length - 1; i++) {
    const [start, end] = [edges[i], edges[i + 1]];
    if (end <= start) continue;
    const covering = chunks.filter((c) => c.start <= start && c.end >= end).map((c) => c.index);
    segments.push({ start, end, text: text.slice(start, end), chunks: covering });
  }
  return segments;
}

export interface Bin {
  from: number;
  to: number;
  count: number;
  /** The bin lies beyond the token limit: everything in it is truncated. */
  over: boolean;
}

/**
 * Token counts binned so the limit falls exactly on a bin edge, which means every bar is
 * either wholly within the limit or wholly beyond it.
 */
export function tokenHistogram(counts: readonly number[], limit: number, target = 12): Bin[] {
  const top = Math.max(...counts, 1);
  const domain = Math.min(Math.max(top, limit), limit * 4);
  const perLimit = Math.max(1, Math.round(limit / (domain / target)));
  const width = limit / perLimit;
  const bins: Bin[] = [];
  for (let from = 0; from < top || bins.length === 0; from += width) {
    const to = from + width;
    const count = counts.filter((c) => c > from && c <= to).length;
    bins.push({ from: Math.round(from), to: Math.round(to), count, over: from >= limit });
  }
  return bins;
}

export interface ElementChunks {
  /** Chunk indexes whose span overlaps the element. */
  chunks: number[];
  /** The element is not inside any single chunk span. */
  split: boolean;
}

/** For each element (by index), the chunks it falls in. */
export function elementChunks(doc: ParsedDocument, chunks: readonly Chunk[]): ElementChunks[] {
  return doc.elements.map((e) => {
    const touching = chunks.filter((c) => c.start < e.end && c.end > e.start);
    const whole = touching.some((c) => c.start <= e.start && c.end >= e.end);
    return { chunks: touching.map((c) => c.index), split: touching.length > 1 && !whole };
  });
}

export type EmbedRelation =
  | { kind: 'same' }
  | { kind: 'enriched'; prefix: string; suffix: string }
  | { kind: 'window'; before: string; after: string }
  | { kind: 'different' };

/** How what is embedded relates to what the LLM sees. */
export function embedRelation(chunk: Pick<Chunk, 'text' | 'embed_text'>): EmbedRelation {
  const { text, embed_text: embed } = chunk;
  if (embed === text) return { kind: 'same' };
  const inEmbed = embed.indexOf(text);
  if (text && inEmbed >= 0) {
    return {
      kind: 'enriched',
      prefix: embed.slice(0, inEmbed),
      suffix: embed.slice(inEmbed + text.length),
    };
  }
  const inText = text.indexOf(embed);
  if (embed && inText >= 0) {
    return {
      kind: 'window',
      before: text.slice(0, inText),
      after: text.slice(inText + embed.length),
    };
  }
  return { kind: 'different' };
}

export function percent(rate: number | null | undefined): string {
  return rate == null ? '–' : `${Math.round(rate * 100)}%`;
}

/** "0, 3–5, 9" for a sorted list of chunk indexes. */
export function rangeLabel(indexes: readonly number[]): string {
  const parts: string[] = [];
  let i = 0;
  while (i < indexes.length) {
    let j = i;
    while (j + 1 < indexes.length && indexes[j + 1] === indexes[j] + 1) j++;
    parts.push(j > i ? `${indexes[i]}–${indexes[j]}` : `${indexes[i]}`);
    i = j + 1;
  }
  return parts.join(', ');
}

/** The chunk index from an id like "chunk-00012". */
export function chunkNumber(id: string): number {
  return Number(id.replace(/^chunk-/, ''));
}
