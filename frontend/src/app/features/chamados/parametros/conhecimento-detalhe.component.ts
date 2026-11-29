import { Component, inject, OnInit, signal } from '@angular/core';
import { FormsModule, NgForm } from '@angular/forms';
import { RouterLink, ActivatedRoute, Router } from '@angular/router';

import { EsqueletoComponent } from '../../../shared/componentes/esqueleto/esqueleto.component';
import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { EditorRicoComponent } from '../../contratacoes/editor-rico.component';
import { ChamadosApiService } from '../chamados-api.service';
import { GravacaoArtigo } from '../chamados.models';

@Component({
  selector: 'app-conhecimento-detalhe',
  standalone: true,
  imports: [RouterLink, FormsModule, EsqueletoComponent, EditorRicoComponent],
  template: `
    <div class="modulo-chamados">
      <div class="cabecalho-secao-params">
        <a routerLink="/chamados/parametros/conhecimento" class="link-voltar-params">← Base de Conhecimento</a>
      </div>
      <section class="painel-gestao protocolo">
        <div class="barra-lista-params">
          <h2>{{ editandoId() ? 'Editar artigo' : 'Novo artigo' }}</h2>
        </div>

        @if (carregando()) {
          <app-esqueleto tipo="formulario" [linhas]="4" />
        } @else {
          <form class="grade-formulario form-detalhe-params" (ngSubmit)="salvar(fm)" #fm="ngForm">
            <div class="ocupa-duas">
              <label for="art-titulo">Título do artigo</label>
              <input id="art-titulo" name="titulo" required minlength="5" maxlength="300"
                placeholder="Ex.: Como acessar a VPN fora do escritório" [(ngModel)]="artigo.titulo" />
            </div>

            <div>
              <label for="art-vis">Visibilidade</label>
              <select id="art-vis" name="visibilidade" [(ngModel)]="artigo.visibilidade">
                <option value="interna">Interna (só analistas)</option>
                <option value="publica">Pública (solicitante vê ao abrir chamado)</option>
              </select>
            </div>

            <div>
              <label for="art-tags">Tags <small>(separadas por vírgula)</small></label>
              <input id="art-tags" name="tags" placeholder="vpn, acesso remoto, senha"
                [ngModel]="tagsTexto" (ngModelChange)="atualizarTags($event)" />
            </div>

            <div class="ocupa-duas">
              <label>Conteúdo do artigo</label>
              @defer (on viewport) {
                <app-editor-rico [(html)]="artigo.corpo" rotulo="Conteúdo do artigo" [colarFormatado]="true" />
              }
              @placeholder { <app-esqueleto tipo="formulario" [linhas]="4" /> }
            </div>

            @if (editandoId() && chamadoOrigem()) {
              <div class="ocupa-duas">
                <p class="dica-formulario">
                  Originado do chamado <strong>#{{ chamadoOrigem() }}</strong>.
                </p>
              </div>
            }

            <div class="ocupa-duas acoes-detalhe-params">
              <button type="button" class="acao-secundaria" routerLink="/chamados/parametros/conhecimento">Cancelar</button>
              <button type="submit" class="acao-primaria" [class.carregando]="salvando()"
                [disabled]="fm.invalid || !artigo.corpo.trim() || salvando()">
                {{ editandoId() ? 'Salvar alterações' : 'Criar artigo' }}
              </button>
            </div>
          </form>
        }
      </section>
    </div>
  `,
})
export class ConhecimentoDetalheComponent implements OnInit {
  private readonly api = inject(ChamadosApiService);
  private readonly rota = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly dialogos = inject(DialogosService);

  protected readonly editandoId = signal<string | null>(null);
  protected readonly carregando = signal(true);
  protected readonly salvando = signal(false);
  protected readonly chamadoOrigem = signal<number | null>(null);

  protected artigo: GravacaoArtigo = {
    titulo: '', corpo: '', tags: [], visibilidade: 'interna', servico_ids: [], chamado_origem_numero: null,
  };
  protected tagsTexto = '';

  ngOnInit(): void {
    const id = this.rota.snapshot.paramMap.get('id');
    if (id && id !== 'novo') {
      this.api.listarArtigos().subscribe({
        next: (lista) => {
          const item = lista.find((a) => a.id === id);
          if (item) {
            this.editandoId.set(id);
            this.artigo = {
              titulo: item.titulo, corpo: item.corpo, tags: item.tags,
              visibilidade: item.visibilidade as 'interna' | 'publica',
              servico_ids: [], chamado_origem_numero: item.chamado_origem_numero,
            };
            this.tagsTexto = item.tags.join(', ');
            this.chamadoOrigem.set(item.chamado_origem_numero);
          }
          this.carregando.set(false);
        },
        error: () => this.carregando.set(false),
      });
    } else {
      this.carregando.set(false);
    }
  }

  protected atualizarTags(valor: string): void {
    this.tagsTexto = valor;
    this.artigo.tags = valor.split(',').map((t) => t.trim()).filter(Boolean);
  }

  protected salvar(form: NgForm): void {
    if (form.invalid || !this.artigo.corpo.trim()) return;
    this.salvando.set(true);
    this.api.salvarArtigo(this.editandoId(), this.artigo).subscribe({
      next: () => {
        this.salvando.set(false);
        void this.router.navigate(['/chamados/parametros/conhecimento']);
      },
      error: (e) => {
        this.salvando.set(false);
        this.dialogos.mostrarErro(e, 'Não foi possível salvar o artigo');
      },
    });
  }
}
