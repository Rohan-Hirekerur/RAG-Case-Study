import { Injectable, computed, inject, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';

import { ApiClient, errorMessage } from './api/api-client';
import type { ProviderStatus } from './api/types';

/** Provider catalogue with live status, discovered models and today's usage. */
@Injectable({ providedIn: 'root' })
export class ProvidersStore {
  private readonly api = inject(ApiClient);

  readonly providers = signal<ProviderStatus[]>([]);
  readonly loading = signal(false);
  readonly loaded = signal(false);
  readonly error = signal<string | null>(null);

  readonly ready = computed(() => this.providers().filter((p) => p.state === 'ready'));
  readonly readyChat = computed(() => this.ready().filter((p) => p.services.includes('chat')));

  async load(refresh = false): Promise<void> {
    this.loading.set(true);
    try {
      this.providers.set(await firstValueFrom(this.api.providers(refresh)));
      this.error.set(null);
      this.loaded.set(true);
    } catch (err) {
      this.error.set(errorMessage(err));
    } finally {
      this.loading.set(false);
    }
  }
}
