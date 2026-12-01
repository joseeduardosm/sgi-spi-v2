/**
 * =============================================================================
 * ARQUIVO: painel.component.ts
 * AUTOR: José Eduardo Santana Martins
 *
 * FINALIDADE:
 * Controla o painel de contratos ao vivo: indicadores do topo, onde estão as
 * competências (por etapa), gargalos, execução acumulada do exercício,
 * alertas, competências que exigem atenção, pendências do usuário e o
 * orçamento executivo.
 *
 * RESUMO TÉCNICO:
 * Componente standalone com template em painel.component.html. Lê exercício,
 * empresa e contrato da query string e chama ContratosApiService.painel.
 * Recarrega sozinho a cada minuto (pausa com a aba escondida), mostra o
 * relógio e "Atualizado às" e entra em tela cheia (Fullscreen API) no
 * contêiner do painel, como o painel de TV dos Chamados. As barras de etapas e
 * gargalos são HTML/CSS (larguras em %); a execução acumulada usa o
 * GraficoComponent dentro de @defer. Exporta listaExercicios, usada também
 * pela tela de alertas de risco.
 *
 * FINALIDADE DE NEGÓCIO:
 * É a página de entrada da gestão de contratos: mostra o que precisa da ação
 * de cada servidor, onde os pagamentos estão parados, o que está atrasado e
 * como o dinheiro do exercício está sendo usado, numa tela que pode ficar
 * aberta numa TV.
 *
 * CONTEXTO NO SISTEMA:
 * Rota /contratos/painel. Usa ContratosApiService, PainelContratos
 * (contratos.models), GraficoComponent, OrcamentoExecutivoComponent e os pipes
 * de formatação. Leva às telas minhas-pendencias, alertas-de-risco, vigências,
 * à carteira (filtro "OB para conferir") e à execução de cada competência.
 * Estilos em painel.component.scss (carregados só com esta rota).
 *
 * =============================================================================
 */

import { afterNextRender, Component, computed, DestroyRef, ElementRef, inject, OnInit, signal, viewChild } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { CarrosselComponent } from '../../../shared/componentes/carrossel/carrossel.component';
import { GraficoComponent, SerieGrafico } from '../../../shared/componentes/grafico/grafico.component';
import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { PIPES_FORMATACAO } from '../../../shared/utilitarios/formatadores.pipes';
import { OrcamentoExecutivoComponent } from '../compartilhado/orcamento-executivo.component';
import { CabecalhoModuloComponent } from '../compartilhado/cabecalho-modulo.component';
import { ContratosApiService } from '../compartilhado/contratos-api.service';
import { CompetenciaAtencao, PainelContratos } from '../compartilhado/contratos.models';
import { EsqueletoComponent } from '../../../shared/componentes/esqueleto/esqueleto.component';

const MESES = ['Jan', 'Fev', 'Mar', 'Abr', 'Mai', 'Jun', 'Jul', 'Ago', 'Set', 'Out', 'Nov', 'Dez'];
/** De quanto em quanto tempo o painel se atualiza sozinho (1 minuto). */
const RECARGA_MS = 60_000;
/** Linhas da tabela de atenção por slide (cabe numa tela sem rolagem; o resto vai para os slides seguintes). */
const LINHAS_POR_SLIDE = 6;
/** Altura mínima do painel: abaixo disso (tela muito baixa) a página volta a rolar, para nada ficar espremido. */
const ALTURA_MINIMA = 560;

/** Colunas da tabela "Competências que exigem atenção" (todas ordenáveis). */
type ColunaAtencao = 'contrato' | 'empresa' | 'competencia' | 'etapa' | 'valor' | 'dias' | 'pendencia' | 'excesso';

/** Lê a cor de um token do tema (`--spi-*`) para o gráfico, que desenha em canvas e não entende `var()`. */
function corDoTema(token: string, padrao: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(token).trim() || padrao;
}

