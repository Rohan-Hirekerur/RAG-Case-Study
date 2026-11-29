import { ChangeDetectionStrategy, Component, computed, input, output } from '@angular/core';

const W = 640;
const H = 220;
const PAD = { left: 44, right: 12, top: 24, bottom: 34 };

/** The trace the semantic chunker returns. */
export interface SemanticTrace {
  kind: 'semantic';
  method: string;
  amount: number;
  threshold: number;
  compared: 'distance' | 'gradient';
  distances: number[];
  gradient: number[];
  sentences: [number, number][];
  breakpoints: number[];
  forced: number[];
  merged: number[];
}

export function isSemanticTrace(trace: unknown): trace is SemanticTrace {
  return !!trace && (trace as { kind?: string }).kind === 'semantic';
}

const METHODS: Record<string, string> = {
  percentile: 'percentile of distances',
  std_dev: 'mean + k standard deviations',
  iqr: 'mean + k × interquartile range',
  gradient: 'percentile of the gradient',
};

/**
 * The semantic chunker's decision, drawn: cosine distance between consecutive sentences, the
 * threshold taken from the curve, and where it cut (solid), where the size cap forced a cut
 * (dashed), and where short pieces were merged back (no line).
 */
@Component({
  selector: 'app-distance-curve',
  template: `
    <figure class="chart">
      <svg
        [attr.viewBox]="'0 0 ' + width + ' ' + height"
        role="img"
        [attr.aria-label]="caption()"
        data-testid="distance-curve"
      >
        @for (tick of yTicks(); track tick.label) {
          <line
            class="grid"
            [attr.x1]="pad.left"
            [attr.x2]="width - pad.right"
            [attr.y1]="tick.y"
            [attr.y2]="tick.y"
          />
          <text class="axis" [attr.x]="pad.left - 6" [attr.y]="tick.y + 4" text-anchor="end">
            {{ tick.label }}
          </text>
        }
        @for (cut of cuts(); track cut.gap) {
          <line
            class="cut"
            [class.cut--forced]="cut.forced"
            [attr.x1]="cut.x"
            [attr.x2]="cut.x"
            [attr.y1]="pad.top"
            [attr.y2]="pad.top + plotH"
          />
        }
        <polyline class="line" [attr.points]="points()" />
        <line
          class="threshold"
          [attr.x1]="pad.left"
          [attr.x2]="width - pad.right"
          [attr.y1]="thresholdY()"
          [attr.y2]="thresholdY()"
        />
        <text
          class="threshold-label"
          [attr.x]="width - pad.right"
          [attr.y]="thresholdY() - 6"
          text-anchor="end"
        >
          threshold {{ trace().threshold.toFixed(3) }}
        </text>
        @for (gap of gaps(); track gap.index) {
          <rect
            class="hit"
            [attr.x]="gap.x - gap.half"
            [attr.y]="pad.top"
            [attr.width]="gap.half * 2"
            [attr.height]="plotH"
            (click)="selectSentence.emit(gap.index + 1)"
            tabindex="-1"
          >
            <title>{{ gap.title }}</title>
          </rect>
        }
        <line
          class="baseline"
          [attr.x1]="pad.left"
          [attr.x2]="width - pad.right"
          [attr.y1]="pad.top + plotH"
          [attr.y2]="pad.top + plotH"
        />
        <text class="axis" [attr.x]="width - pad.right" [attr.y]="height - 6" text-anchor="end">
          sentence boundary (1 → {{ values().length + 1 }})
        </text>
        <text class="axis" [attr.x]="pad.left" [attr.y]="12">
          {{ trace().compared === 'gradient' ? 'gradient of distance' : 'cosine distance' }}
        </text>
      </svg>
      <figcaption class="muted">{{ caption() }}</figcaption>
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
      opacity: 0.6;
    }
    .baseline {
      stroke: var(--mat-sys-outline);
    }
    .axis {
      fill: var(--mat-sys-on-surface-variant);
      font-size: 11px;
      font-variant-numeric: tabular-nums;
    }
    .line {
      fill: none;
      stroke: var(--app-ingestion);
      stroke-width: 2;
      stroke-linejoin: round;
    }
    .threshold {
      stroke: var(--app-error);
      stroke-width: 2;
      stroke-dasharray: 5 4;
    }
    .threshold-label {
      fill: var(--mat-sys-on-surface);
      font-size: 11px;
      font-weight: 600;
    }
    .cut {
      stroke: var(--mat-sys-on-surface-variant);
      stroke-width: 1;
      opacity: 0.7;
    }
    .cut--forced {
      stroke-dasharray: 3 3;
    }
    .hit {
      fill: transparent;
      cursor: pointer;
    }
    .hit:hover {
      fill: color-mix(in srgb, var(--app-ingestion) 12%, transparent);
    }
    figcaption {
      font-size: 12px;
      margin-top: 2px;
    }
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class DistanceCurve {
  readonly trace = input.required<SemanticTrace>();
  /** The parsed text, to show the sentences on either side of each boundary. */
  readonly text = input.required<string>();
  /** Index of the sentence after the clicked boundary. */
  readonly selectSentence = output<number>();

  protected readonly width = W;
  protected readonly height = H;
  protected readonly pad = PAD;
  protected readonly plotH = H - PAD.top - PAD.bottom;
  private readonly plotW = W - PAD.left - PAD.right;

  protected readonly values = computed(() => {
    const t = this.trace();
    return t.compared === 'gradient' && t.gradient.length ? t.gradient : t.distances;
  });
  private readonly range = computed(() => {
    const all = [...this.values(), this.trace().threshold];
    const min = Math.min(0, ...all);
    const max = Math.max(...all, 0.05) * 1.1;
    return { min, max };
  });

  private x(gap: number): number {
    const n = Math.max(this.values().length - 1, 1);
    return PAD.left + (gap / n) * this.plotW;
  }

  private y(value: number): number {
    const { min, max } = this.range();
    return PAD.top + this.plotH - ((value - min) / (max - min)) * this.plotH;
  }

  protected readonly points = computed(() =>
    this.values()
      .map((v, i) => `${this.x(i).toFixed(1)},${this.y(v).toFixed(1)}`)
      .join(' '),
  );
  protected readonly thresholdY = computed(() => this.y(this.trace().threshold));

  protected readonly cuts = computed(() => {
    const t = this.trace();
    const merged = new Set(t.merged);
    const forced = new Set(t.forced);
    const all = new Set([...t.breakpoints, ...t.forced].filter((g) => !merged.has(g)));
    return [...all]
      .sort((a, b) => a - b)
      .map((gap) => ({
        gap,
        x: this.x(gap),
        forced: forced.has(gap) && !t.breakpoints.includes(gap),
      }));
  });

  protected readonly gaps = computed(() => {
    const t = this.trace();
    const text = this.text();
    const half = Math.max(this.plotW / Math.max(this.values().length, 1) / 2, 3);
    const snippet = (i: number) => {
      const [s, e] = t.sentences[i] ?? [0, 0];
      const body = text.slice(s, e).replace(/\s+/g, ' ');
      return body.length > 70 ? body.slice(0, 70) + '…' : body;
    };
    return this.values().map((value, index) => ({
      index,
      x: this.x(index),
      half,
      title:
        `Boundary ${index + 1}: ${value.toFixed(3)}` +
        `\n“${snippet(index)}”\n→ “${snippet(index + 1)}”`,
    }));
  });

  protected readonly yTicks = computed(() => {
    const { min, max } = this.range();
    return [0, 0.25, 0.5, 0.75, 1].map((f) => {
      const value = min + f * (max - min);
      return { label: value.toFixed(2), y: this.y(value) };
    });
  });

  protected readonly caption = computed(() => {
    const t = this.trace();
    const kept = this.cuts().length;
    return (
      `${t.sentences.length} sentences, ${kept} cut${kept === 1 ? '' : 's'}. Threshold: ` +
      `${METHODS[t.method] ?? t.method} (${t.amount}). ${t.forced.length} forced by the size ` +
      `cap (dashed), ${t.merged.length} merged back for being too short.`
    );
  });
}
