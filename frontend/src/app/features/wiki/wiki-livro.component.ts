// Criado por José Eduardo Santana Martins
// Detalhe de um livro da Wiki: título, descrição, lista de artigos e ações de editar/excluir.

import { Component, inject, OnInit, signal } from '@angular/core';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';

import { EsqueletoComponent } from '../../shared/componentes/esqueleto/esqueleto.component';
import { DialogosService } from '../../shared/servicos/dialogos.service';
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
            <h1 class="pagina-titulo">{{ livro()!.icone }} {{ livro()!.titulo }}</h1>
            @if (livro()!.descricao) {
              <p class="pagina-descricao">{{ livro()!.descricao }}</p>
            }
            @if (livro()!.setor_nome) {
              <p class="pagina-descricao">Setor: {{ livro()!.setor_nome }}</p>
            }
          </div>
          <div class="pagina-cabecalho-acoes">
            <a [routerLink]="['/wiki/livros', livroId(), 'novo']" class="botao acao-primaria">+ Novo artigo</a>
            <a routerLink="/wiki/admin" class="botao acao-secundaria">Editar livro</a>
            <button type="button" class="botao acao-perigo" (click)="confirmarExcluir()">Excluir livro</button>
          </div>
        </div>

        @if (livro()!.artigos.length === 0) {
          <p class="texto-vazio">Nenhum artigo publicado neste livro ainda.</p>
        } @else {
          <ul class="wiki-artigos-lista">
            @for (artigo of livro()!.artigos; track artigo.id) {
              <li class="wiki-artigo-item">
                <a [routerLink]="['/wiki/artigos', artigo.id]" class="wiki-artigo-link">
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

        <!-- Modal de exclusão com timer (5s) quando há artigos -->
        @if (confirmandoExcluir()) {
          <div class="fundo-modal" (click)="cancelarExcluir()">
            <div class="modal-portal modal-portal-pequeno" (click)="$event.stopPropagation()">
              <div class="modal-cabecalho">
                <h2 class="modal-titulo">Excluir livro</h2>
              </div>
              <div class="modal-corpo">
                @if (livro()!.artigos.length > 0) {
                  <p class="texto-alerta">
                    <strong>Atenção:</strong> Este livro contém
                    <strong>{{ livro()!.artigos.length }} artigo{{ livro()!.artigos.length !== 1 ? 's' : '' }}</strong>.
                    Excluir o livro irá arquivar todos eles. Esta ação <strong>não poderá ser desfeita</strong>.
                  </p>
                  @if (timerAtivo()) {
                    <p class="texto-suave">Aguarde {{ timer() }}s para confirmar...</p>
                  }
                } @else {
                  <p>Deseja excluir o livro <strong>{{ livro()!.titulo }}</strong>? Esta ação não poderá ser desfeita.</p>
                }
              </div>
              <div class="modal-rodape">
                <button type="button" class="botao acao-terciaria" (click)="cancelarExcluir()">Cancelar</button>
                <button
                  type="button"
                  class="botao acao-perigo"
                  [disabled]="timerAtivo()"
                  (click)="executarExcluir()"
                >
                  {{ timerAtivo() ? 'Excluir (' + timer() + 's)' : 'Excluir livro' }}
                </button>
              </div>
            </div>
          </div>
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
  private readonly router = inject(Router);
  private readonly dialogos = inject(DialogosService);

  protected readonly carregando = signal(true);
  protected readonly livro = signal<LivroLeitura | null>(null);
  protected readonly livroId = signal('');
  protected readonly confirmandoExcluir = signal(false);
  protected readonly timer = signal(5);
  protected readonly timerAtivo = signal(false);

  private intervalo?: ReturnType<typeof setInterval>;

  ngOnInit(): void {
    const id = this.route.snapshot.paramMap.get('livro_id') ?? '';
    this.livroId.set(id);
    this.api.detalheLivro(id).subscribe({
      next: (l) => { this.livro.set(l); this.carregando.set(false); },
      error: () => this.carregando.set(false),
    });
  }

  protected confirmarExcluir(): void {
    this.confirmandoExcluir.set(true);
    const temArtigos = (this.livro()?.artigos.length ?? 0) > 0;
    if (temArtigos) {
      // Timer de 5s só quando há artigos dentro
      this.timer.set(5);
      this.timerAtivo.set(true);
      this.intervalo = setInterval(() => {
        const resto = this.timer() - 1;
        if (resto <= 0) {
          clearInterval(this.intervalo);
          this.timerAtivo.set(false);
        } else {
          this.timer.set(resto);
        }
      }, 1000);
    }
  }

  protected cancelarExcluir(): void {
    clearInterval(this.intervalo);
    this.confirmandoExcluir.set(false);
    this.timerAtivo.set(false);
    this.timer.set(5);
  }

  protected executarExcluir(): void {
    const id = this.livroId();
    this.api.arquivarLivro(id).subscribe({
      next: () => this.router.navigate(['/wiki']),
      error: (e) => { this.cancelarExcluir(); this.dialogos.mostrarErro(e, 'Erro ao excluir o livro'); },
    });
  }
}
