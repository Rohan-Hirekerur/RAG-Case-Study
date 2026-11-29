import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { firstValueFrom } from 'rxjs';

import { ApiClient } from '../../../core/api/api-client';
import type { Chunk, ChunkLabResult, ParsedDocument } from '../../../core/api/types';
import { liveRun } from '../../../core/live-run';
import { LabDocument } from '../parse/lab-document';
import { ChunkConfigForm } from './chunk-config';
import { ChunkLabStore } from './chunk-lab.store';
import { ChunkConfig } from './chunk-model';
import { ChunkResultView } from './chunk-result';

export interface ChunkOutput {
  result: ChunkLabResult;
  doc: ParsedDocument;
  chunks: Chunk[];
}

/** Load the typed result, the parsed document and the chunks of a finished chunk run. */
export async function loadChunkOutput(api: ApiClient, runId: string): Promise<ChunkOutput> {
  const result = await firstValueFrom(api.chunkResult(runId));
  const [doc, chunks] = await Promise.all([
    firstValueFrom(api.parsed(result.parsed_key)),
    firstValueFrom(api.chunks(result.key)),
  ]);
  return { result, doc, chunks };
}

/** How many LLM calls a configuration may make, so the user knows before pressing Run. */
export function llmCallEstimate(config: ChunkConfig): number {
  let calls = 0;
  if (config.chunker.id === 'chunker.proposition') {
    calls += Number(config.chunker.params?.['max_passages'] ?? 4);
  }
  for (const e of config.enrichers) {
    if (e.id !== 'enricher.breadcrumb') calls += Number(e.params?.['max_chunks'] ?? 6);
  }
  return calls;
}

/** The Chunking Playground: one chunker and its enrichers on one parsed document. */
@Component({
  selector: 'app-chunk-lab',
  imports: [
    ChunkConfigForm,
    ChunkResultView,
    LabDocument,
    MatButtonModule,
    MatIconModule,
    MatProgressBarModule,
  ],
  template: `
    <div class="lab">
      <aside class="lab__controls surface-card" aria-label="Chunker settings">
        <app-lab-document [disabled]="run.busy()" />
        <app-chunk-config
          [parsers]="store.docs.parsers.value() ?? []"
          [chunkers]="store.chunkers.value() ?? []"
          [enrichers]="store.enrichers.value() ?? []"
          [tokenizers]="store.tokenizers.value() ?? []"
          [format]="store.docs.format()"
          [disabled]="run.busy()"
          [(config)]="store.config"
        />
        @if (llmCalls(); as calls) {
          <p class="llm-note" role="note">
            <mat-icon aria-hidden="true">smart_toy</mat-icon>
            Up to {{ calls }} LLM call{{ calls === 1 ? '' : 's' }}: about 30–60 s each on local
            gemma4, much faster with a cloud key. Repeat runs come from the cache.
          </p>
        }
        <button
          mat-flat-button
          type="button"
          data-testid="run-chunk"
          [disabled]="!store.docs.documentId() || run.busy()"
          (click)="start()"
        >
          <mat-icon>play_arrow</mat-icon> Chunk
        </button>
      </aside>

      <section class="lab__output" aria-live="polite" aria-label="Chunk result">
        @if (run.busy()) {
          <div class="surface-card progress" role="status">
            <mat-progress-bar
              [mode]="progress().total ? 'determinate' : 'indeterminate'"
              [value]="progress().total ? (100 * progress().current) / progress().total : 0"
            />
            <p class="muted">{{ progress().message }}</p>
          </div>
        }
        @if (run.error(); as message) {
          <p class="error" role="alert">
            <mat-icon aria-hidden="true">error</mat-icon>{{ message }}
          </p>
        }
        @if (output(); as out) {
          <div class="surface-card">
            <app-chunk-result [result]="out.result" [doc]="out.doc" [chunks]="out.chunks" />
          </div>
        } @else if (!run.busy()) {
          <div class="surface-card empty">
            <mat-icon aria-hidden="true">segment</mat-icon>
            <p>
              Pick a chunker and press <strong>Chunk</strong>. Try fixed-size windows on the finance
              report and look at the table on page 3, then switch to structure-aware and watch the
              flags clear and evidence containment rise.
            </p>
          </div>
        }
      </section>
    </div>
  `,
  styleUrls: ['../parse/parse-lab.scss', './chunk-lab.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ChunkLab {
  protected readonly store = inject(ChunkLabStore);
  private readonly api = inject(ApiClient);
  protected readonly output = signal<ChunkOutput | null>(null);
  protected readonly run = liveRun(async (runId) => {
    this.output.set(await loadChunkOutput(this.api, runId));
  });
  protected readonly llmCalls = computed(() => llmCallEstimate(this.store.config()));

  protected readonly progress = computed(() => {
    const stages = this.run.view().stages;
    const active = stages.find((s) => s.status === 'running') ?? stages.at(-1);
    return {
      current: active?.current ?? 0,
      total: active?.total ?? 0,
      message:
        active?.message ??
        (active?.stage === 'load-parse' ? 'Parsing (cached after the first run)…' : 'Chunking…'),
    };
  });

  protected async start(): Promise<void> {
    const params = this.store.runParams(this.store.config());
    if (params) await this.run.start({ kind: 'chunk', params });
  }
}
