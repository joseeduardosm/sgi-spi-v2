// Criado por José Eduardo Santana Martins
// Lista todos os artigos publicados visíveis ao usuário, com busca e filtro por livro.

import { DatePipe } from '@angular/common';
import { Component, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';

import { EsqueletoComponent } from '../../shared/componentes/esqueleto/esqueleto.component';
import { ArtigoResumo, LivroResumo } from './wiki.models';
import { WikiApiService } from './wiki-api.service';

@Component({
  selector: 'app-wiki-artigos-lista',
  imports: [RouterLink, FormsModule, EsqueletoComponent, DatePipe],
  template: `
    <div class="pagina-conteudo">
      <div class="pagina-cabecalho">
        <div>
          <nav class="wiki-breadcrumb">
            <a routerLink="/wiki">Wiki</a>
            <span> / </span>
            <span>Artigos</span>
          </nav>
          <h1 class="pagina-titulo">Todos os artigos</h1>
        </div>
        <a routerLink="/wiki/artigos/novo" class="botao acao-primaria">+ Novo artigo</a>
      </div>

      <!-- Filtros -->
      <div class="wiki-lista-filtros" style="margin-top: 1rem">
        <input
          type="search"
          class="wiki-busca-input"
          style="max-width: 360px"
          placeholder="Filtrar por título ou conteúdo…"
          [(ngModel)]="termoBusca"
          (ngModelChange)="filtrar()"
        />
        <select class="campo-select" [(ngModel)]="livroFiltro" (ngModelChange)="filtrar()">
          <option value="">Todos os livros</option>
          @for (l of livros(); track l.id) {
            <option [value]="l.id">{{ l.titulo }}</option>
          }
        </select>
      </div>

      <!-- Lista -->
      @if (carregando()) {
        <app-esqueleto [linhas]="8" />
      } @else if (artigos().length === 0) {
        <p class="texto-vazio">Nenhum artigo encontrado.</p>
      } @else {
        <div class="wiki-recentes-lista">
          @for (a of artigos(); track a.id) {
            <a [routerLink]="['/wiki/artigos', a.id]" class="wiki-recente-item">
              <span class="wiki-recente-icone">📄</span>
              <div class="wiki-recente-info">
                <div class="wiki-recente-titulo">{{ a.titulo }}</div>
                <div class="wiki-recente-meta">
                  {{ a.livro_titulo ?? 'Sem livro' }}
                  · {{ a.atualizado_em | date:'dd/MM/yyyy HH:mm' }}
                  @if (a.tags.length > 0) {
                    · {{ a.tags.join(', ') }}
                  }
                </div>
              </div>
              <span class="wiki-badge"
                    [class.wiki-badge-novo]="a.eh_novo"
                    [class.wiki-badge-atualizado]="!a.eh_novo">
                {{ a.eh_novo ? 'Novo' : 'Atualizado' }}
              </span>
            </a>
          }
        </div>
        <p class="wiki-lista-total">{{ artigos().length }} artigo{{ artigos().length !== 1 ? 's' : '' }}</p>
      }
    </div>
  `,
})
export class WikiArtigosListaComponent implements OnInit {
  private readonly api = inject(WikiApiService);

  protected readonly carregando = signal(true);
  protected readonly artigos = signal<ArtigoResumo[]>([]);
  protected readonly livros = signal<LivroResumo[]>([]);

  protected termoBusca = '';
  protected livroFiltro = '';

  ngOnInit(): void {
    this.api.listarLivros().subscribe({ next: (l) => this.livros.set(l) });
    this.filtrar();
  }

  protected filtrar(): void {
    this.carregando.set(true);
    this.api.listarArtigos(this.livroFiltro || undefined, this.termoBusca).subscribe({
      next: (a) => { this.artigos.set(a); this.carregando.set(false); },
      error: () => this.carregando.set(false),
    });
  }
}