@Component({
  selector: 'app-painel',
  imports: [EsqueletoComponent, FormsModule, RouterLink, CabecalhoModuloComponent, CarrosselComponent, GraficoComponent, OrcamentoExecutivoComponent, ...PIPES_FORMATACAO],
  templateUrl: './painel.component.html',
  styleUrl: './painel.component.scss',
})
export class PainelComponent implements OnInit {
  private readonly api = inject(ContratosApiService);
  private readonly dialogos = inject(DialogosService);
  private readonly rota = inject(ActivatedRoute);
  private readonly roteador = inject(Router);
  private readonly destruir = inject(DestroyRef);
  /** Contêiner que vai para a tela cheia (só o painel, sem a barra lateral). */
  private readonly quadro = viewChild<ElementRef<HTMLElement>>('quadro');

  // Dados do painel e os filtros do topo
  protected readonly painel = signal<PainelContratos | null>(null);
  protected exercicio = new Date().getFullYear();
  protected empresaId = '';
  protected contratoId = '';
  /** A última atualização automática falhou (a tela continua com os dados anteriores). */
  protected readonly semConexao = signal(false);
  protected readonly telaCheia = signal(false);
  /** Carrossel: slide em exibição e pausa pedida pela pessoa. */
  protected readonly slide = signal(0);
  protected readonly pausado = signal(false);
  /** Altura do painel fora da tela cheia: do topo dele até o fim da janela (assim nada rola). */
  protected readonly altura = signal<number | null>(null);
  /** A Fullscreen API existe neste navegador (sem ela, o botão não aparece). */
  protected readonly podeTelaCheia = typeof document !== 'undefined' && !!document.fullscreenEnabled;
  // Relógio do topo: atualizado a cada 30 segundos (só minutos aparecem)
  private readonly agora = signal(Date.now());
  protected readonly relogio = computed(() => new Date(this.agora()).toLocaleTimeString('pt-BR', { timeZone: 'America/Sao_Paulo', hour: '2-digit', minute: '2-digit' }));
  protected readonly atualizadoAs = computed(() => {
    const p = this.painel();
    return p ? new Date(p.atualizado_em).toLocaleTimeString('pt-BR', { timeZone: 'America/Sao_Paulo', hour: '2-digit', minute: '2-digit' }) : '';
  });

  /** Texto dos filtros escolhidos (aparece no topo em tela cheia, onde os campos somem). */
  protected readonly resumoFiltros = computed(() => {
    const p = this.painel();
    const empresa = p?.empresas.find((e) => e.id === this.empresaId)?.rotulo ?? 'Todas as empresas';
    const contrato = p?.contratos.find((c) => c.id === this.contratoId)?.rotulo ?? 'Todos os contratos';
    return `Exercício ${this.exercicio} · ${empresa} · ${contrato}`;
  });

  /** Largura da barra em % (o valor pode chegar como texto decimal da API, ex.: "6.4"). */
  protected largura(valor: number | string | null, maior: number): number {
    return Math.max(0, Math.min(100, (Number(valor ?? 0) * 100) / maior));
  }
  /** Posição (CSS `left`) de uma marca: a área das barras é o trilho menos o espaço do número à direita. */
  protected posicao(porcento: number): string {
    return `calc((100% - var(--espaco-numero)) * ${porcento / 100})`;
  }
  // --- Gargalos em "% do prazo usado": todas as etapas na mesma escala, com uma única linha em 100% ---
  /** Dias médios ÷ prazo de referência, em %. */
  protected usoDoPrazo(dias: string | null, referencia: number): number {
    return dias === null || !referencia ? 0 : (Number(dias) * 100) / referencia;
  }
  /** Fim da escala: 125% ou, se alguma etapa passou disso, o próximo degrau de 25% acima dela. */
  protected readonly maiorUso = computed(() => {
    const maior = Math.max(0, ...(this.painel()?.gargalos ?? []).map((g) => this.usoDoPrazo(g.dias_medios, g.referencia)));
    return Math.max(125, Math.ceil(maior / 25) * 25);
  });
  /** Marcas redondas do eixo: de 25 em 25% (de 50 em 50% quando a escala passa de 250%). */
  protected readonly marcasUso = computed(() => {
    const passo = this.maiorUso() > 250 ? 50 : 25;
    return Array.from({ length: Math.floor(this.maiorUso() / passo) + 1 }, (_, i) => i * passo);
  });
  /** "69%": uso do prazo arredondado, para o número ao lado da barra. */
  protected percentualUso(dias: string | null, referencia: number): string {
    return `${Math.round(this.usoDoPrazo(dias, referencia))}%`;
  }
  /** "20,8d de 30d" (ou "sem dados" quando nenhuma competência concluiu a etapa no exercício). */
  protected textoPrazo(dias: string | null, referencia: number): string {
    if (dias === null) return 'sem dados no ano';
    return `${Number(dias).toLocaleString('pt-BR', { maximumFractionDigits: 1 })}d de ${referencia}d`;
  }
  protected acimaDaReferencia(dias: string | null, referencia: number): boolean {
    return dias !== null && Number(dias) > referencia;
  }

