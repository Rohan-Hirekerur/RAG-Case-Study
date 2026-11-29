/**
 * The 12 lab stages in pipeline order. Slugs match the backend (`LAB_STAGES`) and the
 * Markdown files in content/stages/.
 */
export type StageGroup = 'ingestion' | 'query' | 'evaluation';

export interface LabStage {
  slug: string;
  number: number;
  title: string;
  shortTitle: string;
  group: StageGroup;
  icon: string;
  summary: string;
  /** Roadmap phase that delivers this stage's Playground and Compare tabs. */
  phase: number;
  /** Backend component stages whose algorithms appear in this lab. */
  componentStages: string[];
  /** What the Playground tab will let you do (shown until it arrives). */
  playground: string[];
}

export const STAGE_GROUPS: readonly { id: StageGroup; label: string; description: string }[] = [
  { id: 'ingestion', label: 'Ingest', description: 'Done once per document' },
  { id: 'query', label: 'Query', description: 'Done for every question' },
  { id: 'evaluation', label: 'Evaluate', description: 'Measures every stage' },
];

export const STAGES: readonly LabStage[] = [
  {
    slug: 'load-parse',
    number: 1,
    title: 'Load & Parse',
    shortTitle: 'Parse',
    group: 'ingestion',
    icon: 'description',
    summary: 'Turn files into text and structure. Tables, columns, images and scans lose the most.',
    phase: 2,
    componentStages: ['parser', 'transform'],
    playground: [
      'Run pypdf, pdfplumber, Docling, OCR or a vision model on the same document',
      'See detected elements drawn over the original page',
      'Diff two parsers word by word and measure fact survival',
    ],
  },
  {
    slug: 'chunk',
    number: 2,
    title: 'Chunk',
    shortTitle: 'Chunk',
    group: 'ingestion',
    icon: 'view_agenda',
    summary: 'Split documents into passages. Boundaries decide whether an answer arrives whole.',
    phase: 3,
    componentStages: ['chunker', 'enricher'],
    playground: [
      'Compare fixed, recursive, structure-aware, semantic and LLM chunking',
      'See chunk boundaries over the text and the page, with size histograms',
      'Catch tables split across chunks and measure evidence containment',
    ],
  },
  {
    slug: 'embed',
    number: 3,
    title: 'Embed',
    shortTitle: 'Embed',
    group: 'ingestion',
    icon: 'scatter_plot',
    summary: 'Turn passages into vectors. The model decides what "similar" means.',
    phase: 4,
    componentStages: ['embedder', 'sparse'],
    playground: [
      'Map the same chunks in 2-D under different embedding models',
      'Probe with a question and compare top results between models',
      'Estimate storage and cost at enterprise scale',
    ],
  },
  {
    slug: 'index',
    number: 4,
    title: 'Index / Vector DB',
    shortTitle: 'Index',
    group: 'ingestion',
    icon: 'database',
    summary: 'Store vectors for fast search. Index settings trade recall for speed and memory.',
    phase: 4,
    componentStages: ['vector_store'],
    playground: [
      'Plot recall against latency and memory for HNSW, IVF and quantized indexes',
      'Tune Chroma HNSW settings and compare with exact search',
      'See how metadata filters change results',
    ],
  },
  {
    slug: 'query-transform',
    number: 5,
    title: 'Query Transform',
    shortTitle: 'Transform',
    group: 'query',
    icon: 'auto_fix_high',
    summary:
      'Rewrite or expand the question before searching. Questions and answers rarely look alike.',
    phase: 5,
    componentStages: ['query_transform'],
    playground: [
      'Try rewriting, multi-query, HyDE, step-back and decomposition',
      'See the question, its hypothetical answer and the gold passage on one map',
      'Measure how each technique changes retrieval',
    ],
  },
  {
    slug: 'retrieve',
    number: 6,
    title: 'Retrieve',
    shortTitle: 'Retrieve',
    group: 'query',
    icon: 'manage_search',
    summary: 'Find candidate passages. Dense, keyword and hybrid search fail differently.',
    phase: 5,
    componentStages: ['retriever'],
    playground: [
      'Compare dense, MMR, BM25 and hybrid retrieval on the same question',
      'Highlight every hit on the original page',
      'Score each strategy with recall@k and MRR',
    ],
  },
  {
    slug: 'rerank',
    number: 7,
    title: 'Rerank',
    shortTitle: 'Rerank',
    group: 'query',
    icon: 'sort',
    summary: 'Reorder candidates with a slower, more accurate model.',
    phase: 6,
    componentStages: ['reranker'],
    playground: [
      'Run local cross-encoders, API rerankers or an LLM over the same candidates',
      'Watch each passage move in a rank slope chart',
      'Weigh ranking gains against added latency',
    ],
  },
  {
    slug: 'context',
    number: 8,
    title: 'Build Context',
    shortTitle: 'Context',
    group: 'query',
    icon: 'stacks',
    summary: 'Choose, order and trim what the model sees. The prompt is a budget.',
    phase: 6,
    componentStages: ['context_builder'],
    playground: [
      'Pack passages into a token budget sized to the chosen model',
      'Compare orderings, deduplication and compression',
      'Read the exact final prompt, coloured by source',
    ],
  },
  {
    slug: 'generate',
    number: 9,
    title: 'Generate',
    shortTitle: 'Generate',
    group: 'query',
    icon: 'smart_toy',
    summary: 'Write the answer from the context. The model changes faithfulness, speed and cost.',
    phase: 7,
    componentStages: ['generator'],
    playground: [
      'Stream answers from several free models side by side on identical context',
      'Compare latency, tokens, faithfulness and data-policy labels',
      'Spot hallucinations on an unanswerable question',
    ],
  },
  {
    slug: 'cite',
    number: 10,
    title: 'Cite',
    shortTitle: 'Cite',
    group: 'query',
    icon: 'format_quote',
    summary: 'Link every claim to its source, then verify the link.',
    phase: 7,
    componentStages: ['citation'],
    playground: [
      'Compare inline markers, structured quotes and post-hoc attribution',
      'Click a citation to see the supporting span highlighted on the page',
      'Measure citation precision and recall',
    ],
  },
  {
    slug: 'guardrails',
    number: 11,
    title: 'Guardrails & Governance',
    shortTitle: 'Guard',
    group: 'query',
    icon: 'shield',
    summary: 'Check inputs, permissions, documents and outputs, and keep an audit trail.',
    phase: 8,
    componentStages: ['guard'],
    playground: [
      'Run prepared attacks: hidden-text injection, jailbreaks, data exfiltration',
      'Switch roles (Intern, Analyst, HR Admin) to see access control at retrieval',
      'See which provider received which data',
    ],
  },
  {
    slug: 'evaluate',
    number: 12,
    title: 'Evaluate & Compare',
    shortTitle: 'Evaluate',
    group: 'evaluation',
    icon: 'analytics',
    summary: 'Measure every stage against known answers, and find where evidence was lost.',
    phase: 9,
    componentStages: ['evaluator'],
    playground: [
      'Score pipeline recipes on golden question sets',
      'Compare one stage at a time and chart quality against latency',
      'Trace each failure to the stage that lost the evidence',
    ],
  },
];

const BY_SLUG = new Map(STAGES.map((stage) => [stage.slug, stage]));

export function stageBySlug(slug: string): LabStage | undefined {
  return BY_SLUG.get(slug);
}

export function stagesInGroup(group: StageGroup): LabStage[] {
  return STAGES.filter((stage) => stage.group === group);
}
