import type { RunEvent } from './api/types';

export type RunPhase = 'idle' | 'starting' | 'running' | 'completed' | 'failed' | 'cancelled';
export type StagePhase = 'running' | 'done' | 'failed';

export interface StageProgress {
  stage: string;
  status: StagePhase;
  current: number;
  total: number;
  message: string | null;
  durationMs: number | null;
}

/** Everything the UI shows about one run, rebuilt from its event stream. */
export interface RunView {
  runId: string | null;
  status: RunPhase;
  stages: StageProgress[];
  answer: string;
  /** A thinking model's reasoning, streamed separately from the answer. */
  reasoning: string;
  error: string | null;
  result: Record<string, unknown> | null;
  events: RunEvent[];
}

export const EMPTY_RUN_VIEW: RunView = {
  runId: null,
  status: 'idle',
  stages: [],
  answer: '',
  reasoning: '',
  error: null,
  result: null,
  events: [],
};

function updateStage(
  stages: StageProgress[],
  name: string,
  update: (stage: StageProgress) => StageProgress,
): StageProgress[] {
  const existing = stages.find((s) => s.stage === name);
  if (!existing) {
    const created: StageProgress = {
      stage: name,
      status: 'running',
      current: 0,
      total: 0,
      message: null,
      durationMs: null,
    };
    return [...stages, update(created)];
  }
  return stages.map((s) => (s.stage === name ? update(s) : s));
}

/** Pure reducer: apply one event to the view. Duplicate or out-of-order replays are ignored. */
export function reduceRunEvent(view: RunView, event: RunEvent): RunView {
  const last = view.events.at(-1);
  if (last && event.seq <= last.seq) {
    return view;
  }
  const data = (event.data ?? {}) as Record<string, unknown>;
  const next: RunView = { ...view, runId: event.run_id, events: [...view.events, event] };
  const stage = event.stage ?? '';

  switch (event.type) {
    case 'run.started':
      return { ...next, status: 'running' };
    case 'stage.started':
      return {
        ...next,
        stages: updateStage(next.stages, stage, (s) => ({ ...s, status: 'running' })),
      };
    case 'stage.progress':
      return {
        ...next,
        stages: updateStage(next.stages, stage, (s) => ({
          ...s,
          current: Number(data['current'] ?? s.current),
          total: Number(data['total'] ?? s.total),
          message: (data['message'] as string | null) ?? s.message,
        })),
      };
    case 'stage.completed':
      return {
        ...next,
        stages: updateStage(next.stages, stage, (s) => ({
          ...s,
          status: 'done',
          current: s.total || s.current,
          durationMs: (data['duration_ms'] as number | undefined) ?? s.durationMs,
        })),
      };
    case 'llm.token':
      return data['channel'] === 'reasoning'
        ? { ...next, reasoning: next.reasoning + String(data['text'] ?? '') }
        : { ...next, answer: next.answer + String(data['text'] ?? '') };
    case 'run.completed':
      return {
        ...next,
        status: 'completed',
        result: (data['result'] as Record<string, unknown> | undefined) ?? null,
      };
    case 'run.failed':
      return {
        ...next,
        status: 'failed',
        error: String(data['error'] ?? 'The run failed'),
        stages: next.stages.map((s) => (s.status === 'running' ? { ...s, status: 'failed' } : s)),
      };
    case 'run.cancelled':
      return {
        ...next,
        status: 'cancelled',
        stages: next.stages.map((s) => (s.status === 'running' ? { ...s, status: 'failed' } : s)),
      };
    default:
      return next;
  }
}
