import { ChangeDetectionStrategy, Component, input, model } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';

/**
 * The A/B settings of a Compare tab. Expanded while configuring; collapsed to a one-line
 * summary per side once a comparison runs, so the results fit side by side on screen. The
 * forms stay alive while hidden, so nothing is lost when they are reopened.
 */
@Component({
  selector: 'app-compare-settings',
  imports: [MatButtonModule, MatIconModule],
  template: `
    <div class="bar">
      <button
        mat-button
        type="button"
        data-testid="toggle-settings"
        [attr.aria-expanded]="open()"
        (click)="open.set(!open())"
      >
        <mat-icon>{{ open() ? 'expand_less' : 'tune' }}</mat-icon>
        {{ open() ? 'Hide settings' : 'Edit settings' }}
      </button>
      @if (!open()) {
        <span class="summary" data-testid="summary-a">
          <span class="tag tag--a">A</span>{{ summaryA() }}
        </span>
        <span class="summary" data-testid="summary-b">
          <span class="tag tag--b">B</span>{{ summaryB() }}
        </span>
      }
    </div>
    <div class="configs" [hidden]="!open()">
      <div class="configs__col">
        <h3><span class="tag tag--a">A</span></h3>
        <ng-content select="[slot=a]" />
      </div>
      <div class="configs__col">
        <h3><span class="tag tag--b">B</span></h3>
        <ng-content select="[slot=b]" />
      </div>
    </div>
  `,
  styles: `
    @use '../compare-common';

    :host {
      display: flex;
      flex-direction: column;
      gap: 12px;
    }
    .bar {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 8px 16px;
    }
    .summary {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      font-size: 13px;
      min-width: 0;
      overflow-wrap: anywhere;
    }
    .configs[hidden] {
      display: none;
    }
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class CompareSettings {
  readonly summaryA = input('');
  readonly summaryB = input('');
  readonly open = model(true);
}
