import { Component, inject, OnInit, signal } from '@angular/core';
import { RouterLink } from '@angular/router';

import { EsqueletoComponent } from '../../../shared/componentes/esqueleto/esqueleto.component';
import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { ChamadosApiService } from '../chamados-api.service';
import { DIAS_SEMANA, Expediente, FaixaExpediente } from '../chamados.models';

@Component({
  selector: 'app-expedientes-lista',
  standalone: true,
  imports: [RouterLink, EsqueletoComponent],
  template: `
    <div class="modulo-chamados">
      <div class="cabecalho-secao-params">
        <a routerLink="/chamados/parametros" class="link-voltar-params">← Parâmetros</a>
      </div>
      <section class="painel-gestao protocolo">
        <div class="barra-lista-params">
          <h2>Expedientes</h2>
          <a routerLink="./novo" class="acao-primaria">Novo expediente</a>
        </div>

        @if (carregando()) {
          <app-esqueleto tipo="tabela" [linhas]="3" [colunas]="3" />
        } @else {
          <div class="tabela-gestao-envoltorio">
            <table class="tabela-gestao">
              <thead>
                <tr><th>Expediente</th><th>Horários</th><th></th></tr>
              </thead>
              <tbody>
                @for (e of lista(); track e.id) {
                  <tr>
                    <td>
                      <strong>{{ e.nome }}</strong>
                      @if (!e.ativo) { <span class="selo-status" data-chamado="neutro">Inativo</span> }
                    </td>
                    <td>{{ resumo(e.faixas) }}</td>
                    <td>
                      <div class="botoes-linha">
                        <a [routerLink]="['./', e.id]" class="acao-secundaria acao-pequena">Editar</a>
                        <button type="button" class="acao-perigo acao-pequena" (click)="excluir(e)">Excluir</button>
                      </div>
                    </td>
                  </tr>
                } @empty {
                  <tr><td colspan="3" class="estado-vazio">Nenhum expediente cadastrado.</td></tr>
                }
              </tbody>
            </table>
          </div>
        }
      </section>
    </div>
  `,
})
export class ExpedientesListaComponent implements OnInit {
  private readonly api = inject(ChamadosApiService);
  private readonly dialogos = inject(DialogosService);

  protected readonly carregando = signal(true);
  protected readonly lista = signal<Expediente[]>([]);

  ngOnInit(): void {
    this.recarregar();
  }

  private recarregar(): void {
    this.api.expedientes().subscribe({
      next: (x) => { this.lista.set(x); this.carregando.set(false); },
      error: (e) => { this.carregando.set(false); this.dialogos.mostrarErro(e, 'Não foi possível carregar os expedientes'); },
    });
  }

  protected resumo(faixas: FaixaExpediente[]): string {
    return faixas.map((f) => `${DIAS_SEMANA[f.dia_semana].slice(0, 3)} ${f.inicio.slice(0, 5)}–${f.fim.slice(0, 5)}`).join(' · ');
  }

  protected async excluir(e: Expediente): Promise<void> {
    const ok = await this.dialogos.confirmar({
      titulo: `Excluir o expediente "${e.nome}"?`,
      mensagem: 'Só é possível excluir um expediente que nenhum SLA usa. Não há como desfazer.',
      rotuloConfirmar: 'Excluir expediente', segundos: 3,
    });
    if (!ok) return;
    this.api.excluirExpediente(e.id).subscribe({
      next: () => this.recarregar(),
      error: (e2) => this.dialogos.mostrarErro(e2, 'Não foi possível excluir'),
    });
  }
}
