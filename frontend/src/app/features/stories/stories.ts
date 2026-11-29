import { ChangeDetectionStrategy, Component } from '@angular/core';

import { PhasePlaceholder } from '../../shared/phase-placeholder/phase-placeholder';

@Component({
  selector: 'app-stories',
  imports: [PhasePlaceholder],
  template: `
    <header class="page-header">
      <div>
        <h1>Story mode</h1>
        <p>
          Guided enterprise scenarios. Each starts with a pipeline that gets the answer wrong, then
          fixes one stage at a time and shows the measured effect.
        </p>
      </div>
    </header>
    <app-phase-placeholder
      icon="auto_stories"
      [phase]="12"
      heading="Three enterprise scenarios"
      [items]="items"
    />
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class Stories {
  protected readonly items = [
    'Finance annual report: table-aware parsing and chunking, numeric grounding, cell-level citations, GraphRAG for cross-segment themes',
    'HR policies and records: PII redaction before cloud calls, role-based access at retrieval, a hidden prompt injection, local-only privacy mode',
    'Technical manual: diagrams and a scanned page, exact part-number search with hybrid retrieval, reranking for procedures',
  ];
}
