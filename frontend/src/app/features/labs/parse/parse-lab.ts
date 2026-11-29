import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { firstValueFrom } from 'rxjs';

import { ApiClient } from '../../../core/api/api-client';
import type { ParseLabResult, ParsedDocument } from '../../../core/api/types';
import { liveRun } from '../../../core/live-run';
import { LabDocument } from './lab-document';
import { ParseConfigForm } from './parse-config';
import { ParseLabStore } from './parse-lab.store';
import { ParseResultView } from './parse-result';

export interface ParseOutput {
  result: ParseLabResult;
  doc: ParsedDocument;
}

/** Load the typed result and the full parsed document of a finished parse run. */
export async function loadParseOutput(api: ApiClient, runId: string): Promise<ParseOutput> {
  const result = await firstValueFrom(api.parseResult(runId));
  const doc = await firstValueFrom(api.parsed(result.key));
  return { result, doc };
}

/** The Load & Parse Playground: one parser and its transforms on one document. */
@Component({
  selector: 'app-parse-lab',
  imports: [
    LabDocument,
    MatButtonModule,
    MatIconModule,
    MatProgressBarModule,
    ParseConfigForm,
    ParseResultView,
  ],
  template: `
    <div class="lab">
      <aside class="lab__controls surface-card" aria-label="Parser settings">
        <app-lab-document [disabled]="run.busy()" />
        <app-parse-config
          [parsers]="store.parsers.value() ?? []"
          [transforms]="store.transforms.value() ?? []"
          [format]="store.format()"
          [disabled]="run.busy()"
          [(config)]="store.config"
        />
        <button
          mat-flat-button
          type="button"
          data-testid="run-parse"
          [disabled]="!store.documentId() || run.busy()"
          (click)="start()"
        >
          <mat-icon>play_arrow</mat-icon> Parse
        </button>
      </aside>

      <section class="lab__output" aria-live="polite" aria-label="Parse result">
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
            <app-parse-result
              [result]="out.result"
              [doc]="out.doc"
              [documentId]="out.result.document_id"
            />
          </div>
        } @else if (!run.busy()) {
          <div class="surface-card empty">
            <mat-icon aria-hidden="true">document_scanner</mat-icon>
            <p>
              Pick a parser and press <strong>Parse</strong>. Start with pypdf on the finance
              report, then switch to pdfplumber or Docling and watch fact survival change.
            </p>
          </div>
        }
      </section>
    </div>
  `,
  styleUrl: './parse-lab.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ParseLab {
  protected readonly store = inject(ParseLabStore);
  private readonly api = inject(ApiClient);
  protected readonly output = signal<ParseOutput | null>(null);
  protected readonly run = liveRun(async (runId) => {
    this.output.set(await loadParseOutput(this.api, runId));
  });

  protected readonly progress = computed(() => {
    const stage = this.run.view().stages.find((s) => s.stage === 'load-parse');
    return {
      current: stage?.current ?? 0,
      total: stage?.total ?? 0,
      message: stage?.message ?? 'Parsing… Docling and vision models can take a minute or more.',
    };
  });

  protected async start(): Promise<void> {
    const documentId = this.store.documentId();
    if (!documentId) return;
    const config = this.store.config();
    await this.run.start({
      kind: 'parse',
      params: { document_id: documentId, parser: config.parser, transforms: config.transforms },
    });
  }
}
