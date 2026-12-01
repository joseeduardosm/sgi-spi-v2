/**
 * =============================================================================
 * ARQUIVO: painel-lista.component.ts
 * AUTOR: José Eduardo Santana Martins
 *
 * FINALIDADE:
 * Tela com a tabela por trás de cada elemento do Painel de contratos
 * (indicadores, barras de etapas e gargalos, execução do exercício): as
 * competências ou os contratos que formam aquele número.
 *
 * RESUMO TÉCNICO:
 * Lê da URL o recorte (andamento, atrasadas, etapa, gargalo, execucao,
 * a_vencer), a etapa e os filtros do painel (exercício, empresa e contrato) e
 * chama ContratosApiService.listaDoPainel. Mostra uma de duas tabelas
 * (competências ou contratos) com todas as colunas ordenáveis; a linha inteira
 * abre o detalhe (execução da competência ou contrato) pelo link da primeira
 * coluna (padrão tr.linha-link da carteira), o que permite Ctrl+clique.
 *
 * FINALIDADE DE NEGÓCIO:
 * Deixa a gestão conferir de onde vem cada número do painel e ir direto ao
 * pagamento ou ao contrato que precisa de ação.
 *
 * CONTEXTO NO SISTEMA:
 * Rota /contratos/painel/lista, aberta pelos elementos de painel.component.
 * Usa a tabela padrão (.tabela-gestao, th[aria-sort] + button.ordenar-coluna),
 * .painel-gestao, selos .selo-situacao e app-esqueleto.
 *
 * =============================================================================
 */

import { Component, computed, inject, OnInit, signal } from '@angular/core';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { EsqueletoComponent } from '../../../shared/componentes/esqueleto/esqueleto.component';
import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { PIPES_FORMATACAO } from '../../../shared/utilitarios/formatadores.pipes';
import { CabecalhoModuloComponent } from '../compartilhado/cabecalho-modulo.component';
import { ContratosApiService } from '../compartilhado/contratos-api.service';
import { CompetenciaAtencao, ContratoPainelLinha, ListaPainel } from '../compartilhado/contratos.models';

/** Coluna de uma tabela: rótulo, alinhamento e como ler o valor para ordenar. */
interface Coluna<T> { id: string; rotulo: string; num?: boolean; ler: (l: T) => string | number }

// Colunas da tabela de competências (todas ordenáveis)
const COLUNAS_COMPETENCIAS: Coluna<CompetenciaAtencao>[] = [
  { id: 'contrato', rotulo: 'Contrato', ler: (l) => l.contrato_numero },
  { id: 'empresa', rotulo: 'Empresa', ler: (l) => l.empresa.toLowerCase() },
  { id: 'competencia', rotulo: 'Competência', ler: (l) => l.competencia.split('/').reverse().join('/') },
  { id: 'etapa', rotulo: 'Etapa', ler: (l) => l.etapa_rotulo },
  { id: 'valor', rotulo: 'Valor', num: true, ler: (l) => Number(l.valor) },
  { id: 'dias', rotulo: 'Dias / prazo', num: true, ler: (l) => l.dias_na_etapa },
  { id: 'pendencia', rotulo: 'Pendência', ler: (l) => l.pendencia },
  { id: 'excesso', rotulo: 'Situação', ler: (l) => l.excesso },
];
// Colunas da tabela de contratos (todas ordenáveis)
const COLUNAS_CONTRATOS: Coluna<ContratoPainelLinha>[] = [
  { id: 'numero', rotulo: 'Contrato', ler: (l) => l.numero },
  { id: 'empresa', rotulo: 'Empresa', ler: (l) => l.empresa.toLowerCase() },
  { id: 'data_fim', rotulo: 'Fim da vigência', ler: (l) => l.data_fim },
  { id: 'valor_global', rotulo: 'Valor global', num: true, ler: (l) => Number(l.valor_global) },
  { id: 'previsto', rotulo: 'Previsto', num: true, ler: (l) => Number(l.previsto) },
  { id: 'medido', rotulo: 'Medido', num: true, ler: (l) => Number(l.medido) },
  { id: 'pago', rotulo: 'Pago', num: true, ler: (l) => Number(l.pago) },
  { id: 'percentual', rotulo: '% pago', num: true, ler: (l) => Number(l.percentual_pago) },
];

