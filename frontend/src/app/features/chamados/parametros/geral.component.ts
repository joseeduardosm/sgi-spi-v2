import { Component, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';

import { EsqueletoComponent } from '../../../shared/componentes/esqueleto/esqueleto.component';
import { CampoEscolhaComponent, OpcaoEscolha } from '../../../shared/componentes/campo-escolha/campo-escolha.component';
import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { ChamadosApiService } from '../chamados-api.service';
import { ParametrosGerais } from '../chamados.models';

@Component({
  selector: 'app-geral-parametros',
  standalone: true,
  imports: [RouterLink, FormsModule, EsqueletoComponent, CampoEscolhaComponent],
  template: `
    <div class="modulo-chamados">
      <div class="cabecalho-secao-params">
        <a routerLink="/chamados/parametros" class="link-voltar-params">← Parâmetros</a>
      </div>
      <section class="painel-gestao protocolo">
        <div class="barra-lista-params">
          <h2>Geral</h2>
        </div>

        @if (!dados) {
          <app-esqueleto tipo="formulario" [linhas]="4" />
        } @else {
          <form class="grade-formulario form-detalhe-params" (ngSubmit)="salvar()" #fg="ngForm">
            <div>
              <label for="pg-dias">Dias úteis para dizer "Não resolveu"</label>
              <input id="pg-dias" name="dias" type="number" min="1" max="30" required [(ngModel)]="dados.dias_reabrir" />
            </div>
            <div>
              <label for="pg-pf">Ponto facultativo do RH</label>
              <app-campo-escolha idCampo="pg-pf" name="pf" [opcoes]="opPontoFacultativo" [(ngModel)]="dados.ponto_facultativo_util" />
            </div>
            <div class="ocupa-duas">
              <p class="dica-formulario">Cor do prazo na fila, no chamado e no painel de TV, pela parte do prazo já consumida (cumprido fica verde):</p>
            </div>
            <div>
              <label for="pg-alerta">Âmbar a partir de (%)</label>
              <input id="pg-alerta" name="alerta" type="number" min="1" max="100" required [(ngModel)]="dados.limite_alerta" />
            </div>
            <div>
              <label for="pg-atencao">Laranja a partir de (%)</label>
              <input id="pg-atencao" name="atencao" type="number" min="1" max="100" required [(ngModel)]="dados.limite_atencao" />
            </div>
            <div>
              <label for="pg-perigo">Vermelho a partir de (%)</label>
              <input id="pg-perigo" name="perigo" type="number" min="1" max="100" required [(ngModel)]="dados.limite_perigo" />
            </div>
            <div class="ocupa-duas">
              <label for="pg-inicio">Atendimento no SGI a partir de</label>
              <input id="pg-inicio" name="inicio" type="date" [ngModel]="dados.inicio_atendimento" (ngModelChange)="dados.inicio_atendimento = $event || null" />
              <small class="dica-formulario">
                Nesse dia o "Abrir chamado" do sistema passa a abrir aqui, para todos. Até lá ele continua indo para o GLPI, e só quem tem Controle total abre
                chamado no SGI (para testar e treinar). As equipes terminam os pendentes no GLPI. Vazio = sem data marcada.
              </small>
            </div>
            <div class="ocupa-duas acoes-detalhe-params">
              <button type="submit" class="acao-primaria" [class.carregando]="salvando()" [disabled]="fg.invalid || salvando()">Salvar</button>
            </div>
          </form>
        }
      </section>
    </div>
  `,
})
export class GeralComponent implements OnInit {
  private readonly api = inject(ChamadosApiService);
  private readonly dialogos = inject(DialogosService);

  protected dados: ParametrosGerais | null = null;
  protected readonly salvando = signal(false);

  protected readonly opPontoFacultativo: OpcaoEscolha[] = [
    { valor: false, rotulo: 'Não conta como dia útil (o prazo para)' },
    { valor: true, rotulo: 'Conta como dia útil (o prazo anda)' },
  ];

  ngOnInit(): void {
    this.api.geral().subscribe({
      next: (g) => (this.dados = g),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível carregar os parâmetros gerais'),
    });
  }

  protected salvar(): void {
    if (!this.dados) return;
    this.salvando.set(true);
    this.api.salvarGeral(this.dados).subscribe({
      next: (g) => {
        this.salvando.set(false);
        this.dados = g;
        this.dialogos.avisar('Salvo', 'Parâmetros gerais salvos com sucesso.');
      },
      error: (e) => {
        this.salvando.set(false);
        this.dialogos.mostrarErro(e, 'Não foi possível salvar');
      },
    });
  }
}
