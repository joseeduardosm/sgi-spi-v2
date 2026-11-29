import { Component, computed, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';

import { EsqueletoComponent } from '../../../shared/componentes/esqueleto/esqueleto.component';
import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { ChamadosApiService } from '../chamados-api.service';
import { SetorAtendimento } from '../chamados.models';

@Component({
  selector: 'app-setores-parametros',
  standalone: true,
  imports: [RouterLink, FormsModule, EsqueletoComponent],
  template: `
    <div class="modulo-chamados">
      <div class="cabecalho-secao-params">
        <a routerLink="/chamados/parametros" class="link-voltar-params">← Parâmetros</a>
      </div>
      <section class="painel-gestao protocolo">
        <div class="barra-lista-params">
          <h2>Setores de atendimento</h2>
        </div>
        <p class="dica-formulario">Todo setor ativo pode atender chamados. Marque "vê todos" para os membros que atendem enxergarem os chamados de todos os setores.</p>

        @if (carregando()) {
          <app-esqueleto tipo="tabela" [linhas]="8" [colunas]="2" />
        } @else {
          <div class="barra-protocolo">
            <div class="campo">
              <label for="pst-busca">Buscar setor</label>
              <input id="pst-busca" type="search" [ngModel]="busca()" (ngModelChange)="busca.set($event)" />
            </div>
          </div>
          <div class="tabela-gestao-envoltorio">
            <table class="tabela-gestao">
              <thead>
                <tr>
                  <th>Setor</th>
                  <th>Vê todos os chamados</th>
                </tr>
              </thead>
              <tbody>
                @for (x of filtrados(); track x.setor_id) {
                  <tr>
                    <td>
                      <strong>{{ x.nome }}</strong>
                      @if (x.caminho !== x.nome) { <br /><small>{{ x.caminho }}</small> }
                    </td>
                    <td>
                      <label class="linha-caixa">
                        <input type="checkbox" [checked]="x.ve_todos" (change)="salvar(x, $any($event.target).checked)" />
                        {{ x.ve_todos ? 'Sim' : 'Não' }}
                      </label>
                    </td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        }
      </section>
    </div>
  `,
})
export class SetoresComponent implements OnInit {
  private readonly api = inject(ChamadosApiService);
  private readonly dialogos = inject(DialogosService);

  protected readonly carregando = signal(true);
  protected readonly lista = signal<SetorAtendimento[]>([]);
  protected readonly busca = signal('');
  protected readonly filtrados = computed(() => {
    const termo = this.busca().trim().toLowerCase();
    return termo ? this.lista().filter((x) => x.caminho.toLowerCase().includes(termo)) : this.lista();
  });

  ngOnInit(): void {
    this.api.setoresAtendimento().subscribe({
      next: (x) => { this.lista.set(x); this.carregando.set(false); },
      error: (e) => { this.carregando.set(false); this.dialogos.mostrarErro(e, 'Não foi possível carregar os setores'); },
    });
  }

  protected salvar(x: SetorAtendimento, veTodos: boolean): void {
    this.api.salvarSetorAtendimento(x.setor_id, veTodos).subscribe({
      next: () => this.lista.update((l) => l.map((y) => (y.setor_id === x.setor_id ? { ...y, ve_todos: veTodos } : y))),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível salvar'),
    });
  }
}
