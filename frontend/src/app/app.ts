import { BreakpointObserver } from '@angular/cdk/layout';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  inject,
  viewChild,
} from '@angular/core';
import { takeUntilDestroyed, toSignal } from '@angular/core/rxjs-interop';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatListModule } from '@angular/material/list';
import { MatSidenav, MatSidenavModule } from '@angular/material/sidenav';
import { MatToolbarModule } from '@angular/material/toolbar';
import { NavigationEnd, Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { filter, map } from 'rxjs';

import { STAGES } from './core/stages';
import { StatusStore } from './core/status.store';
import { PipelineStrip } from './shared/pipeline-strip/pipeline-strip';
import { StatusIndicator } from './shared/status-indicator/status-indicator';

interface NavLink {
  path: string;
  label: string;
  icon: string;
  exact?: boolean;
}

@Component({
  selector: 'app-root',
  imports: [
    MatButtonModule,
    MatIconModule,
    MatListModule,
    MatSidenavModule,
    MatToolbarModule,
    PipelineStrip,
    RouterLink,
    RouterLinkActive,
    RouterOutlet,
    StatusIndicator,
  ],
  templateUrl: './app.html',
  styleUrl: './app.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class App {
  protected readonly stages = STAGES;
  protected readonly primaryLinks: NavLink[] = [
    { path: '/', label: 'Overview', icon: 'map', exact: true },
    { path: '/inspector', label: 'Pipeline Inspector', icon: 'frame_inspect' },
  ];
  protected readonly analysisLinks: NavLink[] = [
    { path: '/experiments', label: 'Experiments', icon: 'science' },
    { path: '/stories', label: 'Story mode', icon: 'auto_stories' },
  ];
  protected readonly settingsLinks: NavLink[] = [
    { path: '/settings/providers', label: 'Providers', icon: 'dns' },
    { path: '/settings/developer', label: 'Developer', icon: 'terminal' },
  ];

  protected readonly isHandset = toSignal(
    inject(BreakpointObserver)
      .observe('(max-width: 959.98px)')
      .pipe(map((result) => result.matches)),
    { initialValue: false },
  );

  private readonly content = viewChild.required('content', { read: ElementRef<HTMLElement> });

  constructor() {
    const destroyRef = inject(DestroyRef);
    inject(StatusStore).startPolling(destroyRef);
    // The sidenav content is the scroll container, so reset it on every navigation.
    inject(Router)
      .events.pipe(
        filter((event) => event instanceof NavigationEnd),
        takeUntilDestroyed(),
      )
      .subscribe(() => this.content().nativeElement.scrollTo({ top: 0 }));
  }

  protected closeOnHandset(nav: MatSidenav): void {
    if (this.isHandset()) {
      void nav.close();
    }
  }
}
