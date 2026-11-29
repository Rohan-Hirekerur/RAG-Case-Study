import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';

import { ApiClient } from '../../../core/api/api-client';
import type { ChunkMetrics } from '../../../core/api/types';
import { liveRun } from '../../../core/live-run';
import { LabDocument } from '../parse/lab-document';
import { shortId } from '../parse/parse-model';
import { ChunkConfigForm } from './chunk-config';
import { ChunkOutput, loadChunkOutput } from './chunk-lab';
import { ChunkLabStore } from './chunk-lab.store';
import { percent } from './chunk-model';
import { ChunkResultView } from './chunk-result';

type Better = 'higher' | 'lower' | 'neither';

interface MetricSpec {
  label: string;
  value: (m: ChunkMetrics) => number | null;
  format: (v: number, m: ChunkMetrics) => string;
  better: Better;
}

const cutTables = (m: ChunkMetrics) =>
  m.split_tables.filter((t) => t.cut_mid_row || t.rows_without_header.length).length;

const METRICS: MetricSpec[] = [
  {
    label: 'Evidence containment',
    value: (m) => m.containment?.rate ?? null,
    format: (v, m) => `${percent(v)} (${m.containment?.found}/${m.containment?.total})`,
    better: 'higher',
  },
  {
    label: 'Multi-quote questions in one chunk',
    value: (m) =>
      m.containment?.multi_evidence?.length
        ? m.containment.multi_evidence.filter((q) => q.together).length
        : null,
    format: (v, m) => `${v} of ${m.containment?.multi_evidence?.length}`,
    better: 'higher',
  },
  {
    label: 'Tables cut',
    value: cutTables,
    format: (v, m) => `${v} of ${m.tables}`,
    better: 'lower',
  },
  {
    label: 'Chunks over the token limit',
    value: (m) => m.tokens.truncated.length,
    format: String,
    better: 'lower',
  },
  {
    label: 'Orphan headings',
    value: (m) => m.orphan_headings.length,
    format: String,
    better: 'lower',
  },
  { label: 'Chunks', value: (m) => m.count, format: String, better: 'neither' },
  {
    label: 'Median / max tokens',
    value: (m) => m.tokens.stats.max,
    format: (_v, m) => `${m.tokens.stats.median} / ${m.tokens.stats.max}`,
    better: 'neither',
  },
];

