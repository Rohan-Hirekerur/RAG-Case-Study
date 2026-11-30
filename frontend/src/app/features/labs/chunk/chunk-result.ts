import { ChangeDetectionStrategy, Component, computed, input, model } from '@angular/core';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatIconModule } from '@angular/material/icon';
import { MatTooltipModule } from '@angular/material/tooltip';

import type { Chunk, ChunkLabResult, ParsedDocument } from '../../../core/api/types';
import { spansAt } from '../parse/page-geometry';
import { ElementPaint, PageView, WordPaint } from '../parse/page-view';
import { ChunkInspector } from './chunk-inspector';
import {
  CHUNK_TINTS,
  chunkNumber,
  elementChunks,
  overlaySegments,
  percent,
  rangeLabel,
} from './chunk-model';
import { DistanceCurve, isSemanticTrace } from './distance-curve';
import { TokenHistogram } from './token-histogram';

/** Chunk tints for page boxes (SVG needs real colours) and the split-element colour. */
const TINT_COLORS = ['#1e88e5', '#00897b', '#8e24aa', '#ef6c00'];
const SPLIT_COLOR = '#d32f2f';
const OVERLAP_COLOR = '#37474f';

export interface Span {
  start: number;
  end: number;
}

export type ChunkView = View;

type View = 'text' | 'page' | 'sizes' | 'chunks' | 'evidence' | 'curve' | 'calls';

interface LlmCall {
  passage: number;
  provider: string;
  model: string;
  cached: boolean;
  latency_ms: number;
}

/** Everything one chunk run produced: metrics, flags, overlays, charts and the chunk inspector. */
@Component({
  selector: 'app-chunk-result',
  imports: [
    ChunkInspector,
    DistanceCurve,
    MatButtonToggleModule,
    MatIconModule,
    MatTooltipModule,
    PageView,
    TokenHistogram,
  ],
  templateUrl: './chunk-result.html',
  styleUrl: './chunk-result.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '[class.as-rows]': 'compact()' },
})
export class ChunkResultView {
  readonly result = input.required<ChunkLabResult>();
  readonly doc = input.required<ParsedDocument>();
  readonly chunks = input.required<Chunk[]>();
  /** Side-by-side use in Compare: less chrome, and rows join the parent's grid. */
  readonly compact = input(false);

  protected readonly percent = percent;
  protected readonly rangeLabel = rangeLabel;
  protected readonly tints = CHUNK_TINTS;

  protected readonly metrics = computed(() => this.result().metrics);
  /** The chosen view; a model so the Compare tab can switch A and B together. */
  readonly view = model<View>('text');
  /** The page in the Page view; shared between A and B in Compare. */
  readonly page = model(1);
  /**
   * The selected text span. Selection is by span, not chunk number, so the Compare tab can
   * highlight the chunk in B that covers the text selected in A (when both chunk the same
   * parsed text), and a new run keeps pointing at the same passage.
   */
  readonly focus = model<Span | null>(null);

  /** The chunk whose span matches the focus exactly, else the first one covering its middle. */
  protected readonly selected = computed<number | null>(() => {
    const focus = this.focus();
    if (!focus) return null;
    const chunks = this.chunks();
    const exact = chunks.find((c) => c.start === focus.start && c.end === focus.end);
    if (exact) return exact.index;
    const middle = (focus.start + focus.end) / 2;
    return chunks.find((c) => c.start <= middle && c.end > middle)?.index ?? null;
  });

  protected readonly semantic = computed(() => {
    const trace = this.result().trace;
    return isSemanticTrace(trace) ? trace : null;
  });
  protected readonly calls = computed<LlmCall[]>(() => {
    const trace = this.result().trace as { kind?: string; calls?: LlmCall[] } | null;
    return trace?.kind === 'llm' ? (trace.calls ?? []) : [];
  });

