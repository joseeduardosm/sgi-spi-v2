// Criado por José Eduardo Santana Martins
// Home da Wiki: lista livros agrupados por setor, com total de artigos em cada um.

import { Component, inject, OnInit, signal } from '@angular/core';
import { RouterLink } from '@angular/router';

import { EsqueletoComponent } from '../../shared/componentes/esqueleto/esqueleto.component';
import { LivroResumo } from './wiki.models';
import { WikiApiService } from './wiki-api.service';

// Livros sem setor aparecem num grupo "Geral"
interface GrupoSetor {
  setor_id: number | null;
  setor_nome: string;
  livros: LivroResumo[];
}

@Component({
  selector: 'app-wiki-home',
  imports: [RouterLink, EsqueletoComponent],
  template: `
    <div class="pagina-conteudo">
      <div class="pagina-cabecalho">
        <div>
          <h1 class="pagina-titulo">Wiki</h1>
          <p class="pagina-descricao">Base de conhecimento interna — manuais, procedimentos e soluções reutilizáveis.</p>
        </div>
        <a routerLink="/wiki/artigo/novo" class="botao acao-primaria">+ Novo artigo</a>
      </div>

      @if (carregando()) {
        <app-esqueleto [linhas]="6" />
      } @else if (grupos().length === 0) {
        <p class="texto-vazio">Nenhum livro criado ainda. Peça ao administrador para criar o primeiro.</p>
      } @else {
        <div class="wiki-grupos">
          @for (grupo of grupos(); track grupo.setor_id) {
            <section class="wiki-grupo">
              <h2 class="wiki-grupo-titulo">{{ grupo.setor_nome }}</h2>
              <div class="wiki-livros-grid">
                @for (livro of grupo.livros; track livro.id) {
                  <a [routerLink]="['/wiki', livro.id]" class="wiki-livro-card">
                    <span class="wiki-livro-icone">📖</span>
                    <div class="wiki-livro-info">
                      <span class="wiki-livro-titulo">{{ livro.titulo }}</span>
                      @if (livro.descricao) {
                        <span class="wiki-livro-desc">{{ livro.descricao }}</span>
                      }
                      <span class="wiki-livro-meta">{{ livro.total_artigos }} artigo{{ livro.total_artigos !== 1 ? 's' : '' }}</span>
                    </div>
                    @if (livro.visibilidade_padrao !== 'publica') {
                      <span class="wiki-vis-badge wiki-vis-{{ livro.visibilidade_padrao }}">
                        {{ livro.visibilidade_padrao === 'setor' ? 'Setor' : 'Interno' }}
                      </span>
                    }
                  </a>
                }
              </div>
            </section>
          }
        </div>
      }
    </div>
  `,
})
export class WikiHomeComponent implements OnInit {
  private readonly api = inject(WikiApiService);

  protected readonly carregando = signal(true);
  protected readonly grupos = signal<GrupoSetor[]>([]);

  ngOnInit(): void {
    this.api.listarLivros().subscribe({
      next: (livros) => {
        // Agrupa por setor
        const mapa = new Map<number | null, GrupoSetor>();
        for (const l of livros) {
          const chave = l.setor_id;
          if (!mapa.has(chave)) {
            mapa.set(chave, { setor_id: chave, setor_nome: l.setor_nome ?? 'Geral', livros: [] });
          }
          mapa.get(chave)!.livros.push(l);
        }
        // Setores com nome real primeiro; "Geral" por último
        const ordenados = [...mapa.values()].sort((a, b) => {
          if (a.setor_id === null) return 1;
          if (b.setor_id === null) return -1;
          return a.setor_nome.localeCompare(b.setor_nome, 'pt');
        });
        this.grupos.set(ordenados);
        this.carregando.set(false);
      },
      error: () => this.carregando.set(false),
    });
  }
}