  // --- Execução acumulada (linha previsto × pago, em milhares de reais) ---
  protected readonly rotulosMeses = computed(() => (this.painel()?.execucao.meses ?? []).map((m) => MESES[Number(m.competencia.slice(5, 7)) - 1]));
  protected readonly seriesAcumuladas = computed<SerieGrafico[]>(() => {
    const p = this.painel();
    const meses = p?.execucao.meses ?? [];
    const acumular = (campo: 'previsto' | 'pago') => {
      let soma = 0;
      return meses.map((m) => (soma += Number(m[campo]) / 1000));
    };
    // O pago só vai até o mês atual (no exercício corrente); depois disso a linha para, em vez de ficar reta até dezembro
    const pago = acumular('pago');
    const hoje = p ? new Date(p.hoje + 'T12:00:00') : new Date();
    const ultimoMes = p && p.execucao.exercicio === hoje.getFullYear() ? hoje.getMonth() : 11;
    return [
      { nome: 'Previsto (acumulado)', dados: acumular('previsto'), cor: corDoTema('--spi-apagado', '#8e99a6'), tracejada: true, semPontos: true },
      { nome: 'Pago (acumulado)', dados: pago.map((v, i) => (i <= ultimoMes ? v : null)), cor: corDoTema('--spi-info', '#2f6db5') },
    ];
  });
  /** Diferença entre previsto e pago acumulados até o mês atual (o destaque "abaixo do plano"). */
  protected readonly diferencaAtual = computed(() => {
    const p = this.painel();
    if (!p) return 0;
    const hoje = new Date(p.hoje + 'T12:00:00');
    const ate = p.execucao.exercicio === hoje.getFullYear() ? hoje.getMonth() : 11;
    const meses = p.execucao.meses.slice(0, ate + 1);
    return meses.reduce((t, m) => t + Number(m.previsto) - Number(m.pago), 0);
  });

  // --- Slides: 1 etapas e gargalos, 2 execução e alertas, 3..N páginas de atenção, último orçamento ---
  /** A tabela de atenção em páginas de LINHAS_POR_SLIDE (pelo menos uma, para mostrar "nenhuma atrasada"). */
  protected readonly paginasAtencao = computed(() => {
    const linhas = this.atencao();
    const paginas: CompetenciaAtencao[][] = [];
    for (let i = 0; i < linhas.length; i += LINHAS_POR_SLIDE) paginas.push(linhas.slice(i, i + LINHAS_POR_SLIDE));
    return paginas.length ? paginas : [[]];
  });
  protected readonly totalSlides = computed(() => 3 + this.paginasAtencao().length);
  protected readonly rotulosSlides = computed(() => {
    const n = this.paginasAtencao().length;
    return ['Onde estão e gargalos', 'Execução e alertas',
      ...this.paginasAtencao().map((_, i) => `Competências que exigem atenção${n > 1 ? ` ${i + 1}/${n}` : ''}`), 'Orçamento executivo'];
  });
  // Quantidade de riscos de gravidade alta (destaque no cartão de alertas)
  protected readonly alertasAltos = computed(() => this.painel()?.alertas.reduce((t, c) => t + c.riscos.filter((r) => r.gravidade === 'alta').length, 0) ?? 0);
  /** Os primeiros grupos de alertas (a lista completa fica na tela dedicada). */
  protected readonly alertasResumo = computed(() => (this.painel()?.alertas ?? []).slice(0, 4));

