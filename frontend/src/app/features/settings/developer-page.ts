import { httpResource } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  computed,
  inject,
  linkedSignal,
  signal,
} from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { Subscription, firstValueFrom } from 'rxjs';

import { API_BASE, ApiClient, errorMessage } from '../../core/api/api-client';
import type { ComponentDescription, RunKindInfo } from '../../core/api/types';
import { RunEventsService } from '../../core/run-events.service';
import { EMPTY_RUN_VIEW, RunView, reduceRunEvent } from '../../core/run-view';
import { RunMonitor } from '../../shared/run-monitor/run-monitor';
import { SchemaForm } from '../../shared/schema-form/schema-form';
import type { JsonSchema } from '../../shared/schema-form/schema-fields';

const EGRESS_LABELS: Record<string, string> = {
  local: 'Stays on this machine',
  cloud: 'Sent to a cloud service',
  provider_dependent: 'Depends on the chosen provider',
};

/** Platform checks: live demo run over SSE, the component registry and run types. */
@Component({
  selector: 'app-developer-page',
  imports: [MatButtonModule, MatIconModule, MatProgressBarModule, RunMonitor, SchemaForm],
  templateUrl: './developer-page.html',
  styleUrl: './developer-page.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class DeveloperPage {
  private readonly api = inject(ApiClient);
  private readonly runEvents = inject(RunEventsService);
  private subscription: Subscription | null = null;

  protected readonly ticker = httpResource<ComponentDescription>(
    () => `${API_BASE}/registry/demo.ticker`,
  );
  protected readonly components = httpResource<ComponentDescription[]>(
    () => `${API_BASE}/registry`,
  );
  protected readonly runKinds = httpResource<RunKindInfo[]>(() => `${API_BASE}/run-kinds`);

  protected readonly tickerSchema = computed(
    () => (this.ticker.value()?.params_schema ?? null) as JsonSchema | null,
  );
  /** Demo settings, reset to the component defaults whenever its description (re)loads. */
  protected readonly params = linkedSignal<Record<string, unknown>>(() => ({
    ...(this.ticker.value()?.defaults ?? {}),
  }));

  protected readonly view = signal<RunView>(EMPTY_RUN_VIEW);
  protected readonly startError = signal<string | null>(null);
  protected readonly busy = computed(() => ['starting', 'running'].includes(this.view().status));

  constructor() {
    inject(DestroyRef).onDestroy(() => this.subscription?.unsubscribe());
  }

  protected egressLabel(component: ComponentDescription): string {
    return EGRESS_LABELS[component.meta.egress ?? 'local'] ?? String(component.meta.egress);
  }

  protected resetParams(): void {
    this.params.set({ ...(this.ticker.value()?.defaults ?? {}) });
  }

  protected async start(): Promise<void> {
    this.startError.set(null);
    this.subscription?.unsubscribe();
    this.view.set({ ...EMPTY_RUN_VIEW, status: 'starting' });
    try {
      const run = await firstValueFrom(this.api.createRun({ kind: 'demo', params: this.params() }));
      this.view.update((v) => ({ ...v, runId: run.id }));
      this.subscription = this.runEvents.stream(run.id).subscribe({
        next: (event) => this.view.update((v) => reduceRunEvent(v, event)),
        error: (err: unknown) =>
          this.view.update((v) => ({ ...v, status: 'failed', error: errorMessage(err) })),
      });
    } catch (err) {
      this.view.set(EMPTY_RUN_VIEW);
      this.startError.set(errorMessage(err));
    }
  }

  protected async cancel(): Promise<void> {
    const runId = this.view().runId;
    if (!runId) {
      return;
    }
    try {
      await firstValueFrom(this.api.cancelRun(runId));
    } catch (err) {
      this.startError.set(errorMessage(err));
    }
  }
}
