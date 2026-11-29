import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';

import type { Chunk } from '../../../core/api/types';
import { embedRelation } from './chunk-model';

interface EnrichmentRecord {
  prefix?: string;
  questions?: string[];
  skipped?: string;
  provider?: string;
  model?: string;
  cached?: boolean;
}

const ENRICHER_NAMES: Record<string, string> = {
  'enricher.breadcrumb': 'Breadcrumb',
  'enricher.contextual': 'Contextual summary',
  'enricher.questions': 'Hypothetical questions',
};

/**
 * One chunk in detail: what the LLM sees (`text`) beside what is embedded (`embed_text`), with
 * added context, the small-to-big window and any silently truncated tail marked.
 */
@Component({
  selector: 'app-chunk-inspector',
  imports: [MatIconModule],
  template: `
    @let c = chunk();
    <header class="head">
      <strong>Chunk {{ c.index }}</strong>
      <span class="muted">
        page {{ c.pages?.join(', ') }}
        @if (c.section_path?.length) {
          · {{ c.section_path?.join(' › ') }}
        }
        · {{ c.text.length }} characters · {{ embedTokens() }} tokens embedded
        @if (limit()) {
          of {{ limit() }}
        }
      </span>
    </header>

    @switch (relation().kind) {
      @case ('same') {
        <h4>Embedded and given to the LLM <span class="muted">(identical)</span></h4>
        <!-- prettier-ignore -->
        <pre class="text" data-testid="inspector-embed">{{ kept() }}<span class="lost" [title]="lostTitle()">{{ lost() }}</span></pre>
      }
      @default {
        <div class="split">
          <section>
            <h4>Given to the LLM <span class="muted">(text)</span></h4>
            @if (relation(); as r) {
              @if (r.kind === 'window') {
                <!-- prettier-ignore -->
                <pre class="text"><span class="ctx">{{ r.before }}</span><mark class="core">{{ c.embed_text }}</mark><span class="ctx">{{ r.after }}</span></pre>
                <p class="note muted">
                  Small-to-big: the highlighted part is embedded; the rest is context the LLM
                  receives.
                </p>
              } @else {
                <!-- prettier-ignore -->
                <pre class="text">{{ c.text }}</pre>
              }
            }
          </section>
          <section>
            <h4>
              Embedded <span class="muted">(embed_text · {{ embedTokens() }} tokens)</span>
            </h4>
            @if (relation(); as r) {
              @if (r.kind === 'enriched' && !lost()) {
                <!-- prettier-ignore -->
                <pre class="text" data-testid="inspector-embed"><mark class="added">{{ r.prefix }}</mark>{{ c.text }}<mark class="added">{{ r.suffix }}</mark></pre>
                <p class="note muted">
                  Highlighted: added by enrichers, embedded but not shown to the LLM.
                </p>
              } @else {
                <!-- prettier-ignore -->
                <pre class="text" data-testid="inspector-embed">{{ kept() }}<span class="lost" [title]="lostTitle()">{{ lost() }}</span></pre>
              }
            }
          </section>
        </div>
      }
    }
    @if (lost()) {
      <p class="alert-line" role="note">
        <mat-icon aria-hidden="true">content_cut</mat-icon>
        The struck-through tail ({{ lost().length }} characters) is past the model's token limit and
        is silently never embedded, so it can't be found by search.
      </p>
    }

    @if (enrichments().length) {
      <h4>Enrichment</h4>
      <ul class="enrich">
        @for (e of enrichments(); track e.id) {
          <li>
            <strong>{{ e.name }}</strong>
            @if (e.record.skipped) {
              <span class="muted"> skipped: {{ e.record.skipped }}</span>
            } @else {
              @if (e.record.model) {
                <span class="muted">
                  · {{ e.record.provider }} {{ e.record.model
                  }}{{ e.record.cached ? ' · cached' : '' }}
                </span>
              }
              @if (e.record.prefix) {
                <div class="added-text">{{ e.record.prefix }}</div>
              }
              @for (q of e.record.questions ?? []; track $index) {
                <div class="added-text">• {{ q }}</div>
              }
            }
          </li>
        }
      </ul>
    }
    @if (extraMeta().length) {
      <details>
        <summary class="muted">Chunk metadata</summary>
        <dl class="meta">
          @for (m of extraMeta(); track m.key) {
            <dt>{{ m.key }}</dt>
            <dd>{{ m.value }}</dd>
          }
        </dl>
      </details>
    }
  `,
  styles: `
    :host {
      display: flex;
      flex-direction: column;
      gap: 6px;
      min-width: 0;
    }
    .head {
      display: flex;
      flex-wrap: wrap;
      gap: 4px 10px;
      align-items: baseline;
      font-size: 14px;
    }
    h4 {
      margin: 6px 0 4px;
      font-size: 13px;
    }
    .split {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
      gap: 12px;
    }
    .text {
      margin: 0;
      padding: 8px 10px;
      max-height: 320px;
      overflow: auto;
      white-space: pre-wrap;
      overflow-wrap: anywhere;
      font-family: var(--app-mono);
      font-size: 12px;
      line-height: 1.5;
      border-radius: 8px;
      background: var(--mat-sys-surface-container);
    }
    mark {
      color: inherit;
      border-radius: 3px;
    }
    .added {
      background: color-mix(in srgb, var(--app-query) 22%, transparent);
    }
    .core {
      background: color-mix(in srgb, var(--app-ingestion) 24%, transparent);
    }
    .ctx {
      color: var(--mat-sys-on-surface-variant);
    }
    .lost {
      text-decoration: line-through;
      color: var(--app-error);
      opacity: 0.8;
    }
    .note {
      margin: 2px 0 0;
      font-size: 12px;
    }
    .alert-line {
      display: flex;
      gap: 6px;
      align-items: center;
      margin: 0;
      font-size: 13px;
      color: var(--app-error);
    }
    .enrich {
      margin: 0;
      padding-left: 18px;
      font-size: 13px;
    }
    .added-text {
      margin: 2px 0;
      padding-left: 8px;
      border-left: 3px solid var(--app-query);
    }
    .meta {
      display: grid;
      grid-template-columns: max-content 1fr;
      gap: 2px 12px;
      font-size: 12px;
      margin: 4px 0 0;
    }
    dt {
      color: var(--mat-sys-on-surface-variant);
    }
    dd {
      margin: 0;
      font-family: var(--app-mono);
      overflow-wrap: anywhere;
    }
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ChunkInspector {
  readonly chunk = input.required<Chunk>();
  readonly embedTokens = input(0);
  readonly limit = input(0);
  /** Characters of embed_text past the model's limit (0 if it fits). */
  readonly lostChars = input(0);

  protected readonly relation = computed(() => embedRelation(this.chunk()));
  private readonly cut = computed(() => this.chunk().embed_text.length - this.lostChars());
  protected readonly kept = computed(() => this.chunk().embed_text.slice(0, this.cut()));
  protected readonly lost = computed(() => this.chunk().embed_text.slice(this.cut()));
  protected readonly lostTitle = computed(() =>
    this.lost() ? 'Past the token limit: never embedded' : '',
  );

  protected readonly enrichments = computed(() => {
    const records = (this.chunk().meta?.['enrichment'] ?? {}) as Record<string, EnrichmentRecord>;
    return Object.entries(records).map(([id, record]) => ({
      id,
      name: ENRICHER_NAMES[id] ?? id,
      record,
    }));
  });

  protected readonly extraMeta = computed(() =>
    Object.entries(this.chunk().meta ?? {})
      .filter(([key]) => key !== 'enrichment')
      .map(([key, value]) => ({
        key,
        value: typeof value === 'string' ? value : JSON.stringify(value),
      })),
  );
}
