import { DecimalPipe, JsonPipe } from '@angular/common';
import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import { MatExpansionModule } from '@angular/material/expansion';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';

import { RunPhase, RunView, StageProgress } from '../../core/run-view';
import { stageBySlug } from '../../core/stages';

const STATUS_LABELS: Record<RunPhase, string> = {
  idle: 'Not started',
  starting: 'Starting…',
  running: 'Running',
  completed: 'Completed',
  failed: 'Failed',
  cancelled: 'Cancelled',
};

/** Live view of a run: per-stage progress, streamed tokens, errors and the raw event log. */
@Component({
  selector: 'app-run-monitor',
  imports: [DecimalPipe, JsonPipe, MatExpansionModule, MatIconModule, MatProgressBarModule],
  templateUrl: './run-monitor.html',
  styleUrl: './run-monitor.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class RunMonitor {
  readonly view = input.required<RunView>();

  protected readonly statusLabel = computed(() => STATUS_LABELS[this.view().status]);
  protected readonly running = computed(() => this.view().status === 'running');

  protected stageTitle(slug: string): string {
    const stage = stageBySlug(slug);
    return stage ? `${stage.number}. ${stage.title}` : slug;
  }

  protected percent(stage: StageProgress): number {
    if (stage.status === 'done') {
      return 100;
    }
    return stage.total ? Math.round((stage.current / stage.total) * 100) : 0;
  }

  protected icon(stage: StageProgress): string {
    switch (stage.status) {
      case 'done':
        return 'check_circle';
      case 'failed':
        return 'error';
      default:
        return 'progress_activity';
    }
  }
}
