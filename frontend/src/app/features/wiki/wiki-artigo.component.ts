// Criado por José Eduardo Santana Martins
// Leitura de artigo da Wiki com sumário automático (TOC) construído a partir dos headings H2/H3.

import { AfterViewInit, Component, ElementRef, inject, OnInit, signal, ViewChild } from '@angular/core';
import { DatePipe } from '@angular/common';
import { ActivatedRoute, RouterLink } from '@angular/router';

import { EsqueletoComponent } from '../../shared/componentes/esqueleto/esqueleto.component';
import { ArtigoLeitura } from './wiki.models';
import { WikiApiService } from './wiki-api.service';

// Entrada do sumário lateral
interface EntradaToc {
  id: string;
  texto: string;
  nivel: 2 | 3;
}

@Component({
  selector: 'app-wiki-artigo',
  imports: [RouterLink, EsqueletoComponent, DatePipe],
  template: `
    <div class="pagina-conteudo">
      @if (carregando()) {
        <app-esqueleto [linhas]="12" />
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
            <a [routerLink]="['/wiki/artigo', artigo()!.id, 'editar']" class="botao acao-secundaria">Editar</a>
            <a [routerLink]="['/wiki/artigo', artigo()!.id, 'revisoes']" class="botao acao-terciaria">Histórico</a>
          </div>
        </div>

        <!-- Layout: TOC + conteúdo -->
        <div class="wiki-layout">
          <!-- Sumário lateral (só se tiver headings) -->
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

          <!-- Corpo do artigo -->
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

            <!-- HTML do corpo renderizado -->
            <div #corpoEl [innerHTML]="artigo()!.corpo" class="wiki-artigo-html"></div>

            <!-- Rodapé com metadados -->
            <footer class="wiki-artigo-rodape">
              @if (artigo()!.proprietario_nome) {
                <span>Responsável: <strong>{{ artigo()!.proprietario_nome }}</strong></span>
              }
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
        <p class="texto-vazio">Artigo não encontrado.</p>
      }
    </div>
  `,
})
export class WikiArtigoComponent implements OnInit, AfterViewInit {
  private readonly api = inject(WikiApiService);
  private readonly route = inject(ActivatedRoute);

  protected readonly carregando = signal(true);
  protected readonly artigo = signal<ArtigoLeitura | null>(null);
  protected readonly toc = signal<EntradaToc[]>([]);

  @ViewChild('corpoEl') private corpoEl?: ElementRef<HTMLDivElement>;

  ngOnInit(): void {
    const id = this.route.snapshot.paramMap.get('id') ?? '';
    this.api.artigoDetalhe(id).subscribe({
      next: (a) => { this.artigo.set(a); this.carregando.set(false); },
      error: () => this.carregando.set(false),
    });
  }

  ngAfterViewInit(): void {
    // Aguarda o Angular renderizar o [innerHTML] antes de construir o TOC
    queueMicrotask(() => this.construirToc());
  }

  protected get revisar_vencido(): () => boolean {
    return () => {
      const data = this.artigo()?.revisar_ate;
      return !!data && new Date(data) < new Date();
    };
  }

  /** Varre os H2/H3 do corpo renderizado e monta o TOC com âncoras. */
  private construirToc(): void {
    const el = this.corpoEl?.nativeElement;
    if (!el) return;

    const headings = Array.from(el.querySelectorAll('h2, h3')) as HTMLElement[];
    const entradas: EntradaToc[] = headings.map((h, i) => {
      // Gera um id único a partir do texto (slug simples)
      const id = h.id || `h-${i}-${h.textContent!.toLowerCase().replace(/[^a-z0-9]+/g, '-').substring(0, 40)}`;
      h.id = id;
      // Adiciona âncora visível ao hover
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
