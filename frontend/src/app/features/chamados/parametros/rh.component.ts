import { Component, computed, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';

import { EsqueletoComponent } from '../../../shared/componentes/esqueleto/esqueleto.component';
import { CampoEscolhaComponent, OpcaoEscolha } from '../../../shared/componentes/campo-escolha/campo-escolha.component';
import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { ChamadosApiService } from '../chamados-api.service';
import { ParametrosRh, ROTULOS_PRIORIDADE, ROTULOS_UNIDADE, ServicoRh, SetorResumo, Sla } from '../chamados.models';

@Component({
  selector: 'app-rh-parametros',
  standalone: true,
  imports: [RouterLink, FormsModule, EsqueletoComponent, CampoEscolhaComponent],
  template: `
    <div class="modulo-chamados">
      <div class="cabecalho-secao-params">
        <a routerLink="/chamados/parametros" class="link-voltar-params">← Parâmetros</a>
      </div>
      <section class="painel-gestao protocolo">
        <div class="barra-lista-params">
          <h2>RH</h2>
        </div>

        @if (!dados()) {
          <app-esqueleto tipo="formulario" [linhas]="6" />
        } @else {
          <p class="dica-formulario">
            Na Nomeação (RH > Admissão) e na Exoneração (RH > Cargos > Vagar, motivo Exoneração), cada serviço marcado vira um chamado.
            Enquanto o destino for o GLPI, nada muda para o RH. Para virar, escolha a fila (o setor que atende), a prioridade e os prazos de cada serviço e troque o destino.
          </p>
          <form class="grade-formulario form-detalhe-params" (ngSubmit)="salvar()">
            <div class="ocupa-duas">
              <label for="prh-destino">Para onde vão os chamados da Nomeação</label>
              <app-campo-escolha idCampo="prh-destino" name="destino" [opcoes]="opDestinos" [(ngModel)]="dados()!.destino" />
              @if (dados()!.destino === 'na_data') {
                <small class="dica-formulario">
                  Vira no mesmo dia que os chamados (Geral > Atendimento no SGI a partir de). Hoje o RH envia para
                  <strong>{{ dados()!.destino_atual === 'chamados' ? 'o SGI' : 'o GLPI' }}</strong>.
                </small>
              }
            </div>

            @for (grupo of grupos(); track grupo.chave) {
              <h3 class="ocupa-duas titulo-grupo-rh">{{ grupo.titulo }}@if (grupo.nota) { <small>{{ grupo.nota }}</small> }</h3>
              @for (s of grupo.servicos; track s.servico) {
                <h4 class="ocupa-duas subtitulo-servico-rh">{{ s.rotulo }}</h4>
                <div>
                  <label [for]="grupo.chave + '-fila-' + s.servico">Fila</label>
                  <app-campo-escolha [idCampo]="grupo.chave + '-fila-' + s.servico" [name]="grupo.chave + '-fila-' + s.servico"
                    [opcoes]="opSetores()" vazio="Sem fila" [(ngModel)]="s.setor_id" />
                </div>
                <div>
                  <label [for]="grupo.chave + '-prio-' + s.servico">Prioridade</label>
                  <app-campo-escolha [idCampo]="grupo.chave + '-prio-' + s.servico" [name]="grupo.chave + '-prio-' + s.servico"
                    [opcoes]="opPrioridades" [(ngModel)]="s.prioridade" />
                </div>
                <div>
                  <label [for]="grupo.chave + '-tto-' + s.servico">Prazo de atendimento</label>
                  <app-campo-escolha [idCampo]="grupo.chave + '-tto-' + s.servico" [name]="grupo.chave + '-tto-' + s.servico"
                    [opcoes]="opSlasTto()" vazio="Sem prazo" [(ngModel)]="s.sla_tto_id" />
                </div>
                <div>
                  <label [for]="grupo.chave + '-ttr-' + s.servico">Prazo de solução</label>
                  <app-campo-escolha [idCampo]="grupo.chave + '-ttr-' + s.servico" [name]="grupo.chave + '-ttr-' + s.servico"
                    [opcoes]="opSlasTtr()" vazio="Sem prazo" [(ngModel)]="s.sla_ttr_id" />
                </div>
              }
            }

            <div class="ocupa-duas acoes-detalhe-params">
              <button type="submit" class="acao-primaria" [class.carregando]="salvando()" [disabled]="salvando()">Salvar</button>
            </div>
          </form>
        }
      </section>
    </div>
  `,
})
export class RhComponent implements OnInit {
  private readonly api = inject(ChamadosApiService);
  private readonly dialogos = inject(DialogosService);

  protected readonly dados = signal<ParametrosRh | null>(null);
  protected readonly salvando = signal(false);

  private readonly setores = signal<SetorResumo[]>([]);
  private readonly slas = signal<Sla[]>([]);

  protected readonly opSetores = computed<OpcaoEscolha[]>(() => this.setores().map((s) => ({ valor: s.id, rotulo: s.caminho || s.nome })));
  protected readonly opSlasTto = computed<OpcaoEscolha[]>(() =>
    this.slas().filter((s) => s.tipo === 'tto' && s.ativo).map((s) => ({ valor: s.id, rotulo: `${s.nome} (${s.tempo} ${ROTULOS_UNIDADE[s.unidade]})` })));
  protected readonly opSlasTtr = computed<OpcaoEscolha[]>(() =>
    this.slas().filter((s) => s.tipo === 'ttr' && s.ativo).map((s) => ({ valor: s.id, rotulo: `${s.nome} (${s.tempo} ${ROTULOS_UNIDADE[s.unidade]})` })));

  protected readonly opPrioridades: OpcaoEscolha[] = (Object.entries(ROTULOS_PRIORIDADE) as [string, string][]).map(([valor, rotulo]) => ({ valor, rotulo }));
  protected readonly opDestinos: OpcaoEscolha[] = [
    { valor: 'glpi', rotulo: 'GLPI (formulário "CGP - Nomeações", como hoje)' },
    { valor: 'na_data', rotulo: 'GLPI até a data "a partir de", depois o SGI (vira sozinho)' },
    { valor: 'chamados', rotulo: 'Chamados do SGI (um chamado por serviço)' },
  ];

  protected grupos(): { chave: string; titulo: string; nota: string; servicos: ServicoRh[] }[] {
    const r = this.dados();
    if (!r) return [];
    return [
      { chave: 'prh', titulo: 'Nomeação', nota: '', servicos: r.servicos },
      { chave: 'prhx', titulo: 'Exoneração', nota: '(o inverso de cada serviço da nomeação)', servicos: r.servicos_exoneracao },
    ];
  }

  ngOnInit(): void {
    this.api.setores().subscribe({ next: (s) => this.setores.set(s) });
    this.api.slas().subscribe({ next: (s) => this.slas.set(s) });
    this.api.parametrosRh().subscribe({
      next: (x) => this.dados.set(x),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível carregar os parâmetros de RH'),
    });
  }

  protected salvar(): void {
    const r = this.dados();
    if (!r) return;
    const config = (lista: ServicoRh[]) => Object.fromEntries(lista.map((s) => [s.servico, { setor_id: s.setor_id, prioridade: s.prioridade, sla_tto_id: s.sla_tto_id, sla_ttr_id: s.sla_ttr_id }]));
    this.salvando.set(true);
    this.api.salvarParametrosRh(r.destino, config(r.servicos), config(r.servicos_exoneracao)).subscribe({
      next: (x) => {
        this.salvando.set(false);
        this.dados.set(x);
        const msg = x.destino === 'chamados' ? 'A Nomeação e a Exoneração passam a abrir os chamados aqui.'
          : x.destino === 'na_data' ? (x.destino_atual === 'chamados' ? 'A data já chegou: a Nomeação e a Exoneração abrem os chamados aqui.'
            : 'A Nomeação e a Exoneração vão para o GLPI até a data "a partir de" e, nesse dia, passam a abrir aqui.')
          : 'A Nomeação e a Exoneração continuam indo para o GLPI.';
        this.dialogos.avisar('RH salvo', msg);
      },
      error: (e) => {
        this.salvando.set(false);
        this.dialogos.mostrarErro(e, 'Não foi possível salvar o RH');
      },
    });
  }
}
