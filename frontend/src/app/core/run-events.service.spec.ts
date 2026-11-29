import { TestBed } from '@angular/core/testing';

import type { RunEvent } from './api/types';
import { EVENT_SOURCE_FACTORY, EventSourceLike, RunEventsService } from './run-events.service';

class FakeEventSource implements EventSourceLike {
  static last: FakeEventSource | null = null;
  readyState = 1;
  onmessage: ((event: MessageEvent<string>) => void) | null = null;
  onerror: ((event: Event) => void) | null = null;
  closed = false;

  constructor(readonly url: string) {
    FakeEventSource.last = this;
  }

  send(data: string): void {
    this.onmessage?.(new MessageEvent('message', { data }));
  }

  emit(type: RunEvent['type'], seq: number): void {
    this.send(JSON.stringify({ run_id: 'run_1', seq, ts: '', type, stage: null, data: {} }));
  }

  close(): void {
    this.closed = true;
    this.readyState = 2;
  }
}

describe('RunEventsService', () => {
  let service: RunEventsService;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        { provide: EVENT_SOURCE_FACTORY, useValue: (url: string) => new FakeEventSource(url) },
      ],
    });
    service = TestBed.inject(RunEventsService);
  });

  it('emits parsed events and completes after the terminal event', () => {
    const received: number[] = [];
    let completed = false;
    service.stream('run_1').subscribe({
      next: (event) => received.push(event.seq),
      complete: () => (completed = true),
    });
    const source = FakeEventSource.last!;
    expect(source.url).toBe('/api/runs/run_1/events');

    source.emit('run.started', 1);
    source.send('not json'); // ignored
    source.emit('run.completed', 2);

    expect(received).toEqual([1, 2]);
    expect(completed).toBe(true);
    expect(source.closed).toBe(true);
  });

  it('errors only when the connection is closed for good', () => {
    let error: unknown = null;
    service.stream('run_1').subscribe({ error: (err) => (error = err) });
    const source = FakeEventSource.last!;

    source.onerror?.(new Event('error')); // still reconnecting
    expect(error).toBeNull();

    source.readyState = 2;
    source.onerror?.(new Event('error'));
    expect(error).toBeInstanceOf(Error);
  });

  it('closes the connection on unsubscribe', () => {
    const subscription = service.stream('run_1').subscribe();
    subscription.unsubscribe();
    expect(FakeEventSource.last!.closed).toBe(true);
  });
});
