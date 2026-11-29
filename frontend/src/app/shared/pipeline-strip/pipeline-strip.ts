import { ChangeDetectionStrategy, Component, ElementRef, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { MatTooltipModule } from '@angular/material/tooltip';
import { NavigationEnd, Router, RouterLink, RouterLinkActive } from '@angular/router';
import { filter } from 'rxjs';

import { STAGE_GROUPS, stagesInGroup } from '../../core/stages';

/** The whole RAG pipeline as a strip of stage chips, always visible in the top bar. */
@Component({
  selector: 'app-pipeline-strip',
  imports: [MatTooltipModule, RouterLink, RouterLinkActive],
  template: `
    <nav class="strip" aria-label="Pipeline stages">
      @for (group of groups; track group.id) {
        <div class="strip__group" [attr.data-group]="group.id">
          <span class="strip__label" [matTooltip]="group.description">{{ group.label }}</span>
          <div class="strip__stages">
            @for (stage of stagesIn(group.id); track stage.slug) {
              <a
                class="strip__chip"
                [routerLink]="['/labs', stage.slug]"
                routerLinkActive="is-active"
                ariaCurrentWhenActive="page"
                [matTooltip]="stage.number + '. ' + stage.title"
                [attr.aria-label]="stage.number + '. ' + stage.title"
              >
                <span class="strip__num">{{ stage.number }}</span>
                <span class="strip__name">{{ stage.shortTitle }}</span>
              </a>
            }
          </div>
        </div>
      }
    </nav>
  `,
  styles: `
    :host {
      display: block;
      min-width: 0;
      container-type: inline-size;
    }
    .strip {
      display: flex;
      align-items: center;
      gap: 14px;
      overflow-x: auto;
      scrollbar-width: none;
      padding: 4px 2px;
    }
    .strip::-webkit-scrollbar {
      display: none;
    }
    .strip__group {
      --group: var(--app-ingestion);
      display: flex;
      align-items: center;
      gap: 6px;
    }
    .strip__group[data-group='query'] {
      --group: var(--app-query);
    }
    .strip__group[data-group='evaluation'] {
      --group: var(--app-evaluation);
    }
    .strip__label {
      font: var(--mat-sys-label-small);
      text-transform: uppercase;
      letter-spacing: 0.08em;
      color: var(--group);
      writing-mode: initial;
    }
    .strip__stages {
      display: flex;
      align-items: center;
      gap: 4px;
    }
    .strip__chip {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 3px 10px 3px 3px;
      border-radius: 999px;
      border: 1px solid color-mix(in srgb, var(--group) 45%, transparent);
      color: var(--mat-sys-on-surface);
      text-decoration: none;
      font: var(--mat-sys-label-medium);
      white-space: nowrap;
      transition: background-color 120ms ease;
    }
    .strip__chip:hover {
      background: color-mix(in srgb, var(--group) 12%, transparent);
    }
    .strip__chip:focus-visible {
      outline: 2px solid var(--group);
      outline-offset: 2px;
    }
    .strip__chip.is-active {
      background: var(--group);
      color: var(--mat-sys-surface);
      border-color: var(--group);
    }
    .strip__num {
      display: inline-grid;
      place-items: center;
      width: 20px;
      height: 20px;
      border-radius: 50%;
      background: color-mix(in srgb, var(--group) 20%, transparent);
      color: var(--group);
      font: var(--mat-sys-label-small);
      font-weight: 700;
    }
    .strip__chip.is-active .strip__num {
      background: var(--mat-sys-surface);
    }
    /* Names need about 1,180px; below that the chips show numbers only (tooltips keep names). */
    @container (max-width: 1180px) {
      .strip__name {
        display: none;
      }
      .strip__chip {
        padding: 3px;
      }
    }
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class PipelineStrip {
  protected readonly groups = STAGE_GROUPS;
  protected readonly stagesIn = stagesInGroup;

  constructor() {
    const host = inject<ElementRef<HTMLElement>>(ElementRef).nativeElement;
    // On narrow screens the strip scrolls; keep the current stage's chip in view.
    inject(Router)
      .events.pipe(
        filter((event) => event instanceof NavigationEnd),
        takeUntilDestroyed(),
      )
      .subscribe(() =>
        requestAnimationFrame(() =>
          host.querySelector('.is-active')?.scrollIntoView({ block: 'nearest', inline: 'center' }),
        ),
      );
  }
}
