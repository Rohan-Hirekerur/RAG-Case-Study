import { httpResource } from '@angular/common/http';
import { Injectable, computed, signal } from '@angular/core';

import { API_BASE } from '../../../core/api/api-client';
import type { ComponentDescription, DocumentInfo, SampleInfo } from '../../../core/api/types';
import { DEFAULT_PARSE_CONFIG, ParseConfig } from './parse-model';

const FORMATS: Record<string, string> = {
  'application/pdf': 'pdf',
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document': 'docx',
  'application/vnd.openxmlformats-officedocument.presentationml.presentation': 'pptx',
  'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': 'xlsx',
  'text/html': 'html',
};

export function documentFormat(doc: DocumentInfo | null | undefined): string {
  return (doc && FORMATS[doc.content_type]) ?? 'pdf';
}

/** State shared by the Load & Parse Playground and Compare tabs (kept while switching tabs). */
@Injectable({ providedIn: 'root' })
export class ParseLabStore {
  readonly documents = httpResource<DocumentInfo[]>(() => `${API_BASE}/documents`);
  readonly samples = httpResource<SampleInfo[]>(() => `${API_BASE}/samples`);
  readonly parsers = httpResource<ComponentDescription[]>(
    () => `${API_BASE}/registry?stage=parser`,
  );
  readonly transforms = httpResource<ComponentDescription[]>(
    () => `${API_BASE}/registry?stage=transform`,
  );

  readonly documentId = signal<string | null>(null);
  readonly document = computed(() => {
    const docs = this.documents.value() ?? [];
    return docs.find((d) => d.id === this.documentId()) ?? null;
  });
  readonly format = computed(() => documentFormat(this.document()));

  /** The Playground's configuration; the Compare tab starts A from it. */
  readonly config = signal<ParseConfig>(DEFAULT_PARSE_CONFIG);
  readonly configA = signal<ParseConfig>(DEFAULT_PARSE_CONFIG);
  readonly configB = signal<ParseConfig>({
    parser: { id: 'parser.pdfplumber', params: {} },
    transforms: [],
  });
}