@Component({
  selector: 'app-painel-lista',
  imports: [RouterLink, CabecalhoModuloComponent, EsqueletoComponent, ...PIPES_FORMATACAO],
  template: `
    <app-cabecalho-modulo [titulo]="lista()?.titulo ?? 'Painel de contratos'" [trilha]="['Painel', 'Detalhe']" [descricao]="lista()?.descricao ?? ''" />
    <section class="painel-gestao" aria-labelledby="titulo-lista-painel">
      <div class="barra-ferramentas">
        <div><h2 id="titulo-lista-painel">{{ lista()?.titulo ?? 'Painel de contratos' }}</h2><p>{{ total() }} registro(s). Clique numa linha para abrir o detalhe.</p></div>
        <div class="acoes-formulario"><a class="acao-secundaria" routerLink="/contratos/painel" [queryParams]="filtrosPainel()">‹ Voltar ao painel</a></div>
      </div>

      @if (!lista()) {
        <app-esqueleto tipo="tabela" [linhas]="8" [colunas]="8" />
      } @else if (lista()!.tipo === 'competencias') {
        <div class="tabela-gestao-envoltorio">
          <table class="tabela-gestao">
            <thead><tr>
              @for (c of colunasCompetencias; track c.id) {
                <th [class.num]="c.num" [attr.aria-sort]="sentido(c.id)"><button type="button" class="ordenar-coluna" [class.ativa]="ordenarPor() === c.id" (click)="ordenar(c.id, !!c.num)" [title]="'Ordenar por ' + c.rotulo.toLowerCase()">{{ c.rotulo }}<span aria-hidden="true">{{ seta(c.id) }}</span></button></th>
              }
            </tr></thead>
            <tbody>
              @for (l of competencias(); track l.contrato_id + l.competencia + l.etapa + $index) {
                <tr class="linha-clicavel linha-link">
                  <td data-rotulo="Contrato"><a class="link-contrato texto-codigo" [routerLink]="l.rota" [title]="'Abrir a execução de ' + l.competencia">{{ l.contrato_numero }}</a>@if (l.contrato_apelido) { <small>{{ l.contrato_apelido }}</small> }</td>
                  <td data-rotulo="Empresa">{{ l.empresa }}</td>
                  <td data-rotulo="Competência" class="texto-codigo">{{ l.competencia }}</td>
                  <td data-rotulo="Etapa"><span class="selo-situacao inativo">{{ l.etapa_rotulo }}</span></td>
                  <td data-rotulo="Valor" class="num">{{ l.valor | moeda }}</td>
                  <td data-rotulo="Dias / prazo" class="num texto-codigo">{{ l.dias_na_etapa }} <small>/ {{ l.referencia }}</small></td>
                  <td data-rotulo="Pendência">{{ l.pendencia }}</td>
                  <td data-rotulo="Situação"><span class="selo-situacao" [class.perigo]="l.gravidade === 'alta'" [class.alerta]="l.gravidade === 'media'">{{ l.excesso > 0 ? '+' + l.excesso + ' dias' : 'No prazo' }}</span></td>
                </tr>
              } @empty { <tr><td colspan="8" class="estado-vazio">Nenhuma competência neste recorte.</td></tr> }
            </tbody>
          </table>
        </div>
      } @else {
        <div class="tabela-gestao-envoltorio">
          <table class="tabela-gestao">
            <thead><tr>
              @for (c of colunasContratos; track c.id) {
                <th [class.num]="c.num" [attr.aria-sort]="sentido(c.id)"><button type="button" class="ordenar-coluna" [class.ativa]="ordenarPor() === c.id" (click)="ordenar(c.id, !!c.num)" [title]="'Ordenar por ' + c.rotulo.toLowerCase()">{{ c.rotulo }}<span aria-hidden="true">{{ seta(c.id) }}</span></button></th>
              }
            </tr></thead>
            <tbody>
              @for (l of contratos(); track l.contrato_id) {
                <tr class="linha-clicavel linha-link">
                  <td data-rotulo="Contrato"><a class="link-contrato texto-codigo" [routerLink]="l.rota" [title]="'Abrir o contrato ' + l.numero">{{ l.numero }}</a>@if (l.apelido) { <small>{{ l.apelido }}</small> }</td>
                  <td data-rotulo="Empresa">{{ l.empresa }}</td>
                  <td data-rotulo="Fim da vigência">{{ l.data_fim | dataBr }} <small>({{ l.dias_restantes }} dia(s))</small></td>
                  <td data-rotulo="Valor global" class="num">{{ l.valor_global | moeda }}</td>
                  <td data-rotulo="Previsto" class="num">{{ l.previsto | moeda }}</td>
                  <td data-rotulo="Medido" class="num">{{ l.medido | moeda }}</td>
                  <td data-rotulo="Pago" class="num">{{ l.pago | moeda }}</td>
                  <td data-rotulo="% pago" class="num">{{ l.percentual_pago | percentual }}</td>
                </tr>
              } @empty { <tr><td colspan="8" class="estado-vazio">Nenhum contrato neste recorte.</td></tr> }
            </tbody>
          </table>
        </div>
      }
    </section>
  `,
})
export class PainelListaComponent implements OnInit {
  private readonly api = inject(ContratosApiService);
  private readonly dialogos = inject(DialogosService);
  private readonly rota = inject(ActivatedRoute);

