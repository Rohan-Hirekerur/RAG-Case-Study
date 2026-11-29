import { httpResource } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';

import { API_BASE } from '../../../core/api/api-client';
import type { ComponentDescription, TokenizerSpec } from '../../../core/api/types';
import { ParseLabStore } from '../parse/parse-lab.store';
import { ChunkConfig, DEFAULT_CHUNK_CONFIG, DEFAULT_COMPARE } from './chunk-model';

/**
 * State shared by the Chunking Playground and Compare tabs. The selected document is shared
 * with the Load & Parse lab, so moving between stages keeps the same file.
 */
@Injectable({ providedIn: 'root' })
export class ChunkLabStore {
  readonly docs = inject(ParseLabStore);
  readonly chunkers = httpResource<ComponentDescription[]>(
    () => `${API_BASE}/registry?stage=chunker`,
  );
  readonly enrichers = httpResource<ComponentDescription[]>(
    () => `${API_BASE}/registry?stage=enricher`,
  );
  readonly tokenizers = httpResource<TokenizerSpec[]>(() => `${API_BASE}/tokenizers`);

  readonly config = signal<ChunkConfig>(DEFAULT_CHUNK_CONFIG);
  readonly configA = signal<ChunkConfig>(DEFAULT_COMPARE[0]);
  readonly configB = signal<ChunkConfig>(DEFAULT_COMPARE[1]);

  /** The run parameters for a configuration, or null without a document. */
  runParams(config: ChunkConfig, label = ''): Record<string, unknown> | null {
    const documentId = this.docs.documentId();
    if (!documentId) return null;
    return {
      document_id: documentId,
      parser: config.parser,
      transforms: config.transforms,
      chunker: config.chunker,
      enrichers: config.enrichers,
      tokenizer: config.tokenizer,
      label,
    };
  }
}
