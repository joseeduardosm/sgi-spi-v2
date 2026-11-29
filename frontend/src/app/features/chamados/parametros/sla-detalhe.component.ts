import { Component, computed, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink, ActivatedRoute, Router } from '@angular/router';

import { EsqueletoComponent } from '../../../shared/componentes/esqueleto/esqueleto.component';
import { CampoEscolhaComponent, OpcaoEscolha } from '../../../shared/componentes/campo-escolha/campo-escolha.component';
import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { ChamadosApiService } from '../chamados-api.service';
import { Expediente, ROTULOS_UNIDADE, Sla } from '../chamados.models';

@Component({
  selector: 'app-sla-detalhe',
  standalone: true,
  imports: [RouterLink, FormsModule, EsqueletoComponent, CampoEscolhaComponent],
  template: `
    <div class="modulo-chamados">
      <div class="cabecalho-secao-params">
        <a routerLink="/chamados/parametros/slas" class="link-voltar-params">← SLAs</a>
      </div>
      <section class="painel-gestao protocolo">
        <div class="barra-lista-params">
          <h2>{{ editandoId() ? 'Editar SLA' : 'Novo SLA' }}</h2>
          @if (editandoId()) {
            <button type="button" class="acao-perigo acao-pequena" (click)="excluir()">Excluir</button>
          }
        </div>

        @if (carregando()) {
          <app-esqueleto tipo="formulario" [linhas]="4" />
        } @else {
          <form class="grade-formulario form-detalhe-params" (ngSubmit)="salvar()" #fs="ngForm">
            <div>
              <label for="ps-nome">Nome</label>
              <input id="ps-nome" name="nome" required maxlength="150" [(ngModel)]="dados.nome" />
            </div>
            <div>
              <label for="ps-tipo">Tipo</label>
              <app-campo-escolha idCampo="ps-tipo" name="tipo" [opcoes]="opTipos" [(ngModel)]="dados.tipo" />
            </div>
            <div>
              <label for="ps-tempo">Tempo</label>
              <input id="ps-tempo" name="tempo" type="number" min="1" required [(ngModel)]="dados.tempo" />
            </div>
            <div>
              <label for="ps-unidade">Unidade</label>
              <app-campo-escolha idCampo="ps-unidade" name="unidade" [opcoes]="opUnidades" [(ngModel)]="dados.unidade" />
            </div>
            <div class="ocupa-duas">
              <label for="ps-exp">Expediente</label>
              <app-campo-escolha idCampo="ps-exp" name="expediente" required [opcoes]="opExpedientes()" [(ngModel)]="dados.expediente_id" />
              <small class="dica-formulario">O prazo só anda dentro do expediente e para nos feriados do RH.</small>
            </div>
            <div class="ocupa-duas">
              <label class="linha-caixa">
                <input type="checkbox" name="ativo" [(ngModel)]="dados.ativo" /> Ativo
              </label>
            </div>
            <div class="ocupa-duas acoes-detalhe-params">
              <button type="submit" class="acao-primaria" [class.carregando]="salvando()" [disabled]="fs.invalid || salvando()">
                {{ editandoId() ? 'Salvar' : 'Criar SLA' }}
              </button>
            </div>
          </form>
        }
      </section>
    </div>
  `,
})
export class SlaDetalheComponent implements OnInit {
  private readonly api = inject(ChamadosApiService);
  private readonly rota = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly dialogos = inject(DialogosService);

  protected readonly editandoId = signal<string | null>(null);
  protected readonly carregando = signal(true);
  protected readonly salvando = signal(false);

  protected dados: Omit<Sla, 'id' | 'expediente_nome'> = { nome: '', tipo: 'ttr', tempo: 4, unidade: 'hora', expediente_id: '', ativo: true };

  private readonly expedientes = signal<Expediente[]>([]);
  protected readonly opExpedientes = computed<OpcaoEscolha[]>(() => this.expedientes().map((e) => ({ valor: e.id, rotulo: e.nome })));

  protected readonly opTipos: OpcaoEscolha[] = [
    { valor: 'tto', rotulo: 'Atendimento (até a primeira ação)' },
    { valor: 'ttr', rotulo: 'Solução' },
  ];
  protected readonly opUnidades: OpcaoEscolha[] = [
    { valor: 'minuto', rotulo: 'Minutos úteis' },
    { valor: 'hora', rotulo: 'Horas úteis' },
    { valor: 'dia', rotulo: 'Dias úteis' },
  ];

  ngOnInit(): void {
    this.api.expedientes().subscribe({
      next: (x) => {
        this.expedientes.set(x);
        // Define expediente padrão para criação
        if (!this.editandoId() && x.length) this.dados.expediente_id = x[0].id;
      },
    });

    const id = this.rota.snapshot.paramMap.get('id');
    if (id) {
      this.api.slas().subscribe({
        next: (lista) => {
          const item = lista.find((s) => s.id === id);
          if (item) {
            this.editandoId.set(id);
            this.dados = { nome: item.nome, tipo: item.tipo, tempo: item.tempo, unidade: item.unidade, expediente_id: item.expediente_id, ativo: item.ativo };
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
    this.api.salvarSla(this.editandoId(), this.dados).subscribe({
      next: () => {
        this.salvando.set(false);
        this.router.navigate(['/chamados/parametros/slas']);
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
      titulo: `Excluir o SLA "${this.dados.nome}"?`,
      mensagem: 'Só é possível excluir um SLA que nenhum serviço nem nenhum chamado usa. Não há como desfazer.',
      rotuloConfirmar: 'Excluir SLA', segundos: 3,
    });
    if (!ok) return;
    this.api.excluirSla(id).subscribe({
      next: () => this.router.navigate(['/chamados/parametros/slas']),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível excluir'),
    });
  }
}