  protected readonly flagged = computed(() => {
    const ids = new Set((this.metrics().flags ?? []).flatMap((f) => f.chunk_ids ?? []));
    return new Set([...ids].map(chunkNumber));
  });
  protected readonly truncatedChars = computed(() => {
    const map = new Map<number, number>();
    for (const t of this.metrics().tokens.truncated) map.set(t.index, t.lost_chars);
    return map;
  });
  protected readonly tablesCut = computed(
    () =>
      this.metrics().split_tables.filter((t) => t.cut_mid_row || t.rows_without_header.length)
        .length,
  );

  protected readonly segments = computed(() => {
    const starts = new Map(this.chunks().map((c) => [c.start, c.index]));
    return overlaySegments(this.doc().canonical_text, this.chunks()).map((s) => ({
      ...s,
      starts: starts.get(s.start) ?? null,
    }));
  });

  protected readonly selectedChunk = computed(() => {
    const index = this.selected();
    return index == null ? null : (this.chunks()[index] ?? null);
  });

  protected readonly pages = computed(() => this.doc().pages.map((p) => p.number));
  private readonly elementMap = computed(() => elementChunks(this.doc(), this.chunks()));
  protected readonly paint = computed<ElementPaint>(() => {
    const map = this.elementMap();
    return (_element, index) => {
      const info = map[index];
      if (!info?.chunks.length) return null;
      if (info.split) {
        return { color: SPLIT_COLOR, label: `Split across chunks ${rangeLabel(info.chunks)}` };
      }
      return {
        color: TINT_COLORS[info.chunks[0] % TINT_COLORS.length],
        label: `Chunk ${info.chunks[0]}`,
      };
    };
  });

  /** Word-level page colouring: each word takes the tint of the chunk(s) covering it. */
  protected readonly wordPaint = computed<WordPaint>(() => {
    const chunks = this.chunks();
    return (offset) => {
      const hits = spansAt(chunks, offset).map((i) => chunks[i].index);
      if (!hits.length) return null;
      if (hits.length > 1) {
        return { color: OVERLAP_COLOR, label: `In chunks ${rangeLabel(hits)} (overlap)` };
      }
      return { color: TINT_COLORS[hits[0] % TINT_COLORS.length], label: `Chunk ${hits[0]}` };
    };
  });

  protected selectOffset(offset: number): void {
    const chunk = this.chunks().find((c) => c.start <= offset && offset < c.end);
    this.select(chunk?.index);
  }

  protected tint(segmentChunks: number[]): number {
    return segmentChunks.length ? segmentChunks[0] % CHUNK_TINTS : -1;
  }

  protected select(index: number | null | undefined): void {
    if (index == null) return;
    const chunk = this.chunks()[index];
    if (!chunk) return;
    this.focus.set({ start: chunk.start, end: chunk.end });
    if (chunk.pages?.length) this.page.set(chunk.pages[0]);
  }

  protected selectFlag(chunkIds: string[] | undefined): void {
    if (chunkIds?.length) this.select(chunkNumber(chunkIds[0]));
  }

  protected selectSentence(sentence: number): void {
    const trace = this.semantic();
    if (!trace) return;
    const [start] = trace.sentences[sentence] ?? [0];
    const chunk = this.chunks().find((c) => c.start <= start && c.end > start);
    this.select(chunk?.index);
  }

  protected chunkTokens(index: number): number {
    return this.metrics().tokens.counts[index] ?? 0;
  }

  protected preview(text: string): string {
    const flat = text.replace(/\s+/g, ' ').trim();
    return flat.length > 90 ? flat.slice(0, 90) + '…' : flat;
  }

  protected chunkIndexes(ids: string[]): string {
    return ids.length ? rangeLabel(ids.map(chunkNumber)) : '–';
  }

  protected flagIcon(severity: string): string {
    return severity === 'error' ? 'error' : severity === 'warning' ? 'warning' : 'info';
  }

  protected seconds(value: number): string {
    return value < 1 ? `${Math.round(value * 1000)} ms` : `${value.toFixed(1)} s`;
  }
}
