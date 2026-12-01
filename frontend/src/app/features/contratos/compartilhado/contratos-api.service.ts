// Criado por José Eduardo Santana Martins
// Este arquivo serve para centralizar as chamadas à API de contratos, empresas, orçamento, painel, relatórios e modelos.

import { HttpClient, HttpParams } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { Observable } from 'rxjs';

import { ambiente } from '../../../../environments/ambiente';
import { OpcaoUsuario } from '../../../core/modelos/usuario.model';
import { baixarArquivo } from '../../../shared/utilitarios/download';
import {
  AlteracaoCampo,
  DetalheContrato,
  DiarioContrato,
  DetalheEmpresa,
  DocumentoContrato,
  PagamentoContrato,
  GravacaoContrato,
  GravacaoEmpresa,
  GravacaoOcorrencia,
  GravacaoPreposto,
  GradeMesParcial,
  LinhaItemMesParcial,
  Modelo, PlaceholderPortaria, TipoModelo,
  NotaEmpenho,
  OrcamentoExecutivo,
  OcorrenciaDiario,
  OpcaoEmpresa,
  Pagina,
  PainelContratos,
  ListaPainel,
  PainelVigencias,
  CalendarioVencimentos,
  VerificacaoDocumento,
  Previsao,
  PreviaImportacao,
  PreviaImportacaoModelo,
  RascunhoContratoSgi,
  ParametrosContratos,
  ResumoContrato,
  ResumoEmpresa,
  ValoresParametrosContratos,
  VizinhosContrato,
  GravacaoAbsorcao,
  PreviaAbsorcao,
  LeituraAbsorcao,
} from './contratos.models';

/** Estado da lista da carteira guardado ao abrir um contrato, para o anterior/próximo respeitá-lo. */
export interface ContextoCarteira {
  busca: string;
  meus: boolean;
  /** Filtro "OB para conferir" (ausente nos contextos gravados antes do filtro existir). */
  obParaConferir?: boolean;
  ordenarPor: string;
  direcao: 'asc' | 'desc';
}

/** Chave do `sessionStorage` com o contexto da carteira. */
export const CHAVE_CONTEXTO_CARTEIRA = 'sgi-spi.carteira-contexto';

/** Contratos, empresas, orçamento, painel, relatórios e modelos (docs/endpoints/contratos-*.md). */
@Injectable({ providedIn: 'root' })
export class ContratosApiService {
  private readonly http = inject(HttpClient);
  readonly base = `${ambiente.urlApi}/contratos`;

  // --- Carteira e contrato ---
  /** Carteira paginada, com busca livre. */
  listar(busca: string, pagina: number, tamanhoPagina: number, meus = false, ordenarPor = 'numero', direcao: 'asc' | 'desc' = 'desc',
         obParaConferir = false): Observable<Pagina<ResumoContrato>> {
    let params = new HttpParams().set('busca', busca).set('pagina', pagina).set('tamanho_pagina', tamanhoPagina);
    if (meus) params = params.set('meus', true);
    if (obParaConferir) params = params.set('ob_para_conferir', true);
    // Ordem padrão da API (número, mais recentes primeiro): só envia quando o usuário escolheu outra
    if (ordenarPor !== 'numero' || direcao !== 'desc') params = params.set('ordenar_por', ordenarPor).set('direcao', direcao);
    return this.http.get<Pagina<ResumoContrato>>(this.base, { params });
  }

  /** Contrato anterior e próximo na lista que a pessoa estava vendo (mesma busca, filtro e ordenação da carteira). */
  vizinhos(id: string, contexto: ContextoCarteira): Observable<VizinhosContrato> {
    let params = new HttpParams().set('busca', contexto.busca).set('ordenar_por', contexto.ordenarPor).set('direcao', contexto.direcao);
    if (contexto.meus) params = params.set('meus', true);
    if (contexto.obParaConferir) params = params.set('ob_para_conferir', true);
    return this.http.get<VizinhosContrato>(`${this.base}/${id}/vizinhos`, { params });
  }

  /** Detalhe completo do contrato. */
  consultar(id: string): Observable<DetalheContrato> {
    return this.http.get<DetalheContrato>(`${this.base}/${id}`);
  }

  /** Cadastra um contrato. */
  criar(dados: GravacaoContrato): Observable<DetalheContrato> {
    return this.http.post<DetalheContrato>(this.base, dados);
  }