/** Compare tab: two chunking configurations on one document, metric by metric and side by side. */
@Component({
  selector: 'app-chunk-compare',
  imports: [
    ChunkConfigForm,
    ChunkResultView,
    LabDocument,
    MatButtonModule,
    MatIconModule,
    MatProgressBarModule,
  ],
  template: `
    <div class="surface-card setup">
      <app-lab-document [disabled]="busy()" />
      <div class="configs">
        @for (side of sides; track side.label) {
          <div class="configs__col">
            <h3>
              <span class="tag tag--{{ side.label.toLowerCase() }}">{{ side.label }}</span>
            </h3>
            <app-chunk-config
              [label]="side.label"
              [parsers]="store.docs.parsers.value() ?? []"
              [chunkers]="store.chunkers.value() ?? []"
              [enrichers]="store.enrichers.value() ?? []"
              [tokenizers]="store.tokenizers.value() ?? []"
              [format]="store.docs.format()"
              [disabled]="busy()"
              [config]="side.config()"
              (configChange)="side.config.set($event)"
            />
          </div>
        }
      </div>
      <div class="actions">
        <button
          mat-flat-button
          type="button"
          data-testid="run-chunk-compare"
          [disabled]="!store.docs.documentId() || busy()"
          (click)="compare()"
        >
          <mat-icon>compare</mat-icon> Compare A and B
        </button>
        <button mat-stroked-button type="button" [disabled]="busy()" (click)="swap()">
          <mat-icon>swap_horiz</mat-icon> Swap
        </button>
        <button mat-button type="button" [disabled]="busy()" (click)="copyFromPlayground()">
          Copy the Playground's settings into A
        </button>
      </div>
      @if (busy()) {
        <div class="progress" role="status"><mat-progress-bar mode="indeterminate" /></div>
      }
      @for (message of errors(); track $index) {
        <p class="error" role="alert"><mat-icon aria-hidden="true">error</mat-icon>{{ message }}</p>
      }
    </div>

    @if (both(); as pair) {
      <section class="surface-card" aria-labelledby="chunk-cmp-metrics">
        <h2 id="chunk-cmp-metrics">Metrics</h2>
        <div class="table-scroll">
          <table class="cmp" data-testid="chunk-compare-metrics">
            <thead>
              <tr>
                <th>Metric</th>
                <th><span class="tag tag--a">A</span> {{ describe(pair.a) }}</th>
                <th><span class="tag tag--b">B</span> {{ describe(pair.b) }}</th>
              </tr>
            </thead>
            <tbody>
              @for (row of rows(); track row.label) {
                <tr>
                  <td>{{ row.label }}</td>
                  <td [class.win]="row.winner === 'a'">{{ row.a }}</td>
                  <td [class.win]="row.winner === 'b'">{{ row.b }}</td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      </section>

      @if (quotes().length) {
        <section class="surface-card" aria-labelledby="chunk-cmp-quotes">
          <h2 id="chunk-cmp-quotes">Is each gold quote whole inside one chunk?</h2>
          <div class="table-scroll">
            <table class="cmp cmp--facts" data-testid="chunk-compare-quotes">
              <thead>
                <tr>
                  <th>Evidence</th>
                  <th><span class="tag tag--a">A</span></th>
                  <th><span class="tag tag--b">B</span></th>
                </tr>
              </thead>
              <tbody>
                @for (q of quotes(); track q.evidence) {
                  <tr [class.differs]="q.differs">
                    <td>
                      <q>{{ q.evidence }}</q>
                    </td>
                    <td>{{ q.a }}</td>
                    <td>{{ q.b }}</td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        </section>
      }

      <div class="side-by-side">
        <section class="surface-card" aria-label="Result A">
          <h2><span class="tag tag--a">A</span> {{ describe(pair.a) }}</h2>
          <app-chunk-result
            [result]="pair.a.result"
            [doc]="pair.a.doc"
            [chunks]="pair.a.chunks"
            [compact]="true"
          />
        </section>
        <section class="surface-card" aria-label="Result B">
          <h2><span class="tag tag--b">B</span> {{ describe(pair.b) }}</h2>
          <app-chunk-result
            [result]="pair.b.result"
            [doc]="pair.b.doc"
            [chunks]="pair.b.chunks"
            [compact]="true"
          />
        </section>
      </div>
    }
  `,
  styleUrls: ['../parse/parse-compare.scss', './chunk-compare.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ChunkCompare {
  protected readonly store = inject(ChunkLabStore);
  private readonly api = inject(ApiClient);
  protected readonly outA = signal<ChunkOutput | null>(null);
  protected readonly outB = signal<ChunkOutput | null>(null);
  protected readonly runA = liveRun(async (id) =>
    this.outA.set(await loadChunkOutput(this.api, id)),
  );
  protected readonly runB = liveRun(async (id) =>
    this.outB.set(await loadChunkOutput(this.api, id)),
  );
  protected readonly sides = [
    { label: 'A', config: this.store.configA },
    { label: 'B', config: this.store.configB },
  ];
  protected readonly busy = computed(() => this.runA.busy() || this.runB.busy());
  protected readonly errors = computed(() =>
    [this.runA.error(), this.runB.error()].filter((e): e is string => !!e),
  );

  protected readonly both = computed(() => {
    const a = this.outA();
    const b = this.outB();
    return a && b && a.result.document_id === b.result.document_id ? { a, b } : null;
  });

  protected readonly rows = computed(() => {
    const pair = this.both();
    if (!pair) return [];
    return METRICS.flatMap((spec) => {
      const [ma, mb] = [pair.a.result.metrics, pair.b.result.metrics];
      const [va, vb] = [spec.value(ma), spec.value(mb)];
      if (va == null || vb == null) return [];
      const [a, b] = [spec.format(va, ma), spec.format(vb, mb)];
      const winner =
        a === b || spec.better === 'neither' || va === vb
          ? null
          : (spec.better === 'higher') === va > vb
            ? ('a' as const)
            : ('b' as const);
      return [{ label: spec.label, a, b, winner }];
    });
  });

  protected readonly quotes = computed(() => {
    const pair = this.both();
    const [ca, cb] = [pair?.a.result.metrics.containment, pair?.b.result.metrics.containment];
    if (!ca || !cb) return [];
    const verdict = (i: (typeof ca.items)[number]) =>
      !i.in_parse
        ? 'lost in parsing'
        : i.contained
          ? `whole · chunk ${i.chunk_ids.map((id) => Number(id.slice(6))).join(', ')}`
          : 'split';
    const status = (i?: (typeof ca.items)[number]) =>
      !i ? '' : !i.in_parse ? 'lost' : i.contained ? 'whole' : 'split';
    return ca.items.map((item, n) => ({
      evidence: item.evidence,
      a: verdict(item),
      b: cb.items[n] ? verdict(cb.items[n]) : '–',
      differs: status(item) !== status(cb.items[n]),
    }));
  });

  protected describe(out: ChunkOutput): string {
    const r = out.result;
    const extras = (r.enrichers ?? []).map(shortId);
    return [shortId(r.chunker), ...extras].join(' + ') + ` · ${shortId(r.parser)}`;
  }

  protected async compare(): Promise<void> {
    const a = this.store.runParams(this.store.configA(), 'A');
    const b = this.store.runParams(this.store.configB(), 'B');
    if (!a || !b) return;
    this.outA.set(null);
    this.outB.set(null);
    await Promise.all([
      this.runA.start({ kind: 'chunk', params: a }),
      this.runB.start({ kind: 'chunk', params: b }),
    ]);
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
