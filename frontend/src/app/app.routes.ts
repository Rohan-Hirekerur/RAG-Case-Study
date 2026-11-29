import { ResolveFn, Routes } from '@angular/router';

import { stageBySlug } from './core/stages';

const APP = 'RAG Playground';

const stageTitle: ResolveFn<string> = (route) => {
  const stage = stageBySlug(route.paramMap.get('slug') ?? '');
  return stage ? `${stage.number}. ${stage.title} · ${APP}` : `Unknown stage · ${APP}`;
};

export const routes: Routes = [
  {
    path: '',
    pathMatch: 'full',
    title: APP,
    loadComponent: () => import('./features/home/home').then((m) => m.Home),
  },
  {
    path: 'inspector',
    title: `Pipeline Inspector · ${APP}`,
    loadComponent: () => import('./features/inspector/inspector').then((m) => m.Inspector),
  },
  { path: 'labs', pathMatch: 'full', redirectTo: 'labs/load-parse' },
  {
    path: 'labs/:slug',
    title: stageTitle,
    loadComponent: () => import('./features/labs/stage-lab').then((m) => m.StageLab),
  },
  {
    path: 'experiments',
    title: `Experiments · ${APP}`,
    loadComponent: () => import('./features/experiments/experiments').then((m) => m.Experiments),
  },
  {
    path: 'stories',
    title: `Story mode · ${APP}`,
    loadComponent: () => import('./features/stories/stories').then((m) => m.Stories),
  },
  { path: 'settings', pathMatch: 'full', redirectTo: 'settings/providers' },
  {
    path: 'settings/providers',
    title: `Providers · ${APP}`,
    loadComponent: () => import('./features/settings/providers-page').then((m) => m.ProvidersPage),
  },
  {
    path: 'settings/developer',
    title: `Developer · ${APP}`,
    loadComponent: () => import('./features/settings/developer-page').then((m) => m.DeveloperPage),
  },
  {
    path: '**',
    title: `Not found · ${APP}`,
    loadComponent: () => import('./features/not-found/not-found').then((m) => m.NotFound),
  },
];
