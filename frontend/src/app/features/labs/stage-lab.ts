import { ChangeDetectionStrategy, Component, computed, input, linkedSignal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatTabsModule } from '@angular/material/tabs';
import { RouterLink } from '@angular/router';

import { LabStage, STAGES, STAGE_GROUPS, stageBySlug } from '../../core/stages';
import { MarkdownDoc } from '../../shared/markdown-doc/markdown-doc';
import { PhasePlaceholder } from '../../shared/phase-placeholder/phase-placeholder';
import { ChunkCompare } from './chunk/chunk-compare';
import { ChunkLab } from './chunk/chunk-lab';
import { ParseCompare } from './parse/parse-compare';
import { ParseLab } from './parse/parse-lab';

/** One stage of the pipeline: Learn (case-study content), Playground and Compare tabs. */
@Component({
  selector: 'app-stage-lab',
  imports: [
    ChunkCompare,
    ChunkLab,
    MarkdownDoc,
    MatButtonModule,
    MatIconModule,
    MatTabsModule,
    ParseCompare,
    ParseLab,
    PhasePlaceholder,
    RouterLink,
  ],
  templateUrl: './stage-lab.html',
  styleUrl: './stage-lab.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class StageLab {
  /** Bound from the `:slug` route parameter. */
  readonly slug = input.required<string>();

  protected readonly stage = computed(() => stageBySlug(this.slug()));
  protected readonly previous = computed(() => this.neighbour(-1));
  protected readonly next = computed(() => this.neighbour(1));
  /** Back to the Learn tab whenever the stage changes. */
  protected readonly tab = linkedSignal({ source: this.slug, computation: () => 0 });

  protected groupLabel(stage: LabStage): string {
    return STAGE_GROUPS.find((g) => g.id === stage.group)?.label ?? stage.group;
  }

  protected compareItems(stage: LabStage): string[] {
    return [
      `Run two ${stage.title.toLowerCase()} configurations on the same document and question`,
      'See both outputs side by side with the differences highlighted',
      'Compare the stage metric and its effect on the final answer',
    ];
  }

  private neighbour(offset: number): LabStage | undefined {
    const current = this.stage();
    return current ? STAGES[current.number - 1 + offset] : undefined;
  }
}
