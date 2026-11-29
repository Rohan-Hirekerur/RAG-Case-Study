import { DecimalPipe } from '@angular/common';
import { ChangeDetectionStrategy, Component, OnInit, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatTooltipModule } from '@angular/material/tooltip';
import { firstValueFrom } from 'rxjs';

import { ApiClient, errorMessage } from '../../core/api/api-client';
import type { ModelInfo, ProviderStatus, ProviderTestResult } from '../../core/api/types';
import { ProvidersStore } from '../../core/providers.store';
import { StatusStore } from '../../core/status.store';

interface TestState {
  running: boolean;
  result?: ProviderTestResult;
}

const STATE_LABELS: Record<ProviderStatus['state'], string> = {
  ready: 'Ready',
  not_configured: 'Not configured',
  unreachable: 'Unreachable',
  blocked_by_privacy: 'Blocked by privacy mode',
};

const TIER_LABELS: Record<string, string> = {
  local: 'Runs locally',
  free: 'Free tier',
  free_credits: 'Free monthly credits',
  free_tokens: 'Free token allowance',
  trial: 'Trial',
  varies: 'Free tier varies',
};

const MAX_VISIBLE_MODELS = 8;

@Component({
  selector: 'app-providers-page',
  imports: [
    DecimalPipe,
    MatButtonModule,
    MatFormFieldModule,
    MatIconModule,
    MatProgressBarModule,
    MatSelectModule,
    MatTooltipModule,
  ],
  templateUrl: './providers-page.html',
  styleUrl: './providers-page.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ProvidersPage implements OnInit {
  protected readonly store = inject(ProvidersStore);
  protected readonly status = inject(StatusStore);
  private readonly api = inject(ApiClient);

  private readonly tests = signal<Record<string, TestState>>({});
  private readonly chosenModels = signal<Record<string, string>>({});

  ngOnInit(): void {
    void this.store.load();
  }

  protected refresh(): void {
    void this.store.load(true);
    void this.status.refresh();
  }

  protected stateLabel(provider: ProviderStatus): string {
    return STATE_LABELS[provider.state];
  }

  protected tierLabel(provider: ProviderStatus): string {
    return TIER_LABELS[provider.tier] ?? provider.tier;
  }

  protected limitsLabel(provider: ProviderStatus): string {
    const { rpm, rpd, tpm } = provider.limits;
    const parts = [
      rpm ? `${rpm.toLocaleString()} requests/min` : null,
      rpd ? `${rpd.toLocaleString()} requests/day` : null,
      tpm ? `${tpm.toLocaleString()} tokens/min` : null,
    ].filter(Boolean);
    return parts.length ? parts.join(' · ') : 'No published limit';
  }

  protected usagePercent(provider: ProviderStatus): number | null {
    const rpd = provider.limits.rpd;
    return rpd ? Math.min(100, Math.round((provider.usage_today.requests / rpd) * 100)) : null;
  }

  protected chatModels(provider: ProviderStatus): ModelInfo[] {
    return provider.models.filter((m) => m.type === 'chat' && m.available !== false);
  }

  protected visibleModels(provider: ProviderStatus): ModelInfo[] {
    return provider.models.slice(0, MAX_VISIBLE_MODELS);
  }

  protected hiddenModelCount(provider: ProviderStatus): number {
    return Math.max(0, provider.models.length - MAX_VISIBLE_MODELS);
  }

  protected modelTooltip(model: ModelInfo): string {
    const availability =
      model.available === true
        ? 'Offered by the provider now'
        : model.available === false
          ? 'Not offered by the provider (or not installed)'
          : 'Availability unknown until the provider is configured';
    const notes = model.notes ? ` · ${model.notes}` : '';
    return `${model.type} · ${availability}${notes}`;
  }

  protected selectedModel(provider: ProviderStatus): string | undefined {
    const chosen = this.chosenModels()[provider.id];
    if (chosen) {
      return chosen;
    }
    const chat = this.chatModels(provider);
    return (chat.find((m) => m.recommended) ?? chat[0])?.id;
  }

  protected chooseModel(providerId: string, modelId: string): void {
    this.chosenModels.update((current) => ({ ...current, [providerId]: modelId }));
  }

  protected testState(providerId: string): TestState | undefined {
    return this.tests()[providerId];
  }

  protected async test(provider: ProviderStatus): Promise<void> {
    const model = this.selectedModel(provider);
    this.tests.update((t) => ({ ...t, [provider.id]: { running: true } }));
    let result: ProviderTestResult;
    try {
      result = await firstValueFrom(this.api.testProvider(provider.id, { model }));
    } catch (err) {
      result = { ok: false, provider: provider.id, model, error: errorMessage(err) };
    }
    this.tests.update((t) => ({ ...t, [provider.id]: { running: false, result } }));
    void this.store.load(); // usage counters changed
  }
}