  /** Altera um contrato (a `versao` enviada precisa ser a atual; senão, 409). */
  alterar(id: string, dados: GravacaoContrato): Observable<DetalheContrato> {
    return this.http.put<DetalheContrato>(`${this.base}/${id}`, dados);
  }

  /** Exclui um contrato (exige controle total). */
  excluir(id: string): Observable<void> {
    return this.http.delete<void>(`${this.base}/${id}`);
  }

  /** Próximo número livre do ano, sugerido no cadastro. */
  proximoNumero(ano: number): Observable<{ numero: string }> {
    return this.http.get<{ numero: string }>(`${this.base}/proximo-numero`, { params: { ano } });
  }

  /** Fonte do seletor de usuários da equipe (não exige acesso ao módulo Usuários). */
  readonly opcoesUsuarios = (busca: string): Observable<OpcaoUsuario[]> =>
    this.http.get<OpcaoUsuario[]>(`${this.base}/opcoes-usuarios`, { params: { busca, limite: 20 } });

  /** Histórico de alterações campo a campo. */
  historico(id: string): Observable<AlteracaoCampo[]> {
    return this.http.get<AlteracaoCampo[]>(`${this.base}/${id}/historico`);
  }

  // --- Documentos importantes ---
  /** Catálogo de documentos importantes, anexados ou não. */
  documentos(id: string): Observable<DocumentoContrato[]> {
    return this.http.get<DocumentoContrato[]>(`${this.base}/${id}/documentos`);
  }

  /** Pagamentos do contrato ("Pagamento MM/AAAA": OB/PD + consolidado), em Documentos Importantes. */
  pagamentos(id: string): Observable<PagamentoContrato[]> {
    return this.http.get<PagamentoContrato[]>(`${this.base}/${id}/pagamentos`);
  }

  /** Baixa um arquivo de uma competência (a OB/PD ou o consolidado de um pagamento). */
  baixarArquivoDaCompetencia(id: string, competenciaId: string, anexoId: string, nome: string) {
    return baixarArquivo(this.http, `${this.base}/${id}/competencias/${competenciaId}/arquivos/${anexoId}`, nome);
  }

  /** Anexa um PDF a um documento do catálogo (envio como formulário multipart). */
  enviarDocumento(id: string, codigo: number, arquivo: File): Observable<DocumentoContrato[]> {
    const dados = new FormData();
    dados.append('arquivo', arquivo);
    return this.http.post<DocumentoContrato[]>(`${this.base}/${id}/documentos/${codigo}`, dados);
  }

  /** Retira o PDF de um documento importante (volta a "Não anexado"); devolve a lista atualizada. */
  limparDocumento(id: string, codigo: number): Observable<DocumentoContrato[]> {
    return this.http.delete<DocumentoContrato[]>(`${this.base}/${id}/documentos/${codigo}`);
  }

  /** Baixa o PDF de um documento importante. */
  /** Relatório dos itens do contrato em PDF (aba Itens). */
  baixarRelatorioItens(id: string) {
    return baixarArquivo(this.http, `${this.base}/${id}/itens/pdf`, 'itens.pdf');
  }

  baixarDocumento(id: string, codigo: number) {
    return baixarArquivo(this.http, `${this.base}/${id}/documentos/${codigo}/arquivo`);
  }

  // --- Previsão e NEs ---
  /** Previsão orçamentária de todas as vigências. */
  previsao(id: string): Observable<Previsao> {
    return this.http.get<Previsao>(`${this.base}/${id}/previsao`);
  }

  /** Grava a grade de apontamentos de uma vigência (e sela a previsão). */
  salvarPrevisao(id: string, vigencia: number, apontamentos: { item_id: string; competencia: string; quantidade: string }[]): Observable<Previsao> {
    return this.http.put<Previsao>(`${this.base}/${id}/previsao/${vigencia}`, { apontamentos });
  }

  /** Baixa a planilha da previsão de uma vigência. */
  exportarPrevisao(id: string, vigencia: number) {
    return baixarArquivo(this.http, `${this.base}/${id}/previsao/${vigencia}/xlsx`, 'previsao.xlsx');
  }

  /** Notas de Empenho do contrato. */
  /** Grava só o Processo Financeiro (equipe ou Financeiro/DOF). */
  informarProcessoFinanceiro(id: string, processoFinanceiro: string): Observable<DetalheContrato> {
    return this.http.put<DetalheContrato>(`${this.base}/${id}/processo-financeiro`, { processo_financeiro: processoFinanceiro });
  }

