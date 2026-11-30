import { httpResource } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  computed,
  input,
  model,
  output,
  signal,
} from '@angular/core';

import { pageGeometryUrl, pageImageUrl } from '../../../core/api/api-client';
import type { PageGeometry, ParsedDocument, ParsedElement } from '../../../core/api/types';
import { elementAt, readingPath } from './page-geometry';
import { ELEMENT_STYLES } from './parse-model';

interface Box {
  index: number;
  element: ParsedElement;
  x: number;
  y: number;
  width: number;
  height: number;
  color: string;
  label: string;
}

interface WordBox {
  key: string;
  start: number;
  end: number;
  x: number;
  y: number;
  width: number;
  height: number;
  color: string;
  label: string;
  low: boolean;
  active: boolean;
}

export type ElementPaint = (
  element: ParsedElement,
  index: number,
) => { color: string; label: string } | null;

/** Colour for the parsed token starting at this canonical-text offset (null: in no group). */
export type WordPaint = (offset: number) => { color: string; label: string } | null;

export type BoxMode = 'words' | 'elements';

const UNGROUPED = '#9e9e9e';

/**
 * A rendered PDF page with the parse drawn over it.
 *
 * - **Words** (default when a parsed key is given): every parsed word placed on the page,
 *   coloured by its element (or by `wordPaint`, e.g. its chunk). Works for any parser, because
 *   the text is aligned to the PDF's own words on the server. Dashed boxes are words on the page
 *   the parser never produced; the optional reading-order line shows the order the parsed text
 *   visits them.
 * - **Elements**: the parser's own element boxes, for parsers that report them. Scanned pages
 *   (no text layer) always use these, since OCR parsers supply their boxes.
 */
