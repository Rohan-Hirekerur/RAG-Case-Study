/**
 * Shapes of the `stage.artifact` event payloads (see backend app/pipelines/summaries.py and
 * the query graph). Events are untyped JSON on the wire, so these are best-effort views.
 */

export interface ParsePage {
  number: number;
  chars: number;
  has_text_layer: boolean;
  text: string;
  truncated: boolean;
}

export interface ParseArtifact {
  artifact_key: string;
  cached: boolean;
  parser: string;
  page_count: number;
  total_chars: number;
  element_count: number;
  warnings: string[];
  pages: ParsePage[];
}

export interface ChunkPreview {
  id: string;
  index: number;
  pages: number[];
  chars: number;
  tokens: number;
  text: string;
  truncated: boolean;
}

export interface ChunkArtifact {
  artifact_key: string;
  cached: boolean;
  chunker: string;
  count: number;
  sizes: number[];
  stats: { min: number; max: number; mean: number; median: number };
  chunks: ChunkPreview[];
  preview_count: number;
}

export interface EmbedArtifact {
  artifact_key: string;
  cached: boolean;
  embedder: string;
  model: string;
  dims: number;
  max_tokens: number | null;
  count: number;
  computed: number;
  from_cache: number;
  over_token_limit: string[];
  query_prefix: string;
  sample_vector: number[];
  bytes_per_vector: number;
}

export interface IndexArtifact {
  artifact_key: string;
  cached: boolean;
  store: string;
  collection: string;
  count: number;
  params: Record<string, unknown>;
}

export interface Hit {
  chunk_id: string;
  rank: number;
  score: number;
  text: string;
  pages: number[];
  relevant?: boolean;
}

export interface RetrieveArtifact {
  retriever: string;
  params: Record<string, unknown>;
  query_text: string;
  query_vector_preview: number[];
  embed_ms: number;
  search_ms: number;
  hits: Hit[];
  judged: boolean;
}

export interface ContextItem {
  number: number;
  chunk_id: string;
  pages: number[];
  tokens: number;
  text: string;
}

export interface ContextArtifact {
  builder: string;
  tokens: number;
  budget: number;
  items: ContextItem[];
  dropped: string[];
  messages: { role: string; content: string }[];
  prompt_tokens_estimate: number;
}

export interface GenerateArtifact {
  provider: string;
  provider_name: string;
  model: string;
  egress: string;
  answer: string;
  latency_ms: number;
  ttft_ms: number | null;
  input_tokens: number | null;
  output_tokens: number | null;
  cached: boolean;
  temperature: number;
  max_tokens: number;
  reasoning_mode: string;
  reasoning: string;
  finish_reason: string | null;
  hit_token_limit: boolean;
  warning: string | null;
}

export interface CitationInfo {
  number: number;
  chunk_id: string | null;
  pages: number[];
  valid: boolean;
  occurrences: number;
}

export interface CiteArtifact {
  citations: CitationInfo[];
  invalid_numbers: number[];
  sentences: number;
  cited_sentences: number;
  abstained: boolean;
  coverage: number;
}

export interface FunnelStage {
  stage: string;
  label: string;
  found: number;
  total: number;
  detail: boolean[];
}

export interface EvaluateArtifact {
  gold_item: {
    id: string;
    question: string;
    type: string;
    reference_answer: string;
    evidence: string[];
    key_facts: string[];
    page: number | null;
    trap: string | null;
  };
  k: number;
  relevant: boolean[];
  hit_at_k: number | null;
  mrr: number | null;
  evidence_recall: number | null;
  key_fact_recall: number | null;
  expected_abstain: boolean;
  abstained: boolean;
  funnel: FunnelStage[];
  lost_at: string | null;
}
