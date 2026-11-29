import { httpResource } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  computed,
  effect,
  inject,
  signal,
  untracked,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatExpansionModule } from '@angular/material/expansion';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSlideToggleModule } from '@angular/material/slide-toggle';
import { MatTooltipModule } from '@angular/material/tooltip';
import { Subscription, firstValueFrom } from 'rxjs';

import { API_BASE, ApiClient, errorMessage } from '../../core/api/api-client';
import type { DocumentInfo, GoldSet, SampleInfo } from '../../core/api/types';
import { ProvidersStore } from '../../core/providers.store';
import { RunEventsService } from '../../core/run-events.service';
import { EMPTY_RUN_VIEW, RunView, reduceRunEvent } from '../../core/run-view';
import { LabStage, STAGES } from '../../core/stages';
import { StageDetail, emptyStage, formatMs, stageDetails } from './inspector-model';
import { StageOutput } from './stage-output';

const TYPE_LABELS: Record<string, string> = {
  factoid: 'Fact',
  table: 'Table',
  multi_hop: 'Multi-hop',
  unanswerable: 'Not in the document',
  global: 'Whole document',
};

interface StageRow {
  stage: LabStage;
  detail: StageDetail;
}

/** Pipeline Inspector v1: pick a document, ingest it live, ask, and open every stage. */
@Component({
  selector: 'app-inspector',
  imports: [
    FormsModule,
    MatButtonModule,
    MatExpansionModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
    MatSelectModule,
    MatSlideToggleModule,
    MatTooltipModule,
    StageOutput,
  ],
  templateUrl: './inspector.html',
  styleUrl: './inspector.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class Inspector {
  private readonly api = inject(ApiClient);
  private readonly runEvents = inject(RunEventsService);
  protected readonly providers = inject(ProvidersStore);
  private ingestSub: Subscription | null = null;
  private querySub: Subscription | null = null;

  protected readonly samples = httpResource<SampleInfo[]>(() => `${API_BASE}/samples`);
  protected readonly documents = httpResource<DocumentInfo[]>(() => `${API_BASE}/documents`);
  protected readonly selectedId = signal<string | null>(null);
  protected readonly selected = computed(
    () => this.documents.value()?.find((d) => d.id === this.selectedId()) ?? null,
  );
  protected readonly goldset = httpResource<GoldSet>(() => {
    const sample = this.selected()?.sample_id;
    return sample ? `${API_BASE}/goldsets/${encodeURIComponent(sample)}` : undefined;
  });

  protected readonly ingestView = signal<RunView>(EMPTY_RUN_VIEW);
  protected readonly queryView = signal<RunView>(EMPTY_RUN_VIEW);
  protected readonly busyMessage = signal<string | null>(null);
  protected readonly error = signal<string | null>(null);

  protected readonly question = signal('');
  protected readonly goldItemId = signal<string | null>(null);
  protected readonly provider = signal('auto');
  protected readonly model = signal('');
  protected readonly reasoning = signal(false);
  protected readonly openPanels = signal<ReadonlySet<string>>(new Set());
  protected readonly selectedSource = signal<number | null>(null);

  protected readonly typeLabels = TYPE_LABELS;
  protected readonly formatMs = formatMs;

  protected readonly ingesting = computed(() =>
    ['starting', 'running'].includes(this.ingestView().status),
  );
  protected readonly asking = computed(() =>
    ['starting', 'running'].includes(this.queryView().status),
  );
  protected readonly ingested = computed(
    () => !!this.selected()?.last_ingest || this.ingestView().status === 'completed',
  );
  protected readonly chatProviders = computed(() => this.providers.readyChat());
  protected readonly models = computed(() => {
    const provider = this.providers.providers().find((p) => p.id === this.provider());
    return (provider?.models ?? []).filter((m) => m.type === 'chat' && m.available !== false);
  });
  protected readonly goldItems = computed(() => this.goldset.value()?.items ?? []);

  protected readonly rows = computed<StageRow[]>(() => {
    const details = new Map([
      ...stageDetails(this.ingestView().events),
      ...stageDetails(this.queryView().events),
    ]);
    return STAGES.map((stage) => ({
      stage,
      detail: details.get(stage.slug) ?? emptyStage(stage.slug),
    }));
  });
  protected readonly totals = computed(() => {
    const sum = (group: string) =>
      this.rows()
        .filter(
          (r) => r.stage.group === group || (group === 'query' && r.stage.group === 'evaluation'),
        )
        .reduce((total, r) => total + (r.detail.durationMs ?? 0), 0);
    return { ingest: sum('ingestion'), query: sum('query') };
  });

  constructor() {
    void this.providers.load();
    inject(DestroyRef).onDestroy(() => {
      this.ingestSub?.unsubscribe();
      this.querySub?.unsubscribe();
    });
    // Pick the first document automatically, and replay its last ingest run when it changes.
    effect(() => {
      const docs = this.documents.value();
      if (docs?.length && !untracked(this.selectedId)) {
        this.selectDocument(docs[0]);
      }
    });
  }

  protected selectDocument(doc: DocumentInfo): void {
    if (doc.id === this.selectedId()) {
      return;
    }
    this.selectedId.set(doc.id);
    this.error.set(null);
    this.querySub?.unsubscribe();
    this.queryView.set(EMPTY_RUN_VIEW);
    this.question.set('');
    this.goldItemId.set(null);
    this.openPanels.set(new Set());
    this.ingestSub?.unsubscribe();
    this.ingestView.set(EMPTY_RUN_VIEW);
    const runId = doc.last_ingest?.run_id;
    if (runId) {
      this.ingestSub = this.follow(runId, this.ingestView);
    }
  }

  protected async useSample(sample: SampleInfo): Promise<void> {
    await this.withBusy(`Adding ${sample.title}…`, async () => {
      const doc = await firstValueFrom(this.api.importSample(sample.id));
      await this.reloadAndSelect(doc);
      this.samples.reload();
    });
  }

  protected async upload(event: Event): Promise<void> {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = '';
    if (!file) {
      return;
    }
    await this.withBusy(`Uploading ${file.name}…`, async () => {
      const doc = await firstValueFrom(this.api.uploadDocument(file));
      await this.reloadAndSelect(doc);
    });
  }

  protected async remove(doc: DocumentInfo, event: Event): Promise<void> {
    event.stopPropagation();
    await this.withBusy(`Removing ${doc.filename}…`, async () => {
      await firstValueFrom(this.api.deleteDocument(doc.id));
      if (this.selectedId() === doc.id) {
        this.selectedId.set(null);
        this.ingestView.set(EMPTY_RUN_VIEW);
        this.queryView.set(EMPTY_RUN_VIEW);
      }
      this.documents.reload();
      this.samples.reload();
    });
  }

  protected async ingest(): Promise<void> {
    const doc = this.selected();
    if (!doc) {
      return;
    }
    this.error.set(null);
    this.queryView.set(EMPTY_RUN_VIEW);
    this.ingestSub?.unsubscribe();
    this.ingestView.set({ ...EMPTY_RUN_VIEW, status: 'starting' });
    try {
      const run = await firstValueFrom(
        this.api.createRun({ kind: 'ingest', params: { document_id: doc.id } }),
      );
      this.ingestSub = this.follow(run.id, this.ingestView, () => this.documents.reload());
    } catch (err) {
      this.ingestView.set(EMPTY_RUN_VIEW);
      this.error.set(errorMessage(err));
    }
  }

  protected pickGold(itemId: string | null): void {
    const item = this.goldItems().find((i) => i.id === itemId);
    this.goldItemId.set(item?.id ?? null);
    if (item) {
      this.question.set(item.question);
    }
  }

  protected async ask(): Promise<void> {
    const doc = this.selected();
    const question = this.question().trim();
    if (!doc || !question) {
      return;
    }
    const gold = this.goldItems().find((i) => i.id === this.goldItemId());
    const generator: Record<string, string> = {
      provider: this.provider(),
      reasoning: this.reasoning() ? 'on' : 'off',
    };
    if (this.model()) {
      generator['model'] = this.model();
    }
    this.error.set(null);
    this.selectedSource.set(null);
    this.openPanels.set(new Set(['generate']));
    this.querySub?.unsubscribe();
    this.queryView.set({ ...EMPTY_RUN_VIEW, status: 'starting' });
    try {
      const run = await firstValueFrom(
        this.api.createRun({
          kind: 'query',
          params: {
            document_id: doc.id,
            question,
            gold_item_id: gold && gold.question === question ? gold.id : null,
            overrides: { generator },
          },
        }),
      );
      this.querySub = this.follow(run.id, this.queryView, () =>
        this.openPanels.update((open) => new Set([...open, 'cite', 'evaluate'])),
      );
    } catch (err) {
      this.queryView.set(EMPTY_RUN_VIEW);
      this.error.set(errorMessage(err));
    }
  }

  protected setProvider(provider: string): void {
    this.provider.set(provider);
    this.model.set('');
  }

  protected togglePanel(slug: string, open: boolean): void {
    this.openPanels.update((current) => {
      const next = new Set(current);
      if (open) {
        next.add(slug);
      } else {
        next.delete(slug);
      }
      return next;
    });
  }

  protected showSource(number: number): void {
    this.selectedSource.set(number);
    this.togglePanel('context', true);
    setTimeout(() =>
      document.getElementById(`source-${number}`)?.scrollIntoView({ block: 'center' }),
    );
  }

  protected statusIcon(detail: StageDetail): string {
    switch (detail.status) {
      case 'done':
        return 'check_circle';
      case 'running':
        return 'progress_activity';
      case 'skipped':
        return 'remove_circle_outline';
      case 'failed':
        return 'error';
      default:
        return 'radio_button_unchecked';
    }
  }

  protected sizeLabel(bytes: number): string {
    return bytes < 1024 * 1024
      ? `${Math.round(bytes / 1024)} KB`
      : `${(bytes / 1048576).toFixed(1)} MB`;
  }

  private follow(
    runId: string,
    view: ReturnType<typeof signal<RunView>>,
    onComplete?: () => void,
  ): Subscription {
    view.update((v) => ({ ...v, runId }));
    return this.runEvents.stream(runId).subscribe({
      next: (event) => {
        view.update((v) => reduceRunEvent(v, event));
        if (event.type === 'run.completed') {
          onComplete?.();
        }
        if (event.type === 'run.failed') {
          this.error.set(String((event.data as Record<string, unknown>)['error'] ?? 'Run failed'));
        }
      },
      error: (err: unknown) => {
        view.update((v) => ({ ...v, status: 'failed', error: errorMessage(err) }));
        this.error.set(errorMessage(err));
      },
    });
  }

  private async reloadAndSelect(doc: DocumentInfo): Promise<void> {
    this.documents.reload();
    // Wait until the reloaded list contains the document, then select it.
    for (
      let attempt = 0;
      attempt < 50 && !this.documents.value()?.some((d) => d.id === doc.id);
      attempt++
    ) {
      await new Promise((resolve) => setTimeout(resolve, 50));
    }
    this.selectedId.set(null);
    this.selectDocument(this.documents.value()?.find((d) => d.id === doc.id) ?? doc);
  }

  private async withBusy(message: string, work: () => Promise<void>): Promise<void> {
    this.busyMessage.set(message);
    this.error.set(null);
    try {
      await work();
    } catch (err) {
      this.error.set(errorMessage(err));
    } finally {
      this.busyMessage.set(null);
    }
  }
}
