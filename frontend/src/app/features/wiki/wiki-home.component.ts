// Criado por José Eduardo Santana Martins
// Dashboard da Wiki: busca inline, KPIs, biblioteca de livros e últimas atualizações.
// Layout fiel ao design de referência: busca + 3 tiles + grade de livros + lista de recentes.

import { DatePipe, SlicePipe } from '@angular/common';
import { Component, inject, OnDestroy, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Subject } from 'rxjs';
import { debounceTime, distinctUntilChanged, switchMap } from 'rxjs/operators';

import { EsqueletoComponent } from '../../shared/componentes/esqueleto/esqueleto.component';
import { ArtigoResumo, LivroResumo, PainelWiki } from './wiki.models';
import { WikiApiService } from './wiki-api.service';

// Paleta de cores para os ícones dos livros (rotaciona por índice)
const PALETAS_ICONE = [
  { bg: '#eff6ff', cor: '#1d4ed8' },  // azul
  { bg: '#f0fdfa', cor: '#0f766e' },  // verde-água
  { bg: '#f5f3ff', cor: '#7c3aed' },  // roxo
  { bg: '#fff7ed', cor: '#c2410c' },  // laranja
  { bg: '#f0fdf4', cor: '#15803d' },  // verde
  { bg: '#fdf4ff', cor: '#a21caf' },  // rosa
];

@Component({
  selector: 'app-wiki-home',
  imports: [RouterLink, FormsModule, EsqueletoComponent, DatePipe, SlicePipe],
  template: `
    <div class="pagina-conteudo">

      <!-- ── Cabeçalho ───────────────────────────────────────────────────── -->
      <div class="wiki-dash-header">
        <div>
          <div class="wiki-dash-titulo">
            <span>📚</span>
            <span>Wiki — Central de conhecimento</span>
          </div>
          <p class="wiki-dash-subtitulo">Documentação, manuais e procedimentos institucionais</p>
        </div>
        <div class="wiki-dash-acoes">
          @if (painel()?.pode_administrar) {
            <a routerLink="/wiki/admin" class="botao acao-terciaria">⚙ Gerenciar livros</a>
          }
          <a routerLink="/wiki/artigos/novo" class="botao acao-primaria">+ Novo artigo</a>
        </div>
      </div>

      <!-- ── Busca ────────────────────────────────────────────────────────── -->
      <div class="wiki-dash-busca">
        <span class="wiki-busca-icone">🔍</span>
        <input
          type="search"
          class="wiki-busca-input"
          placeholder="Pesquisar artigos, livros e conteúdos…"
          [(ngModel)]="termoBusca"
          (ngModelChange)="busca$.next($event)"
          (blur)="fecharDropdown()"
          autocomplete="off"
        />
        @if (resultadosBusca().length > 0 && termoBusca.length > 0) {
          <div class="wiki-busca-dropdown">
            @for (r of resultadosBusca(); track r.id) {
              <a
                [routerLink]="['/wiki/artigos', r.id]"
                class="wiki-busca-resultado"
                (mousedown)="$event.preventDefault()"
              >
                <span class="wiki-busca-resultado-icone">📄</span>
                <div>
                  <div class="wiki-busca-resultado-titulo">{{ r.titulo }}</div>
                  <div class="wiki-busca-resultado-livro">
                    {{ r.livro_titulo ?? 'Sem livro' }}
                    @if (r.snippet) { · {{ r.snippet | slice:0:80 }}… }
                  </div>
                </div>
              </a>
            }
          </div>
        }
      </div>

      <!-- ── KPI Tiles ────────────────────────────────────────────────────── -->
      @if (carregandoPainel()) {
        <div class="wiki-kpi-tiles">
          @for (_ of [1,2,3]; track $index) {
            <div class="wiki-kpi-tile"><app-esqueleto [linhas]="2" /></div>
          }
        </div>
      } @else if (painel()) {
        <div class="wiki-kpi-tiles">
          <a class="wiki-kpi-tile" [routerLink]="['/wiki']" fragment="biblioteca">
            <div class="wiki-kpi-header">
              <span>📚</span>
              <span>Livros</span>
            </div>
            <span class="wiki-kpi-valor">{{ painel()!.total_livros }}</span>
          </a>
          <a class="wiki-kpi-tile" routerLink="/wiki/artigos">
            <div class="wiki-kpi-header">
              <span>📄</span>
              <span>Artigos</span>
            </div>
            <span class="wiki-kpi-valor">{{ painel()!.total_artigos }}</span>
          </a>
          <a class="wiki-kpi-tile" routerLink="/wiki/artigos">
            <div class="wiki-kpi-header">
              <span>🔄</span>
              <span>Atualizados em 30 dias</span>
            </div>
            <span class="wiki-kpi-valor">{{ painel()!.atualizados_30d }}</span>
          </a>
        </div>
      }

      <!-- ── Biblioteca de conhecimento ──────────────────────────────────── -->
      <section id="biblioteca" class="wiki-secao">
        <div class="wiki-secao-cabecalho">
          <h2 class="wiki-secao-titulo">Biblioteca de conhecimento</h2>
        </div>

        @if (carregandoLivros()) {
          <div class="wiki-livros-grid">
            @for (_ of [1,2,3,4,5,6]; track $index) {
              <div class="wiki-livro-card-skel"><app-esqueleto [linhas]="3" /></div>
            }
          </div>
        } @else if (livros().length === 0) {
          <p class="texto-vazio">Nenhum livro criado ainda. Use "Gerenciar livros" para criar o primeiro.</p>
        } @else {
          <div class="wiki-livros-grid">
            @for (livro of livros(); track livro.id; let i = $index) {
              <a [routerLink]="['/wiki/livros', livro.id]" class="wiki-livro-card">
                <div class="wiki-livro-icone-box"
                     [style.background]="paleta(i).bg"
                     [style.color]="paleta(i).cor">
                  {{ livro.icone }}
                </div>
                <div class="wiki-livro-titulo">{{ livro.titulo }}</div>
                <div class="wiki-livro-contagem">{{ livro.total_artigos }} artigo{{ livro.total_artigos !== 1 ? 's' : '' }}</div>
              </a>
            }
          </div>
        }
      </section>

      <!-- ── Últimas atualizações ─────────────────────────────────────────── -->
      @if (recentes().length > 0 || carregandoRecentes()) {
        <section id="recentes" class="wiki-secao">
          <div class="wiki-secao-cabecalho">
            <h2 class="wiki-secao-titulo">Últimas atualizações</h2>
          </div>

          @if (carregandoRecentes()) {
            <app-esqueleto [linhas]="4" />
          } @else {
            <div class="wiki-recentes-lista">
              @for (a of recentes(); track a.id) {
                <a [routerLink]="['/wiki/artigos', a.id]" class="wiki-recente-item">
                  <span class="wiki-recente-icone">📄</span>
                  <div class="wiki-recente-info">
                    <div class="wiki-recente-titulo">{{ a.titulo }}</div>
                    <div class="wiki-recente-meta">
                      {{ a.livro_titulo ?? 'Sem livro' }}
                      · {{ a.atualizado_em | date:'dd/MM HH:mm' }}
                    </div>
                  </div>
                  <span class="wiki-badge"
                        [class.wiki-badge-novo]="a.eh_novo"
                        [class.wiki-badge-atualizado]="!a.eh_novo">
                    {{ a.eh_novo ? 'Novo artigo' : 'Atualizado' }}
                  </span>
                </a>
              }
            </div>
          }
        </section>
      }

    </div>
  `,
})
export class WikiHomeComponent implements OnInit, OnDestroy {
  private readonly api = inject(WikiApiService);

