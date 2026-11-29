import { ChangeDetectionStrategy, Component } from '@angular/core';

import { PhasePlaceholder } from '../../shared/phase-placeholder/phase-placeholder';

@Component({
  selector: 'app-inspector',
  imports: [PhasePlaceholder],
  template: `
    <header class="page-header">
      <div>
        <h1>Pipeline Inspector</h1>
        <p>
          A step-through debugger for RAG: one document, one question, and the intermediate output
          of every stage.
        </p>
      </div>
    </header>
    <app-phase-placeholder
      icon="frame_inspect"
      [phase]="1"
      heading="Upload, ask, and inspect every stage"
      [items]="items"
    />
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class Inspector {
  protected readonly items = [
    'Upload a PDF, or pick a sample: a finance annual report, HR policies and records, or a technical manual',
    'Watch ingestion live as the document is parsed, chunked, embedded and indexed',
    'Ask a question and open each stage to see exactly what it produced for that question',
    'See timings, retrieved passages, the final prompt and the cited answer in one place',
  ];
}
