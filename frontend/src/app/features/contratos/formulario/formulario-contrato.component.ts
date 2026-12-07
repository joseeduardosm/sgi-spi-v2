// Criado por José Eduardo Santana Martins
// Este arquivo serve para controlar o cadastro e a edição do contrato (dados, processos SEI, equipe e itens financeiros).

import { DatePipe } from '@angular/common';
import { Component, computed, inject, input, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { concatMap, forkJoin, from, last, of, switchMap } from 'rxjs';

import { AutenticacaoService } from '../../../core/autenticacao/autenticacao.service';
import { OpcaoUsuario } from '../../../core/modelos/usuario.model';
import { SeletorUsuariosComponent } from '../../../shared/componentes/seletor-usuarios/seletor-usuarios.component';
import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { formatarData } from '../../../shared/utilitarios/formatadores';
import { PIPES_FORMATACAO } from '../../../shared/utilitarios/formatadores.pipes';
import { CabecalhoModuloComponent } from '../compartilhado/cabecalho-modulo.component';
import { ContratosApiService } from '../compartilhado/contratos-api.service';
import { DetalheContrato, GravacaoContrato, ModalidadeContratacao, ModalidadeGarantia, GravacaoItem, GradeMesParcial, OpcaoEmpresa, Papel, RascunhoContratoSgi, Situacao, TipoItem } from '../compartilhado/contratos.models';
import { ExecucaoApiService } from '../compartilhado/execucao-api.service';
import { AbaMesParcialComponent } from '../detalhe/aba-meses-parciais.component';
import { PARAMETROS_DE_FABRICA } from '../compartilhado/parametros-contratos.service';
import { MESES, PAPEIS, PERIODICIDADES, paraDecimalApi, paraDecimalTela, ROTULOS_SITUACAO, ROTULOS_TIPO_ITEM } from '../compartilhado/rotulos';

import { EsqueletoComponent } from '../../../shared/componentes/esqueleto/esqueleto.component';
/** Item na lista da tela (com a marca de item já salvo). */
interface ItemEdicao extends GravacaoItem {
  /** Item já salvo: nome, tipo e faturamento não mudam. */
  salvo: boolean;
}

// Item em branco para a janela de novo item
const ITEM_VAZIO: ItemEdicao = {
  id: null,
  descricao: '',
  tipo: 'continuo',
  calcula_pro_rata: true,
  unidade_fornecimento: '',
  codigo_classe: '',
  codigo_natureza_despesa: '',
  codigo_siafisico: '',
  codigo_catmat_catser: '',
  quantidade_mensal: '',
  quantidade_total: '',
  valor_unitario: '',
  salvo: false,
};

/** Tela 2: cadastro e edição do contrato (dados, processos SEI, equipe e itens financeiros). */
@Component({
  selector: 'app-formulario-contrato',
  imports: [DatePipe, EsqueletoComponent, FormsModule, RouterLink, CabecalhoModuloComponent, SeletorUsuariosComponent, AbaMesParcialComponent, ...PIPES_FORMATACAO],
  templateUrl: './formulario-contrato.component.html',
  // Esc fecha a janela do item
  host: { '(document:keydown.escape)': 'fecharItem()' },
})
export class FormularioContratoComponent implements OnInit {
  /** Parâmetro de rota `:id` (ausente no cadastro). */
  readonly id = input<string>();

  protected readonly api = inject(ContratosApiService);
  private readonly execucao = inject(ExecucaoApiService);
  private readonly dialogos = inject(DialogosService);
  private readonly roteador = inject(Router);
  private readonly autenticacao = inject(AutenticacaoService);

  // Listas fixas para os seletores
  protected readonly papeis = PAPEIS;
  protected readonly periodicidades = PERIODICIDADES;
  protected readonly meses = MESES;
  protected readonly situacoes = Object.entries(ROTULOS_SITUACAO) as [Situacao, string][];
  protected readonly rotulosTipo = ROTULOS_TIPO_ITEM;

  // Estado da tela
  protected readonly carregando = signal(true);
  protected readonly salvando = signal(false);
  protected readonly autoSalvando = signal(false);
  protected readonly autoSalvo = signal(false);
  private autoSalvoTimer: ReturnType<typeof setTimeout> | null = null;
  protected readonly empresas = signal<OpcaoEmpresa[]>([]);
  protected readonly original = signal<DetalheContrato | null>(null);
  // Com prorrogação, as datas iniciais ficam travadas
  protected readonly execucaoGerada = signal(false);
  protected readonly superRoot = computed(() => this.autenticacao.possuiPapel('SuperRoot'));
  // Equipe, criador e SuperRoot têm os mesmos poderes: com a execução gerada, quem edita o contrato também altera os itens
  protected readonly itensBloqueados = computed(() => false);
  protected readonly datasBloqueadas = computed(() => (this.original()?.vigencias.length ?? 1) > 1);
  // Contrato lido no SGI pelo botão "Importar do SGI" (conta root): preenche o cadastro, nada foi gravado
  protected readonly rascunhoSgi = signal<RascunhoContratoSgi | null>(null);
  protected readonly cadastrandoEmpresa = signal(false);

  // Campos do cabeçalho do contrato (ligados por [(ngModel)])
  protected dados = {
    numero: '',
    empresa_id: '',
    apelido: '',
    objeto: '',
    data_inicio: '',
    vigencia_inicial_meses: 12,
    vigencia_maxima_meses: 60,
    periodicidade_meses: 1,
    mes_reajuste: new Date().getMonth() + 1,
    liberar_todas_competencias: false,
    permite_medicao_adicional: false,
    alertas_a_partir_de: null as string | null,
    sei_gestao_numero: '',
    sei_gestao_link: '',
    sei_execucao_numero: '',
    sei_execucao_link: '',
    processo_financeiro: '',
    modalidade_contratacao: '' as ModalidadeContratacao,
    exige_garantia: false,
    garantia_modalidade: '' as ModalidadeGarantia,
    garantia_percentual: null as number | string | null,
    garantia_valor: null as number | string | null,
    garantia_emissor: '',
    garantia_cnpj_emissor: '',
    garantia_apolice: '',
    situacao_forcada: null as Situacao | null,
  };
  // Um signal por papel da equipe (cada seletor de usuário guarda no máximo uma pessoa)
  protected readonly equipe: Record<Papel, ReturnType<typeof signal<OpcaoUsuario[]>>> = Object.fromEntries(
    PAPEIS.map((p) => [p.papel, signal<OpcaoUsuario[]>([])]),
  ) as Record<Papel, ReturnType<typeof signal<OpcaoUsuario[]>>>;
  /** Autoridade do despacho de pagamento (no máximo uma pessoa). */
  protected readonly autoridade = signal<OpcaoUsuario[]>([]);
  protected readonly itens = signal<ItemEdicao[]>([]);

  /** Contrato recém-criado aguardando configuração de meses parciais (null = sem modal). */
  protected readonly mesParcialPos = signal<{ contratoId: string; grade: GradeMesParcial } | null>(null);
  /** Torna-se true quando o usuário salva os meses parciais ou clica em "Pular". */
  protected readonly mesParcialDecidido = signal(false);

  // Janela do item (2 passos)
  protected readonly itemAberto = signal<{ passo: 1 | 2; indice: number | null } | null>(null);
  protected item: ItemEdicao = { ...ITEM_VAZIO };
  // Questionário do passo 1: as respostas definem o tipo e o faturamento do item (nulo = ainda sem resposta)
  protected respostas: { quantidade: 'fixa' | 'variavel' | null; faturamento: 'dias' | 'mes' | null } = { quantidade: null, faturamento: null };
  // Posição do item sendo arrastado (reordenação por arrastar e soltar)
  private arrastando: number | null = null;

  // Base mensal estimada enquanto o usuário edita os itens
  protected readonly baseMensal = computed(() =>
    this.itens().filter((i) => i.tipo === 'continuo').reduce((t, i) => t + this.numero(i.quantidade_mensal) * this.numero(i.valor_unitario), 0),
  );

  /** Carrega empresas e, na edição, o contrato e a situação da execução (em paralelo). */
  ngOnInit(): void {
    const id = this.id();
    // Contrato novo: a vigência máxima já vem com o padrão dos parâmetros de Contratos (se a pessoa ainda não mexeu no campo)
    if (!id) this.api.parametros().subscribe({ next: (p) => { if (this.dados.vigencia_maxima_meses === PARAMETROS_DE_FABRICA.vigencia_maxima_padrao_meses) this.dados.vigencia_maxima_meses = p.vigencia_maxima_padrao_meses; }, error: () => undefined });
    forkJoin({
      empresas: this.api.opcoesEmpresas(true),
      contrato: id ? this.api.consultar(id) : of(null),
      execucao: id ? this.execucao.painel(id) : of(null),
    }).subscribe({
      next: ({ empresas, contrato, execucao }) => {
        this.empresas.set(empresas);
        this.execucaoGerada.set(!!execucao?.geradas);
        const rascunho = (history.state?.rascunhoSgi ?? null) as RascunhoContratoSgi | null;
        if (contrato && !contrato.permissoes.pode_editar && !contrato.permissoes.pode_editar_processo_financeiro) {
          this.dialogos.mostrarErro(new Error('Você não pode editar este contrato.'), 'Sem permissão');
          void this.roteador.navigate(['/contratos', contrato.id]);
          return;
        }
        if (contrato) this.preencher(contrato);
        else if (rascunho) this.preencherRascunho(rascunho);
        else this.sugerirNumero();
        this.carregando.set(false);
      },
      error: (e) => {
        this.carregando.set(false);
        this.dialogos.mostrarErro(e, 'Não foi possível carregar o contrato');
      },
    });
  }

  /** Financeiro (DOF) sem edição do contrato: só o Processo Financeiro fica aberto. */
  protected readonly somenteProcesso = computed(() => {
    const c = this.original();
    return !!c && !c.permissoes.pode_editar && c.permissoes.pode_editar_processo_financeiro;
  });
  protected readonly pedindoProcesso = signal(false);
  /** Último pedido ao DOF (legenda do campo): vem do contrato e se atualiza quando um novo pedido é enviado. */
  protected readonly ultimoPedido = signal<{ em: string; por: string } | null>(null);

  /** Manda o pedido do processo financeiro a todo o Financeiro (DOF): e-mail e aviso no sino com o link desta tela. */
  protected async pedirProcesso(): Promise<void> {
    const c = this.original();
    if (!c) return;
    const ok = await this.dialogos.confirmar({
      titulo: 'Pedir o processo financeiro ao DOF?',
      mensagem: `Todo o Financeiro (DOF) recebe um e-mail e um aviso no sino pedindo para preencher o Processo Financeiro do contrato ${c.numero}.`,
      rotuloConfirmar: 'Enviar pedido',
    });
    if (!ok) return;
    this.pedindoProcesso.set(true);
    this.api.pedirProcessoFinanceiro(c.id).subscribe({
      next: (r) => { this.pedindoProcesso.set(false); this.ultimoPedido.set({ em: r.pedido_em, por: r.pedido_por }); this.dialogos.avisar('Pedido enviado', `${r.destinatarios} pessoa(s) do Financeiro receberam o pedido.`); },
      error: (e) => { this.pedindoProcesso.set(false); this.dialogos.mostrarErro(e, 'Não foi possível enviar o pedido'); },
    });
  }

  /** Preenche o formulário com o contrato carregado (valores no formato brasileiro). */
  private preencher(c: DetalheContrato): void {
    this.original.set(c);
    this.ultimoPedido.set(c.processo_financeiro_pedido_em ? { em: c.processo_financeiro_pedido_em, por: c.processo_financeiro_pedido_por ?? '' } : null);
    this.dados = {
      numero: c.numero, empresa_id: c.empresa.id, apelido: c.apelido, objeto: c.objeto, data_inicio: c.data_inicio,
      vigencia_inicial_meses: c.vigencia_inicial_meses, vigencia_maxima_meses: c.vigencia_maxima_meses,
      periodicidade_meses: c.periodicidade_meses, mes_reajuste: c.mes_reajuste, liberar_todas_competencias: c.liberar_todas_competencias, permite_medicao_adicional: c.permite_medicao_adicional, alertas_a_partir_de: c.alertas_a_partir_de, sei_gestao_numero: c.sei_gestao_numero,
      sei_gestao_link: c.sei_gestao_link, sei_execucao_numero: c.sei_execucao_numero, sei_execucao_link: c.sei_execucao_link,
      processo_financeiro: c.processo_financeiro ?? '', situacao_forcada: c.situacao_forcada,
      modalidade_contratacao: c.modalidade_contratacao ?? '', exige_garantia: c.exige_garantia ?? false, garantia_modalidade: c.garantia_modalidade ?? '',
      garantia_percentual: c.garantia_percentual ?? null, garantia_valor: c.garantia_valor ?? null, garantia_emissor: c.garantia_emissor ?? '',
      garantia_cnpj_emissor: c.garantia_cnpj_emissor ?? '', garantia_apolice: c.garantia_apolice ?? '',
    };
    for (const membro of c.equipe) {
      this.equipe[membro.papel].set([{ id: membro.usuario_id, login: membro.login, nome_completo: membro.nome, cargo: '', ativo: true }]);
    }
    const a = c.autoridade_despacho;
    this.autoridade.set(a ? [{ id: a.id, login: '', nome_completo: a.nome, cargo: a.cargo, ativo: true }] : []);
    this.itens.set(
      c.itens.map((i) => ({
        id: i.id, descricao: i.descricao, tipo: i.tipo, calcula_pro_rata: i.calcula_pro_rata, unidade_fornecimento: i.unidade_fornecimento ?? '',
        codigo_classe: i.codigo_classe, codigo_natureza_despesa: i.codigo_natureza_despesa, codigo_siafisico: i.codigo_siafisico, codigo_catmat_catser: i.codigo_catmat_catser,
        quantidade_mensal: paraDecimalTela(i.quantidade_mensal),
        // Para sob demanda, a quantidade total da vigência inicial é o teto original do item
        quantidade_total: i.tipo === 'sob_demanda' ? paraDecimalTela(i.quantidade_original) : '',
        valor_unitario: paraDecimalTela(i.valor_unitario), salvo: true,
      })),
    );
  }

  /** Preenche o cadastro com o contrato lido no SGI (itens como novos; a UF não existe lá e fica em branco). */
  private preencherRascunho(r: RascunhoContratoSgi): void {
    this.rascunhoSgi.set(r);
    this.dados = {
      numero: r.numero, empresa_id: r.empresa.id ?? '', apelido: r.apelido, objeto: r.objeto, data_inicio: r.data_inicio,
      vigencia_inicial_meses: r.vigencia_inicial_meses, vigencia_maxima_meses: r.vigencia_maxima_meses, periodicidade_meses: r.periodicidade_meses,
      mes_reajuste: r.mes_reajuste, liberar_todas_competencias: false, permite_medicao_adicional: false, alertas_a_partir_de: null, sei_gestao_numero: r.sei_gestao_numero, sei_gestao_link: r.sei_gestao_link,
      sei_execucao_numero: r.sei_execucao_numero, sei_execucao_link: r.sei_execucao_link, processo_financeiro: '', situacao_forcada: null,
      modalidade_contratacao: '' as ModalidadeContratacao, exige_garantia: false, garantia_modalidade: '' as ModalidadeGarantia, garantia_percentual: null as number | string | null, garantia_valor: null as number | string | null, garantia_emissor: '', garantia_cnpj_emissor: '', garantia_apolice: '',
    };
    for (const membro of r.equipe) {
      this.equipe[membro.papel].set([{ id: membro.usuario_id, login: membro.login, nome_completo: membro.nome, cargo: '', ativo: true }]);
    }
    this.itens.set(
      r.itens.map((i) => ({
        id: null, descricao: i.descricao, tipo: i.tipo, calcula_pro_rata: i.calcula_pro_rata, unidade_fornecimento: '',
        codigo_classe: i.codigo_classe, codigo_natureza_despesa: i.codigo_natureza_despesa, codigo_siafisico: i.codigo_siafisico,
        codigo_catmat_catser: i.codigo_catmat_catser, quantidade_mensal: paraDecimalTela(i.quantidade_mensal),
        quantidade_total: i.tipo === 'sob_demanda' ? paraDecimalTela(i.quantidade_total) : '', valor_unitario: paraDecimalTela(i.valor_unitario),
        salvo: false,
      })),
    );
    // O rascunho não fica no histórico: recarregar a página volta ao cadastro em branco
    history.replaceState({ ...history.state, rascunhoSgi: null }, '');
  }

  /** Cadastra a empresa do SGI (e os prepostos ativos) e a escolhe no formulário. O contrato continua sem salvar. */
  protected cadastrarEmpresaSgi(): void {
    const r = this.rascunhoSgi();
    if (!r || r.empresa.id) return;
    this.cadastrandoEmpresa.set(true);
    const e = r.empresa;
    this.api.salvarEmpresa({ cnpj: e.cnpj, razao_social: e.razao_social, nome_fantasia: e.nome_fantasia, endereco: e.endereco, ativa: true }).pipe(
      switchMap((empresa) =>
        r.prepostos.length
          ? from(r.prepostos).pipe(concatMap((p) => this.api.salvarPreposto(empresa.id, { ...p, ativo: true, representante_legal: false })), last())
          : of(empresa),
      ),
      switchMap((empresa) => forkJoin({ empresa: of(empresa), opcoes: this.api.opcoesEmpresas(true) })),
    ).subscribe({
      next: ({ empresa, opcoes }) => {
        this.cadastrandoEmpresa.set(false);
        this.empresas.set(opcoes);
        this.dados.empresa_id = empresa.id;
        this.rascunhoSgi.set({ ...r, empresa: { ...e, id: empresa.id } });
      },
      error: (erro) => {
        this.cadastrandoEmpresa.set(false);
        this.dialogos.mostrarErro(erro, 'Não foi possível cadastrar a empresa');
      },
    });
  }

  // Último número sugerido: um número digitado pelo usuário (qualquer formato) não é sobrescrito
  private numeroSugerido = '';

  /** No cadastro, sugere o próximo número NNN/AAAA do ano da data inicial, se o campo estiver vazio ou com a sugestão anterior. */
  protected sugerirNumero(): void {
    if (this.original()) return;
    if (this.dados.numero.trim() && this.dados.numero !== this.numeroSugerido) return;
    const ano = this.dados.data_inicio ? Number(this.dados.data_inicio.slice(0, 4)) : new Date().getFullYear();
    this.api.proximoNumero(ano).subscribe((r) => (this.dados.numero = this.numeroSugerido = r.numero));
  }

  /** Data final prevista (início + vigência inicial − 1 dia), calculada em UTC. */
  protected dataFinal(): string {
    return this.fimDoPrazo(this.dados.vigencia_inicial_meses);
  }

  /** Data-limite com todas as prorrogações possíveis (início + vigência máxima − 1 dia). */
  protected dataLimite(): string {
    return this.fimDoPrazo(this.dados.vigencia_maxima_meses);
  }

  /** Fim de um prazo em meses a partir da data inicial (início + meses − 1 dia), calculado em UTC. */
  private fimDoPrazo(meses: number | null | undefined): string {
    if (!this.dados.data_inicio || !meses) return '—';
    const [ano, mes, dia] = this.dados.data_inicio.split('-').map(Number);
    const alvo = new Date(Date.UTC(ano, mes - 1 + Number(meses), 1));
    // Último dia do mês de destino: evita datas inválidas como 31/02
    const ultimo = new Date(Date.UTC(alvo.getUTCFullYear(), alvo.getUTCMonth() + 1, 0)).getUTCDate();
    alvo.setUTCDate(Math.min(dia, ultimo));
    alvo.setUTCDate(alvo.getUTCDate() - 1);
    return formatarData(alvo.toISOString().slice(0, 10));
  }

  /** Texto digitado (formato brasileiro) como número; inválido vira 0. */
  protected numero(valor: string | number): number {
    const n = Number(paraDecimalApi(valor));
    return Number.isFinite(n) ? n : 0;
  }

  /** Valor global estimado da vigência atual (contínuos × meses + sob demanda × teto). */
  protected valorGlobal(): number {
    return this.itens().reduce((t, i) => t + this.quantidadeTotal(i) * this.numero(i.valor_unitario), 0);
  }

  /** Meses da vigência atual (na edição) ou da vigência inicial digitada (no cadastro). */
  protected mesesVigencia(): number {
    return this.original()?.vigencias.at(-1)?.meses ?? Number(this.dados.vigencia_inicial_meses || 0);
  }

  /** Quantidade total da vigência: contínuo = qtd. mensal × meses; sob demanda = limite digitado. */
  protected quantidadeTotal(i: GravacaoItem): number {
    return i.tipo === 'continuo' ? this.numero(i.quantidade_mensal) * this.mesesVigencia() : this.numero(i.quantidade_total);
  }

  // --- Itens ---
  /** Abre a janela de item no passo 1 (nome, tipo e faturamento). */
  protected novoItem(): void {
    this.item = { ...ITEM_VAZIO };
    // Item novo começa sem resposta: a pessoa precisa responder, não herdar um padrão sem perceber
    this.respostas = { quantidade: null, faturamento: null };
    this.itemAberto.set({ passo: 1, indice: null });
  }

  /** Abre um item existente; itens já salvos vão direto ao passo 2 (nome/tipo não mudam). */
  protected editarItem(indice: number): void {
    this.item = { ...this.itens()[indice] };
    // Item ainda não salvo volta ao passo 1 com as respostas que levaram ao tipo e ao faturamento dele
    this.respostas = { quantidade: this.item.tipo === 'continuo' ? 'fixa' : 'variavel', faturamento: this.item.calcula_pro_rata ? 'dias' : 'mes' };
    this.itemAberto.set({ passo: 1, indice });
  }

  /** Grava a resposta do questionário e traduz para o tipo (contínuo/sob demanda) e o faturamento (pró-rata/integral). */
  protected responder(pergunta: 'quantidade' | 'faturamento', valor: 'fixa' | 'variavel' | 'dias' | 'mes'): void {
    if (pergunta === 'quantidade') {
      this.respostas.quantidade = valor as 'fixa' | 'variavel';
      this.item.tipo = valor === 'fixa' ? 'continuo' : 'sob_demanda';
    } else {
      this.respostas.faturamento = valor as 'dias' | 'mes';
      this.item.calcula_pro_rata = valor === 'dias';
    }
  }

  /** As duas perguntas respondidas: o tipo e o faturamento estão definidos. */
  protected respondido(): boolean {
    return this.respostas.quantidade !== null && this.respostas.faturamento !== null;
  }

  /** Avança para o passo 2 (códigos, quantidades e preço). */
  protected continuarItem(): void {
    if (!this.item.descricao.trim() || !this.item.unidade_fornecimento.trim() || !this.respondido()) return;
    this.itemAberto.update((a) => (a ? { ...a, passo: 2 } : a));
  }

  /** Confirma o item na lista (novo no fim ou substituindo o editado). A gravação é no "Salvar". */
  protected concluirItem(): void {
    const aberto = this.itemAberto();
    if (!aberto) return;
    const lista = [...this.itens()];
    if (aberto.indice === null) lista.push({ ...this.item });
    else lista[aberto.indice] = { ...this.item };
    this.itens.set(lista);
    this.itemAberto.set(null);
  }

  /** Fecha a janela do item sem aplicar. */
  protected fecharItem(): void {
    this.itemAberto.set(null);
  }

  /** Todos os campos obrigatórios do passo 2 preenchidos. */
  protected itemCompleto(): boolean {
    const i = this.item;
    const codigos = [i.codigo_classe, i.codigo_natureza_despesa, i.codigo_siafisico, i.codigo_catmat_catser].every((c) => c.trim());
    const qtdTotal = this.numero(i.quantidade_total);
    const qtdMensal = this.numero(i.quantidade_mensal);
    // Para sob demanda: total deve ser >= mensal (não faz sentido consumir X/mês com total < X)
    const quantidades = i.tipo === 'continuo' ? qtdMensal > 0 : qtdTotal > 0 && qtdTotal >= qtdMensal;
    // A UF também é exigida aqui: itens antigos (sem UF) precisam recebê-la ao serem editados
    return codigos && quantidades && !!i.unidade_fornecimento.trim() && i.valor_unitario !== '' && this.casasValidas(i.valor_unitario) && this.numero(i.valor_unitario) >= 0;
  }

  /** Remove o item da lista (pede confirmação se ele já estava salvo). */
  protected async removerItem(indice: number): Promise<void> {
    const item = this.itens()[indice];
    if (item.salvo) {
      const ok = await this.dialogos.confirmar({
        titulo: `Excluir o item "${item.descricao}"?`,
        mensagem: 'O item será removido quando você salvar o contrato.',
        rotuloConfirmar: 'Excluir item',
      });
      if (!ok) return;
    }
    this.itens.update((l) => l.filter((_, i) => i !== indice));
  }

  /** Sobe ou desce o item na lista (botões ▲/▼). */
  protected mover(indice: number, deslocamento: number): void {
    const destino = indice + deslocamento;
    const lista = [...this.itens()];
    if (destino < 0 || destino >= lista.length) return;
    [lista[indice], lista[destino]] = [lista[destino], lista[indice]];
    this.itens.set(lista);
  }

  /** Início do arrastar: guarda a posição do item. */
  protected aoArrastar(indice: number): void {
    this.arrastando = indice;
  }

  /** Soltar: tira o item da posição antiga e o insere na nova. */
  protected aoSoltar(indice: number): void {
    if (this.arrastando === null || this.arrastando === indice) return;
    const lista = [...this.itens()];
    const [movido] = lista.splice(this.arrastando, 1);
    lista.splice(indice, 0, movido);
    this.itens.set(lista);
    this.arrastando = null;
  }

  /** Preço unitário: até 9 dígitos inteiros e 9 casas decimais (como a API e o banco). */
  protected casasValidas(valor: string | number): boolean {
    return /^\d{1,9}(\.\d{1,9})?$/.test(paraDecimalApi(valor).trim());
  }

  /** Texto do tipo de item. */
  protected tipoItem(tipo: TipoItem): string {
    return this.rotulosTipo[tipo];
  }

  // --- Gravação ---
  /** Auto-save no blur de campo (somente em modo edição, formulário válido). */
  protected aoSairCampo(): void {
    if (!this.original() || this.somenteProcesso() || this.salvando() || this.autoSalvando()) return;
    this.salvar(true);
  }

  /** Monta o corpo no formato da API e cadastra ou altera o contrato. */
  protected salvar(auto = false): void {
    const original = this.original();
    // Financeiro (DOF): grava só o processo financeiro (não disponível no auto-save)
    if (!auto && this.somenteProcesso() && original) {
      this.salvando.set(true);
      this.api.informarProcessoFinanceiro(original.id, this.dados.processo_financeiro.trim()).subscribe({
        next: () => void this.roteador.navigate(['/contratos', original.id]),
        error: (e) => { this.salvando.set(false); this.dialogos.mostrarErro(e, 'Não foi possível salvar o processo financeiro'); },
      });
      return;
    }
    const corpo: GravacaoContrato = {
      ...this.dados,
      autoridade_despacho_id: this.autoridade()[0]?.id ?? null,
      vigencia_inicial_meses: Number(this.dados.vigencia_inicial_meses),
      vigencia_maxima_meses: Number(this.dados.vigencia_maxima_meses),
      periodicidade_meses: Number(this.dados.periodicidade_meses),
      mes_reajuste: Number(this.dados.mes_reajuste),
      liberar_todas_competencias: !!this.dados.liberar_todas_competencias,
      permite_medicao_adicional: !!this.dados.permite_medicao_adicional,
      alertas_a_partir_de: this.dados.alertas_a_partir_de || null,
      situacao_forcada: this.dados.situacao_forcada || null,
      // Equipe: o id da pessoa escolhida em cada papel (ou null)
      equipe: Object.fromEntries(PAPEIS.map((p) => [p.papel, this.equipe[p.papel]()[0]?.id ?? null])),
      itens: this.itens().map((i) => ({
        id: i.id, descricao: i.descricao.trim(), tipo: i.tipo, calcula_pro_rata: i.calcula_pro_rata,
        unidade_fornecimento: i.unidade_fornecimento.trim(), codigo_classe: i.codigo_classe.trim(),
        codigo_natureza_despesa: i.codigo_natureza_despesa.trim(), codigo_siafisico: i.codigo_siafisico.trim(),
        codigo_catmat_catser: i.codigo_catmat_catser.trim(), quantidade_mensal: paraDecimalApi(i.quantidade_mensal),
        quantidade_total: i.tipo === 'sob_demanda' ? paraDecimalApi(i.quantidade_total) : '0', valor_unitario: paraDecimalApi(i.valor_unitario),
      })),
      // Na alteração, a versão lida garante que ninguém salvou por cima (senão a API responde 409)
      versao: original?.versao ?? null,
    };
    // Auto-save: só altera (não cria), não navega, mostra indicador "Salvo ✓"
    if (auto && original) {
      this.autoSalvando.set(true);
      this.api.alterar(original.id, corpo).subscribe({
        next: (contrato) => {
          this.autoSalvando.set(false);
          this.autoSalvo.set(true);
          this.original.set(contrato);
          if (this.autoSalvoTimer !== null) clearTimeout(this.autoSalvoTimer);
          this.autoSalvoTimer = setTimeout(() => this.autoSalvo.set(false), 3000);
        },
        error: () => this.autoSalvando.set(false),
      });
      return;
    }
    this.salvando.set(true);
    const requisicao = original ? this.api.alterar(original.id, corpo) : this.api.criar(corpo);
    requisicao.pipe(
      switchMap((contrato) => {
        // Edição: vai direto para o detalhe
        if (original) return of({ contrato, grade: null as GradeMesParcial | null });
        // Criação: consulta meses parciais antes de redirecionar
        return this.api.obterMesParciais(contrato.id).pipe(
          switchMap((grade) => of({ contrato, grade })),
        );
      }),
    ).subscribe({
      next: ({ contrato, grade }) => {
        this.salvando.set(false);
        if (grade && grade.meses.length > 0) {
          // Contrato com meses parciais: exibe modal antes de redirecionar
          this.mesParcialDecidido.set(false);
          this.mesParcialPos.set({ contratoId: contrato.id, grade });
        } else {
          void this.roteador.navigate(['/contratos', contrato.id]);
        }
      },
      error: (e) => {
        this.salvando.set(false);
        this.dialogos.mostrarErro(e, 'Não foi possível salvar o contrato');
      },
    });
  }

  /** Fecha o modal de meses parciais e vai para o detalhe do contrato. */
  protected irParaContrato(): void {
    const pos = this.mesParcialPos();
    if (pos) void this.roteador.navigate(['/contratos', pos.contratoId]);
  }
}