  /** Pede o processo financeiro a todo o Financeiro (DOF), por e-mail e no sino. */
  pedirProcessoFinanceiro(id: string): Observable<{ destinatarios: number; pedido_em: string; pedido_por: string }> {
    return this.http.post<{ destinatarios: number; pedido_em: string; pedido_por: string }>(`${this.base}/${id}/processo-financeiro/pedido`, null);
  }

  /** Saldo remanescente e decisões de empenho do exercício. */
  orcamentoExecutivo(id: string, exercicio?: number): Observable<OrcamentoExecutivo> {
    return this.http.get<OrcamentoExecutivo>(`${this.base}/${id}/orcamento-executivo`, { params: exercicio ? { exercicio } : {} });
  }

  notas(id: string): Observable<NotaEmpenho[]> {
    return this.http.get<NotaEmpenho[]>(`${this.base}/${id}/notas-empenho`);
  }

  /** Cadastra (sem notaId) ou altera (com notaId) uma NE. */
  salvarNota(id: string, dados: { numero: string; valor_original: string }, notaId?: string): Observable<NotaEmpenho[]> {
    return notaId
      ? this.http.put<NotaEmpenho[]>(`${this.base}/${id}/notas-empenho/${notaId}`, dados)
      : this.http.post<NotaEmpenho[]>(`${this.base}/${id}/notas-empenho`, dados);
  }

  /** Registra a NE de cancelamento (abate o saldo da NE original). */
  cancelarNota(id: string, notaId: string, dados: { numero: string; valor: string; justificativa: string }): Observable<NotaEmpenho[]> {
    return this.http.post<NotaEmpenho[]>(`${this.base}/${id}/notas-empenho/${notaId}/cancelamentos`, dados);
  }

  /** Exclui uma NE nunca usada. */
  excluirNota(id: string, notaId: string): Observable<void> {
    return this.http.delete<void>(`${this.base}/${id}/notas-empenho/${notaId}`);
  }

  // --- Empresas ---
  /** Lista paginada de empresas, com busca e ordenação no servidor. */
  empresas(busca: string, ordenar: string, direcao: string, pagina: number, tamanhoPagina: number): Observable<Pagina<ResumoEmpresa>> {
    const params = new HttpParams()
      .set('busca', busca).set('ordenar', ordenar).set('direcao', direcao).set('pagina', pagina).set('tamanho_pagina', tamanhoPagina);
    return this.http.get<Pagina<ResumoEmpresa>>(`${this.base}/empresas`, { params });
  }

  /** Empresas para o seletor do cadastro de contrato. */
  opcoesEmpresas(incluirInativas = false): Observable<OpcaoEmpresa[]> {
    return this.http.get<OpcaoEmpresa[]>(`${this.base}/empresas/opcoes`, { params: { incluir_inativas: incluirInativas } });
  }

  /** Detalhe de uma empresa. */
  empresa(id: string): Observable<DetalheEmpresa> {
    return this.http.get<DetalheEmpresa>(`${this.base}/empresas/${id}`);
  }

  /** Cadastra (sem id) ou altera (com id) uma empresa. */
  salvarEmpresa(dados: GravacaoEmpresa, id?: string): Observable<DetalheEmpresa> {
    return id ? this.http.put<DetalheEmpresa>(`${this.base}/empresas/${id}`, dados) : this.http.post<DetalheEmpresa>(`${this.base}/empresas`, dados);
  }

  /** Exclui uma empresa sem contratos. */
  excluirEmpresa(id: string): Observable<void> {
    return this.http.delete<void>(`${this.base}/empresas/${id}`);
  }

  /** Cadastra (sem prepostoId) ou altera (com prepostoId) um preposto. */
  salvarPreposto(empresaId: string, dados: GravacaoPreposto, prepostoId?: string): Observable<DetalheEmpresa> {
    const url = `${this.base}/empresas/${empresaId}/prepostos`;
    return prepostoId ? this.http.put<DetalheEmpresa>(`${url}/${prepostoId}`, dados) : this.http.post<DetalheEmpresa>(url, dados);
  }

  /** Exclui um preposto. */
  excluirPreposto(empresaId: string, prepostoId: string): Observable<void> {
    return this.http.delete<void>(`${this.base}/empresas/${empresaId}/prepostos/${prepostoId}`);
  }

