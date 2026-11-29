import { Component, inject, OnInit, signal } from '@angular/core';
import { RouterLink } from '@angular/router';

import { EsqueletoComponent } from '../../../shared/componentes/esqueleto/esqueleto.component';
import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { ChamadosApiService } from '../chamados-api.service';
import { RespostaPronta } from '../chamados.models';

@Component({
  selector: 'app-respostas-lista',
  standalone: true,
  imports: [RouterLink, EsqueletoComponent],
  template: `
    <div class="modulo-chamados">
      <div class="cabecalho-secao-params">
        <a routerLink="/chamados/parametros" class="link-voltar-params">← Parâmetros</a>
      </div>
      <section class="painel-gestao protocolo">
        <div class="barra-lista-params">
          <h2>Respostas prontas</h2>
          <a routerLink="./novo" class="acao-primaria">Nova resposta</a>
        </div>
        <p class="dica-formulario">Textos que quem atende insere na resposta com um clique. Sem setor, valem para todos os que atendem.</p>

        @if (carregando()) {
          <app-esqueleto tipo="tabela" [linhas]="4" [colunas]="3" />
        } @else {
          <div class="tabela-gestao-envoltorio">
            <table class="tabela-gestao">
              <thead>
                <tr><th>Resposta pronta</th><th>Setor</th><th></th></tr>
              </thead>
              <tbody>
                @for (r of lista(); track r.id) {
                  <tr>
                    <td>
                      <strong>{{ r.titulo }}</strong>
                      @if (!r.ativo) { <span class="selo-status" data-chamado="neutro">Inativa</span> }
                    </td>
                    <td>{{ r.setor_nome || 'Todos' }}</td>
                    <td>
                      <div class="botoes-linha">
                        <a [routerLink]="['./', r.id]" class="acao-secundaria acao-pequena">Editar</a>
                        <button type="button" class="acao-perigo acao-pequena" (click)="excluir(r)">Excluir</button>
                      </div>
                    </td>
                  </tr>
                } @empty {
                  <tr><td colspan="3" class="estado-vazio">Nenhuma resposta pronta.</td></tr>
                }
              </tbody>
            </table>
          </div>
        }
      </section>
    </div>
  `,
})
export class RespostasListaComponent implements OnInit {
  private readonly api = inject(ChamadosApiService);
  private readonly dialogos = inject(DialogosService);

  protected readonly carregando = signal(true);
  protected readonly lista = signal<RespostaPronta[]>([]);

  ngOnInit(): void {
    this.recarregar();
  }

  private recarregar(): void {
    this.api.parametrosRespostas().subscribe({
      next: (x) => { this.lista.set(x); this.carregando.set(false); },
      error: (e) => { this.carregando.set(false); this.dialogos.mostrarErro(e, 'Não foi possível carregar as respostas'); },
    });
  }

  protected async excluir(r: RespostaPronta): Promise<void> {
    const ok = await this.dialogos.confirmar({
      titulo: `Excluir a resposta pronta "${r.titulo}"?`,
      mensagem: 'As respostas já enviadas com ela continuam.',
      rotuloConfirmar: 'Excluir resposta', segundos: 3,
    });
    if (!ok) return;
    this.api.excluirResposta(r.id).subscribe({
      next: () => this.recarregar(),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível excluir'),
    });
  }
}
