import { Component, inject, OnInit, signal } from '@angular/core';
import { FormsModule, NgForm } from '@angular/forms';
import { RouterLink, ActivatedRoute, Router } from '@angular/router';

import { EsqueletoComponent } from '../../../shared/componentes/esqueleto/esqueleto.component';
import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { ChamadosApiService } from '../chamados-api.service';
import { MotivoPendencia } from '../chamados.models';

@Component({
  selector: 'app-motivo-detalhe',
  standalone: true,
  imports: [RouterLink, FormsModule, EsqueletoComponent],
  template: `
    <div class="modulo-chamados">
      <div class="cabecalho-secao-params">
        <a routerLink="/chamados/parametros/motivos" class="link-voltar-params">← Motivos de pendência</a>
      </div>
      <section class="painel-gestao protocolo">
        <div class="barra-lista-params">
          <h2>{{ editandoId() ? 'Editar motivo' : 'Novo motivo' }}</h2>
          @if (editandoId()) {
            <button type="button" class="acao-perigo acao-pequena" (click)="excluir()">Excluir</button>
          }
        </div>

        @if (carregando()) {
          <app-esqueleto tipo="formulario" [linhas]="2" />
        } @else {
          <form class="grade-formulario form-detalhe-params" (ngSubmit)="salvar(fm)" #fm="ngForm">
            <div class="ocupa-duas">
              <label for="pmo-nome">Nome do motivo</label>
              <input id="pmo-nome" name="nome" required minlength="3" maxlength="120" placeholder="Ex.: Aguardando peça" [(ngModel)]="nome" />
            </div>
            <div class="ocupa-duas">
              <label class="linha-caixa">
                <input type="checkbox" name="mot-ativo" [(ngModel)]="ativo" /> Ativo
              </label>
            </div>
            <div class="ocupa-duas acoes-detalhe-params">
              <button type="submit" class="acao-primaria" [class.carregando]="salvando()" [disabled]="fm.invalid || salvando()">
                {{ editandoId() ? 'Salvar' : 'Criar motivo' }}
              </button>
            </div>
          </form>
        }
      </section>
    </div>
  `,
})
export class MotivoDetalheComponent implements OnInit {
  private readonly api = inject(ChamadosApiService);
  private readonly rota = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly dialogos = inject(DialogosService);

  protected readonly editandoId = signal<string | null>(null);
  protected readonly carregando = signal(true);
  protected readonly salvando = signal(false);

  protected nome = '';
  protected ativo = true;

  ngOnInit(): void {
    const id = this.rota.snapshot.paramMap.get('id');
    if (id) {
      // Carrega a lista e encontra o motivo pelo ID
      this.api.parametrosMotivos().subscribe({
        next: (lista) => {
          const item = lista.find((m) => m.id === id);
          if (item) {
            this.editandoId.set(id);
            this.nome = item.nome;
            this.ativo = item.ativo;
          }
          this.carregando.set(false);
        },
        error: () => this.carregando.set(false),
      });
    } else {
      this.carregando.set(false);
    }
  }

  protected salvar(form: NgForm): void {
    this.salvando.set(true);
    const dados = { nome: this.nome, ativo: this.ativo, ordem: 0 };
    this.api.salvarMotivo(this.editandoId(), dados).subscribe({
      next: () => {
        this.salvando.set(false);
        this.router.navigate(['/chamados/parametros/motivos']);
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
      titulo: `Excluir o motivo "${this.nome}"?`,
      mensagem: 'Os chamados que já ficaram pendentes por ele guardam o texto.',
      rotuloConfirmar: 'Excluir motivo', segundos: 3,
    });
    if (!ok) return;
    this.api.excluirMotivo(id).subscribe({
      next: () => this.router.navigate(['/chamados/parametros/motivos']),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível excluir'),
    });
  }
}
