import { Injectable, InjectionToken, inject } from '@angular/core';
import { Observable } from 'rxjs';

import { API_BASE } from './api/api-client';
import type { RunEvent } from './api/types';

/** The minimal EventSource surface we use (lets tests substitute a fake). */
export interface EventSourceLike {
  readonly readyState: number;
  onmessage: ((event: MessageEvent<string>) => void) | null;
  onerror: ((event: Event) => void) | null;
  close(): void;
}

export const EVENT_SOURCE_FACTORY = new InjectionToken<(url: string) => EventSourceLike>(
  'EVENT_SOURCE_FACTORY',
  { providedIn: 'root', factory: () => (url: string) => new EventSource(url) },
);

const EVENT_SOURCE_CLOSED = 2;
const TERMINAL_TYPES = new Set<string>(['run.completed', 'run.failed', 'run.cancelled']);

export function isTerminalEvent(event: RunEvent): boolean {
  return TERMINAL_TYPES.has(event.type);
}

/**
 * Streams a run's events over server-sent events. The server replays anything missed first,
 * then live events. The browser reconnects by itself and resumes from `Last-Event-ID`, so a
 * dropped connection loses nothing. The observable completes after the run's final event.
 */
@Injectable({ providedIn: 'root' })
export class RunEventsService {
  private readonly createSource = inject(EVENT_SOURCE_FACTORY);

  stream(runId: string): Observable<RunEvent> {
    return new Observable<RunEvent>((subscriber) => {
      const source = this.createSource(`${API_BASE}/runs/${encodeURIComponent(runId)}/events`);
      source.onmessage = (message) => {
        let event: RunEvent;
        try {
          event = JSON.parse(message.data) as RunEvent;
        } catch {
          return; // ignore malformed messages
        }
        subscriber.next(event);
        if (isTerminalEvent(event)) {
          source.close();
          subscriber.complete();
        }
      };
      source.onerror = () => {
        if (source.readyState === EVENT_SOURCE_CLOSED) {
          subscriber.error(new Error('Lost the connection to the run event stream.'));
        }
      };
      return () => source.close();
    });
  }
}