  protected readonly lista = signal<ListaPainel | null>(null);
  protected readonly colunasCompetencias = COLUNAS_COMPETENCIAS;
  protected readonly colunasContratos = COLUNAS_CONTRATOS;
  /** Filtros vindos do painel (o "Voltar" devolve o painel com a mesma seleção). */
  protected readonly filtrosPainel = signal<Record<string, string>>({});

  // Ordenação no próprio navegador (a lista vem inteira): coluna e sentido
  protected readonly ordenarPor = signal('');
  protected readonly direcao = signal<'asc' | 'desc'>('desc');

  protected readonly total = computed(() => (this.lista()?.tipo === 'contratos' ? this.lista()!.contratos.length : this.lista()?.competencias.length ?? 0));
  protected readonly competencias = computed(() => this.ordenada(this.lista()?.competencias ?? [], COLUNAS_COMPETENCIAS));
  protected readonly contratos = computed(() => this.ordenada(this.lista()?.contratos ?? [], COLUNAS_CONTRATOS));

  /** Cópia da lista na ordem escolhida (sem coluna escolhida, fica a ordem da API). */
  private ordenada<T>(linhas: T[], colunas: Coluna<T>[]): T[] {
    const coluna = colunas.find((c) => c.id === this.ordenarPor());
    if (!coluna) return linhas;
    const sinal = this.direcao() === 'asc' ? 1 : -1;
    return [...linhas].sort((a, b) => {
      const x = coluna.ler(a), y = coluna.ler(b);
      return (x < y ? -1 : x > y ? 1 : 0) * sinal;
    });
  }

  protected ordenar(coluna: string, numerica: boolean): void {
    if (this.ordenarPor() === coluna) this.direcao.set(this.direcao() === 'asc' ? 'desc' : 'asc');
    else { this.ordenarPor.set(coluna); this.direcao.set(numerica ? 'desc' : 'asc'); }
  }
  protected sentido(coluna: string): 'ascending' | 'descending' | 'none' {
    return this.ordenarPor() !== coluna ? 'none' : this.direcao() === 'asc' ? 'ascending' : 'descending';
  }
  protected seta(coluna: string): string {
    return this.ordenarPor() !== coluna ? '↕' : this.direcao() === 'asc' ? '▲' : '▼';
  }

  ngOnInit(): void {
    const q = this.rota.snapshot.queryParamMap;
    const filtros: Record<string, string> = {};
    for (const chave of ['exercicio', 'empresa_id', 'contrato_id']) { const v = q.get(chave); if (v) filtros[chave] = v; }
    this.filtrosPainel.set(filtros);
    this.api.listaDoPainel({ ...filtros, recorte: q.get('recorte') ?? 'andamento', etapa: q.get('etapa') ?? undefined }).subscribe({
      next: (l) => this.lista.set(l),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível carregar os dados do painel'),
    });
  }
}
