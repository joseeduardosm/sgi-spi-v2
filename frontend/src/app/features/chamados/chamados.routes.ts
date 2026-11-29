/**
 * =============================================================================
 * ARQUIVO: chamados.routes.ts
 * AUTOR: José Eduardo Santana Martins
 *
 * FINALIDADE:
 * Definir as rotas filhas do módulo Chamados: abrir chamado, meus chamados,
 * fila de atendimento, parâmetros, aprovações, painel, relatórios e detalhe.
 *
 * RESUMO TÉCNICO:
 * Exporta o vetor ROTAS_CHAMADOS. Cada rota carrega o componente sob demanda
 * (loadComponent + import dinâmico, o chamado "lazy loading"). As telas que
 * exigem papel específico usam o guarda guardaChamados, que lê o campo
 * data.papelChamados ('atender' ou 'administrar'). A rota ':numero' fica por
 * último para não "engolir" os caminhos fixos acima dela.
 *
 * FINALIDADE DE NEGÓCIO:
 * Organiza o atendimento de chamados (pedidos de serviço feitos ao setor
 * responsável): quem pede abre e acompanha; quem atende trabalha na fila e
 * nos relatórios; quem administra configura categorias, SLAs e afins.
 *
 * CONTEXTO NO SISTEMA:
 * Carregado como filho da rota autenticada em app.routes.ts. Usa o guarda de
 * core/acesso/acesso.guards.ts; a API confere de novo o papel em cada chamada.
 *
 * =============================================================================
 */

import { Routes } from '@angular/router';

import { guardaChamados } from '../../core/acesso/acesso.guards';

/**
 * Rotas do módulo Chamados.
 *
 * Cada tela exige o seu papel (`abrir`, `atender` ou `administrar`); a API confere de novo em cada chamada.
 * Rotas sem `canActivate` ficam abertas a qualquer usuário logado (todo mundo pode abrir e acompanhar
 * os próprios chamados). `title` é o texto da aba do navegador.
 */
