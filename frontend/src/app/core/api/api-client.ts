import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';

import type {
  AppStatus,
  CancelResult,
  ComponentDescription,
  ContentDoc,
  ProviderStatus,
  ProviderTestRequest,
  ProviderTestResult,
  RunCreate,
  RunInfo,
  RunKindInfo,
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
