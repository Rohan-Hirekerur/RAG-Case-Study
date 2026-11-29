import { DecimalPipe, PercentPipe } from '@angular/common';
import { ChangeDetectionStrategy, Component, computed, input, output } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { RouterLink } from '@angular/router';

import { stageBySlug } from '../../core/stages';
import type {
  ChunkArtifact,
  CiteArtifact,
  ContextArtifact,
  EmbedArtifact,
  EvaluateArtifact,
  GenerateArtifact,
  IndexArtifact,
  ParseArtifact,
  RetrieveArtifact,
} from './artifacts';
import { StageDetail, answerSegments, formatMs, histogram } from './inspector-model';

/** The body of one Inspector stage panel: what that stage produced, shown its own way. */
@Component({
  selector: 'app-stage-output',
  imports: [DecimalPipe, PercentPipe, MatIconModule, RouterLink],
  templateUrl: './stage-output.html',
  styleUrl: './stage-output.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class StageOutput {
  readonly detail = input.required<StageDetail>();
  /** Answer text streamed so far (generate and cite stages). */
  readonly streamedAnswer = input('');
  /** Reasoning streamed so far by a thinking model (generate stage). */
  readonly streamedReasoning = input('');
  /** Context source number to highlight (set by clicking a citation). */
  readonly selectedSource = input<number | null>(null);
  readonly selectSource = output<number>();

  protected readonly formatMs = formatMs;

  private readonly art = computed(() => this.detail().artifact);
  protected readonly parse = computed(() => this.art() as ParseArtifact | null);
  protected readonly chunk = computed(() => this.art() as ChunkArtifact | null);
  protected readonly embed = computed(() => this.art() as EmbedArtifact | null);
  protected readonly index = computed(() => this.art() as IndexArtifact | null);
  protected readonly retrieve = computed(() => this.art() as RetrieveArtifact | null);
  protected readonly context = computed(() => this.art() as ContextArtifact | null);
  protected readonly generate = computed(() => this.art() as GenerateArtifact | null);
  protected readonly cite = computed(() => this.art() as CiteArtifact | null);
  protected readonly evaluate = computed(() => this.art() as EvaluateArtifact | null);

  protected readonly sizeBins = computed(() => histogram(this.chunk()?.sizes ?? []));
  protected readonly maxBin = computed(() =>
    Math.max(1, ...this.sizeBins().map((bin) => bin.count)),
  );
  protected readonly answer = computed(
    () => this.generate()?.answer ?? this.streamedAnswer() ?? '',
  );
  protected readonly reasoning = computed(
    () => this.generate()?.reasoning || this.streamedReasoning() || '',
  );
  protected readonly segments = computed(() => answerSegments(this.answer()));
  protected readonly validNumbers = computed(
    () => new Set((this.cite()?.citations ?? []).filter((c) => c.valid).map((c) => c.number)),
  );
  protected readonly lostStage = computed(() => {
    const slug = this.evaluate()?.lost_at;
    return slug ? (stageBySlug(slug) ?? null) : null;
  });
  protected readonly skippedStage = computed(() => stageBySlug(this.detail().slug) ?? null);

  protected stageTitle(slug: string): string {
    return stageBySlug(slug)?.title ?? slug;
  }

  protected pages(pages: readonly number[]): string {
    if (!pages.length) {
      return '?';
    }
    return pages.length === 1 ? `p. ${pages[0]}` : `pp. ${pages[0]}–${pages[pages.length - 1]}`;
  }

  protected scoreWidth(score: number): number {
    return Math.max(2, Math.min(100, Math.round(score * 100)));
  }

  protected splitPrefix(queryText: string, question: string): { prefix: string; rest: string } {
    const at = queryText.lastIndexOf(question);
    return at > 0
      ? { prefix: queryText.slice(0, at), rest: queryText.slice(at) }
      : { prefix: '', rest: queryText };
  }

  protected percent(value: number | null | undefined): string {
    return value === null || value === undefined ? '–' : `${Math.round(value * 100)}%`;
  }
}