  // --- Tabela de atenção: ordenação por qualquer coluna (padrão: mais dias além do prazo primeiro) ---
  protected readonly ordenarPor = signal<ColunaAtencao>('excesso');
  protected readonly direcao = signal<'asc' | 'desc'>('desc');
  protected readonly atencao = computed(() => {
    const linhas = [...(this.painel()?.atencao ?? [])];
    const chave: Record<ColunaAtencao, (a: CompetenciaAtencao) => string | number> = {
      contrato: (a) => a.contrato_numero, empresa: (a) => a.empresa.toLowerCase(), competencia: (a) => a.competencia, etapa: (a) => a.etapa_rotulo,
      valor: (a) => Number(a.valor), dias: (a) => a.dias_na_etapa, pendencia: (a) => a.pendencia, excesso: (a) => a.excesso,
    };
    const ler = chave[this.ordenarPor()];
    const sinal = this.direcao() === 'asc' ? 1 : -1;
    return linhas.sort((a, b) => (ler(a) < ler(b) ? -1 : ler(a) > ler(b) ? 1 : 0) * sinal);
  });
  protected ordenar(coluna: ColunaAtencao): void {
    if (this.ordenarPor() === coluna) this.direcao.set(this.direcao() === 'asc' ? 'desc' : 'asc');
    else { this.ordenarPor.set(coluna); this.direcao.set(coluna === 'valor' || coluna === 'dias' || coluna === 'excesso' ? 'desc' : 'asc'); }
  }
  protected sentido(coluna: ColunaAtencao): 'ascending' | 'descending' | 'none' {
    return this.ordenarPor() !== coluna ? 'none' : this.direcao() === 'asc' ? 'ascending' : 'descending';
  }
  protected seta(coluna: ColunaAtencao): string {
    return this.ordenarPor() !== coluna ? '↕' : this.direcao() === 'asc' ? '▲' : '▼';
  }

  /**
   * Exercícios oferecidos no seletor: lista fixa (não muda ao escolher), do ano mais antigo entre o
   * contrato mais antigo da carteira e 8 anos atrás até 2 anos à frente, do mais recente para o mais antigo.
   * Exercício é o ano orçamentário (de janeiro a dezembro).
   */
  protected readonly exercicios = computed(() => listaExercicios(this.painel()?.contratos.map((c) => c.rotulo) ?? [], this.exercicio));

  /** Lê os filtros da URL (permite voltar das telas dedicadas com a mesma seleção), carrega e liga a atualização automática. */
  ngOnInit(): void {
    const parametros = this.rota.snapshot.queryParamMap;
    this.exercicio = Number(parametros.get('exercicio')) || this.exercicio;
    this.empresaId = parametros.get('empresa_id') ?? '';
    this.contratoId = parametros.get('contrato_id') ?? '';
    this.carregar();
    // Relógio a cada 30 s; dados a cada minuto, só com a aba visível (aba escondida não consome o servidor)
    const relogio = setInterval(() => this.agora.set(Date.now()), 30_000);
    const recarga = setInterval(() => { if (!document.hidden) this.carregar(true); }, RECARGA_MS);
    // Ao voltar para a aba depois de um tempo, atualiza na hora
    const aoMostrar = () => { if (!document.hidden && this.painel() && Date.now() - new Date(this.painel()!.atualizado_em).getTime() > RECARGA_MS) this.carregar(true); };
    const aoMudarTela = () => { this.telaCheia.set(!!document.fullscreenElement); this.medir(); };
    const aoRedimensionar = () => this.medir();
    window.addEventListener('resize', aoRedimensionar);
    document.addEventListener('visibilitychange', aoMostrar);
    document.addEventListener('fullscreenchange', aoMudarTela);
    this.destruir.onDestroy(() => {
      clearInterval(relogio); clearInterval(recarga);
      document.removeEventListener('visibilitychange', aoMostrar); document.removeEventListener('fullscreenchange', aoMudarTela);
      window.removeEventListener('resize', aoRedimensionar);
    });
  }

