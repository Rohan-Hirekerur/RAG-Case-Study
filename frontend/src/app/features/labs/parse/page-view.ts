import { ChangeDetectionStrategy, Component, computed, input, model, signal } from '@angular/core';

import { pageImageUrl } from '../../../core/api/api-client';
import type { ParsedDocument, ParsedElement } from '../../../core/api/types';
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

export type ElementPaint = (
  element: ParsedElement,
  index: number,
) => { color: string; label: string } | null;

/** A rendered PDF page with every parsed element's box drawn over it, coloured by type. */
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
          [attr.aria-label]="boxes().length + ' element boxes on page ' + pageNumber()"
        >
          @for (box of boxes(); track box.index) {
            <rect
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
        </svg>
      </figure>
      @if (missing() > 0) {
        <p class="muted note">
          {{ missing() }} element{{ missing() === 1 ? '' : 's' }} on this page have no box (OCR
          lines grouped by text, or a parser without positions).
        </p>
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
      fill-opacity: 0.08;
      stroke-width: 1.2;
      vector-effect: non-scaling-stroke;
      cursor: pointer;
      outline: none;
    }
    rect:hover,
    rect:focus-visible {
      fill-opacity: 0.22;
    }
    rect.active {
      fill-opacity: 0.3;
      stroke-width: 2.5;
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
  /**
   * Optional colouring, e.g. by chunk instead of element type. Returning null hides the box.
   */
  readonly paint = input<ElementPaint | null>(null);

  protected readonly page = computed(() => {
    const page = this.doc().pages.find((p) => p.number === this.pageNumber());
    return page?.width && page.height ? { width: page.width, height: page.height } : null;
  });
  /** The URL whose image has finished loading: boxes stay hidden until it matches. */
  protected readonly loaded = signal<string | null>(null);
  protected readonly imageUrl = computed(() => pageImageUrl(this.documentId(), this.pageNumber()));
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
}
