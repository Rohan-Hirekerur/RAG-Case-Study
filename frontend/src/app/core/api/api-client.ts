import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';

import type {
  Chunk,
  ChunkLabResult,
  AppStatus,
  ArtifactPage,
  CancelResult,
  ComponentDescription,
  ContentDoc,
  DocumentInfo,
  GoldSet,
  ParseLabResult,
  ParsedDocument,
  ProviderStatus,
  ProviderTestRequest,
  ProviderTestResult,
  RunCreate,
  RunInfo,
  RunKindInfo,
  SampleInfo,
  WorkspaceInfo,
} from './types';

export const API_BASE = '/api';

/** Encode each path segment but keep the slashes (content paths look like `stages/chunk`). */
export function contentUrl(path: string): string {
  return `${API_BASE}/content/${path.split('/').map(encodeURIComponent).join('/')}`;
}

/** Typed wrapper around the backend REST API. */
@Injectable({ providedIn: 'root' })
export class ApiClient {
  private readonly http = inject(HttpClient);

  status(): Observable<AppStatus> {
    return this.http.get<AppStatus>(`${API_BASE}/status`);
  }

  providers(refresh = false): Observable<ProviderStatus[]> {
    return this.http.get<ProviderStatus[]>(`${API_BASE}/providers`, { params: { refresh } });
  }

  testProvider(providerId: string, body: ProviderTestRequest): Observable<ProviderTestResult> {
    return this.http.post<ProviderTestResult>(
      `${API_BASE}/providers/${encodeURIComponent(providerId)}/test`,
      body,
    );
  }

  components(stage?: string): Observable<ComponentDescription[]> {
    return this.http.get<ComponentDescription[]>(`${API_BASE}/registry`, {
      params: stage ? { stage } : {},
    });
  }

  runKinds(): Observable<RunKindInfo[]> {
    return this.http.get<RunKindInfo[]>(`${API_BASE}/run-kinds`);
  }

  createRun(body: RunCreate): Observable<RunInfo> {
    return this.http.post<RunInfo>(`${API_BASE}/runs`, body);
  }

  run(runId: string): Observable<RunInfo> {
    return this.http.get<RunInfo>(`${API_BASE}/runs/${encodeURIComponent(runId)}`);
  }

  cancelRun(runId: string): Observable<CancelResult> {
    return this.http.post<CancelResult>(`${API_BASE}/runs/${encodeURIComponent(runId)}/cancel`, {});
  }

  content(path: string): Observable<ContentDoc> {
    return this.http.get<ContentDoc>(contentUrl(path));
  }

  workspaces(): Observable<WorkspaceInfo[]> {
    return this.http.get<WorkspaceInfo[]>(`${API_BASE}/workspaces`);
  }

  documents(): Observable<DocumentInfo[]> {
    return this.http.get<DocumentInfo[]>(`${API_BASE}/documents`);
  }

  document(documentId: string): Observable<DocumentInfo> {
    return this.http.get<DocumentInfo>(`${API_BASE}/documents/${encodeURIComponent(documentId)}`);
  }

  uploadDocument(file: File): Observable<DocumentInfo> {
    const form = new FormData();
    form.append('file', file, file.name);
    return this.http.post<DocumentInfo>(`${API_BASE}/documents`, form);
  }

  deleteDocument(documentId: string): Observable<void> {
    return this.http.delete<void>(`${API_BASE}/documents/${encodeURIComponent(documentId)}`);
  }

  samples(): Observable<SampleInfo[]> {
    return this.http.get<SampleInfo[]>(`${API_BASE}/samples`);
  }

  importSample(sampleId: string): Observable<DocumentInfo> {
    return this.http.post<DocumentInfo>(
      `${API_BASE}/samples/${encodeURIComponent(sampleId)}/import`,
      {},
    );
  }

  goldset(goldsetId: string): Observable<GoldSet> {
    return this.http.get<GoldSet>(`${API_BASE}/goldsets/${encodeURIComponent(goldsetId)}`);
  }

  parsed(key: string): Observable<ParsedDocument> {
    return this.http.get<ParsedDocument>(`${API_BASE}/parsed/${encodeURIComponent(key)}`);
  }

  parseResult(runId: string): Observable<ParseLabResult> {
    return this.http.get<ParseLabResult>(
      `${API_BASE}/runs/${encodeURIComponent(runId)}/parse-result`,
    );
  }

  chunks(key: string): Observable<Chunk[]> {
    return this.http.get<Chunk[]>(`${API_BASE}/chunks/${encodeURIComponent(key)}`);
  }

  chunkResult(runId: string): Observable<ChunkLabResult> {
    return this.http.get<ChunkLabResult>(
      `${API_BASE}/runs/${encodeURIComponent(runId)}/chunk-result`,
    );
  }

  artifact(key: string, offset = 0, limit?: number): Observable<ArtifactPage> {
    const params: Record<string, number> = { offset };
    if (limit) {
      params['limit'] = limit;
    }
    return this.http.get<ArtifactPage>(`${API_BASE}/artifacts/${encodeURIComponent(key)}`, {
      params,
    });
  }
}

/** A rendered PDF page (PNG), for drawing element boxes over it. */
export function pageImageUrl(documentId: string, page: number, dpi = 110): string {
  return `${API_BASE}/documents/${encodeURIComponent(documentId)}/pages/${page}/image?dpi=${dpi}`;
}

/** Word geometry of one page: a parsed document's text placed on the PDF's own words. */
export function pageGeometryUrl(documentId: string, parsedKey: string, page: number): string {
  return (
    `${API_BASE}/documents/${encodeURIComponent(documentId)}/geometry/` +
    `${encodeURIComponent(parsedKey)}?page=${page}`
  );
}

/** Human-readable message for an HTTP or runtime error (FastAPI puts details in `detail`). */
export function errorMessage(error: unknown): string {
  if (error instanceof HttpErrorResponse) {
    if (error.status === 0) {
      return 'Cannot reach the backend. Is `docker compose up` running?';
    }
    const detail: unknown = error.error?.detail;
    if (typeof detail === 'string') {
      return detail;
    }
    if (Array.isArray(detail)) {
      return detail
        .map((item: { loc?: unknown[]; msg?: string }) => {
          const field = (item.loc ?? []).filter((part) => part !== 'body').join('.');
          return field ? `${field}: ${item.msg}` : (item.msg ?? 'Invalid value');
        })
        .join('; ');
    }
    return `${error.status} ${error.statusText}`.trim();
  }
  return error instanceof Error ? error.message : String(error);
}
