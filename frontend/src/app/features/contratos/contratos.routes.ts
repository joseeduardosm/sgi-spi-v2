// Criado por José Eduardo Santana Martins
// Este arquivo serve para definir as rotas (telas) do módulo de contratos.

import { Routes } from '@angular/router';

import { guardaAcl } from '../../core/acesso/acesso.guards';
import { guardaPapel } from '../../core/autenticacao/autenticacao.guards';

/** Rotas do módulo de contratos (filhas de `/contratos`, que já exige ACL `contratos` ≥ LEITURA). */
// Rotas que alteram dados exigem ACL MODIFICACAO; o spread (...edicao) aplica esta configuração em cada uma
const edicao = { canActivate: [guardaAcl], data: { acl: 'contratos', nivelAcl: 'MODIFICACAO' } };

export const ROTAS_CONTRATOS: Routes = [
  // Carteira (lista de contratos), painel e as páginas dedicadas do painel
  {
    path: '',
    title: 'Carteira de contratos | SGI SPI',
    loadComponent: () => import('./carteira/carteira.component').then((m) => m.CarteiraComponent),
  },
  {
    path: 'painel',
    title: 'Painel de contratos | SGI SPI',
    loadComponent: () => import('./painel/painel.component').then((m) => m.PainelComponent),
  },
  {
    // Tabela por trás de cada elemento do painel (indicadores, barras e gráfico); cada linha abre o detalhe
    path: 'painel/lista',
    title: 'Painel de contratos: detalhe | SGI SPI',
    loadComponent: () => import('./painel/painel-lista.component').then((m) => m.PainelListaComponent),
  },
  {
    // Painel de vigências: uma linha do tempo de vigência por contrato vigente
    path: 'vigencias',
    title: 'Vigências | SGI SPI',
    loadComponent: () => import('./painel/vigencias.component').then((m) => m.VigenciasComponent),
  },
  {
    // Verificação de autenticidade dos PDFs gerados pelo sistema (fica antes de `:id`)
    path: 'verificar',
    title: 'Verificar documento | SGI SPI',
    loadComponent: () => import('./painel/verificar-documento.component').then((m) => m.VerificarDocumentoComponent),
  },
  {
    // Calendário de vencimentos (fica antes de `:id`)
    path: 'calendario',
    title: 'Calendário de vencimentos | SGI SPI',
    loadComponent: () => import('./painel/calendario-vencimentos.component').then((m) => m.CalendarioVencimentosComponent),
  },
  {
    path: 'minhas-pendencias',
    title: 'Minhas pendências | SGI SPI',
    loadComponent: () => import('./painel/minhas-pendencias.component').then((m) => m.MinhasPendenciasComponent),
  },
  {
    path: 'alertas-de-risco',
    title: 'Alertas de risco | SGI SPI',
    loadComponent: () => import('./painel/alertas-de-risco.component').then((m) => m.AlertasDeRiscoComponent),
  },
  {
    // Empresas contratadas e prepostos
    path: 'empresas',
    title: 'Empresas contratadas | SGI SPI',
    loadComponent: () => import('./empresas/empresas.component').then((m) => m.EmpresasComponent),
  },
  {
    path: 'empresas/nova',
    title: 'Cadastrar empresa | SGI SPI',
    ...edicao,
    loadComponent: () => import('./empresas/empresa-detalhe.component').then((m) => m.EmpresaDetalheComponent),
  },
  {
    path: 'empresas/:empresaId',
    title: 'Empresa | SGI SPI',
    loadComponent: () => import('./empresas/empresa-detalhe.component').then((m) => m.EmpresaDetalheComponent),
  },
  {
    // Parâmetros do módulo (cortes de alertas, prazos, regras e limites): quem altera é o controle total em Contratos ou o SuperRoot
    path: 'parametros',
    title: 'Parâmetros de Contratos | SGI SPI',
    canActivate: [guardaAcl],
    data: { acl: 'contratos', nivelAcl: 'CONTROLE_TOTAL' },
    loadComponent: () => import('./parametros/parametros.component').then((m) => m.ParametrosContratosComponent),
  },
  {
    // Modelos globais: checklist e formulário (só SuperRoot) e máscaras de portaria (SuperRoot ou controle total em Contratos)
    path: 'modelos',
    title: 'Modelos globais | SGI SPI',
    canActivate: [guardaAcl],
    data: { acl: 'contratos', nivelAcl: 'CONTROLE_TOTAL' },
    loadComponent: () => import('./modelos/modelos.component').then((m) => m.ModelosComponent),
  },
  {
    // Página da máscara de portaria: `novo` ou o id (mesmas permissões da lista de modelos)
    path: 'modelos/portaria/:id',
    title: 'Máscara de portaria | SGI SPI',
    canActivate: [guardaAcl],
    data: { acl: 'contratos', nivelAcl: 'CONTROLE_TOTAL' },
    loadComponent: () => import('./modelos/modelo-portaria.component').then((m) => m.ModeloPortariaComponent),
  },
  {
    // Página da máscara da prorrogação (minutas, declarações e despachos): `novo` ou o id (mesmas permissões da lista de modelos)
    path: 'modelos/prorrogacao/:id',
    title: 'Máscara da prorrogação | SGI SPI',
    canActivate: [guardaAcl],
    data: { acl: 'contratos', nivelAcl: 'CONTROLE_TOTAL' },
    loadComponent: () => import('./modelos/modelo-prorrogacao.component').then((m) => m.ModeloProrrogacaoComponent),
  },
  {
    // Página da máscara do despacho de pagamento do consolidado: `novo` ou o id (mesmas permissões da lista de modelos)
    path: 'modelos/despacho/:id',
    title: 'Máscara do despacho | SGI SPI',
    canActivate: [guardaAcl],
    data: { acl: 'contratos', nivelAcl: 'CONTROLE_TOTAL' },
    loadComponent: () => import('./modelos/modelo-despacho.component').then((m) => m.ModeloDespachoComponent),
  },
  {
    // Página da máscara do e-mail de pendência no CADIN: `novo` ou o id (mesmas permissões da lista de modelos)
    path: 'modelos/email_cadin/:id',
    title: 'Máscara do e-mail de CADIN | SGI SPI',
    canActivate: [guardaAcl],
    data: { acl: 'contratos', nivelAcl: 'CONTROLE_TOTAL' },
    loadComponent: () => import('./modelos/modelo-email-cadin.component').then((m) => m.ModeloEmailCadinComponent),
  },  {
    // Página da máscara do e-mail de pendência no CADIN: `novo` ou o id (mesmas permissões da lista de modelos)
    path: 'modelos/email_ob/:id',
    title: 'Máscara do e-mail de CADIN | SGI SPI',
    canActivate: [guardaAcl],
    data: { acl: 'contratos', nivelAcl: 'CONTROLE_TOTAL' },
    loadComponent: () => import('./modelos/modelo-email-ob.component').then((m) => m.ModeloEmailObComponent),
  },
  {
    // Cadastro de contrato; "novo" precisa vir antes de ":id" para não ser lido como um id
    path: 'novo',
    title: 'Novo contrato | SGI SPI',
    ...edicao,
    loadComponent: () => import('./formulario/formulario-contrato.component').then((m) => m.FormularioContratoComponent),
  },
  {
    // Detalhe do contrato (com as abas) e a edição
    path: ':id',
    title: 'Contrato | SGI SPI',
    loadComponent: () => import('./detalhe/detalhe-contrato.component').then((m) => m.DetalheContratoComponent),
  },
  {
    path: ':id/editar',
    title: 'Editar contrato | SGI SPI',
    // Leitura basta: o Financeiro (DOF) entra para preencher só o Processo Financeiro; a tela confere as permissões do contrato
    canActivate: [guardaAcl],
    data: { acl: 'contratos', nivelAcl: 'LEITURA' },
    loadComponent: () => import('./formulario/formulario-contrato.component').then((m) => m.FormularioContratoComponent),
  },
  {
    // Execução de uma competência (ex.: /contratos/<id>/execucao/2026-03)
    path: ':id/execucao/:competencia',
    title: 'Execução da competência | SGI SPI',
    loadComponent: () => import('./execucao/competencia.component').then((m) => m.CompetenciaComponent),
  },
  {
    // Atos do contrato: prorrogação, reajuste, aditamento e supressão (os dois últimos usam a mesma tela)
    path: ':id/prorrogar',
    title: 'Prorrogação | SGI SPI',
    loadComponent: () => import('./prorrogacao/prorrogacao.component').then((m) => m.ProrrogacaoComponent),
  },
  {
    path: ':id/retroagir',
    title: 'Retroação | SGI SPI',
    loadComponent: () => import('./prorrogacao/prorrogacao.component').then((m) => m.ProrrogacaoComponent),
  },
  {
    // rota antiga — mantida para não quebrar links em e-mails/bookmarks
    path: ':id/prorrogacao',
    redirectTo: ':id/prorrogar',
  },
  {
    path: ':id/reajuste',
    title: 'Reajuste | SGI SPI',
    loadComponent: () => import('./reajuste/reajuste.component').then((m) => m.ReajusteComponent),
  },
  {
    path: ':id/repactuacao',
    title: 'Repactuação | SGI SPI',
    loadComponent: () => import('./repactuacao/repactuacao.component').then((m) => m.RepactuacaoComponent),
  },
  {
    // Absorção de contrato: transfere dados de um contrato origem para o destino em preparação (controle_total)
    path: ':id/absorver',
    title: 'Absorver dados | SGI SPI',
    canActivate: [guardaAcl],
    data: { acl: 'contratos', nivelAcl: 'CONTROLE_TOTAL' },
    loadComponent: () => import('./absorcao/absorcao.component').then((m) => m.AbsorcaoComponent),
  },
  {
    path: ':id/aditamento',
    title: 'Aditamento | SGI SPI',
    data: { tipo: 'aditamento' },
    loadComponent: () => import('./alteracao/alteracao.component').then((m) => m.AlteracaoComponent),
  },
  {
    path: ':id/supressao',
    title: 'Supressão | SGI SPI',
    data: { tipo: 'supressao' },
    loadComponent: () => import('./alteracao/alteracao.component').then((m) => m.AlteracaoComponent),
  },
];
