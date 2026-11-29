import { describe, expect, it } from 'vitest';

import type { RunEvent } from '../../core/api/types';
import { answerSegments, formatMs, histogram, stageDetails } from './inspector-model';

let seq = 0;
function ev(type: RunEvent['type'], stage: string | null, data: Record<string, unknown> = {}) {
  seq += 1;
  return { run_id: 'r', seq, ts: '2026-01-01T00:00:00Z', type, stage, data } as RunEvent;
}

describe('stageDetails', () => {
  it('folds artifacts, metrics, cache and skip flags per stage', () => {
    const stages = stageDetails([
      ev('run.started', null),
      ev('stage.started', 'chunk', { component: 'chunker.recursive' }),
      ev('stage.artifact', 'chunk', { count: 8 }),
      ev('stage.metric', 'chunk', { name: 'chunks', value: 8, unit: null }),
      ev('stage.completed', 'chunk', { duration_ms: 12.5, cached: true }),
      ev('stage.started', 'rerank'),
      ev('stage.completed', 'rerank', { duration_ms: 0, skipped: true, reason: 'No', phase: 6 }),
      ev('stage.started', 'generate'),
      ev('stage.progress', 'generate', { current: 1, total: 2, message: 'half' }),
      ev('run.failed', null, { error: 'boom' }),
    ]);
    const chunk = stages.get('chunk')!;
    expect(chunk.status).toBe('done');
    expect(chunk.cached).toBe(true);
    expect(chunk.durationMs).toBe(12.5);
    expect(chunk.artifact).toEqual({ count: 8 });
    expect(chunk.metrics['chunks'].value).toBe(8);
    expect(chunk.startedData['component']).toBe('chunker.recursive');
    expect(stages.get('rerank')).toMatchObject({
      status: 'skipped',
      skipReason: 'No',
      skipPhase: 6,
    });
    expect(stages.get('generate')).toMatchObject({
      status: 'failed',
      progress: { current: 1, total: 2, message: 'half' },
    });
  });
});

describe('answerSegments', () => {
  it('splits citation markers out of the text', () => {
    expect(answerSegments('A [1]. B [2, 3][4].')).toEqual([
      { kind: 'text', text: 'A ' },
      { kind: 'cite', number: 1 },
      { kind: 'text', text: '. B ' },
      { kind: 'cite', number: 2 },
      { kind: 'cite', number: 3 },
      { kind: 'cite', number: 4 },
      { kind: 'text', text: '.' },
    ]);
    expect(answerSegments('No citations')).toEqual([{ kind: 'text', text: 'No citations' }]);
    expect(answerSegments('<b>[x]</b>')).toEqual([{ kind: 'text', text: '<b>[x]</b>' }]);
  });
});

describe('formatting helpers', () => {
  it('formats durations', () => {
    expect(formatMs(null)).toBe('');
    expect(formatMs(0.2)).toBe('<1 ms');
    expect(formatMs(79.9)).toBe('80 ms');
    expect(formatMs(1495.9)).toBe('1.50 s');
    expect(formatMs(80554)).toBe('80.6 s');
  });

  it('bins values into a histogram', () => {
    const bins = histogram([100, 250, 790, 800], 4);
    expect(bins.map((b) => b.count)).toEqual([1, 1, 0, 2]);
    expect(bins[0].label).toBe('0–200');
    expect(histogram([])).toEqual([]);
  });
});
