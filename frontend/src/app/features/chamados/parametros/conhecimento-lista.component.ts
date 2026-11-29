import { Component, inject, OnInit, signal } from '@angular/core';
import { RouterLink } from '@angular/router';

import { EsqueletoComponent } from '../../../shared/componentes/esqueleto/esqueleto.component';
import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { ChamadosApiService } from '../chamados-api.service';
import { ArtigoLeitura } from '../chamados.models';

@Component({
  selector: 'app-conhecimento-lista',
  standalone: true,
  imports: [RouterLink, EsqueletoComponent],
  template: `
    <div class="modulo-chamados">
      <div class="cabecalho-secao-params">
        <a routerLink="/chamados/parametros" class="link-voltar-params">← Parâmetros</a>
      </div>
      <section class="painel-gestao protocolo">
        <div class="barra-lista-params">
          <h2>Base de Conhecimento</h2>
          <a routerLink="./novo" class="acao-primaria">Novo artigo</a>
        </div>
        <p class="dica-formulario">
          Artigos publicados a partir de soluções de chamados. Visíveis como sugestão ao solicitante ao digitar a descrição do chamado.
        </p>

        @if (carregando()) {
          <app-esqueleto tipo="tabela" [linhas]="5" [colunas]="4" />
        } @else {
          <div class="tabela-gestao-envoltorio">
            <table class="tabela-gestao">
              <thead>
                <tr>
                  <th>Título</th>
                  <th>Visibilidade</th>
                  <th>Visualizações</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                @for (a of lista(); track a.id) {
                  <tr>
                    <td>
                      <strong>{{ a.titulo }}</strong>
                      @if (!a.ativo) { <span class="selo-status" data-chamado="neutro">Arquivado</span> }
                      @if (a.tags.length) {
                        <div class="artigo-tags">
                          @for (t of a.tags; track t) { <span class="artigo-tag">{{ t }}</span> }
                        </div>
                      }
                    </td>
                    <td>
                      @if (a.visibilidade === 'publica') {
                        <span class="selo-status" data-chamado="ok">Pública</span>
                      } @else {
                        <span class="selo-status" data-chamado="neutro">Interna</span>
                      }
                    </td>
                    <td>{{ a.visualizacoes }}</td>
                    <td>
                      <div class="botoes-linha">
                        <a [routerLink]="['./', a.id]" class="acao-secundaria acao-pequena">Editar</a>
                        @if (a.ativo) {
                          <button type="button" class="acao-perigo acao-pequena" (click)="arquivar(a)">Arquivar</button>
                        }
                      </div>
                    </td>
                  </tr>
                } @empty {
                  <tr><td colspan="4" class="estado-vazio">Nenhum artigo cadastrado. Crie o primeiro ou resolva um chamado — será proposto automaticamente.</td></tr>
                }
              </tbody>
            </table>
          </div>
        }
      </section>
    </div>
  `,
})
export class ConhecimentoListaComponent implements OnInit {
  private readonly api = inject(ChamadosApiService);
  private readonly dialogos = inject(DialogosService);

  protected readonly carregando = signal(true);
  protected readonly lista = signal<ArtigoLeitura[]>([]);

  ngOnInit(): void {
    this.recarregar();
  }

  private recarregar(): void {
    this.api.listarArtigos().subscribe({
      next: (x) => { this.lista.set(x); this.carregando.set(false); },
      error: (e) => { this.carregando.set(false); this.dialogos.mostrarErro(e, 'Não foi possível carregar os artigos'); },
    });
  }

  protected async arquivar(a: ArtigoLeitura): Promise<void> {
    const ok = await this.dialogos.confirmar({
      titulo: `Arquivar o artigo "${a.titulo}"?`,
      mensagem: 'O artigo não aparecerá mais nas sugestões. Pode ser editado novamente depois.',
      rotuloConfirmar: 'Arquivar', segundos: 3,
    });
    if (!ok) return;
    this.api.arquivarArtigo(a.id).subscribe({
      next: () => this.recarregar(),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível arquivar'),
    });
  }
}