  protected readonly carregandoPainel = signal(true);
  protected readonly carregandoLivros = signal(true);
  protected readonly carregandoRecentes = signal(true);
  protected readonly painel = signal<PainelWiki | null>(null);
  protected readonly livros = signal<LivroResumo[]>([]);
  protected readonly recentes = signal<ArtigoResumo[]>([]);
  protected readonly resultadosBusca = signal<ArtigoResumo[]>([]);

  protected termoBusca = '';
  readonly busca$ = new Subject<string>();

  protected paleta(i: number) { return PALETAS_ICONE[i % PALETAS_ICONE.length]; }

  ngOnInit(): void {
    // Carrega em paralelo
    this.api.painel().subscribe({
      next: (p) => { this.painel.set(p); this.carregandoPainel.set(false); },
      error: () => this.carregandoPainel.set(false),
    });
    this.api.listarLivros().subscribe({
      next: (l) => { this.livros.set(l); this.carregandoLivros.set(false); },
      error: () => this.carregandoLivros.set(false),
    });
    this.api.artigosRecentes(8).subscribe({
      next: (r) => { this.recentes.set(r); this.carregandoRecentes.set(false); },
      error: () => this.carregandoRecentes.set(false),
    });

    // Busca com debounce
    this.busca$.pipe(
      debounceTime(300),
      distinctUntilChanged(),
      switchMap((q) => q.trim().length >= 2 ? this.api.buscar(q, undefined, 8) : [[]]),
    ).subscribe({
      next: (r) => this.resultadosBusca.set(r as ArtigoResumo[]),
    });
  }

  ngOnDestroy(): void {
    this.busca$.complete();
  }

  protected fecharDropdown(): void {
    setTimeout(() => this.resultadosBusca.set([]), 150);
  }
}
