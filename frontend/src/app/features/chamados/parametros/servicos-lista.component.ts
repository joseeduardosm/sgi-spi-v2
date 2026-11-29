import { Component, computed, inject, OnInit, signal } from '@angular/core';
import { RouterLink } from '@angular/router';

import { EsqueletoComponent } from '../../../shared/componentes/esqueleto/esqueleto.component';
import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { ChamadosApiService } from '../chamados-api.service';
import { Servico } from '../chamados.models';

@Component({
  selector: 'app-servicos-lista',
  standalone: true,
  imports: [RouterLink, EsqueletoComponent],
  template: `
    <div class="modulo-chamados">
      <div class="cabecalho-secao-params">
        <a routerLink="/chamados/parametros" class="link-voltar-params">← Parâmetros</a>
      </div>
      <section class="painel-gestao protocolo">
        <div class="barra-lista-params">
          <h2>Serviços</h2>
          <a routerLink="./novo" class="acao-primaria">Novo serviço</a>
        </div>

        @if (semSetor().length) {
          <p class="aviso-formulario erro">Serviços ativos sem setor responsável: {{ semSetor().length }}. Corrija antes de abrir o módulo.</p>
        }

        @if (carregando()) {
          <app-esqueleto tipo="tabela" [linhas]="8" [colunas]="4" />
        } @else {
          <div class="tabela-gestao-envoltorio">
            <table class="tabela-gestao">
              <thead>
                <tr><th>Serviço</th><th>Setor responsável</th><th>Situação</th><th></th></tr>
              </thead>
              <tbody>
                @for (c of lista(); track c.id) {
                  <tr>
                    <td [style.padding-left.px]="12 + (c.nivel - 1) * 20">
                      <strong>{{ c.nome }}</strong>
                      @if (c.nivel > 1) { <br /><small>{{ c.caminho }}</small> }
                    </td>
                    <td>
                      {{ c.setor_efetivo_nome || '—' }}
                      @if (c.herda_setor && c.setor_efetivo_nome) { <small> (herdado)</small> }
                    </td>
                    <td>
                      @if (!c.ativa) {
                        <span class="selo-status" data-chamado="neutro">Inativa</span>
                      } @else if (!c.setor_efetivo_id) {
                        <span class="selo-situacao" data-prazo="perigo">Sem setor</span>
                      } @else {
                        <span class="selo-status" data-chamado="sucesso">Ativa</span>
                      }
                      @if (c.sigilosa) { <span class="selo-status" data-chamado="alerta">Sigilosa</span> }
                    </td>
                    <td>
                      <div class="botoes-linha">
                        <a [routerLink]="['./', c.id]" class="acao-secundaria acao-pequena">Editar</a>
                        <button type="button" class="acao-perigo acao-pequena" (click)="excluir(c)">Excluir</button>
                      </div>
                    </td>
                  </tr>
                } @empty {
                  <tr><td colspan="4" class="estado-vazio">Nenhum serviço. Crie o primeiro acima.</td></tr>
                }
              </tbody>
            </table>
          </div>
        }
      </section>
    </div>
  `,
})
export class ServicosListaComponent implements OnInit {
  private readonly api = inject(ChamadosApiService);
  private readonly dialogos = inject(DialogosService);

  protected readonly carregando = signal(true);
  protected readonly lista = signal<Servico[]>([]);
  protected readonly semSetor = computed(() => this.lista().filter((c) => c.ativa && !c.setor_efetivo_id));

  ngOnInit(): void {
    this.recarregar();
  }

  private recarregar(): void {
    this.api.servicos().subscribe({
      next: (x) => { this.lista.set(x); this.carregando.set(false); },
      error: (e) => { this.carregando.set(false); this.dialogos.mostrarErro(e, 'Não foi possível carregar os serviços'); },
    });
  }

  protected async excluir(c: Servico): Promise<void> {
    const ok = await this.dialogos.confirmar({
      titulo: `Excluir o serviço "${c.nome}"?`,
      mensagem: 'Só é possível excluir um serviço sem subserviços e que nunca teve chamado. Não há como desfazer.',
      rotuloConfirmar: 'Excluir serviço', segundos: 3,
    });
    if (!ok) return;
    this.api.excluirServico(c.id).subscribe({
      next: () => this.recarregar(),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível excluir o serviço'),
    });
  }
}
