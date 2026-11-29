import { Component, inject, OnInit, signal } from '@angular/core';
import { RouterLink } from '@angular/router';

import { EsqueletoComponent } from '../../../shared/componentes/esqueleto/esqueleto.component';
import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { ChamadosApiService } from '../chamados-api.service';
import { ROTULOS_UNIDADE, Sla } from '../chamados.models';

@Component({
  selector: 'app-slas-lista',
  standalone: true,
  imports: [RouterLink, EsqueletoComponent],
  template: `
    <div class="modulo-chamados">
      <div class="cabecalho-secao-params">
        <a routerLink="/chamados/parametros" class="link-voltar-params">← Parâmetros</a>
      </div>
      <section class="painel-gestao protocolo">
        <div class="barra-lista-params">
          <h2>SLAs</h2>
          <a routerLink="./novo" class="acao-primaria">Novo SLA</a>
        </div>

        @if (carregando()) {
          <app-esqueleto tipo="tabela" [linhas]="4" [colunas]="5" />
        } @else {
          @if (!lista().length) {
            <p class="aviso-formulario erro">Cadastre antes um expediente: todo SLA conta só dentro do horário de trabalho.</p>
          }
          <div class="tabela-gestao-envoltorio">
            <table class="tabela-gestao">
              <thead>
                <tr><th>SLA</th><th>Tipo</th><th>Prazo</th><th>Expediente</th><th></th></tr>
              </thead>
              <tbody>
                @for (s of lista(); track s.id) {
                  <tr>
                    <td>
                      <strong>{{ s.nome }}</strong>
                      @if (!s.ativo) { <span class="selo-status" data-chamado="neutro">Inativo</span> }
                    </td>
                    <td>{{ s.tipo === 'tto' ? 'Atendimento' : 'Solução' }}</td>
                    <td>{{ s.tempo }} {{ unidade(s) }}</td>
                    <td>{{ s.expediente_nome }}</td>
                    <td>
                      <div class="botoes-linha">
                        <a [routerLink]="['./', s.id]" class="acao-secundaria acao-pequena">Editar</a>
                        <button type="button" class="acao-perigo acao-pequena" (click)="excluir(s)">Excluir</button>
                      </div>
                    </td>
                  </tr>
                } @empty {
                  <tr><td colspan="5" class="estado-vazio">Nenhum SLA cadastrado.</td></tr>
                }
              </tbody>
            </table>
          </div>
        }
      </section>
    </div>
  `,
})
export class SlasListaComponent implements OnInit {
  private readonly api = inject(ChamadosApiService);
  private readonly dialogos = inject(DialogosService);

  protected readonly carregando = signal(true);
  protected readonly lista = signal<Sla[]>([]);

  ngOnInit(): void {
    this.recarregar();
  }

  private recarregar(): void {
    this.api.slas().subscribe({
      next: (x) => { this.lista.set(x); this.carregando.set(false); },
      error: (e) => { this.carregando.set(false); this.dialogos.mostrarErro(e, 'Não foi possível carregar os SLAs'); },
    });
  }

  protected unidade(s: Sla): string {
    return ROTULOS_UNIDADE[s.unidade];
  }

  protected async excluir(s: Sla): Promise<void> {
    const ok = await this.dialogos.confirmar({
      titulo: `Excluir o SLA "${s.nome}"?`,
      mensagem: 'Só é possível excluir um SLA que nenhum serviço nem nenhum chamado usa. Não há como desfazer.',
      rotuloConfirmar: 'Excluir SLA', segundos: 3,
    });
    if (!ok) return;
    this.api.excluirSla(s.id).subscribe({
      next: () => this.recarregar(),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível excluir'),
    });
  }
}
