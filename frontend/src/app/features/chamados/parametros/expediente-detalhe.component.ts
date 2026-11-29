import { Component, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink, ActivatedRoute, Router } from '@angular/router';

import { EsqueletoComponent } from '../../../shared/componentes/esqueleto/esqueleto.component';
import { CampoEscolhaComponent, OpcaoEscolha } from '../../../shared/componentes/campo-escolha/campo-escolha.component';
import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { ChamadosApiService } from '../chamados-api.service';
import { DIAS_SEMANA, Expediente, FaixaExpediente } from '../chamados.models';

@Component({
  selector: 'app-expediente-detalhe',
  standalone: true,
  imports: [RouterLink, FormsModule, EsqueletoComponent, CampoEscolhaComponent],
  template: `
    <div class="modulo-chamados">
      <div class="cabecalho-secao-params">
        <a routerLink="/chamados/parametros/expedientes" class="link-voltar-params">← Expedientes</a>
      </div>
      <section class="painel-gestao protocolo">
        <div class="barra-lista-params">
          <h2>{{ editandoId() ? 'Editar expediente' : 'Novo expediente' }}</h2>
          @if (editandoId()) {
            <button type="button" class="acao-perigo acao-pequena" (click)="excluir()">Excluir</button>
          }
        </div>

        @if (carregando()) {
          <app-esqueleto tipo="formulario" [linhas]="4" />
        } @else {
          <form class="form-detalhe-params" (ngSubmit)="salvar()" #fe="ngForm">
            <div class="grade-formulario">
              <div class="ocupa-duas">
                <label for="pe-nome">Nome</label>
                <input id="pe-nome" name="nome" required maxlength="120" [(ngModel)]="dados.nome" />
              </div>
            </div>

            <!-- Faixas de horário -->
            @for (f of dados.faixas; track $index) {
              <div class="faixa-expediente">
                <div>
                  <label [for]="'pe-dia-' + $index">Dia</label>
                  <app-campo-escolha [idCampo]="'pe-dia-' + $index" [name]="'dia' + $index" [opcoes]="opDias" [(ngModel)]="f.dia_semana" />
                </div>
                <div>
                  <label [for]="'pe-ini-' + $index">Início</label>
                  <input [id]="'pe-ini-' + $index" type="time" [name]="'ini' + $index" required [(ngModel)]="f.inicio" />
                </div>
                <div>
                  <label [for]="'pe-fim-' + $index">Fim</label>
                  <input [id]="'pe-fim-' + $index" type="time" [name]="'fim' + $index" required [(ngModel)]="f.fim" />
                </div>
                <button type="button" class="acao-perigo acao-pequena" (click)="removerFaixa($index)" [disabled]="dados.faixas.length === 1">Remover</button>
              </div>
            }

            <label class="linha-caixa">
              <input type="checkbox" name="ativo" [(ngModel)]="dados.ativo" /> Ativo
            </label>

            <div class="acoes-detalhe-params" style="border-top: none; padding-top: var(--spi-espaco-16);">
              <button type="button" class="acao-secundaria" (click)="adicionarFaixa()">Adicionar faixa</button>
              <button type="submit" class="acao-primaria" [class.carregando]="salvando()" [disabled]="fe.invalid || salvando()">
                {{ editandoId() ? 'Salvar' : 'Criar expediente' }}
              </button>
            </div>
          </form>
        }
      </section>
    </div>
  `,
})
export class ExpedienteDetalheComponent implements OnInit {
  private readonly api = inject(ChamadosApiService);
  private readonly rota = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly dialogos = inject(DialogosService);

  protected readonly editandoId = signal<string | null>(null);
  protected readonly carregando = signal(true);
  protected readonly salvando = signal(false);

  protected dados: { nome: string; ativo: boolean; faixas: FaixaExpediente[] } = this.padrao();

  protected readonly opDias: OpcaoEscolha[] = DIAS_SEMANA.map((rotulo, valor) => ({ valor, rotulo }));

  private padrao(): { nome: string; ativo: boolean; faixas: FaixaExpediente[] } {
    return { nome: '', ativo: true, faixas: [0, 1, 2, 3, 4].map((d) => ({ dia_semana: d, inicio: '08:00', fim: '18:00' })) };
  }

  ngOnInit(): void {
    const id = this.rota.snapshot.paramMap.get('id');
    if (id) {
      this.api.expedientes().subscribe({
        next: (lista) => {
          const item = lista.find((e) => e.id === id);
          if (item) {
            this.editandoId.set(id);
            this.dados = { nome: item.nome, ativo: item.ativo, faixas: item.faixas.map((f) => ({ dia_semana: f.dia_semana, inicio: f.inicio.slice(0, 5), fim: f.fim.slice(0, 5) })) };
          }
          this.carregando.set(false);
        },
        error: () => this.carregando.set(false),
      });
    } else {
      this.carregando.set(false);
    }
  }

  protected adicionarFaixa(): void {
    this.dados.faixas = [...this.dados.faixas, { dia_semana: 0, inicio: '08:00', fim: '18:00' }];
  }

  protected removerFaixa(indice: number): void {
    this.dados.faixas = this.dados.faixas.filter((_, i) => i !== indice);
  }

  protected salvar(): void {
    this.salvando.set(true);
    this.api.salvarExpediente(this.editandoId(), this.dados).subscribe({
      next: () => {
        this.salvando.set(false);
        this.router.navigate(['/chamados/parametros/expedientes']);
      },
      error: (e) => {
        this.salvando.set(false);
        this.dialogos.mostrarErro(e, 'Não foi possível salvar');
      },
    });
  }

  protected async excluir(): Promise<void> {
    const id = this.editandoId();
    if (!id) return;
    const ok = await this.dialogos.confirmar({
      titulo: `Excluir o expediente "${this.dados.nome}"?`,
      mensagem: 'Só é possível excluir um expediente que nenhum SLA usa. Não há como desfazer.',
      rotuloConfirmar: 'Excluir expediente', segundos: 3,
    });
    if (!ok) return;
    this.api.excluirExpediente(id).subscribe({
      next: () => this.router.navigate(['/chamados/parametros/expedientes']),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível excluir'),
    });
  }
}
