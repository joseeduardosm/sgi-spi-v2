// Criado por José Eduardo Santana Martins
// Histórico de revisões de um artigo wiki: lista de versões + side-by-side dos corpos selecionados.

import { Component, inject, OnInit, signal } from '@angular/core';
import { DatePipe } from '@angular/common';
import { ActivatedRoute, RouterLink } from '@angular/router';

import { EditorRicoComponent } from '../contratacoes/editor-rico.component';
import { EsqueletoComponent } from '../../shared/componentes/esqueleto/esqueleto.component';
import { RevisaoLeitura } from './wiki.models';
import { WikiApiService } from './wiki-api.service';

@Component({
  selector: 'app-wiki-revisoes',
  imports: [RouterLink, EditorRicoComponent, EsqueletoComponent, DatePipe],
  template: `
    <div class="pagina-conteudo">
      <div class="pagina-cabecalho">
        <div>
          <nav class="wiki-breadcrumb">
            <a routerLink="/wiki">Wiki</a>
            <span> / </span>
            <a [routerLink]="['/wiki/artigos', artigoId()]">Artigo</a>
            <span> / </span>
            <span>Histórico de revisões</span>
          </nav>
          <h1 class="pagina-titulo">Histórico de revisões</h1>
        </div>
      </div>

      @if (carregando()) {
        <app-esqueleto [linhas]="6" />
      } @else if (revisoes().length === 0) {
        <p class="texto-vazio">Nenhuma revisão registrada.</p>
      } @else {
        <!-- Lista de revisões para selecionar -->
        <div class="wiki-revisoes-lista">
          @for (rev of revisoes(); track rev.id) {
            <button
              type="button"
              class="wiki-revisao-item"
              [class.selecionada]="revisaoEsq()?.id === rev.id || revisaoDir()?.id === rev.id"
              (click)="selecionarRevisao(rev)"
            >
              <span class="wiki-rev-numero">v{{ rev.numero }}</span>
              <span class="wiki-rev-titulo">{{ rev.titulo }}</span>
              <span class="wiki-rev-autor">{{ rev.autor_nome ?? 'Desconhecido' }}</span>
              <span class="wiki-rev-data">{{ rev.criado_em | date:'dd/MM/yyyy HH:mm' }}</span>
            </button>
          }
        </div>

        <!-- Comparação side-by-side -->
        @if (revisaoEsq() && revisaoDir()) {
          <div class="wiki-revisoes-cabecalho">
            <div>
              <strong>v{{ revisaoEsq()!.numero }}</strong> — {{ revisaoEsq()!.autor_nome ?? 'Desconhecido' }}
              — {{ revisaoEsq()!.criado_em | date:'dd/MM/yyyy HH:mm' }}
            </div>
            <div>
              <strong>v{{ revisaoDir()!.numero }}</strong> — {{ revisaoDir()!.autor_nome ?? 'Desconhecido' }}
              — {{ revisaoDir()!.criado_em | date:'dd/MM/yyyy HH:mm' }}
            </div>
          </div>
          <div class="wiki-revisoes-grid">
            @defer (on idle) {
              <app-editor-rico [(html)]="corpoEsq" [somenteLeitura]="true" />
              <app-editor-rico [(html)]="corpoDir" [somenteLeitura]="true" />
            } @placeholder {
              <div class="esqueleto-editor" style="height:300px;"></div>
              <div class="esqueleto-editor" style="height:300px;"></div>
            }
          </div>
        } @else {
          <p class="wiki-revisoes-instrucao">Clique em duas revisões para compará-las lado a lado.</p>
        }
      }
    </div>
  `,
})
export class WikiRevisoesComponent implements OnInit {
  private readonly api = inject(WikiApiService);
  private readonly route = inject(ActivatedRoute);

  protected readonly carregando = signal(true);
  protected readonly revisoes = signal<RevisaoLeitura[]>([]);
  protected readonly artigoId = signal('');

  protected readonly revisaoEsq = signal<RevisaoLeitura | null>(null);
  protected readonly revisaoDir = signal<RevisaoLeitura | null>(null);
  protected corpoEsq = '';
  protected corpoDir = '';

  ngOnInit(): void {
    const id = this.route.snapshot.paramMap.get('id') ?? '';
    this.artigoId.set(id);
    this.api.revisoes(id).subscribe({
      next: (r) => { this.revisoes.set(r); this.carregando.set(false); },
      error: () => this.carregando.set(false),
    });
  }

  /** Seleciona revisões para comparação: 1ª clicada = esquerda, 2ª = direita; 3ª reseta para nova seleção. */
  protected selecionarRevisao(rev: RevisaoLeitura): void {
    if (!this.revisaoEsq() || (this.revisaoEsq() && this.revisaoDir())) {
      // Nenhuma ou ambas selecionadas: inicia nova seleção pela esquerda
      this.revisaoEsq.set(rev);
      this.revisaoDir.set(null);
      this.corpoEsq = rev.corpo;
      this.corpoDir = '';
    } else {
      // Esquerda selecionada: define a direita
      this.revisaoDir.set(rev);
      this.corpoDir = rev.corpo;
    }
  }
}
