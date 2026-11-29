import { ChangeDetectionStrategy, Component } from '@angular/core';

import { PhasePlaceholder } from '../../shared/phase-placeholder/phase-placeholder';

@Component({
  selector: 'app-experiments',
  imports: [PhasePlaceholder],
  template: `
    <header class="page-header">
      <div>
        <h1>Experiments</h1>
        <p>
          Score whole pipelines against questions with known answers, and find the weakest stage.
        </p>
      </div>
    </header>
    <app-phase-placeholder
      icon="science"
      [phase]="9"
      heading="Golden sets, ablations and the failure funnel"
      [items]="items"
    />
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class Experiments {
  protected readonly items = [
    'Use the bundled golden question sets, or generate and review one for your own document',
    'Change one stage at a time and see its effect on every metric',
    'Estimate API calls before running, so experiments stay inside free-tier quotas',
    'Leaderboard, quality-against-latency chart, and a funnel showing where evidence was lost',
  ];
}
