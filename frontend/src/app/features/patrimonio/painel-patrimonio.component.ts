// Criado por José Eduardo Santana Martins
// Este arquivo serve para o painel gerencial do Patrimônio: indicadores, gráfico por andar/sala/setor/grupo, bens fora de garantia e exportação.
import { DatePipe } from '@angular/common';
import { Component, computed, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';

import { GraficoComponent, SerieGrafico } from '../../shared/componentes/grafico/grafico.component';
import { DialogosService } from '../../shared/servicos/dialogos.service';
import { PIPES_FORMATACAO } from '../../shared/utilitarios/formatadores.pipes';
import { CabecalhoPatrimonioComponent } from './cabecalho-patrimonio.component';
import { PatrimonioApiService } from './patrimonio-api.service';
import { Agrupamento, Bem, ItemFeed, PainelPatrimonio, ROTULOS_CONSERVACAO, ROTULOS_GARANTIA, ROTULOS_SITUACAO } from './patrimonio.models';

import { EsqueletoComponent } from '../../shared/componentes/esqueleto/esqueleto.component';
type ColunaBem = 'chapa' | 'serie' | 'descricao' | 'sala' | 'situacao' | 'conservacao' | 'valor';
const ROTULOS_AGRUPAMENTO: Record<Agrupamento, string> = { andar: 'Andar', sala: 'Sala', setor: 'Setor', grupo: 'Grupo de material' };

@Component({
  selector: 'app-painel-patrimonio',
  imports: [EsqueletoComponent, FormsModule, RouterLink, DatePipe, ...PIPES_FORMATACAO, GraficoComponent, CabecalhoPatrimonioComponent],
  template: `
    <app-cabecalho-patrimonio titulo="Painel do Patrimônio" descricao="Quantidade e valor por andar, sala, setor ou grupo, e os bens fora de garantia." />

    <!-- Seletor de abas: Painel / Feed -->
    <nav class="pat-abas" role="tablist" aria-label="Visualizações do painel">
      <button role="tab" [attr.aria-selected]="aba() === 'painel'" class="pat-aba" [class.ativa]="aba() === 'painel'" (click)="mudarAba('painel')">Painel</button>
      <button role="tab" [attr.aria-selected]="aba() === 'feed'" class="pat-aba" [class.ativa]="aba() === 'feed'" (click)="mudarAba('feed')">Feed de acontecimentos</button>
    </nav>

    @if (aba() === 'feed') {
      <!-- ── FEED ─────────────────────────────────────────────────────────── -->
      <section class="painel-gestao patrimonio">
        <div class="pat-barra">
          <div class="campo"><label for="pf-dias">Período</label>
            <select id="pf-dias" [(ngModel)]="diasFeed" (ngModelChange)="carregarFeed()">
              <option [value]="7">Últimos 7 dias</option>
              <option [value]="30">Últimos 30 dias</option>
              <option [value]="60">Últimos 60 dias</option>
              <option [value]="90">Últimos 90 dias</option>
            </select></div>
        </div>

        @if (carregandoFeed()) { <app-esqueleto tipo="lista" [linhas]="8" /> }
        @else if (feed().length === 0) { <p class="estado-vazio">Nenhum acontecimento nos últimos {{ diasFeed }} dias.</p> }
        @else {
          <ul class="pat-feed-lista">
            @for (item of feed(); track item.id) {
              <li class="pat-feed-item">
                <span class="pat-feed-icone" [title]="item.tipo">{{ item.icone }}</span>
                <div class="pat-feed-corpo">
                  <div class="pat-feed-topo">
                    <span class="pat-feed-titulo">{{ item.titulo }}</span>
                    @if (item.bem_chapa || item.bem_descricao) {
                      <span class="pat-feed-bem">
                        @if (item.bem_id) { <a [routerLink]="['/patrimonio/bens', item.bem_id]">{{ item.bem_chapa ?? item.bem_descricao }}</a> }
                        @else { {{ item.bem_chapa ?? item.bem_descricao }} }
                      </span>
                    }
                  </div>
                  @if (item.descricao) { <p class="pat-feed-descricao">{{ item.descricao }}</p> }
                  <div class="pat-feed-meta">
                    <span class="pat-feed-autor">{{ item.autor_nome }}</span>
                    <span class="pat-feed-data">{{ item.ocorrido_em | date: 'dd/MM/yyyy HH:mm' }}</span>
                    @if (item.bem_grupo) { <span class="pat-feed-grupo">{{ item.bem_grupo }}</span> }
                  </div>
                </div>
              </li>
            }
          </ul>
        }
      </section>
    } @else {
    <!-- ── PAINEL (existente) ────────────────────────────────────────────── -->
    <section class="painel-gestao patrimonio">
      <div class="pat-barra">
        <div class="campo"><label for="pn-agrupar">Agrupar por</label>
          <select id="pn-agrupar" name="agrupar" [(ngModel)]="agrupar" (ngModelChange)="carregar()">@for (a of agrupamentos; track a[0]) { <option [value]="a[0]">{{ a[1] }}</option> }</select></div>
        <div class="campo"><label for="pn-metrica">Mostrar</label>
          <select id="pn-metrica" name="metrica" [ngModel]="metrica()" (ngModelChange)="metrica.set($event)"><option value="quantidade">Quantidade</option><option value="valor">Valor atual</option></select></div>
        <div class="campo"><label for="pn-situacao">Situação</label>
          <select id="pn-situacao" name="situacao" [(ngModel)]="situacao" (ngModelChange)="carregar()"><option value="">Todas</option>@for (s of situacoes; track s[0]) { @if (s[0] !== 'baixado') { <option [value]="s[0]">{{ s[1] }}</option> } }</select></div>
        <div class="campo"><label for="pn-conservacao">Conservação</label>
          <select id="pn-conservacao" name="conservacao" [(ngModel)]="conservacao" (ngModelChange)="carregar()"><option value="">Todas</option>@for (c of conservacoes; track c[0]) { <option [value]="c[0]">{{ c[0] }} · {{ c[1] }}</option> }</select></div>
        <div class="campo"><label for="pn-garantia">Garantia</label>
          <select id="pn-garantia" name="garantia" [(ngModel)]="garantia" (ngModelChange)="carregar()"><option value="">Todas</option>@for (g of garantias; track g[0]) { <option [value]="g[0]">{{ g[1] }}</option> }</select></div>
        <span class="espacador"></span>
        <button type="button" class="acao-secundaria acao-pequena" (click)="exportar('painel', 'xlsx')">Excel</button>
        <button type="button" class="acao-secundaria acao-pequena" (click)="exportar('painel', 'pdf')">PDF</button>
      </div>

      @if (painel(); as p) {
        <div class="pat-cards-header">
          <div class="pat-card-header"><b>{{ p.indicadores.bens_cadastrados_hoje }}</b><span>Cadastrados hoje</span></div>
          <div class="pat-card-header"><b>{{ p.indicadores.bens_atualizados_hoje }}</b><span>Atualizados hoje</span></div>
          <div class="pat-card-header destaque"><b>{{ p.indicadores.total_bens }}</b><span>Total de bens</span></div>
          <div class="pat-card-header" [class.alerta]="p.indicadores.movimentacoes_pendentes > 0"><b>{{ p.indicadores.movimentacoes_pendentes }}</b><span>Movimentações pendentes</span></div>
          <div class="pat-card-header"><b>{{ p.indicadores.movimentacoes_aprovadas }}</b><span>Movimentações aprovadas</span></div>
          <div class="pat-card-header sucesso"><b>{{ p.indicadores.movimentacoes_realizadas }}</b><span>Movimentações realizadas</span></div>
        </div>
        <div class="pat-indicadores">
          <div><b>{{ p.indicadores.total_bens }}</b><span>Bens</span></div>
          <div><b>{{ p.indicadores.valor_aquisicao | moeda }}</b><span>Valor de aquisição</span></div>
          <div><b>{{ p.indicadores.valor_atual | moeda }}</b><span>Valor atual</span></div>
          <div class="alerta"><b>{{ p.indicadores.fora_garantia }}</b><span>Fora de garantia</span></div>
          <div><b>{{ p.indicadores.aguardando_baixa }}</b><span>Inservíveis e extraviados aguardando baixa</span></div>
          <div class="alerta"><b>{{ p.indicadores.solicitacoes_pendentes }}</b><span>Solicitações aguardando aprovação</span></div>
          <div><b>{{ p.indicadores.dados_contabeis_pendentes }}</b><span>Dados contábeis pendentes</span></div>
          <div><b>{{ p.indicadores.movimentacoes_em_aberto }}</b><span>Movimentações em aberto</span></div>
        </div>

        <h3 class="pat-subtitulo">{{ metrica() === 'valor' ? 'Valor atual' : 'Quantidade de bens' }} por {{ rotulosAgrupamento[p.agrupar_por].toLowerCase() }}</h3>
        @if (p.grupos.length) {
          @defer (on idle) { <app-grafico tipo="bar" [horizontal]="true" [rotulos]="rotulos()" [series]="series()" [formato]="metrica() === 'valor' ? 'moeda' : 'numero'" [semLegenda]="true"
                       [altura]="alturaGrafico()" [clicavel]="true" (itemClicado)="abrirGrupoPorIndice($event)" [titulo]="'Bens por ' + rotulosAgrupamento[p.agrupar_por].toLowerCase()" /> } @placeholder { <app-esqueleto tipo="cartao" /> }
          <p class="pat-dica">Toque numa barra do gráfico ou numa linha da tabela para listar os bens do grupo.</p>
          <div class="tabela-gestao-envoltorio"><table class="tabela-gestao">
            <thead><tr><th>{{ rotulosAgrupamento[p.agrupar_por] }}</th><th class="num">Bens</th><th class="num">Valor atual</th></tr></thead>
            <tbody>@for (g of p.grupos; track g.chave) {
              <tr class="pat-linha-clicavel" (click)="abrirGrupo(g.chave, g.rotulo)" [class.ativa]="grupoAberto()?.chave === g.chave"><td>{{ g.rotulo }}</td><td class="num">{{ g.quantidade }}</td><td class="num">{{ g.valor | moeda }}</td></tr>
            }</tbody></table></div>
          @if (grupoAberto(); as ga) {
            <div class="pat-painel-acao" id="pat-bens-grupo"><strong>{{ ga.rotulo }}: {{ bensGrupo().length }} bem(ns)</strong>
              <div class="tabela-gestao-envoltorio"><table class="tabela-gestao">
                <thead><tr>
                  @for (c of colunasBens; track c.id) {
                    <th [class.num]="c.direita" [attr.aria-sort]="sentido(c.id)"><button type="button" class="ordenar-coluna" [class.ativa]="ordem().coluna === c.id" [title]="'Ordenar por ' + c.rotulo.toLowerCase()" (click)="ordenar(c.id)">{{ c.rotulo }}<span aria-hidden="true">{{ ordem().coluna === c.id ? (ordem().direcao === 'asc' ? '▲' : '▼') : '↕' }}</span></button></th>
                  }
                </tr></thead>
                <tbody>@for (b of bensOrdenados(); track b.id) {
                  <tr><td class="texto-codigo"><a [routerLink]="['/patrimonio/bens', b.id]">{{ b.rotulo }}</a></td><td class="texto-codigo">{{ b.numero_serie ?? '—' }}</td><td>{{ b.descricao }}</td><td>{{ b.sala_rotulo }}</td>
                    <td>{{ situacoesRotulo[b.situacao] }}</td><td class="num">{{ b.conservacao }}</td><td class="num">{{ b.valor_atual === null ? '—' : (b.valor_atual | moeda) }}</td></tr>
                } @empty { <tr><td colspan="7" class="estado-vazio">Nenhum bem neste grupo.</td></tr> }</tbody></table></div></div>
          }
        } @else { <p class="estado-vazio">Sem bens para os filtros escolhidos.</p> }

        <h3 class="pat-subtitulo">Bens fora de garantia ({{ p.fora_garantia.length }})
          <button type="button" class="acao-secundaria acao-pequena" (click)="exportar('fora-garantia', 'xlsx')">Excel</button>
          <button type="button" class="acao-secundaria acao-pequena" (click)="exportar('fora-garantia', 'pdf')">PDF</button></h3>
        @if (p.vencendo_90_dias.length) {
          <div class="pat-aviso"><strong>{{ p.vencendo_90_dias.length }} bem(ns) com a garantia vencendo nos próximos 90 dias:</strong>
            @for (b of p.vencendo_90_dias; track b.id) { <a [routerLink]="['/patrimonio/bens', b.id]">{{ b.rotulo }} ({{ b.dias }} dia(s))</a> }</div>
        }
        <div class="tabela-gestao-envoltorio"><table class="tabela-gestao">
          <thead><tr><th>Chapa</th><th>Descrição</th><th>Sala</th><th>Fim da garantia</th></tr></thead>
          <tbody>@for (b of p.fora_garantia; track b.id) {
            <tr><td><a [routerLink]="['/patrimonio/bens', b.id]">{{ b.rotulo }}</a></td><td>{{ b.descricao }}</td><td>{{ b.sala }}</td><td>{{ b.fim_garantia | date: 'dd/MM/yyyy' }}</td></tr>
          } @empty { <tr><td colspan="4" class="estado-vazio">Nenhum bem fora de garantia.</td></tr> }</tbody></table></div>

        @if (p.contabeis_pendentes.length) {
          <h3 class="pat-subtitulo">Dados contábeis pendentes ({{ p.contabeis_pendentes.length }})</h3>
          <p class="pat-dica">Entram na contagem, mas ficam fora dos totais de valor.</p>
          <ul class="pat-lista-itens">@for (b of p.contabeis_pendentes; track b.id) { <li><div><a [routerLink]="['/patrimonio/bens', b.id]"><strong>{{ b.rotulo }}</strong></a> <span>{{ b.descricao }}</span><small>{{ b.sala }}</small></div></li> }</ul>
        }
      } @else { <app-esqueleto tipo="painel" [linhas]="4" /> }
    </section>
    } <!-- fim @else painel -->
  `,
})
export class PainelPatrimonioComponent implements OnInit {
  private readonly api = inject(PatrimonioApiService);
  private readonly dialogos = inject(DialogosService);

  // Controle de abas
  protected readonly aba = signal<'painel' | 'feed'>('painel');
  protected readonly feed = signal<ItemFeed[]>([]);
  protected readonly carregandoFeed = signal(false);
  protected diasFeed = 30;

  protected readonly painel = signal<PainelPatrimonio | null>(null);
  protected readonly metrica = signal<'quantidade' | 'valor'>('quantidade');
  protected readonly grupoAberto = signal<{ chave: string; rotulo: string } | null>(null);
  protected readonly bensGrupo = signal<Bem[]>([]);
  protected readonly colunasBens: { id: ColunaBem; rotulo: string; direita?: boolean }[] = [
    { id: 'chapa', rotulo: 'Chapa' }, { id: 'serie', rotulo: 'Série' }, { id: 'descricao', rotulo: 'Descrição' }, { id: 'sala', rotulo: 'Sala' },
    { id: 'situacao', rotulo: 'Situação' }, { id: 'conservacao', rotulo: 'Conservação', direita: true }, { id: 'valor', rotulo: 'Valor atual', direita: true },
  ];
  protected readonly ordem = signal<{ coluna: ColunaBem; direcao: 'asc' | 'desc' }>({ coluna: 'chapa', direcao: 'asc' });
  protected readonly situacoesRotulo = ROTULOS_SITUACAO;
  /** Bens do grupo clicado, ordenados pela coluna escolhida (números como número, textos sem diferenciar acento/maiúscula). */
  protected readonly bensOrdenados = computed(() => {
    const { coluna, direcao } = this.ordem();
    const chave = (b: Bem): string | number => {
      switch (coluna) {
        case 'chapa': return b.rotulo; case 'serie': return b.numero_serie ?? ''; case 'descricao': return b.descricao; case 'sala': return b.sala_rotulo;
        case 'situacao': return ROTULOS_SITUACAO[b.situacao]; case 'conservacao': return b.conservacao; case 'valor': return Number(b.valor_atual ?? -1);
      }
    };
    const fator = direcao === 'asc' ? 1 : -1;
    return [...this.bensGrupo()].sort((x, y) => {
      const a = chave(x), b = chave(y);
      return fator * (typeof a === 'number' && typeof b === 'number' ? a - b : String(a).localeCompare(String(b), 'pt-BR', { numeric: true, sensitivity: 'base' }));
    });
  });
  protected agrupar: Agrupamento = 'andar';
  protected situacao = '';
  protected conservacao: number | '' = '';
  protected garantia = '';
  protected readonly rotulosAgrupamento = ROTULOS_AGRUPAMENTO;
  protected readonly agrupamentos = Object.entries(ROTULOS_AGRUPAMENTO);
  protected readonly situacoes = Object.entries(ROTULOS_SITUACAO);
  protected readonly conservacoes = Object.entries(ROTULOS_CONSERVACAO);
  protected readonly garantias = Object.entries(ROTULOS_GARANTIA);

  protected readonly rotulos = computed(() => this.painel()?.grupos.map((g) => g.rotulo) ?? []);
  protected readonly series = computed<SerieGrafico[]>(() => [{ nome: this.metrica() === 'valor' ? 'Valor atual' : 'Bens', dados: (this.painel()?.grupos ?? []).map((g) => (this.metrica() === 'valor' ? Number(g.valor) : g.quantidade)) }]);
  /** Altura proporcional ao número de barras (cada uma precisa de espaço para o rótulo). */
  protected readonly alturaGrafico = computed(() => Math.max(220, (this.painel()?.grupos.length ?? 1) * 34 + 60));

  ngOnInit(): void {
    this.carregar();
  }

  protected mudarAba(aba: 'painel' | 'feed'): void {
    this.aba.set(aba);
    if (aba === 'feed' && this.feed().length === 0 && !this.carregandoFeed()) {
      this.carregarFeed();
    }
  }

  protected carregarFeed(): void {
    this.carregandoFeed.set(true);
    this.api.feedPatrimonio(this.diasFeed).subscribe({
      next: (itens) => { this.feed.set(itens); this.carregandoFeed.set(false); },
      error: (e) => { this.carregandoFeed.set(false); this.dialogos.mostrarErro(e, 'Não foi possível carregar o feed'); },
    });
  }

  protected carregar(): void {
    this.grupoAberto.set(null);
    this.api.painel({ agrupar_por: this.agrupar, situacao: this.situacao, conservacao: this.conservacao, garantia: this.garantia }).subscribe({
      next: (p) => this.painel.set(p), error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível carregar o painel'),
    });
  }

  protected ordenar(coluna: ColunaBem): void {
    this.ordem.update((o) => ({ coluna, direcao: o.coluna === coluna && o.direcao === 'asc' ? 'desc' : 'asc' }));
  }

  protected sentido(coluna: ColunaBem): 'ascending' | 'descending' | 'none' {
    return this.ordem().coluna === coluna ? (this.ordem().direcao === 'asc' ? 'ascending' : 'descending') : 'none';
  }

  protected abrirGrupoPorIndice(indice: number): void {
    const g = this.painel()?.grupos[indice];
    if (g) this.abrirGrupo(g.chave, g.rotulo);
  }

  protected abrirGrupo(chave: string, rotulo: string): void {
    this.grupoAberto.set({ chave, rotulo });
    this.api.bensDoGrupo({ agrupar_por: this.agrupar, chave, situacao: this.situacao, conservacao: this.conservacao, garantia: this.garantia }).subscribe((b) => { this.bensGrupo.set(b); setTimeout(() => document.getElementById('pat-bens-grupo')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })); });
  }

  protected exportar(relatorio: 'painel' | 'fora-garantia', formato: 'xlsx' | 'pdf'): void {
    const filtros = relatorio === 'painel' ? { agrupar_por: this.agrupar, situacao: this.situacao, conservacao: this.conservacao, garantia: this.garantia } : {};
    this.dialogos.executar(this.api.exportar(relatorio, formato, filtros), 'Gerando o relatório…').subscribe({ error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível gerar o relatório') });
  }
}
