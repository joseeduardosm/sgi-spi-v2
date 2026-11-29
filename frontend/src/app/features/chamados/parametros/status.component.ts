import { Component, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';

import { EsqueletoComponent } from '../../../shared/componentes/esqueleto/esqueleto.component';
import { CampoEscolhaComponent, OpcaoEscolha } from '../../../shared/componentes/campo-escolha/campo-escolha.component';
import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { ChamadosApiService } from '../chamados-api.service';
import { CorStatus, ROTULOS_COR, StatusApresentacao, Substatus } from '../chamados.models';

@Component({
  selector: 'app-status-parametros',
  standalone: true,
  imports: [RouterLink, FormsModule, EsqueletoComponent, CampoEscolhaComponent],
  template: `
    <div class="modulo-chamados">
      <div class="cabecalho-secao-params">
        <a routerLink="/chamados/parametros" class="link-voltar-params">← Parâmetros</a>
      </div>
      <section class="painel-gestao protocolo">
        <div class="barra-lista-params">
          <h2>Status</h2>
        </div>
        <p class="dica-formulario">Os cinco status são fixos (as regras de prazo e de encerramento dependem deles). Aqui muda só o nome exibido e a cor.</p>

        @if (carregando()) {
          <app-esqueleto tipo="tabela" [linhas]="5" [colunas]="4" />
        } @else {
          <!-- Grade inline dos 5 status fixos (exceção ao padrão lista→detalhe: só 2 campos editáveis) -->
          <div class="tabela-gestao-envoltorio">
            <table class="tabela-gestao">
              <thead>
                <tr><th>Status</th><th>Nome exibido</th><th>Cor</th><th>Prévia</th><th></th></tr>
              </thead>
              <tbody>
                @for (x of statusEdicao; track x.status_base) {
                  <tr>
                    <td><span class="texto-codigo">{{ x.status_base }}</span></td>
                    <td><input [name]="'st-nome-' + x.status_base" [attr.aria-label]="'Nome de ' + x.status_base" maxlength="60" [(ngModel)]="x.nome" /></td>
                    <td>
                      <app-campo-escolha [name]="'st-cor-' + x.status_base" [rotuloAcessivel]="'Cor de ' + x.status_base" [opcoes]="opCores" [(ngModel)]="x.cor" />
                    </td>
                    <td><span class="selo-status" [attr.data-chamado]="x.cor">{{ x.nome }}</span></td>
                    <td>
                      <button type="button" class="acao-secundaria acao-pequena" [disabled]="salvando()" (click)="salvarStatus(x.status_base, x.nome, x.cor)">Salvar</button>
                    </td>
                  </tr>
                }
              </tbody>
            </table>
          </div>

          <!-- Sub-status: lista com link para detalhe -->
          <h3 class="titulo-secao-parametros">Sub-status</h3>
          <p class="dica-formulario">Detalham um status sem mudar as regras dele (ex.: "Aguardando peça" dentro de "Em atendimento"). Quem atende escolhe no chamado.</p>
          <div class="barra-lista-params" style="padding-top: 0; border-bottom: none;">
            <span></span>
            <a routerLink="/chamados/parametros/substatus/novo" class="acao-primaria acao-pequena">Novo sub-status</a>
          </div>
          <div class="tabela-gestao-envoltorio">
            <table class="tabela-gestao">
              <thead>
                <tr><th>Sub-status</th><th>Dentro de</th><th></th></tr>
              </thead>
              <tbody>
                @for (x of listaSubstatus(); track x.id) {
                  <tr>
                    <td>
                      <span class="selo-status" [attr.data-chamado]="x.cor">{{ x.nome }}</span>
                      @if (!x.ativo) { <span class="selo-status" data-chamado="neutro">Inativo</span> }
                    </td>
                    <td>{{ nomeStatus(x.status_base) }}</td>
                    <td>
                      <div class="botoes-linha">
                        <a [routerLink]="['/chamados/parametros/substatus', x.id]" class="acao-secundaria acao-pequena">Editar</a>
                        <button type="button" class="acao-perigo acao-pequena" (click)="excluirSubstatus(x)">Excluir</button>
                      </div>
                    </td>
                  </tr>
                } @empty {
                  <tr><td colspan="3" class="estado-vazio">Nenhum sub-status.</td></tr>
                }
              </tbody>
            </table>
          </div>
        }
      </section>
    </div>
  `,
})
export class StatusComponent implements OnInit {
  private readonly api = inject(ChamadosApiService);
  private readonly dialogos = inject(DialogosService);

  protected readonly carregando = signal(true);
  protected readonly salvando = signal(false);
  protected statusEdicao: StatusApresentacao[] = [];
  protected readonly listaSubstatus = signal<Substatus[]>([]);

  protected readonly cores = Object.entries(ROTULOS_COR) as [CorStatus, string][];
  protected readonly opCores: OpcaoEscolha[] = (Object.entries(ROTULOS_COR) as [string, string][]).map(([valor, rotulo]) => ({ valor, rotulo }));

  ngOnInit(): void {
    let pendentes = 2;
    const pronto = () => --pendentes === 0 && this.carregando.set(false);
    this.api.statusBase().subscribe({ next: (x) => { this.statusEdicao = x.map((y) => ({ ...y })); pronto(); } });
    this.api.substatus().subscribe({ next: (x) => { this.listaSubstatus.set(x); pronto(); } });
  }

  protected nomeStatus(base: string): string {
    return this.statusEdicao.find((x) => x.status_base === base)?.nome ?? base;
  }

  protected salvarStatus(base: string, nome: string, cor: string): void {
    this.salvando.set(true);
    this.api.salvarStatus(base, nome, cor).subscribe({
      next: (x) => {
        this.salvando.set(false);
        this.statusEdicao = x.map((y: StatusApresentacao) => ({ ...y }));
      },
      error: (e) => {
        this.salvando.set(false);
        this.dialogos.mostrarErro(e, 'Não foi possível salvar');
      },
    });
  }

  protected async excluirSubstatus(x: Substatus): Promise<void> {
    const ok = await this.dialogos.confirmar({
      titulo: `Excluir o sub-status "${x.nome}"?`,
      mensagem: 'Os chamados que estão nele ficam só com o status principal.',
      rotuloConfirmar: 'Excluir sub-status', segundos: 3,
    });
    if (!ok) return;
    this.api.excluirSubstatus(x.id).subscribe({
      next: () => this.api.substatus().subscribe((y) => this.listaSubstatus.set(y)),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível excluir'),
    });
  }
}
