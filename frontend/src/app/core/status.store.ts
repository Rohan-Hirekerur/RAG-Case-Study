import { DestroyRef, Injectable, computed, inject, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';

import { ApiClient, errorMessage } from './api/api-client';
import type { AppStatus, DependencyCheck } from './api/types';

const POLL_MS = 30_000;

/** Backend and dependency health, shown in the top bar. */
@Injectable({ providedIn: 'root' })
export class StatusStore {
  private readonly api = inject(ApiClient);
  private timer: ReturnType<typeof setInterval> | null = null;

  readonly status = signal<AppStatus | null>(null);
  readonly error = signal<string | null>(null);
  readonly apiReachable = computed(() => this.error() === null && this.status() !== null);
  readonly privacyMode = computed(() => this.status()?.privacy_mode ?? false);

  check(name: string): DependencyCheck | undefined {
    return this.status()?.checks.find((c) => c.name === name);
  }

  async refresh(): Promise<void> {
    try {
      this.status.set(await firstValueFrom(this.api.status()));
      this.error.set(null);
    } catch (err) {
      this.error.set(errorMessage(err));
    }
  }

  startPolling(destroyRef: DestroyRef): void {
    if (this.timer !== null) {
      return;
    }
    void this.refresh();
    this.timer = setInterval(() => void this.refresh(), POLL_MS);
    destroyRef.onDestroy(() => {
      if (this.timer !== null) {
        clearInterval(this.timer);
        this.timer = null;
      }
    });
  }
}
