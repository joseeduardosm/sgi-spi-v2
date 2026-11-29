// Criado por José Eduardo Santana Martins
// Leitura de artigo da Wiki com sumário automático (TOC) construído a partir dos headings H2/H3.

import { AfterViewInit, Component, ElementRef, inject, OnInit, signal, ViewChild } from '@angular/core';
import { DatePipe } from '@angular/common';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';

import { EsqueletoComponent } from '../../shared/componentes/esqueleto/esqueleto.component';
import { DialogosService } from '../../shared/servicos/dialogos.service';
import { ArtigoLeitura } from './wiki.models';
import { WikiApiService } from './wiki-api.service';

interface EntradaToc { id: string; texto: string; nivel: 2 | 3; }

@Component({
  selector: 'app-wiki-artigo',
  imports: [RouterLink, EsqueletoComponent, DatePipe],
  template: `
    <div class="pagina-conteudo">
      @if (carregando()) {
        <app-esqueleto [linhas]="12" />
      } @else if (semAcesso()) {
        <div class="pagina-vazia">
          <p class="texto-vazio">Você não tem permissão para ver este artigo.</p>
          <a routerLink="/wiki" class="botao acao-terciaria">← Voltar à Wiki</a>
        </div>
      } @else if (artigo()) {
        <!-- Cabeçalho -->
        <div class="wiki-artigo-cabecalho">
          <nav class="wiki-breadcrumb">
            <a routerLink="/wiki">Wiki</a>
            @if (artigo()!.livro_titulo) {
              <span> / </span>
              <a [routerLink]="['/wiki', artigo()!.livro_id]">{{ artigo()!.livro_titulo }}</a>
            }
            <span> / </span>
            <span>{{ artigo()!.titulo }}</span>
          </nav>

          <div class="wiki-artigo-acoes">
            @if (artigo()!.pode_editar) {
              <a [routerLink]="['/wiki/artigo', artigo()!.id, 'editar']" class="botao acao-secundaria">Editar</a>
              <button type="button" class="botao acao-perigo-terciaria" (click)="confirmarExcluir()">Excluir</button>
            }
            <a [routerLink]="['/wiki/artigo', artigo()!.id, 'revisoes']" class="botao acao-terciaria">Histórico</a>
          </div>
        </div>

        <!-- Layout: TOC + conteúdo -->
        <div class="wiki-layout">
          @if (toc().length > 0) {
            <aside class="wiki-toc">
              <p class="wiki-toc-titulo">Neste artigo</p>
              <ul class="wiki-toc-lista">
                @for (entrada of toc(); track entrada.id) {
                  <li [class]="'wiki-toc-item wiki-toc-h' + entrada.nivel">
                    <a [href]="'#' + entrada.id" class="wiki-toc-link">{{ entrada.texto }}</a>
                  </li>
                }
              </ul>
            </aside>
          }

          <article class="wiki-artigo-corpo">
            <h1>{{ artigo()!.titulo }}</h1>

            <div class="wiki-artigo-meta-linha">
              @for (tag of artigo()!.tags; track tag) {
                <span class="wiki-tag">{{ tag }}</span>
              }
              <span class="wiki-artigo-vis wiki-vis-{{ artigo()!.visibilidade }}">
                {{ artigo()!.visibilidade === 'publica' ? 'Público' : artigo()!.visibilidade === 'setor' ? 'Setor' : 'Interno' }}
              </span>
              @if (artigo()!.status !== 'publicado') {
                <span class="wiki-status-badge wiki-status-{{ artigo()!.status }}">
                  {{ artigo()!.status === 'rascunho' ? 'Rascunho' : 'Desatualizado' }}
                </span>
              }
              <span class="wiki-artigo-vis">{{ artigo()!.visualizacoes }} visualização{{ artigo()!.visualizacoes !== 1 ? 'ões' : '' }}</span>
            </div>

            <div #corpoEl [innerHTML]="artigo()!.corpo" class="wiki-artigo-html"></div>

            <footer class="wiki-artigo-rodape">
              @if (artigo()!.criado_por_nome) {
                <span>Criado por: <strong>{{ artigo()!.criado_por_nome }}</strong></span>
              }
              @if (artigo()!.proprietario_nome) {
                <span>Responsável: <strong>{{ artigo()!.proprietario_nome }}</strong></span>
              }
              <span>Atualizado: {{ artigo()!.atualizado_em | date:'dd/MM/yyyy HH:mm' }}</span>
              @if (artigo()!.revisar_ate) {
                <span [class]="revisar_vencido() ? 'wiki-revisar-alerta' : ''">
                  Revisar até: {{ artigo()!.revisar_ate | date:'dd/MM/yyyy' }}
                </span>
              }
              @if (artigo()!.chamado_origem_numero) {
                <span>Origem: chamado #{{ artigo()!.chamado_origem_numero }}</span>
              }
            </footer>
          </article>
        </div>
      } @else {
        <div class="pagina-vazia">
          <p class="texto-vazio">Artigo não encontrado.</p>
          <a routerLink="/wiki" class="botao acao-terciaria">← Voltar à Wiki</a>
        </div>
      }
    </div>
  `,
})
export class WikiArtigoComponent implements OnInit, AfterViewInit {
  private readonly api = inject(WikiApiService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly dialogos = inject(DialogosService);

  protected readonly carregando = signal(true);
  protected readonly semAcesso = signal(false);
  protected readonly artigo = signal<ArtigoLeitura | null>(null);
  protected readonly toc = signal<EntradaToc[]>([]);

  @ViewChild('corpoEl') private corpoEl?: ElementRef<HTMLDivElement>;

  ngOnInit(): void {
    const id = this.route.snapshot.paramMap.get('id') ?? '';
    this.api.artigoDetalhe(id).subscribe({
      next: (a) => { this.artigo.set(a); this.carregando.set(false); },
      error: (e) => {
        if (e.status === 403) this.semAcesso.set(true);
        this.carregando.set(false);
      },
    });
  }

  ngAfterViewInit(): void {
    queueMicrotask(() => this.construirToc());
  }

  protected async confirmarExcluir(): Promise<void> {
    const a = this.artigo();
    if (!a) return;
    const ok = await this.dialogos.confirmar({
      titulo: 'Excluir artigo',
      mensagem: `Deseja excluir "${a.titulo}"? O artigo será arquivado e deixará de aparecer na Wiki.`,
    });
    if (!ok) return;
    this.api.arquivarArtigo(a.id).subscribe({
      next: () => this.router.navigate(['/wiki']),
      error: (e) => this.dialogos.mostrarErro(e, 'Erro ao excluir o artigo'),
    });
  }

  protected get revisar_vencido(): () => boolean {
    return () => {
      const data = this.artigo()?.revisar_ate;
      return !!data && new Date(data) < new Date();
    };
  }

  private construirToc(): void {
    const el = this.corpoEl?.nativeElement;
    if (!el) return;
    const headings = Array.from(el.querySelectorAll('h2, h3')) as HTMLElement[];
    const entradas: EntradaToc[] = headings.map((h, i) => {
      const id = h.id || `h-${i}-${h.textContent!.toLowerCase().replace(/[^a-z0-9]+/g, '-').substring(0, 40)}`;
      h.id = id;
      if (!h.querySelector('.wiki-ancora')) {
        const ancora = document.createElement('a');
        ancora.href = `#${id}`;
        ancora.className = 'wiki-ancora';
        ancora.textContent = '#';
        h.appendChild(ancora);
      }
      return { id, texto: h.textContent!.replace(/#\s*$/, '').trim(), nivel: parseInt(h.tagName[1]) as 2 | 3 };
    });
    this.toc.set(entradas);
  }
}