export const ROTAS_CHAMADOS: Routes = [
  { path: '', title: 'Abrir chamado | SGI SPI', loadComponent: () => import('./novo-chamado.component').then((m) => m.NovoChamadoComponent) },
  // "Meus chamados" e "Fila" usam o mesmo componente de lista; o campo data.modo diz qual visão montar.
  {
    path: 'meus', title: 'Meus chamados | SGI SPI', data: { modo: 'meus' },
    loadComponent: () => import('./lista-chamados.component').then((m) => m.ListaChamadosComponent),
  },
  {
    path: 'fila', title: 'Fila de atendimento | SGI SPI', data: { modo: 'fila', papelChamados: 'atender' }, canActivate: [guardaChamados],
    loadComponent: () => import('./lista-chamados.component').then((m) => m.ListaChamadosComponent),
  },
  {
    path: 'todos', title: 'Todos os chamados | SGI SPI', data: { modo: 'todos', papelChamados: 'administrar' }, canActivate: [guardaChamados],
    loadComponent: () => import('./lista-chamados.component').then((m) => m.ListaChamadosComponent),
  },
  {
    path: 'parametros',
    data: { papelChamados: 'administrar' },
    canActivate: [guardaChamados],
    children: [
      { path: '', title: 'Parâmetros dos Chamados | SGI SPI', loadComponent: () => import('./parametros/hub.component').then((m) => m.HubParametrosComponent) },
      { path: 'geral', title: 'Geral — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/geral.component').then((m) => m.GeralComponent) },
      { path: 'servicos', title: 'Serviços — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/servicos-lista.component').then((m) => m.ServicosListaComponent) },
      { path: 'servicos/novo', title: 'Novo serviço — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/servico-detalhe.component').then((m) => m.ServicoDetalheComponent) },
      { path: 'servicos/:id', title: 'Editar serviço — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/servico-detalhe.component').then((m) => m.ServicoDetalheComponent) },
      { path: 'itil', title: 'Categorias ITIL — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/itil-lista.component').then((m) => m.ItilListaComponent) },
      { path: 'itil/novo', title: 'Nova categoria ITIL — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/itil-detalhe.component').then((m) => m.ItilDetalheComponent) },
      { path: 'itil/:id', title: 'Editar categoria ITIL — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/itil-detalhe.component').then((m) => m.ItilDetalheComponent) },
      { path: 'status', title: 'Status — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/status.component').then((m) => m.StatusComponent) },
      { path: 'substatus/novo', title: 'Novo sub-status — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/substatus-detalhe.component').then((m) => m.SubstatusDetalheComponent) },
      { path: 'substatus/:id', title: 'Editar sub-status — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/substatus-detalhe.component').then((m) => m.SubstatusDetalheComponent) },
      { path: 'slas', title: 'SLAs — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/slas-lista.component').then((m) => m.SlasListaComponent) },
      { path: 'slas/novo', title: 'Novo SLA — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/sla-detalhe.component').then((m) => m.SlaDetalheComponent) },
      { path: 'slas/:id', title: 'Editar SLA — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/sla-detalhe.component').then((m) => m.SlaDetalheComponent) },
      { path: 'expedientes', title: 'Expedientes — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/expedientes-lista.component').then((m) => m.ExpedientesListaComponent) },
      { path: 'expedientes/novo', title: 'Novo expediente — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/expediente-detalhe.component').then((m) => m.ExpedienteDetalheComponent) },
      { path: 'expedientes/:id', title: 'Editar expediente — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/expediente-detalhe.component').then((m) => m.ExpedienteDetalheComponent) },
      { path: 'setores', title: 'Setores — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/setores.component').then((m) => m.SetoresComponent) },
      { path: 'recorrentes', title: 'Recorrentes — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/recorrentes-lista.component').then((m) => m.RecorrentesListaComponent) },
      { path: 'recorrentes/novo', title: 'Novo recorrente — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/recorrente-detalhe.component').then((m) => m.RecorrenteDetalheComponent) },
      { path: 'recorrentes/:id', title: 'Editar recorrente — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/recorrente-detalhe.component').then((m) => m.RecorrenteDetalheComponent) },
      { path: 'respostas', title: 'Respostas prontas — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/respostas-lista.component').then((m) => m.RespostasListaComponent) },
      { path: 'respostas/novo', title: 'Nova resposta pronta — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/resposta-detalhe.component').then((m) => m.RespostaDetalheComponent) },
      { path: 'respostas/:id', title: 'Editar resposta pronta — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/resposta-detalhe.component').then((m) => m.RespostaDetalheComponent) },
      { path: 'motivos', title: 'Motivos de pendência — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/motivos-lista.component').then((m) => m.MotivosListaComponent) },
      { path: 'motivos/novo', title: 'Novo motivo — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/motivo-detalhe.component').then((m) => m.MotivoDetalheComponent) },
      { path: 'motivos/:id', title: 'Editar motivo — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/motivo-detalhe.component').then((m) => m.MotivoDetalheComponent) },
      { path: 'conhecimento', title: 'Base de Conhecimento — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/conhecimento-lista.component').then((m) => m.ConhecimentoListaComponent) },
      { path: 'conhecimento/novo', title: 'Novo artigo — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/conhecimento-detalhe.component').then((m) => m.ConhecimentoDetalheComponent) },
      { path: 'conhecimento/:id', title: 'Editar artigo — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/conhecimento-detalhe.component').then((m) => m.ConhecimentoDetalheComponent) },
      { path: 'painel', title: 'Painel — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/painel.component').then((m) => m.PainelComponent) },
      { path: 'rh', title: 'RH — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/rh.component').then((m) => m.RhComponent) },
      { path: 'glpi', title: 'Migração do GLPI — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/glpi.component').then((m) => m.GlpiComponent) },
      { path: 'saude', title: 'Saúde — Parâmetros | SGI SPI', loadComponent: () => import('./parametros/saude.component').then((m) => m.SaudeComponent) },
    ],
  },
  {
    path: 'aprovacoes', title: 'Minhas aprovações | SGI SPI',
    loadComponent: () => import('./aprovacoes-chamados.component').then((m) => m.AprovacoesChamadosComponent),
  },
  {
    path: 'painel', title: 'Painel de chamados | SGI SPI',
    loadComponent: () => import('./painel-chamados.component').then((m) => m.PainelChamadosComponent),
  },
  {
    path: 'relatorios', title: 'Relatórios dos Chamados | SGI SPI', data: { papelChamados: 'atender' }, canActivate: [guardaChamados],
    loadComponent: () => import('./relatorios-chamados.component').then((m) => m.RelatoriosChamadosComponent),
  },
  // Rota com parâmetro (:numero = número do chamado) fica no fim: o roteador testa na ordem e
  // ela casaria com qualquer palavra, inclusive "fila" ou "painel", se viesse antes.
  // shellMode: true → o layout-autenticado remove padding e overflow do .portal-conteudo para o Application Shell.
  { path: ':numero', title: 'Chamado | SGI SPI', data: { shellMode: true }, loadComponent: () => import('./detalhe-chamado.component').then((m) => m.DetalheChamadoComponent) },
];
