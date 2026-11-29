import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { MatTooltipModule } from '@angular/material/tooltip';
import { RouterLink } from '@angular/router';

import { StatusStore } from '../../core/status.store';

interface DependencyDot {
  name: string;
  label: string;
  ok: boolean | null;
  detail: string;
}

/** Compact health dots for the API, Chroma and Ollama, plus a privacy-mode badge. */
@Component({
  selector: 'app-status-indicator',
  imports: [MatTooltipModule, RouterLink],
  template: `
    <a class="status" routerLink="/settings/providers" aria-label="Service status">
      @for (dot of dots(); track dot.name) {
        <span class="dep" [attr.data-ok]="dot.ok" [matTooltip]="dot.detail">
          <span class="dep__dot" aria-hidden="true"></span>
          <span class="dep__label">{{ dot.label }}</span>
          <span class="visually-hidden">{{ dot.detail }}</span>
        </span>
      }
      @if (store.privacyMode()) {
        <span class="privacy" matTooltip="Cloud providers and components are blocked"
          >Privacy mode</span
        >
      }
    </a>
  `,
  styles: `
    .status {
      display: flex;
      align-items: center;
      gap: 12px;
      text-decoration: none;
      color: inherit;
      white-space: nowrap;
    }
    .dep {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      font: var(--mat-sys-label-medium);
      color: var(--mat-sys-on-surface-variant);
    }
    .dep__dot {
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: var(--mat-sys-outline);
    }
    .dep[data-ok='true'] .dep__dot {
      background: var(--app-ok);
    }
    .dep[data-ok='false'] .dep__dot {
      background: var(--app-error);
    }
    .privacy {
      font: var(--mat-sys-label-medium);
      padding: 2px 10px;
      border-radius: 999px;
      background: var(--mat-sys-tertiary-container);
      color: var(--mat-sys-on-tertiary-container);
    }
    .visually-hidden {
      position: absolute;
      width: 1px;
      height: 1px;
      overflow: hidden;
      clip: rect(0 0 0 0);
    }
    @media (max-width: 599.98px) {
      .dep__label {
        display: none;
      }
    }
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class StatusIndicator {
  protected readonly store = inject(StatusStore);

  protected readonly dots = computed<DependencyDot[]>(() => {
    const reachable = this.store.apiReachable();
    const error = this.store.error();
    const fromCheck = (name: string, label: string): DependencyDot => {
      const check = this.store.check(name);
      if (!reachable || !check) {
        return { name, label, ok: null, detail: `${label}: unknown (API unreachable)` };
      }
      return {
        name,
        label,
        ok: check.ok,
        detail: `${label}: ${check.detail ?? (check.ok ? 'OK' : 'down')}`,
      };
    };
    return [
      {
        name: 'api',
        label: 'API',
        ok: this.store.status() === null && error === null ? null : reachable,
        detail: reachable ? 'API: reachable' : `API: ${error ?? 'checking…'}`,
      },
      fromCheck('chroma', 'Chroma'),
      fromCheck('ollama', 'Ollama'),
    ];
  });
}