  // --- Painel, relatórios e modelos ---
  /** Dados do painel; só os filtros preenchidos vão na URL. */
  painel(filtros: { exercicio?: number; empresa_id?: string; contrato_id?: string }): Observable<PainelContratos> {
    let params = new HttpParams();
    for (const [chave, valor] of Object.entries(filtros)) if (valor) params = params.set(chave, valor);
    return this.http.get<PainelContratos>(`${this.base}/painel`, { params });
  }

  /** Tabela por trás de um elemento do painel (recorte + etapa), com os mesmos filtros do painel. */
  listaDoPainel(filtros: Record<string, string | number | undefined>): Observable<ListaPainel> {
    let params = new HttpParams();
    for (const [chave, valor] of Object.entries(filtros)) if (valor) params = params.set(chave, valor);
    return this.http.get<ListaPainel>(`${this.base}/painel/lista`, { params });
  }

  /** Verifica um PDF gerado pelo sistema pelo código de verificação da Folha de autenticação. */
  verificarCodigo(codigo: string): Observable<VerificacaoDocumento> {
    return this.http.get<VerificacaoDocumento>(`${this.base}/verificar-documento`, { params: new HttpParams().set('codigo', codigo) });
  }

  /** Verifica se um PDF é exatamente o gerado pelo sistema (confere o hash do arquivo). */
  verificarArquivo(arquivo: File): Observable<VerificacaoDocumento> {
    const corpo = new FormData();
    corpo.append('arquivo', arquivo);
    return this.http.post<VerificacaoDocumento>(`${this.base}/verificar-documento`, corpo);
  }

  /** Calendário de vencimentos: eventos de `de` a `ate` (até 366 dias), com os filtros preenchidos. */
  calendario(de: string, ate: string, meus: boolean, tipos: string[]): Observable<CalendarioVencimentos> {
    let params = new HttpParams().set('de', de).set('ate', ate);
    if (meus) params = params.set('meus', 'true');
    if (tipos.length) params = params.set('tipos', tipos.join(','));
    return this.http.get<CalendarioVencimentos>(`${this.base}/calendario`, { params });
  }

  /** Painel de vigências: vigência de cada contrato vigente, do que vence primeiro ao último. */
  painelVigencias(empresaId: string): Observable<PainelVigencias> {
    const params = empresaId ? new HttpParams().set('empresa_id', empresaId) : new HttpParams();
    return this.http.get<PainelVigencias>(`${this.base}/painel/vigencias`, { params });
  }

  /** Baixa o relatório da carteira (dados essenciais) com a mesma busca, filtro e ordem da tela. */
  exportarCarteira(formato: 'pdf' | 'xlsx', busca: string, meus: boolean, ordenarPor: string, direcao: 'asc' | 'desc', obParaConferir = false) {
    const params = new HttpParams({ fromObject: { formato, busca, meus: String(meus), ordenar_por: ordenarPor, direcao, ob_para_conferir: String(obParaConferir) } });
    return baixarArquivo(this.http, `${this.base}/exportar?${params.toString()}`);
  }

  /** Baixa o relatório executivo de NEs (SuperRoot). */
  relatorioNotas(formato: 'xlsx' | 'pdf') {
    return baixarArquivo(this.http, `${this.base}/relatorios/notas-empenho?formato=${formato}`);
  }

  /** Baixa a previsão orçamentária consolidada com os cenários escolhidos (SuperRoot). */
  relatorioPrevisao(parametros: Record<string, string | number | boolean>) {
    const params = new HttpParams({ fromObject: Object.fromEntries(Object.entries(parametros).map(([k, v]) => [k, String(v)])) });
    return baixarArquivo(this.http, `${this.base}/relatorios/previsao-orcamentaria?${params.toString()}`);
  }

  // --- Parâmetros do módulo ---
  /** Parâmetros atuais de Contratos (cortes de alertas, prazos, regras e limites). */
  parametros(): Observable<ParametrosContratos> {
    return this.http.get<ParametrosContratos>(`${this.base}/parametros`);
  }

  /** Grava os parâmetros (só controle total em Contratos ou SuperRoot). */
  salvarParametros(valores: ValoresParametrosContratos): Observable<ParametrosContratos> {
    return this.http.put<ParametrosContratos>(`${this.base}/parametros`, valores);
  }