@Component({
  selector: 'app-page-view',
  template: `
    @if (page(); as p) {
      <figure class="page" [style.aspect-ratio]="p.width + ' / ' + p.height">
        @for (url of [imageUrl()]; track url) {
          <img
            [src]="url"
            [alt]="'Page ' + pageNumber() + ' of ' + doc().filename"
            (load)="loaded.set(url)"
            (error)="loaded.set(url)"
          />
        }
        @if (loaded() !== imageUrl()) {
          <span class="page__loading muted">Rendering page {{ pageNumber() }}…</span>
        }
        <svg
          [class.hidden]="loaded() !== imageUrl()"
          [attr.viewBox]="'0 0 ' + p.width + ' ' + p.height"
          preserveAspectRatio="none"
          role="group"
          [attr.data-mode]="wordMode() ? 'words' : 'elements'"
          [attr.aria-label]="
            wordMode()
              ? wordBoxes().length + ' parsed words on page ' + pageNumber()
              : boxes().length + ' element boxes on page ' + pageNumber()
          "
        >
          @if (wordMode()) {
            @if (showMissing()) {
              @for (m of missingBoxes(); track $index) {
                <rect
                  class="missing"
                  [attr.x]="m.x"
                  [attr.y]="m.y"
                  [attr.width]="m.width"
                  [attr.height]="m.height"
                >
                  <title>On the page but not in the parsed text: {{ m.text }}</title>
                </rect>
              }
            }
            @for (w of wordBoxes(); track w.key) {
              <rect
                class="word"
                [class.word--low]="w.low"
                [class.active]="w.active"
                [attr.x]="w.x"
                [attr.y]="w.y"
                [attr.width]="w.width"
                [attr.height]="w.height"
                [attr.fill]="w.color"
                [attr.stroke]="w.color"
                (click)="pickWord(w.start)"
              >
                <title>{{ w.label }}{{ w.low ? ' (low-confidence placement)' : '' }}</title>
              </rect>
            }
            @if (showOrder()) {
              <polyline class="order" [attr.points]="orderPath()" data-testid="reading-order" />
            }
          } @else {
            @for (box of boxes(); track box.index) {
              <rect
                class="element"
                [attr.x]="box.x"
                [attr.y]="box.y"
                [attr.width]="box.width"
                [attr.height]="box.height"
                [attr.stroke]="box.color"
                [attr.fill]="box.color"
                [class.active]="box.index === selected()"
                (click)="selected.set(box.index)"
                (keydown.enter)="selected.set(box.index)"
                tabindex="0"
                role="button"
                [attr.aria-label]="box.label + ': ' + box.element.text.slice(0, 80)"
              >
                <title>{{ box.label }}: {{ box.element.text.slice(0, 160) }}</title>
              </rect>
            }
          }
        </svg>
      </figure>
      @if (wordMode()) {
        @if (geometry.value(); as g) {
          <p class="muted note" data-testid="geometry-note">
            Word level: {{ g.placed }}/{{ g.tokens }} parsed words placed{{
              lowCount() ? ' · ' + lowCount() + ' low-confidence (dotted)' : ''
            }}{{
              (g.missing?.length ?? 0)
                ? ' · ' +
                  g.missing?.length +
                  ' words on the page are missing from the parsed text (dashed)'
                : ''
            }}{{
              (g.unplaced?.length ?? 0)
                ? ' · ' + g.unplaced?.length + ' stretches of parsed text are not on this page'
                : ''
            }}.
          </p>
        }
      } @else {
        @if (noTextLayer()) {
          <p class="muted note">
            No text layer on this page (a scan), so words can't be placed; showing the parser's own
            boxes.
          </p>
        }
        @if (missing() > 0) {
          <p class="muted note">
            {{ missing() }} element{{ missing() === 1 ? '' : 's' }} on this page have no box (OCR
            lines grouped by text, or a parser without positions).
          </p>
        }
      }
    } @else {
      <p class="muted">No page image: this parser or file type gives no page geometry.</p>
    }
  `,
  styles: `
    :host {
      display: block;
    }
    .page {
      position: relative;
      margin: 0;
      width: 100%;
      background: #fff;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: 4px;
      overflow: hidden;
    }
    img,
    svg {
      position: absolute;
      inset: 0;
      width: 100%;
      height: 100%;
    }
    svg.hidden {
      visibility: hidden;
    }
    .page__loading {
      position: absolute;
      inset: 0;
      display: grid;
      place-items: center;
      font-size: 13px;
    }
    rect {
      vector-effect: non-scaling-stroke;
      cursor: pointer;
      outline: none;
    }
    .element {
      fill-opacity: 0.08;
      stroke-width: 1.2;
    }
    .element:hover,
    .element:focus-visible {
      fill-opacity: 0.22;
    }
    .element.active {
      fill-opacity: 0.3;
      stroke-width: 2.5;
    }
    .word {
      fill-opacity: 0.3;
      stroke-width: 0;
    }
    .word:hover {
      fill-opacity: 0.5;
    }
    .word--low {
      stroke-width: 1;
      stroke-dasharray: 1 2;
    }
    .word.active {
      fill-opacity: 0.6;
      stroke-width: 1.5;
      stroke-dasharray: none;
    }
    .missing {
      fill: none;
      stroke: #d32f2f;
      stroke-width: 1;
      stroke-dasharray: 3 2;
      cursor: help;
    }
    .order {
      fill: none;
      stroke: #263238;
      stroke-width: 1;
      stroke-opacity: 0.7;
      vector-effect: non-scaling-stroke;
      pointer-events: none;
    }
    .note {
      font-size: 12px;
      margin: 6px 0 0;
    }
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class PageView {
  readonly documentId = input.required<string>();
  readonly doc = input.required<ParsedDocument>();
  readonly pageNumber = input.required<number>();
  /** Index into doc.elements of the highlighted element. */
  readonly selected = model<number | null>(null);
  /** Element-mode colouring, e.g. by chunk instead of element type. Null hides the box. */
  readonly paint = input<ElementPaint | null>(null);
  /** The parsed document's artifact key; enables the word-level view. */
  readonly parsedKey = input<string | null>(null);
  readonly mode = input<BoxMode>('words');
  /** Word-mode colouring; by default words take their element type's colour. */
  readonly wordPaint = input<WordPaint | null>(null);
  /** A canonical-text span to highlight (e.g. the selected chunk). */
  readonly highlight = input<{ start: number; end: number } | null>(null);
  readonly showOrder = input(false);
  readonly showMissing = input(true);
  /** The canonical-text offset of a clicked word. */
  readonly pickOffset = output<number>();

  protected readonly page = computed(() => {
    const page = this.doc().pages.find((p) => p.number === this.pageNumber());
    return page?.width && page.height ? { width: page.width, height: page.height } : null;
  });
  /** The URL whose image has finished loading: boxes stay hidden until it matches. */
  protected readonly loaded = signal<string | null>(null);
  protected readonly imageUrl = computed(() => pageImageUrl(this.documentId(), this.pageNumber()));

  protected readonly geometry = httpResource<PageGeometry>(() => {
    const key = this.parsedKey();
    return key && this.mode() === 'words' && this.page()
      ? pageGeometryUrl(this.documentId(), key, this.pageNumber())
      : undefined;
  });
  private readonly pageGeometry = computed(() => {
    const g = this.geometry.value();
    return g && g.page === this.pageNumber() ? g : null;
  });
  protected readonly wordMode = computed(() => {
    const g = this.pageGeometry();
    return !!g && g.text_layer && g.words.length > 0;
  });
  protected readonly noTextLayer = computed(() => this.pageGeometry()?.text_layer === false);

  private readonly activeSpan = computed(() => {
    const span = this.highlight();
    if (span) return span;
    const index = this.selected();
    const element = index == null ? null : this.doc().elements[index];
    return element ? { start: element.start, end: element.end } : null;
  });

  protected readonly wordBoxes = computed<WordBox[]>(() => {
    const g = this.pageGeometry();
    if (!g) return [];
    const paint = this.wordPaint();
    const elements = this.doc().elements;
    const active = this.activeSpan();
    return g.words.map((w) => {
      let style: { color: string; label: string } | null;
      if (paint) {
        style = paint(w.start) ?? { color: UNGROUPED, label: 'In no chunk' };
      } else {
        const element = elements[elementAt(elements, w.start)];
        style = element
          ? (ELEMENT_STYLES[element.type] ?? { color: UNGROUPED, label: element.type })
          : { color: UNGROUPED, label: 'Between elements' };
      }
      const text = this.doc().canonical_text.slice(w.start, w.end);
      return {
        key: `${w.start}`,
        start: w.start,
        end: w.end,
        x: w.x0,
        y: w.y0,
        width: Math.max(w.x1 - w.x0, 1),
        height: Math.max(w.y1 - w.y0, 1),
        color: style.color,
        label: `${style.label}: “${text}”`,
        low: w.confidence === 'low',
        active: !!active && w.start >= active.start && w.start < active.end,
      };
    });
  });
  protected readonly missingBoxes = computed(() =>
    (this.pageGeometry()?.missing ?? []).map((m) => ({
      x: m.x0,
      y: m.y0,
      width: Math.max(m.x1 - m.x0, 1),
      height: Math.max(m.y1 - m.y0, 1),
      text: m.text,
    })),
  );
  protected readonly lowCount = computed(
    () => this.pageGeometry()?.words.filter((w) => w.confidence === 'low').length ?? 0,
  );
  protected readonly orderPath = computed(() => readingPath(this.pageGeometry()?.words ?? []));

  protected readonly boxes = computed<Box[]>(() =>
    this.doc().elements.flatMap((element, index) => {
      if (element.page !== this.pageNumber() || !element.bbox) return [];
      const { x0, y0, x1, y1 } = element.bbox;
      const painter = this.paint();
      const style = painter ? painter(element, index) : ELEMENT_STYLES[element.type];
      if (!style) return [];
      return [
        {
          index,
          element,
          x: x0,
          y: y0,
          width: Math.max(x1 - x0, 1),
          height: Math.max(y1 - y0, 1),
          color: style.color,
          label: style.label,
        },
      ];
    }),
  );
  protected readonly missing = computed(
    () => this.doc().elements.filter((e) => e.page === this.pageNumber() && !e.bbox).length,
  );

  protected pickWord(offset: number): void {
    const index = elementAt(this.doc().elements, offset);
    if (index >= 0) this.selected.set(index);
    this.pickOffset.emit(offset);
  }
}
