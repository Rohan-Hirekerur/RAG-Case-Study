import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';

import { ApiClient } from '../../../core/api/api-client';
import type { ParseMetrics } from '../../../core/api/types';
import { liveRun } from '../../../core/live-run';
import { LabDocument } from './lab-document';
import { ParseConfigForm } from './parse-config';
import { ParseOutput, loadParseOutput } from './parse-lab';
import { ParseLabStore } from './parse-lab.store';
import type { ParseConfig } from './parse-model';
import { lineDiff, percent, seconds, shortId, toMarkdown, withContext } from './parse-model';
import { CompareSettings } from '../compare/compare-settings';
import { slotSummary } from '../compare/compare-summary';
import type { BoxMode } from './page-view';
import { ParseResultView, ParseView } from './parse-result';

/** Which direction is better; 'neither' for descriptive counts. */
type Better = 'higher' | 'lower' | 'neither';

interface MetricRow {
  label: string;
  a: string;
  b: string;
  winner: 'a' | 'b' | null;
}

interface MetricSpec {
  label: string;
  value: (m: ParseMetrics, out: ParseOutput) => number | null;
  format: (v: number, m: ParseMetrics) => string;
  better: Better;
}

const METRICS: MetricSpec[] = [
  {
    label: 'Fact survival',
    value: (m) => m.fact_survival?.rate ?? null,
    format: (v, m) => `${percent(v)} (${m.fact_survival?.found}/${m.fact_survival?.total})`,
    better: 'higher',
  },
  {
    label: 'Seconds per page',
    value: (m) => m.seconds_per_page,
    format: (v) => seconds(v),
    better: 'lower',
  },
  {
    label: 'Tables with a grid',
    value: (m) => m.tables_with_grid,
    format: (v, m) => `${v} of ${m.tables}`,
    better: 'higher',
  },
  {
    label: 'Hidden text passed on',
    value: (m) => (m.hidden_text ?? []).filter((h) => h.in_output).length,
    format: (v) => String(v),
    better: 'lower',
  },
  {
    label: 'Empty pages',
    value: (m) => m.empty_pages?.length ?? 0,
    format: (v) => String(v),
    better: 'lower',
  },
  { label: 'Elements', value: (_m, o) => o.doc.elements.length, format: String, better: 'neither' },
  { label: 'Tokens (approx.)', value: (m) => m.tokens, format: String, better: 'neither' },
];

/** Compare tab: two parser configurations on one document, metric by metric and line by line. */
@Component({
  selector: 'app-parse-compare',
  imports: [
    CompareSettings,
    LabDocument,
    MatButtonModule,
    MatButtonToggleModule,
    MatIconModule,
    MatProgressBarModule,
    ParseConfigForm,
    ParseResultView,
  ],
  templateUrl: './parse-compare.html',
  styleUrl: './parse-compare.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ParseCompare {
  protected readonly store = inject(ParseLabStore);
  private readonly api = inject(ApiClient);

  protected readonly outA = signal<ParseOutput | null>(null);
  protected readonly outB = signal<ParseOutput | null>(null);
  protected readonly runA = liveRun(async (id) =>
    this.outA.set(await loadParseOutput(this.api, id)),
  );
  protected readonly runB = liveRun(async (id) =>
    this.outB.set(await loadParseOutput(this.api, id)),
  );
  protected readonly busy = computed(() => this.runA.busy() || this.runB.busy());
  protected readonly errors = computed(() =>
    [this.runA.error(), this.runB.error()].filter((e): e is string => !!e),
  );
  protected readonly diffMode = signal<'raw' | 'markdown'>('raw');
  /** Settings collapse when a comparison starts, so both results fit on screen. */
  protected readonly settingsOpen = signal(true);
  /** One view and one page for both sides. */
  protected readonly view = signal<ParseView>('page');
  protected readonly page = signal(1);
  protected readonly boxMode = signal<BoxMode>('words');
  protected readonly showOrder = signal(false);
  protected readonly shortId = shortId;

  protected readonly both = computed(() => {
    const a = this.outA();
    const b = this.outB();
    return a && b && a.result.document_id === b.result.document_id ? { a, b } : null;
  });

  protected readonly rows = computed<MetricRow[]>(() => {
    const pair = this.both();
    if (!pair) return [];
    return METRICS.flatMap((spec) => {
      const va = spec.value(pair.a.result.metrics, pair.a);
      const vb = spec.value(pair.b.result.metrics, pair.b);
      if (va == null || vb == null) return [];
      const a = spec.format(va, pair.a.result.metrics);
      const b = spec.format(vb, pair.b.result.metrics);
      // No winner when the values look the same once formatted (1.06 s vs 1.07 s → "1.1 s").
      const winner =
        a === b || spec.better === 'neither'
          ? null
          : (spec.better === 'higher') === va > vb
            ? ('a' as const)
            : ('b' as const);
      return [{ label: spec.label, a, b, winner }];
    });
  });

  protected readonly facts = computed(() => {
    const pair = this.both();
    const itemsA = pair?.a.result.metrics.fact_survival?.items ?? [];
    const itemsB = pair?.b.result.metrics.fact_survival?.items ?? [];
    return itemsA.map((item, i) => ({
      evidence: item.evidence,
      type: item.item_type,
      a: item.found,
      b: itemsB[i]?.found ?? false,
    }));
  });

  protected readonly diff = computed(() => {
    const pair = this.both();
    if (!pair) return null;
    const text = (out: ParseOutput) =>
      this.diffMode() === 'raw' ? out.doc.canonical_text : toMarkdown(out.doc);
    const result = lineDiff(text(pair.a), text(pair.b));
    return { ...result, shown: withContext(result.lines, 2) };
  });

  protected progress(which: 'a' | 'b'): string {
    const run = which === 'a' ? this.runA : this.runB;
    const stage = run.view().stages.find((s) => s.stage === 'load-parse');
    if (run.view().status === 'completed') return 'Done';
    return stage?.message ?? (run.busy() ? 'Parsing…' : '');
  }

  protected summary(config: ParseConfig): string {
    const parsers = this.store.parsers.value() ?? [];
    const transforms = this.store.transforms.value() ?? [];
    return [
      slotSummary(config.parser, parsers),
      ...config.transforms.map((t) => slotSummary(t, transforms)),
    ].join(' + ');
  }

  protected async compare(): Promise<void> {
    const documentId = this.store.documentId();
    if (!documentId) return;
    this.settingsOpen.set(false);
    this.outA.set(null);
    this.outB.set(null);
    const params = (label: string, config = this.store.configA()) => ({
      kind: 'parse' as const,
      params: {
        document_id: documentId,
        parser: config.parser,
        transforms: config.transforms,
        label,
      },
    });
    await Promise.all([
      this.runA.start(params('A', this.store.configA())),
      this.runB.start(params('B', this.store.configB())),
    ]);
  }

  protected transformsLabel(out: ParseOutput): string {
    const ids = out.result.transforms ?? [];
    return ids.length ? ids.map(shortId).join(', ') : 'none';
  }

  protected swap(): void {
    const a = this.store.configA();
    this.store.configA.set(this.store.configB());
    this.store.configB.set(a);
  }

  protected copyFromPlayground(): void {
    this.store.configA.set(this.store.config());
  }
}
