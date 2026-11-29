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
  // Lista de todos os artigos visíveis
  {
    path: 'artigos',
    loadComponent: () => import('./wiki-artigos-lista.component').then(m => m.WikiArtigosListaComponent),
  },
  // Novo artigo avulso
  {
    path: 'artigos/novo',
    loadComponent: () => import('./wiki-editor.component').then(m => m.WikiEditorComponent),
  },
  // Detalhe de artigo (qualquer, inclusive artigos de livros)
  {
    path: 'artigos/:id',
    loadComponent: () => import('./wiki-artigo.component').then(m => m.WikiArtigoComponent),
  },
  {
    path: 'artigos/:id/editar',
    loadComponent: () => import('./wiki-editor.component').then(m => m.WikiEditorComponent),
  },
  {
    path: 'artigos/:id/revisoes',
    loadComponent: () => import('./wiki-revisoes.component').then(m => m.WikiRevisoesComponent),
  },
  // Detalhe e ações de livro
  {
    path: 'livros/:livro_id',
    loadComponent: () => import('./wiki-livro.component').then(m => m.WikiLivroComponent),
  },
  {
    path: 'livros/:livro_id/novo',
    loadComponent: () => import('./wiki-editor.component').then(m => m.WikiEditorComponent),
  },
  // Redirecionamentos de URLs antigas
  { path: 'artigo/novo', redirectTo: 'artigos/novo', pathMatch: 'full' },
  { path: 'artigo/:id', redirectTo: 'artigos/:id', pathMatch: 'full' },
];