  constructor() {
    // Mede a altura depois da primeira pintura (o topo do painel depende do cabeçalho do módulo)
    afterNextRender(() => this.medir());
  }

  /** Altura disponível: da posição do painel na janela até o fim dela, menos uma folga; nunca menos que ALTURA_MINIMA. */
  private medir(): void {
    const elemento = this.quadro()?.nativeElement;
    if (!elemento || document.fullscreenElement) return;
    const topo = elemento.getBoundingClientRect().top + window.scrollY;
    this.altura.set(Math.max(ALTURA_MINIMA, Math.floor(window.innerHeight - topo - 16)));
  }

  /** Parâmetros da tabela de um elemento do painel (recorte, etapa e os filtros atuais). */
  protected lista(recorte: string, etapa?: string): Record<string, string | number> {
    return { recorte, ...(etapa ? { etapa } : {}), ...this.filtrosUrl() };
  }

  /** Abre a tabela de um elemento (usado onde não cabe um link, como o gráfico). */
  protected abrirLista(recorte: string, etapa?: string): void {
    void this.roteador.navigate(['/contratos/painel/lista'], { queryParams: this.lista(recorte, etapa) });
  }

  /** Filtros atuais, repassados à tela de alertas (a lista de pendências não usa filtros). */
  protected filtrosUrl(): Record<string, string | number> {
    const filtros: Record<string, string | number> = { exercicio: this.exercicio };
    if (this.empresaId) filtros['empresa_id'] = this.empresaId;
    if (this.contratoId) filtros['contrato_id'] = this.contratoId;
    return filtros;
  }

  /**
   * Busca o painel na API com os filtros atuais.
   * `silencioso` (atualização automática): sem caixa de erro; se falhar, mantém os dados e mostra "Sem conexão" no selo.
   */
  protected carregar(silencioso = false): void {
    this.api.painel({ exercicio: this.exercicio, empresa_id: this.empresaId, contrato_id: this.contratoId }).subscribe({
      next: (p) => { this.painel.set(p); this.semConexao.set(false); this.agora.set(Date.now()); },
      error: (e) => (silencioso ? this.semConexao.set(true) : this.dialogos.mostrarErro(e, 'Não foi possível carregar o painel')),
    });
  }

  /** Entra ou sai da tela cheia (só o painel; Esc também sai). */
  protected alternarTelaCheia(): void {
    if (document.fullscreenElement) void document.exitFullscreen();
    else void this.quadro()?.nativeElement.requestFullscreen();
  }
}

/**
 * Lista de exercícios (anos) para o seletor de exercício.
 * @param rotulosContratos Rótulos "NNN/AAAA · …" dos contratos: o ano do mais antigo amplia a lista para trás.
 * @param escolhido Exercício escolhido agora (sempre aparece na lista).
 * @returns Anos do mais recente para o mais antigo.
 */
export function listaExercicios(rotulosContratos: string[], escolhido: number): number[] {
  const atual = new Date().getFullYear();
  const anos = rotulosContratos.map((r) => Number(/\d{1,4}\/(\d{4})/.exec(r)?.[1])).filter((a) => a > 1990);
  const inicio = Math.min(atual - 8, escolhido, ...anos);
  const fim = Math.max(atual + 2, escolhido);
  return Array.from({ length: fim - inicio + 1 }, (_, i) => fim - i);
}
