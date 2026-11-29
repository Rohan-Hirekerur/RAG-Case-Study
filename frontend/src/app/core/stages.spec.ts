import { STAGES, STAGE_GROUPS, stageBySlug, stagesInGroup } from './stages';

// Must match LAB_STAGES in backend/app/runs/handlers.py and the files in content/stages/.
const BACKEND_ORDER = [
  'load-parse',
  'chunk',
  'embed',
  'index',
  'query-transform',
  'retrieve',
  'rerank',
  'context',
  'generate',
  'cite',
  'guardrails',
  'evaluate',
];

describe('stage catalogue', () => {
  it('has the 12 stages numbered in pipeline order', () => {
    expect(STAGES.map((s) => s.slug)).toEqual(BACKEND_ORDER);
    expect(STAGES.map((s) => s.number)).toEqual(Array.from({ length: 12 }, (_, i) => i + 1));
  });

  it('assigns every stage to a known group and roadmap phase', () => {
    const groups = new Set(STAGE_GROUPS.map((g) => g.id));
    for (const stage of STAGES) {
      expect(groups.has(stage.group)).toBe(true);
      expect(stage.phase).toBeGreaterThanOrEqual(2);
      expect(stage.playground.length).toBeGreaterThan(0);
    }
    expect(stagesInGroup('ingestion').map((s) => s.number)).toEqual([1, 2, 3, 4]);
    expect(stagesInGroup('evaluation').map((s) => s.slug)).toEqual(['evaluate']);
  });

  it('looks stages up by slug', () => {
    expect(stageBySlug('rerank')?.number).toBe(7);
    expect(stageBySlug('nope')).toBeUndefined();
  });
});
