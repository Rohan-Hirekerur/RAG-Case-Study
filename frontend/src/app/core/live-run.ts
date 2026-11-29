import { DestroyRef, Signal, computed, inject, signal } from '@angular/core';
import { Subscription, firstValueFrom } from 'rxjs';

import { ApiClient, errorMessage } from './api/api-client';
import type { RunCreate } from './api/types';
import { RunEventsService } from './run-events.service';
import { EMPTY_RUN_VIEW, RunView, reduceRunEvent } from './run-view';

export interface LiveRun {
  readonly view: Signal<RunView>;
  readonly busy: Signal<boolean>;
  readonly error: Signal<string | null>;
  /** Start a run and follow its events. Resolves with the run id once it has been created. */
  start(body: RunCreate): Promise<string | null>;
  /** Follow an existing run (for example, to replay one after a reload). */
  follow(runId: string): void;
  reset(): void;
}

/**
 * Create a run follower in an injection context. Events are folded into `view` with the pure
 * reducer; `onComplete` runs once when the run completes. The stream closes on destroy.
 */
export function liveRun(onComplete?: (runId: string) => void | Promise<void>): LiveRun {
  const api = inject(ApiClient);
  const events = inject(RunEventsService);
  const view = signal<RunView>(EMPTY_RUN_VIEW);
  const error = signal<string | null>(null);
  let subscription: Subscription | null = null;
  inject(DestroyRef).onDestroy(() => subscription?.unsubscribe());

  const follow = (runId: string): void => {
    subscription?.unsubscribe();
    view.set({ ...EMPTY_RUN_VIEW, status: 'starting', runId });
    subscription = events.stream(runId).subscribe({
      next: (event) => {
        view.update((v) => reduceRunEvent(v, event));
        if (event.type === 'run.completed') {
          void Promise.resolve(onComplete?.(runId)).catch((err: unknown) =>
            error.set(errorMessage(err)),
          );
        }
        if (event.type === 'run.failed') {
          error.set(String((event.data as Record<string, unknown>)['error'] ?? 'Run failed'));
        }
      },
      error: (err: unknown) => {
        view.update((v) => ({ ...v, status: 'failed', error: errorMessage(err) }));
        error.set(errorMessage(err));
      },
    });
  };

  return {
    view,
    error,
    busy: computed(() => ['starting', 'running'].includes(view().status)),
    async start(body: RunCreate): Promise<string | null> {
      error.set(null);
      subscription?.unsubscribe();
      view.set({ ...EMPTY_RUN_VIEW, status: 'starting' });
      try {
        const run = await firstValueFrom(api.createRun(body));
        follow(run.id);
        return run.id;
      } catch (err) {
        view.set(EMPTY_RUN_VIEW);
        error.set(errorMessage(err));
        return null;
      }
    },
    follow,
    reset(): void {
      subscription?.unsubscribe();
      view.set(EMPTY_RUN_VIEW);
      error.set(null);
    },
  };
}
