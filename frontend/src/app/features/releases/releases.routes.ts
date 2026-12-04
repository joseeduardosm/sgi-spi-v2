// Criado por José Eduardo Santana Martins
// Rotas do módulo Releases.

import { Routes } from '@angular/router';

export const RELEASES_ROUTES: Routes = [
  {
    path: '',
    loadComponent: () => import('./lista-releases.component').then(m => m.ListaReleasesComponent),
    title: 'Releases | SGI SPI',
  },
  {
    path: 'nova',
    loadComponent: () => import('./nova-release.component').then(m => m.NovaReleaseComponent),
    title: 'Nova release | SGI SPI',
  },
  {
    path: ':id',
    loadComponent: () => import('./detalhe-release.component').then(m => m.DetalheReleaseComponent),
    title: 'Detalhe da release | SGI SPI',
  },
];
