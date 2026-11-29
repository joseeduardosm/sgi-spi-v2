import { Component, inject, OnInit, signal } from '@angular/core';
import { RouterLink } from '@angular/router';

import { EsqueletoComponent } from '../../../shared/componentes/esqueleto/esqueleto.component';
import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { ChamadosApiService } from '../chamados-api.service';
import { CategoriaItil } from '../chamados.models';

@Component({
  selector: 'app-itil-lista',
  standalone: true,
  imports: [RouterLink, EsqueletoComponent],
  template: `
    <div class="modulo-chamados">
      <div class="cabecalho-secao-params">
        <a routerLink="/chamados/parametros" class="link-voltar-params">← Parâmetros</a>
      </div>
      <section class="painel-gestao protocolo">
        <div class="barra-lista-params">
          <h2>Categorias ITIL</h2>
          <a routerLink="./novo" class="acao-primaria">Nova categoria</a>
        </div>
        <p class="dica-formulario">
          A <strong>categoria ITIL</strong> é a classificação técnica do chamado (Servidores, Wi-Fi, Liberação de acesso...). É separada dos
          <strong>serviços</strong> que quem abre escolhe: só quem atende vê e classifica. As categorias do GLPI entram aqui na migração.
        </p>

        @if (carregando()) {
          <app-esqueleto tipo="tabela" [linhas]="6" [colunas]="4" />
        } @else {
          <div class="tabela-gestao-envoltorio">
            <table class="tabela-gestao">
              <thead>
                <tr><th>Categoria ITIL</th><th>Chamados</th><th>Situação</th><th></th></tr>
              </thead>
              <tbody>
                @for (i of lista(); track i.id) {
                  <tr>
                    <td [style.padding-left.px]="12 + (i.nivel - 1) * 20">
                      <strong>{{ i.nome }}</strong>
                      @if (i.nivel > 1) { <br /><small>{{ i.caminho }}</small> }
                    </td>
                    <td>{{ i.chamados }}</td>
                    <td>
                      @if (i.ativa) {
                        <span class="selo-status" data-chamado="sucesso">Ativa</span>
                      } @else {
                        <span class="selo-status" data-chamado="neutro">Inativa</span>
                      }
                    </td>
                    <td>
                      <div class="botoes-linha">
                        <a [routerLink]="['./', i.id]" class="acao-secundaria acao-pequena">Editar</a>
                        <button type="button" class="acao-perigo acao-pequena" (click)="excluir(i)">Excluir</button>
                      </div>
                    </td>
                  </tr>
                } @empty {
                  <tr><td colspan="4" class="estado-vazio">Nenhuma categoria ITIL. Crie a primeira acima ou traga as do GLPI na migração.</td></tr>
                }
              </tbody>
            </table>
          </div>
        }
      </section>
    </div>
  `,
})
export class ItilListaComponent implements OnInit {
  private readonly api = inject(ChamadosApiService);
  private readonly dialogos = inject(DialogosService);

  protected readonly carregando = signal(true);
  protected readonly lista = signal<CategoriaItil[]>([]);

  ngOnInit(): void {
    this.recarregar();
  }

  private recarregar(): void {
    this.api.categoriasItil().subscribe({
      next: (x) => { this.lista.set(x); this.carregando.set(false); },
      error: (e) => { this.carregando.set(false); this.dialogos.mostrarErro(e, 'Não foi possível carregar'); },
    });
  }

  protected async excluir(i: CategoriaItil): Promise<void> {
    const ok = await this.dialogos.confirmar({
      titulo: `Excluir a categoria ITIL "${i.nome}"?`,
      mensagem: 'Só é possível excluir sem subcategorias e sem chamados classificados nela (senão, desative). Não há como desfazer.',
      rotuloConfirmar: 'Excluir categoria ITIL', segundos: 3,
    });
    if (!ok) return;
    this.api.excluirCategoriaItil(i.id).subscribe({
      next: () => this.recarregar(),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível excluir'),
    });
  }
}
