// Criado por José Eduardo Santana Martins
// Rotas do módulo Wiki

import { Routes } from '@angular/router';

export const ROTAS_WIKI: Routes = [
  {
    path: '',
    loadComponent: () => import('./wiki-home.component').then(m => m.WikiHomeComponent),
  },
  {
    path: 'admin',
    loadComponent: () => import('./wiki-admin.component').then(m => m.WikiAdminComponent),
  },
  {
    path: 'artigos',
    loadComponent: () => import('./wiki-artigos-lista.component').then(m => m.WikiArtigosListaComponent),
  },
  // Rotas fixas de artigo antes de :livro_id para evitar conflito
  {
    path: 'artigo/novo',
    loadComponent: () => import('./wiki-editor.component').then(m => m.WikiEditorComponent),
  },
  {
    path: 'artigo/:id',
    loadComponent: () => import('./wiki-artigo.component').then(m => m.WikiArtigoComponent),
  },
  {
    path: 'artigo/:id/editar',
    loadComponent: () => import('./wiki-editor.component').then(m => m.WikiEditorComponent),
  },
  {
    path: 'artigo/:id/revisoes',
    loadComponent: () => import('./wiki-revisoes.component').then(m => m.WikiRevisoesComponent),
  },
  {
    path: ':livro_id',
    loadComponent: () => import('./wiki-livro.component').then(m => m.WikiLivroComponent),
  },
  {
    path: ':livro_id/novo',
    loadComponent: () => import('./wiki-editor.component').then(m => m.WikiEditorComponent),
  },
];
