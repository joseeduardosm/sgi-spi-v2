import { Component, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink, ActivatedRoute, Router } from '@angular/router';

import { EsqueletoComponent } from '../../../shared/componentes/esqueleto/esqueleto.component';
import { CampoEscolhaComponent, OpcaoEscolha } from '../../../shared/componentes/campo-escolha/campo-escolha.component';
import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { ChamadosApiService } from '../chamados-api.service';
import { ROTULOS_COR, StatusApresentacao, Substatus } from '../chamados.models';

@Component({
  selector: 'app-substatus-detalhe',
  standalone: true,
  imports: [RouterLink, FormsModule, EsqueletoComponent, CampoEscolhaComponent],
  template: `
    <div class="modulo-chamados">
      <div class="cabecalho-secao-params">
        <a routerLink="/chamados/parametros/status" class="link-voltar-params">← Status</a>
      </div>
      <section class="painel-gestao protocolo">
        <div class="barra-lista-params">
          <h2>{{ editandoId() ? 'Editar sub-status' : 'Novo sub-status' }}</h2>
          @if (editandoId()) {
            <button type="button" class="acao-perigo acao-pequena" (click)="excluir()">Excluir</button>
          }
        </div>

        @if (carregando()) {
          <app-esqueleto tipo="formulario" [linhas]="4" />
        } @else {
          <form class="grade-formulario form-detalhe-params" (ngSubmit)="salvar()" #fs2="ngForm">
            <div>
              <label for="ps-sub-nome">Nome</label>
              <input id="ps-sub-nome" name="sub-nome" required maxlength="60" [(ngModel)]="dados.nome" />
            </div>
            <div>
              <label for="ps-sub-base">Dentro de</label>
              <app-campo-escolha idCampo="ps-sub-base" name="sub-base" [opcoes]="opStatus()" [(ngModel)]="dados.status_base" />
            </div>
            <div>
              <label for="ps-sub-cor">Cor</label>
              <app-campo-escolha idCampo="ps-sub-cor" name="sub-cor" [opcoes]="opCores" [(ngModel)]="dados.cor" />
            </div>
            <div>
              <label class="linha-caixa">
                <input type="checkbox" name="sub-ativo" [(ngModel)]="dados.ativo" /> Ativo
              </label>
            </div>
            <div class="ocupa-duas acoes-detalhe-params">
              <button type="submit" class="acao-primaria" [class.carregando]="salvando()" [disabled]="fs2.invalid || salvando()">
                {{ editandoId() ? 'Salvar' : 'Criar sub-status' }}
              </button>
            </div>
          </form>
        }
      </section>
    </div>
  `,
})
export class SubstatusDetalheComponent implements OnInit {
  private readonly api = inject(ChamadosApiService);
  private readonly rota = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly dialogos = inject(DialogosService);

  protected readonly editandoId = signal<string | null>(null);
  protected readonly carregando = signal(true);
  protected readonly salvando = signal(false);

  protected dados: Omit<Substatus, 'id'> = { status_base: 'em_atendimento', nome: '', cor: 'info', ordem: 0, ativo: true };

  private statusBase: StatusApresentacao[] = [];

  protected readonly opCores: OpcaoEscolha[] = (Object.entries(ROTULOS_COR) as [string, string][]).map(([valor, rotulo]) => ({ valor, rotulo }));

  protected opStatus(): OpcaoEscolha[] {
    return this.statusBase.map((x) => ({ valor: x.status_base, rotulo: x.nome }));
  }

  ngOnInit(): void {
    // Carrega status base para o campo "Dentro de"
    this.api.statusBase().subscribe({ next: (x) => (this.statusBase = x) });

    const id = this.rota.snapshot.paramMap.get('id');
    if (id) {
      this.api.substatus().subscribe({
        next: (lista) => {
          const item = lista.find((s) => s.id === id);
          if (item) {
            this.editandoId.set(id);
            this.dados = { status_base: item.status_base, nome: item.nome, cor: item.cor, ordem: item.ordem, ativo: item.ativo };
          }
          this.carregando.set(false);
        },
        error: () => this.carregando.set(false),
      });
    } else {
      this.carregando.set(false);
    }
  }

  protected salvar(): void {
    this.salvando.set(true);
    this.api.salvarSubstatus(this.editandoId(), this.dados).subscribe({
      next: () => {
        this.salvando.set(false);
        this.router.navigate(['/chamados/parametros/status']);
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
      titulo: `Excluir o sub-status "${this.dados.nome}"?`,
      mensagem: 'Os chamados que estão nele ficam só com o status principal.',
      rotuloConfirmar: 'Excluir sub-status', segundos: 3,
    });
    if (!ok) return;
    this.api.excluirSubstatus(id).subscribe({
      next: () => this.router.navigate(['/chamados/parametros/status']),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível excluir'),
    });
  }
}
