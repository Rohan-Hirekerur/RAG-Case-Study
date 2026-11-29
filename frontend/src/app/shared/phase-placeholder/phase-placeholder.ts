import { ChangeDetectionStrategy, Component, input } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';

/** Shown where a feature is planned for a later roadmap phase. */
@Component({
  selector: 'app-phase-placeholder',
  imports: [MatIconModule],
  template: `
    <section class="placeholder surface-card">
      <mat-icon class="placeholder__icon" aria-hidden="true">{{ icon() }}</mat-icon>
      <div>
        <p class="eyebrow">Arrives in Phase {{ phase() }}</p>
        <h2 class="placeholder__title">{{ heading() }}</h2>
        @if (items().length) {
          <ul class="placeholder__list">
            @for (item of items(); track item) {
              <li>{{ item }}</li>
            }
          </ul>
        }
        <ng-content />
      </div>
    </section>
  `,
  styles: `
    .placeholder {
      display: flex;
      gap: 20px;
      align-items: flex-start;
    }
    .placeholder__icon {
      font-size: 36px;
      width: 36px;
      height: 36px;
      color: var(--mat-sys-primary);
      flex-shrink: 0;
    }
    .placeholder__title {
      margin: 4px 0 8px;
      font: var(--mat-sys-title-large);
    }
    .placeholder__list {
      margin: 0;
      padding-left: 20px;
      line-height: 1.7;
    }
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class PhasePlaceholder {
  readonly phase = input.required<number>();
  readonly heading = input.required<string>();
  readonly items = input<readonly string[]>([]);
  readonly icon = input('construction');
}
