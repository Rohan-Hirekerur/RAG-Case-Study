import {
  ChangeDetectionStrategy,
  Component,
  computed,
  effect,
  inject,
  input,
  signal,
  untracked,
} from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatSelectModule } from '@angular/material/select';
import { firstValueFrom } from 'rxjs';

import { ApiClient, errorMessage } from '../../../core/api/api-client';
import type { DocumentInfo, SampleInfo } from '../../../core/api/types';
import { ParseLabStore, documentFormat } from './parse-lab.store';

const ACCEPT = '.pdf,.docx,.pptx,.xlsx,.html,.htm';

/** Pick the lab's document: an imported one, a bundled sample, or an upload. */
@Component({
  selector: 'app-lab-document',
  imports: [MatButtonModule, MatFormFieldModule, MatIconModule, MatSelectModule],
  template: `
    <div class="lab-doc">
      <mat-form-field appearance="outline" subscriptSizing="dynamic" class="lab-doc__select">
        <mat-label>Document</mat-label>
        <mat-select
          data-testid="lab-document"
          [value]="store.documentId()"
          (valueChange)="store.documentId.set($event)"
          [disabled]="disabled()"
        >
          @for (doc of store.documents.value() ?? []; track doc.id) {
            <mat-option [value]="doc.id">
              {{ doc.filename }} · {{ formatOf(doc).toUpperCase() }} · {{ doc.page_count }}
              {{ doc.page_count === 1 ? 'page' : 'pages' }}
            </mat-option>
          }
        </mat-select>
      </mat-form-field>
      <div class="lab-doc__actions">
        @for (sample of missingSamples(); track sample.id) {
          <button
            mat-stroked-button
            type="button"
            [disabled]="busy() || disabled() || !sample.available"
            (click)="addSample(sample)"
          >
            <mat-icon>add</mat-icon>{{ sample.domain }} sample
          </button>
        }
        <input #file type="file" [accept]="accept" hidden (change)="upload($event)" />
        <button
          mat-stroked-button
          type="button"
          [disabled]="busy() || disabled()"
          (click)="file.click()"
        >
          <mat-icon>upload_file</mat-icon>Upload
        </button>
      </div>
    </div>
    @if (error(); as message) {
      <p class="lab-doc__error" role="alert">{{ message }}</p>
    }
  `,
  styles: `
    .lab-doc {
      display: flex;
      flex-wrap: wrap;
      gap: 8px 12px;
      align-items: center;
    }
    .lab-doc__select {
      flex: 1 1 320px;
      min-width: 0;
    }
    .lab-doc__actions {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
    }
    .lab-doc__error {
      color: var(--app-error);
      margin: 8px 0 0;
    }
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class LabDocument {
  protected readonly store = inject(ParseLabStore);
  private readonly api = inject(ApiClient);
  readonly disabled = input(false);
  protected readonly busy = signal(false);
  protected readonly error = signal<string | null>(null);
  protected readonly accept = ACCEPT;
  protected readonly formatOf = documentFormat;

  protected readonly missingSamples = computed(() =>
    (this.store.samples.value() ?? []).filter((s) => !s.document_id),
  );

  constructor() {
    // Default to the finance sample, or else the first document.
    effect(() => {
      const docs = this.store.documents.value();
      if (docs?.length && !untracked(this.store.documentId)) {
        const finance = docs.find((d) => d.sample_id === 'finance');
        this.store.documentId.set((finance ?? docs[0]).id);
      }
    });
  }

  protected async addSample(sample: SampleInfo): Promise<void> {
    await this.work(async () => {
      const doc = await firstValueFrom(this.api.importSample(sample.id));
      this.store.samples.reload();
      await this.select(doc);
    });
  }

  protected async upload(event: Event): Promise<void> {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = '';
    if (file) {
      await this.work(async () => this.select(await firstValueFrom(this.api.uploadDocument(file))));
    }
  }

  private async select(doc: DocumentInfo): Promise<void> {
    this.store.documents.reload();
    for (let i = 0; i < 50 && !this.store.documents.value()?.some((d) => d.id === doc.id); i++) {
      await new Promise((resolve) => setTimeout(resolve, 50));
    }
    this.store.documentId.set(doc.id);
  }

  private async work(task: () => Promise<void>): Promise<void> {
    this.busy.set(true);
    this.error.set(null);
    try {
      await task();
    } catch (err) {
      this.error.set(errorMessage(err));
    } finally {
      this.busy.set(false);
    }
  }
}