  /** Modelos globais, opcionalmente de um tipo. */
  modelos(tipo?: TipoModelo, somenteAtivos = true): Observable<Modelo[]> {
    let params = new HttpParams().set('somente_ativos', somenteAtivos);
    if (tipo) params = params.set('tipo', tipo);
    return this.http.get<Modelo[]>(`${this.base}/modelos`, { params });
  }

  /** Placeholders permitidos nas máscaras da prorrogação (do SGI, digitados e condicionais). */
  placeholdersProrrogacao(): Observable<PlaceholderPortaria[]> {
    return this.http.get<PlaceholderPortaria[]>(`${this.base}/modelos/prorrogacao/placeholders`);
  }

  /** Placeholders permitidos nas máscaras de portaria. */
  placeholdersPortaria(): Observable<PlaceholderPortaria[]> {
    return this.http.get<PlaceholderPortaria[]>(`${this.base}/modelos/portaria/placeholders`);
  }

  /** Placeholders permitidos na máscara do despacho de pagamento. */
  /** Placeholders permitidos na máscara do e-mail de pagamento (OB). */
  placeholdersEmailOb(): Observable<PlaceholderPortaria[]> {
    return this.http.get<PlaceholderPortaria[]>(`${this.base}/modelos/email-ob/placeholders`);
  }

  /** Placeholders permitidos na máscara do e-mail de pendência no CADIN. */
  placeholdersEmailCadin(): Observable<PlaceholderPortaria[]> {
    return this.http.get<PlaceholderPortaria[]>(`${this.base}/modelos/email-cadin/placeholders`);
  }

  placeholdersDespacho(): Observable<PlaceholderPortaria[]> {
    return this.http.get<PlaceholderPortaria[]>(`${this.base}/modelos/despacho/placeholders`);
  }

  /** Cria (sem id) ou altera (com id) um modelo global. */
  salvarModelo(dados: unknown, id?: string): Observable<Modelo> {
    return id ? this.http.put<Modelo>(`${this.base}/modelos/${id}`, dados) : this.http.post<Modelo>(`${this.base}/modelos`, dados);
  }

  /** Exclui um modelo global. */
  excluirModelo(id: string): Observable<void> {
    return this.http.delete<void>(`${this.base}/modelos/${id}`);
  }

  // --- Diário de bordo ---
  diario(id: string): Observable<DiarioContrato> {
    return this.http.get<DiarioContrato>(`${this.base}/${id}/diario`);
  }

  /** Registro em multipart: `dados` (JSON da ocorrência) e até 5 `arquivos`. */
  registrarOcorrencia(id: string, dados: GravacaoOcorrencia, arquivos: File[] = []): Observable<OcorrenciaDiario> {
    const corpo = new FormData();
    corpo.append('dados', JSON.stringify(dados));
    for (const a of arquivos) corpo.append('arquivos', a, a.name);
    return this.http.post<OcorrenciaDiario>(`${this.base}/${id}/diario`, corpo);
  }

  /** Tira um e-mail da lista de "outros e-mails" salvos do diário do contrato (as ocorrências já registradas não mudam). */
  removerEmailSalvoDiario(id: string, emailId: number): Observable<void> {
    return this.http.delete<void>(`${this.base}/${id}/diario/emails-salvos/${emailId}`);
  }

  baixarAnexoOcorrencia(id: string, ocorrenciaId: string, anexo: { id: string; nome: string }) {
    return baixarArquivo(this.http, `${this.base}/${id}/diario/${ocorrenciaId}/anexos/${anexo.id}`, anexo.nome);
  }

  reenviarOcorrencia(id: string, ocorrenciaId: string): Observable<OcorrenciaDiario> {
    return this.http.post<OcorrenciaDiario>(`${this.base}/${id}/diario/${ocorrenciaId}/reenviar`, null);
  }

  diarioPdf(id: string, inicio?: string, fim?: string) {
    const params = new HttpParams({ fromObject: { ...(inicio ? { inicio } : {}), ...(fim ? { fim } : {}) } });
    return baixarArquivo(this.http, `${this.base}/${id}/diario/pdf?${params.toString()}`, 'diario_de_bordo.pdf');
  }

  // --- Importação por planilha XLSX (ACL `contratos` ≥ MODIFICACAO) ---
  /** Lê e valida a planilha sem gravar nada (envio multipart no campo `arquivo`). */
  previaImportacao(arquivo: File): Observable<PreviaImportacao> {
    const dados = new FormData();
    dados.append('arquivo', arquivo);
    return this.http.post<PreviaImportacao>(`${this.base}/importacao-xlsx/previa`, dados);
  }

