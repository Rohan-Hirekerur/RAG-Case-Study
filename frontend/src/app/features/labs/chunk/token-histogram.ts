import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import { tokenHistogram } from './chunk-model';

const W = 640;
const H = 210;
const PAD = { left: 40, right: 12, top: 26, bottom: 34 };

/**
 * Chunk sizes in the embedding model's tokens, binned, against the model's limit. Bars past
 * the limit hold chunks the embedder silently truncates.
 */
@Component({
  selector: 'app-token-histogram',
  template: `
    <figure class="chart">
      <svg
        [attr.viewBox]="'0 0 ' + width + ' ' + height"
        role="img"
        [attr.aria-label]="summary()"
        data-testid="token-histogram"
      >
        @for (tick of yTicks(); track tick.value) {
          <line
            class="grid"
            [attr.x1]="pad.left"
            [attr.x2]="width - pad.right"
            [attr.y1]="tick.y"
            [attr.y2]="tick.y"
          />
          <text class="axis" [attr.x]="pad.left - 6" [attr.y]="tick.y + 4" text-anchor="end">
            {{ tick.value }}
          </text>
        }
        @for (bar of bars(); track bar.from) {
          <g class="bar" [class.bar--over]="bar.over">
            <rect
              class="hit"
              [attr.x]="bar.x"
              [attr.y]="pad.top"
              [attr.width]="bar.width + 2"
              [attr.height]="plotH"
            >
              <title>
                {{ bar.from }}–{{ bar.to }} tokens: {{ bar.count }} chunk{{
                  bar.count === 1 ? '' : 's'
                }}{{ bar.over ? ' (truncated)' : '' }}
              </title>
            </rect>
            @if (bar.count > 0) {
              <path [attr.d]="bar.path" />
            }
          </g>
        }
        <line
          class="baseline"
          [attr.x1]="pad.left"
          [attr.x2]="width - pad.right"
          [attr.y1]="pad.top + plotH"
          [attr.y2]="pad.top + plotH"
        />
        @if (limitX(); as x) {
          <line
            class="limit"
            [attr.x1]="x"
            [attr.x2]="x"
            [attr.y1]="pad.top - 8"
            [attr.y2]="pad.top + plotH"
          />
          <text class="limit-label" [attr.x]="x - 4" [attr.y]="pad.top - 12" text-anchor="end">
            {{ limit() }}-token limit
          </text>
        }
        @for (tick of xTicks(); track tick.value) {
          <text
            class="axis"
            [attr.x]="tick.x"
            [attr.y]="height - pad.bottom + 16"
            text-anchor="middle"
          >
            {{ tick.value }}
          </text>
        }
        <text class="axis" [attr.x]="width - pad.right" [attr.y]="height - 4" text-anchor="end">
          tokens per chunk (embedded text)
        </text>
      </svg>
      <figcaption class="muted">
        {{ summary() }}
      </figcaption>
    </figure>
  `,
  styles: `
    .chart {
      margin: 0;
    }
    svg {
      width: 100%;
      height: auto;
      display: block;
    }
    .grid {
      stroke: var(--mat-sys-outline-variant);
      stroke-width: 1;
      opacity: 0.6;
    }
    .baseline {
      stroke: var(--mat-sys-outline);
      stroke-width: 1;
    }
    .axis {
      fill: var(--mat-sys-on-surface-variant);
      font-size: 11px;
      font-variant-numeric: tabular-nums;
    }
    .bar path {
      fill: var(--app-ingestion);
    }
    .bar--over path {
      fill: var(--app-error);
    }
    .hit {
      fill: transparent;
    }
    .bar:hover path {
      opacity: 0.8;
    }
    .limit {
      stroke: var(--app-error);
      stroke-width: 2;
      stroke-dasharray: 5 4;
    }
    .limit-label {
      fill: var(--mat-sys-on-surface);
      font-size: 11px;
      font-weight: 600;
    }
    figcaption {
      font-size: 12px;
      margin-top: 2px;
    }
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class TokenHistogram {
  readonly counts = input.required<number[]>();
  readonly limit = input.required<number>();
  readonly model = input('');

  protected readonly width = W;
  protected readonly height = H;
  protected readonly pad = PAD;
  protected readonly plotH = H - PAD.top - PAD.bottom;
  private readonly plotW = W - PAD.left - PAD.right;

  private readonly bins = computed(() => tokenHistogram(this.counts(), this.limit()));
  private readonly xMax = computed(() => Math.max(this.bins().at(-1)?.to ?? 1, 1));
  private readonly yMax = computed(() => Math.max(...this.bins().map((b) => b.count), 1));

  private x(value: number): number {
    return PAD.left + (value / this.xMax()) * this.plotW;
  }

  protected readonly bars = computed(() => {
    const yMax = this.yMax();
    return this.bins().map((bin) => {
      const x = this.x(bin.from) + 1; // 2px surface gap between neighbours
      const width = Math.max(this.x(bin.to) - this.x(bin.from) - 2, 1);
      const h = (bin.count / yMax) * this.plotH;
      const base = PAD.top + this.plotH;
      const r = Math.min(4, width / 2, h); // rounded data end, square at the baseline
      const path =
        `M${x},${base} V${base - h + r} Q${x},${base - h} ${x + r},${base - h} ` +
        `H${x + width - r} Q${x + width},${base - h} ${x + width},${base - h + r} V${base} Z`;
      return { ...bin, x, width, path };
    });
  });

  protected readonly limitX = computed(() =>
    this.limit() <= this.xMax() ? this.x(this.limit()) : null,
  );

  protected readonly yTicks = computed(() => {
    const yMax = this.yMax();
    const step = Math.max(1, Math.ceil(yMax / 4));
    const ticks = [];
    for (let v = 0; v <= yMax; v += step) {
      ticks.push({ value: v, y: PAD.top + this.plotH - (v / yMax) * this.plotH });
    }
    return ticks;
  });

  protected readonly xTicks = computed(() => {
    const bins = this.bins();
    const every = Math.max(1, Math.ceil(bins.length / 6));
    return [0, ...bins.map((b) => b.to)]
      .filter((_, i) => i % every === 0)
      .map((value) => ({ value, x: this.x(value) }));
  });

  protected readonly summary = computed(() => {
    const counts = this.counts();
    const over = counts.filter((c) => c > this.limit()).length;
    const max = Math.max(...counts, 0);
    const name = this.model() || 'the embedding model';
    return over
      ? `${over} of ${counts.length} chunks exceed ${name}'s ${this.limit()}-token limit (largest ${max}).`
      : `All ${counts.length} chunks fit within ${name}'s ${this.limit()}-token limit (largest ${max}).`;
  });
}
