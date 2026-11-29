import type { RunEvent } from '../../core/api/types';

/** What the Inspector knows about one stage, rebuilt from run events. */
export interface StageDetail {
  slug: string;
  status: 'pending' | 'running' | 'done' | 'skipped' | 'failed';
  startedData: Record<string, unknown>;
  artifact: Record<string, unknown> | null;
  metrics: Record<string, { value: number; unit: string | null }>;
  durationMs: number | null;
  cached: boolean;
  skipReason: string | null;
  skipPhase: number | null;
  progress: { current: number; total: number; message: string | null } | null;
}

export function emptyStage(slug: string): StageDetail {
  return {
    slug,
    status: 'pending',
    startedData: {},
    artifact: null,
    metrics: {},
    durationMs: null,
    cached: false,
    skipReason: null,
    skipPhase: null,
    progress: null,
  };
}

/** Fold a run's events into per-stage details. A failed run marks its running stage failed. */
export function stageDetails(events: readonly RunEvent[]): Map<string, StageDetail> {
  const stages = new Map<string, StageDetail>();
  const get = (slug: string) => {
    let stage = stages.get(slug);
    if (!stage) {
      stage = emptyStage(slug);
      stages.set(slug, stage);
    }
    return stage;
  };
  for (const event of events) {
    const data = (event.data ?? {}) as Record<string, unknown>;
    if (event.type === 'run.failed' || event.type === 'run.cancelled') {
      for (const stage of stages.values()) {
        if (stage.status === 'running') {
          stage.status = 'failed';
        }
      }
      continue;
    }
    if (!event.stage) {
      continue;
    }
    const stage = get(event.stage);
    switch (event.type) {
      case 'stage.started':
        stage.status = 'running';
        stage.startedData = data;
        break;
      case 'stage.progress':
        stage.progress = {
          current: Number(data['current'] ?? 0),
          total: Number(data['total'] ?? 0),
          message: (data['message'] as string | null) ?? null,
        };
        break;
      case 'stage.artifact':
        stage.artifact = data;
        break;
      case 'stage.metric':
        stage.metrics[String(data['name'])] = {
          value: Number(data['value']),
          unit: (data['unit'] as string | null) ?? null,
        };
        break;
      case 'stage.completed':
        stage.status = data['skipped'] ? 'skipped' : 'done';
        stage.durationMs = (data['duration_ms'] as number | undefined) ?? null;
        stage.cached = Boolean(data['cached']);
        stage.skipReason = (data['reason'] as string | undefined) ?? null;
        stage.skipPhase = (data['phase'] as number | null | undefined) ?? null;
        break;
    }
  }
  return stages;
}

/** One piece of an answer: plain text, or an [n] citation marker. */
export type AnswerSegment = { kind: 'text'; text: string } | { kind: 'cite'; number: number };

/** Split an answer into text and citation markers ([1], [2, 3], [1][2]) without using HTML. */
export function answerSegments(answer: string): AnswerSegment[] {
  const segments: AnswerSegment[] = [];
  const marker = /\[(\d+(?:\s*[,;]\s*\d+)*)\]/g;
  let last = 0;
  for (const match of answer.matchAll(marker)) {
    const index = match.index ?? 0;
    if (index > last) {
      segments.push({ kind: 'text', text: answer.slice(last, index) });
    }
    for (const n of match[1].split(/\s*[,;]\s*/)) {
      segments.push({ kind: 'cite', number: Number(n) });
    }
    last = index + match[0].length;
  }
  if (last < answer.length) {
    segments.push({ kind: 'text', text: answer.slice(last) });
  }
  return segments;
}

export function formatMs(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) {
    return '';
  }
  if (ms < 1) {
    return '<1 ms';
  }
  if (ms < 1000) {
    return `${Math.round(ms)} ms`;
  }
  return `${(ms / 1000).toFixed(ms < 10_000 ? 2 : 1)} s`;
}

/** Bars for a size histogram: `bins` equal-width buckets between 0 and the largest value. */
export function histogram(
  values: readonly number[],
  bins = 12,
): { label: string; count: number }[] {
  if (!values.length) {
    return [];
  }
  const max = Math.max(...values);
  const width = Math.max(1, Math.ceil(max / bins));
  const counts = new Array<number>(bins).fill(0);
  for (const value of values) {
    counts[Math.min(bins - 1, Math.floor(value / width))]++;
  }
  return counts.map((count, i) => ({ label: `${i * width}–${(i + 1) * width}`, count }));
}
