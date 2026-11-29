// Criado por José Eduardo Santana Martins
// Detalhe de um livro da Wiki: título, descrição e lista de artigos publicados.

import { Component, inject, OnInit, signal } from '@angular/core';
import { ActivatedRoute, RouterLink } from '@angular/router';

import { EsqueletoComponent } from '../../shared/componentes/esqueleto/esqueleto.component';
import { LivroLeitura } from './wiki.models';
import { WikiApiService } from './wiki-api.service';

@Component({
  selector: 'app-wiki-livro',
  imports: [RouterLink, EsqueletoComponent],
  template: `
    <div class="pagina-conteudo">
      @if (carregando()) {
        <app-esqueleto [linhas]="8" />
      } @else if (livro()) {
        <div class="pagina-cabecalho">
          <div>
            <nav class="wiki-breadcrumb">
              <a routerLink="/wiki">Wiki</a>
              <span> / </span>
              <span>{{ livro()!.titulo }}</span>
            </nav>
            <h1 class="pagina-titulo">{{ livro()!.titulo }}</h1>
            @if (livro()!.descricao) {
              <p class="pagina-descricao">{{ livro()!.descricao }}</p>
            }
          </div>
          <a [routerLink]="['/wiki', livroId(), 'novo']" class="botao acao-primaria">+ Novo artigo</a>
        </div>

        @if (livro()!.artigos.length === 0) {
          <p class="texto-vazio">Nenhum artigo publicado neste livro ainda.</p>
        } @else {
          <ul class="wiki-artigos-lista">
            @for (artigo of livro()!.artigos; track artigo.id) {
              <li class="wiki-artigo-item">
                <a [routerLink]="['/wiki/artigo', artigo.id]" class="wiki-artigo-link">
                  <span class="wiki-artigo-titulo">{{ artigo.titulo }}</span>
                  @if (artigo.snippet) {
                    <span class="wiki-artigo-snippet">{{ artigo.snippet }}</span>
                  }
                </a>
                <div class="wiki-artigo-meta">
                  @for (tag of artigo.tags; track tag) {
                    <span class="wiki-tag">{{ tag }}</span>
                  }
                  <span class="wiki-artigo-vis wiki-vis-{{ artigo.visibilidade }}">
                    {{ artigo.visibilidade === 'publica' ? 'Público' : artigo.visibilidade === 'setor' ? 'Setor' : 'Interno' }}
                  </span>
                </div>
              </li>
            }
          </ul>
        }
      } @else {
        <p class="texto-vazio">Livro não encontrado.</p>
      }
    </div>
  `,
})
export class WikiLivroComponent implements OnInit {
  private readonly api = inject(WikiApiService);
  private readonly route = inject(ActivatedRoute);

  protected readonly carregando = signal(true);
  protected readonly livro = signal<LivroLeitura | null>(null);
  protected readonly livroId = signal('');

  ngOnInit(): void {
    const id = this.route.snapshot.paramMap.get('livro_id') ?? '';
    this.livroId.set(id);
    this.api.detalheLivro(id).subscribe({
      next: (l) => { this.livro.set(l); this.carregando.set(false); },
      error: () => this.carregando.set(false),
    });
  }
}
