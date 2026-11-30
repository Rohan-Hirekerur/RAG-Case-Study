import {
  ChangeDetectionStrategy,
  Component,
  computed,
  input,
  linkedSignal,
  model,
} from '@angular/core';
import { KeyValuePipe } from '@angular/common';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatIconModule } from '@angular/material/icon';
import { MatSlideToggleModule } from '@angular/material/slide-toggle';
import { MatTooltipModule } from '@angular/material/tooltip';

import type { ParseLabResult, ParsedDocument, ParsedElement } from '../../../core/api/types';
import { BoxMode, PageView } from './page-view';
import {
  ELEMENT_STYLES,
  ElementType,
  SOURCE_LABELS,
  pageTexts,
  percent,
  seconds,
  shortId,
  toMarkdown,
} from './parse-model';

export type ParseView = 'page' | 'raw' | 'markdown' | 'elements' | 'tables';
type View = ParseView;

const HIDDEN_REASONS: Record<string, string> = {
  white_text: 'White text',
  tiny_text: 'Microscopic text',
  off_page: 'Off the page',
};

/** Everything one parse run produced: metrics, the page with boxes, and four parsed views. */
@Component({
  selector: 'app-parse-result',
  imports: [
    KeyValuePipe,
    MatButtonToggleModule,
    MatIconModule,
    MatSlideToggleModule,
    MatTooltipModule,
    PageView,
  ],
  templateUrl: './parse-result.html',
  styleUrl: './parse-result.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '[class.as-rows]': 'compact()' },
})
export class ParseResultView {
  readonly result = input.required<ParseLabResult>();
  readonly doc = input.required<ParsedDocument>();
  readonly documentId = input.required<string>();
  /** Compact mode (Compare tab): metrics and views only, no explanations. */
  readonly compact = input(false);

  /** The chosen view; a model so the Compare tab can switch A and B together. */
  readonly view = model<View>('page');
  /** The page shown; a model so the Compare tab can keep A and B on the same page. */
  readonly pageNumber = model(1);
  /** Page boxes: parsed words placed on the page (any parser), or the parser's own elements. */
  readonly boxMode = model<BoxMode>('words');
  /** Draw the order in which the parsed text visits the words on the page. */
  readonly showOrder = model(false);
  /** Documents without page geometry (Office, HTML) show Markdown instead of the page. */
  protected readonly shownView = computed<View>(() =>
    this.view() === 'page' && !this.hasGeometry() ? 'markdown' : this.view(),
  );
  protected readonly page = computed(() => Math.min(this.pageNumber(), this.doc().pages.length));
  protected readonly selected = linkedSignal<ParsedDocument, number | null>({
    source: this.doc,
    computation: () => null,
  });

  protected readonly styles = ELEMENT_STYLES;
  protected readonly sources = SOURCE_LABELS;
  protected readonly hiddenReasons = HIDDEN_REASONS;
  protected readonly percent = percent;
  protected readonly seconds = seconds;
  protected readonly shortId = shortId;

  protected readonly metrics = computed(() => this.result().metrics);
  protected readonly hasGeometry = computed(() => this.doc().pages.some((p) => !!p.width));
  protected readonly pages = computed(() => pageTexts(this.doc()));
  protected readonly markdown = computed(() => toMarkdown(this.doc()));
  protected readonly tables = computed(() => this.doc().elements.filter((e) => e.type === 'table'));
  protected readonly pageElements = computed(() =>
    this.doc()
      .elements.map((element, index) => ({ element, index }))
      .filter((e) => e.element.page === this.page()),
  );
  protected readonly typeCounts = computed(() =>
    Object.entries(this.metrics().element_counts).map(([type, count]) => ({
      type: type as ElementType,
      count,
    })),
  );
  protected readonly leaked = computed(() =>
    (this.metrics().hidden_text ?? []).filter((h) => h.in_output),
  );
  protected readonly selectedElement = computed<ParsedElement | null>(() => {
    const index = this.selected();
    return index == null ? null : (this.doc().elements[index] ?? null);
  });

  protected setView(view: View): void {
    this.view.set(view);
  }

  protected selectElement(index: number): void {
    const element = this.doc().elements[index];
    this.selected.set(index);
    if (element) {
      this.pageNumber.set(element.page);
    }
  }

  protected styleOf(type: string): { label: string; color: string } {
    return ELEMENT_STYLES[type as ElementType] ?? { label: type, color: '#888' };
  }

  protected tableHeader(element: ParsedElement): string[][] {
    const table = element.table;
    return table ? table.rows.slice(0, table.header_rows ?? 1) : [];
  }

  protected tableBody(element: ParsedElement): string[][] {
    const table = element.table;
    return table ? table.rows.slice(table.header_rows ?? 1) : [];
  }
}