  /** Importa o contrato da planilha (a mesma da prévia); devolve o contrato criado. */
  importarXlsx(arquivo: File): Observable<DetalheContrato> {
    const dados = new FormData();
    dados.append('arquivo', arquivo);
    return this.http.post<DetalheContrato>(`${this.base}/importacao-xlsx`, dados);
  }

  /** Baixa a planilha modelo em branco. */
  baixarModeloImportacao() {
    return baixarArquivo(this.http, `${this.base}/importacao-xlsx/modelo`, 'modelo-importacao-contrato.xlsx');
  }

  // --- Importação de checklist e formulário por XLSX (ACL `contratos` ≥ MODIFICACAO) ---
  /** Raiz das rotas: no contrato (versão inativa) ou nos modelos globais (SuperRoot). */
  private raizImportacaoModelo(tipo: 'checklist' | 'formulario', contratoId?: string): string {
    return contratoId
      ? `${this.base}/${contratoId}/${tipo === 'checklist' ? 'checklists' : 'formularios'}/importacao-xlsx`
      : `${this.base}/modelos/importacao-xlsx/${tipo}`;
  }

  /** Baixa a planilha modelo em branco do tipo pedido. */
  baixarModeloImportacaoModelo(tipo: 'checklist' | 'formulario', contratoId?: string) {
    return baixarArquivo(this.http, `${this.raizImportacaoModelo(tipo, contratoId)}/modelo`, `modelo-importacao-${tipo}.xlsx`);
  }

  /** Lê e valida a planilha sem gravar nada. */
  previaImportacaoModelo(tipo: 'checklist' | 'formulario', arquivo: File, contratoId?: string): Observable<PreviaImportacaoModelo> {
    const dados = new FormData();
    dados.append('arquivo', arquivo);
    return this.http.post<PreviaImportacaoModelo>(`${this.raizImportacaoModelo(tipo, contratoId)}/previa`, dados);
  }

  /** Grava a planilha (a mesma da prévia): versão inativa no contrato ou modelo global. */
  importarModelo(tipo: 'checklist' | 'formulario', arquivo: File, contratoId?: string): Observable<unknown> {
    const dados = new FormData();
    dados.append('arquivo', arquivo);
    return this.http.post<unknown>(this.raizImportacaoModelo(tipo, contratoId), dados);
  }

  // --- Importação do SGI (conta root) ---
  /** Lê um contrato no SGI (somente leitura) e devolve o rascunho do cadastro; nada é gravado. */
  rascunhoSgi(numero: string, senhaOrigem: string): Observable<RascunhoContratoSgi> {
    return this.http.post<RascunhoContratoSgi>(`${this.base}/migracao-sgi/rascunho`, { numero, senha_origem: senhaOrigem });
  }

  // --- Meses parciais ---
  /** Retorna a grade de meses parciais do contrato (itens contínuos × meses com fator < 1). */
  obterMesParciais(id: string): Observable<GradeMesParcial> {
    return this.http.get<GradeMesParcial>(`${this.base}/${id}/meses-parciais`);
  }

  /** Salva os overrides de quantidade para meses parciais. */
  salvarMesParciais(id: string, linhas: LinhaItemMesParcial[]): Observable<GradeMesParcial> {
    return this.http.put<GradeMesParcial>(`${this.base}/${id}/meses-parciais`, { linhas });
  }

  // --- Absorção de contrato ---
  /** Simulação da absorção: retorna contagens por grupo e avisos. Não grava nada. */
  previaAbsorcao(contratoDestinoId: string, dados: GravacaoAbsorcao): Observable<PreviaAbsorcao> {
    return this.http.post<PreviaAbsorcao>(`${this.base}/${contratoDestinoId}/absorcao/previa`, dados);
  }

  /** Executa a absorção de forma atômica. Destino precisa estar em_preparacao=true. */
  aplicarAbsorcao(contratoDestinoId: string, dados: GravacaoAbsorcao): Observable<LeituraAbsorcao> {
    return this.http.post<LeituraAbsorcao>(`${this.base}/${contratoDestinoId}/absorcao`, dados);
  }

  /** Histórico de absorções realizadas no contrato. */
  listarAbsorcoes(contratoId: string): Observable<LeituraAbsorcao[]> {
    return this.http.get<LeituraAbsorcao[]>(`${this.base}/${contratoId}/absorcao`);
  }
}
