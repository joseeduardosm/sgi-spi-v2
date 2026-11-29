import { Component, inject, OnInit, signal } from '@angular/core';
import { RouterLink } from '@angular/router';

import { EsqueletoComponent } from '../../../shared/componentes/esqueleto/esqueleto.component';
import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { ChamadosApiService } from '../chamados-api.service';
import { MotivoPendencia } from '../chamados.models';

@Component({
  selector: 'app-motivos-lista',
  standalone: true,
  imports: [RouterLink, EsqueletoComponent],
  template: `
    <div class="modulo-chamados">
      <div class="cabecalho-secao-params">
        <a routerLink="/chamados/parametros" class="link-voltar-params">← Parâmetros</a>
      </div>
      <section class="painel-gestao protocolo">
        <div class="barra-lista-params">
          <h2>Motivos de pendência</h2>
          <a routerLink="./novo" class="acao-primaria">Novo motivo</a>
        </div>
        <p class="dica-formulario">Motivos para escolher ao pôr um chamado em "Pendente". Quem atende ainda pode escrever outro.</p>

        @if (carregando()) {
          <app-esqueleto tipo="tabela" [linhas]="4" [colunas]="2" />
        } @else {
          <div class="tabela-gestao-envoltorio">
            <table class="tabela-gestao">
              <thead>
                <tr><th>Motivo</th><th></th></tr>
              </thead>
              <tbody>
                @for (m of lista(); track m.id) {
                  <tr>
                    <td>
                      <strong>{{ m.nome }}</strong>
                      @if (!m.ativo) { <span class="selo-status" data-chamado="neutro">Inativo</span> }
                    </td>
                    <td>
                      <div class="botoes-linha">
                        <a [routerLink]="['./', m.id]" class="acao-secundaria acao-pequena">Editar</a>
                        <button type="button" class="acao-perigo acao-pequena" (click)="excluir(m)">Excluir</button>
                      </div>
                    </td>
                  </tr>
                } @empty {
                  <tr><td colspan="2" class="estado-vazio">Nenhum motivo cadastrado.</td></tr>
                }
              </tbody>
            </table>
          </div>
        }
      </section>
    </div>
  `,
})
export class MotivosListaComponent implements OnInit {
  private readonly api = inject(ChamadosApiService);
  private readonly dialogos = inject(DialogosService);

  protected readonly carregando = signal(true);
  protected readonly lista = signal<MotivoPendencia[]>([]);

  ngOnInit(): void {
    this.recarregar();
  }

  private recarregar(): void {
    this.api.parametrosMotivos().subscribe({
      next: (x) => { this.lista.set(x); this.carregando.set(false); },
      error: (e) => { this.carregando.set(false); this.dialogos.mostrarErro(e, 'Não foi possível carregar os motivos'); },
    });
  }

  protected async excluir(m: MotivoPendencia): Promise<void> {
    const ok = await this.dialogos.confirmar({
      titulo: `Excluir o motivo "${m.nome}"?`,
      mensagem: 'Os chamados que já ficaram pendentes por ele guardam o texto.',
      rotuloConfirmar: 'Excluir motivo', segundos: 3,
    });
    if (!ok) return;
    this.api.excluirMotivo(m.id).subscribe({
      next: () => this.recarregar(),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível excluir'),
    });
  }
}
