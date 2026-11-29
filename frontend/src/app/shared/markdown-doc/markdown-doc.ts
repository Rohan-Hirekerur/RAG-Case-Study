import { httpResource } from '@angular/common/http';
import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { marked } from 'marked';

import { contentUrl, errorMessage } from '../../core/api/api-client';
import type { ContentDoc } from '../../core/api/types';

/** How to treat the document's own `# Title` when the page already has an <h1>. */
export type LeadingTitle = 'strip' | 'demote';

/**
 * Prepare Markdown for embedding in a page that already has an <h1>: either drop the leading
 * `# Title` line, or push every heading down one level. Fenced code blocks are left alone.
 */
export function adjustHeadings(markdown: string, mode: LeadingTitle): string {
  let inFence = false;
  let stripped = false;
  const lines: string[] = [];
  for (const line of markdown.split('\n')) {
    if (line.trimStart().startsWith('```')) {
      inFence = !inFence;
    }
    const isHeading = !inFence && /^#{1,6} /.test(line);
    if (isHeading && mode === 'strip' && !stripped && line.startsWith('# ')) {
      stripped = true;
      continue;
    }
    lines.push(isHeading && mode === 'demote' && !line.startsWith('###### ') ? `#${line}` : line);
  }
  return lines.join('\n');
}

/** Render Markdown to HTML. The result is bound with [innerHTML], which Angular sanitizes. */
export function renderMarkdown(markdown: string, mode: LeadingTitle = 'strip'): string {
  return marked.parse(adjustHeadings(markdown, mode), { async: false, gfm: true });
}

/** Loads a case-study Markdown file from the backend (`content/<path>.md`) and renders it. */
@Component({
  selector: 'app-markdown-doc',
  imports: [MatButtonModule, MatProgressBarModule],
  template: `
    @if (doc.isLoading()) {
      <mat-progress-bar mode="indeterminate" aria-label="Loading content" />
    }
    @if (doc.error()) {
      <div class="surface-card error" role="alert">
        <p>Couldn't load this page: {{ message() }}</p>
        <button mat-stroked-button (click)="doc.reload()">Try again</button>
      </div>
    } @else if (html(); as html) {
      <article class="prose" [innerHTML]="html"></article>
    }
  `,
  styles: `
    .error p {
      margin: 0 0 12px;
    }
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class MarkdownDoc {
  /** Path inside the content folder without `.md`, e.g. `stages/chunk`. */
  readonly path = input.required<string>();
  /** The host page owns the <h1>, so the document's own title is stripped or demoted. */
  readonly leadingTitle = input<LeadingTitle>('strip');

  protected readonly doc = httpResource<ContentDoc>(() => contentUrl(this.path()));
  protected readonly html = computed(() => {
    const body = this.doc.hasValue() ? this.doc.value()?.body : undefined;
    return body ? renderMarkdown(body, this.leadingTitle()) : '';
  });
  protected readonly message = computed(() => errorMessage(this.doc.error()));
}
