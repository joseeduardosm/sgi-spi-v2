import { Component, inject, OnInit, signal } from '@angular/core';
import { RouterLink } from '@angular/router';

import { EsqueletoComponent } from '../../../shared/componentes/esqueleto/esqueleto.component';
import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { ChamadosApiService } from '../chamados-api.service';
import { dataHora, Recorrente } from '../chamados.models';

@Component({
  selector: 'app-recorrentes-lista',
  standalone: true,
  imports: [RouterLink, EsqueletoComponent],
  template: `
    <div class="modulo-chamados">
      <div class="cabecalho-secao-params">
        <a routerLink="/chamados/parametros" class="link-voltar-params">← Parâmetros</a>
      </div>
      <section class="painel-gestao protocolo">
        <div class="barra-lista-params">
          <h2>Recorrentes</h2>
          <a routerLink="./novo" class="acao-primaria">Novo recorrente</a>
        </div>

        @if (carregando()) {
          <app-esqueleto tipo="tabela" [linhas]="5" [colunas]="5" />
        } @else {
          <div class="tabela-gestao-envoltorio">
            <table class="tabela-gestao">
              <thead>
                <tr><th>Recorrente</th><th>Período</th><th>Próxima</th><th>Última</th><th></th></tr>
              </thead>
              <tbody>
                @for (r of lista(); track r.id) {
                  <tr>
                    <td>
                      <strong>{{ r.nome }}</strong>
                      @if (!r.ativo) { <span class="selo-status" data-chamado="neutro">Inativo</span> }
                      <br /><small>{{ rotuloDest(r) }} · em nome de {{ r.solicitante_nome }}</small>
                    </td>
                    <td>A cada {{ r.periodicidade_quantidade }} {{ rotuloPeriodo(r) }}{{ r.so_dias_uteis ? ' (dias úteis)' : '' }}</td>
                    <td>{{ dataHora(r.proxima_em) }}</td>
                    <td>{{ r.ultima_geracao_em ? dataHora(r.ultima_geracao_em) : '—' }}</td>
                    <td>
                      <div class="botoes-linha">
                        <a [routerLink]="['./', r.id]" class="acao-secundaria acao-pequena">Editar</a>
                        <button type="button" class="acao-perigo acao-pequena" (click)="excluir(r)">Excluir</button>
                      </div>
                    </td>
                  </tr>
                } @empty {
                  <tr><td colspan="5" class="estado-vazio">Nenhum chamado recorrente.</td></tr>
                }
              </tbody>
            </table>
          </div>
        }
      </section>
    </div>
  `,
})
export class RecorrentesListaComponent implements OnInit {
  private readonly api = inject(ChamadosApiService);
  private readonly dialogos = inject(DialogosService);

  protected readonly carregando = signal(true);
  protected readonly lista = signal<Recorrente[]>([]);
  protected readonly dataHora = dataHora;

  ngOnInit(): void {
    this.recarregar();
  }

  private recarregar(): void {
    this.api.recorrentes().subscribe({
      next: (x) => { this.lista.set(x); this.carregando.set(false); },
      error: (e) => { this.carregando.set(false); this.dialogos.mostrarErro(e, 'Não foi possível carregar os recorrentes'); },
    });
  }

  protected rotuloPeriodo(r: Recorrente): string {
    return { dia: 'dia(s)', semana: 'semana(s)', mes: 'mês(es)' }[r.periodicidade_unidade];
  }

  protected rotuloDest(r: Recorrente): string {
    if (!r.destinatarios?.length) return 'Sem destinatário';
    const setores = r.destinatarios.filter((d) => d.setor_id !== null).length;
    const pessoas = r.destinatarios.filter((d) => d.usuario_id !== null).length;
    const partes: string[] = [];
    if (setores) partes.push(`${setores} setor${setores > 1 ? 'es' : ''}`);
    if (pessoas) partes.push(`${pessoas} pessoa${pessoas > 1 ? 's' : ''}`);
    return partes.join(', ');
  }

  protected async excluir(r: Recorrente): Promise<void> {
    const ok = await this.dialogos.confirmar({
      titulo: `Excluir o recorrente "${r.nome}"?`,
      mensagem: 'Os chamados que ele já abriu continuam.',
      rotuloConfirmar: 'Excluir recorrente', segundos: 3,
    });
    if (!ok) return;
    this.api.excluirRecorrente(r.id).subscribe({
      next: () => this.recarregar(),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível excluir'),
    });
  }
}
