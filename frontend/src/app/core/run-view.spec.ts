import type { RunEvent } from './api/types';
import { EMPTY_RUN_VIEW, RunView, reduceRunEvent } from './run-view';

let seq = 0;

function event(type: RunEvent['type'], stage: string | null = null, data = {}): RunEvent {
  seq += 1;
  return { run_id: 'run_1', seq, ts: new Date().toISOString(), type, stage, data };
}

function replay(events: RunEvent[]): RunView {
  return events.reduce(reduceRunEvent, EMPTY_RUN_VIEW);
}

describe('reduceRunEvent', () => {
  beforeEach(() => (seq = 0));

  it('tracks stage progress, streamed tokens and completion', () => {
    const view = replay([
      event('run.started'),
      event('stage.started', 'chunk'),
      event('stage.progress', 'chunk', { current: 1, total: 2, message: 'Step 1' }),
      event('stage.completed', 'chunk', { duration_ms: 120 }),
      event('llm.token', 'generate', { text: 'Hello ' }),
      event('llm.token', 'generate', { text: 'world' }),
      event('run.completed', null, { result: { answer: 'Hello world' } }),
    ]);

    expect(view.status).toBe('completed');
    expect(view.runId).toBe('run_1');
    expect(view.stages).toEqual([
      { stage: 'chunk', status: 'done', current: 2, total: 2, message: 'Step 1', durationMs: 120 },
    ]);
    expect(view.answer).toBe('Hello world');
    expect(view.result).toEqual({ answer: 'Hello world' });
    expect(view.events.length).toBe(7);
  });

  it('keeps reasoning tokens out of the answer', () => {
    const view = replay([
      event('llm.token', 'generate', { text: 'Thinking… ', channel: 'reasoning' }),
      event('llm.token', 'generate', { text: '18.4%' }),
    ]);
    expect(view.reasoning).toBe('Thinking… ');
    expect(view.answer).toBe('18.4%');
  });

  it('marks running stages failed when the run fails', () => {
    const view = replay([
      event('run.started'),
      event('stage.started', 'parse'),
      event('run.failed', null, { error: 'boom' }),
    ]);
    expect(view.status).toBe('failed');
    expect(view.error).toBe('boom');
    expect(view.stages[0].status).toBe('failed');
  });

  it('ignores duplicate or out-of-order events from a reconnect replay', () => {
    const started = event('run.started');
    const stage = event('stage.started', 'embed');
    const view = replay([started, stage, stage, started]);
    expect(view.events.map((e) => e.seq)).toEqual([1, 2]);
  });
});
