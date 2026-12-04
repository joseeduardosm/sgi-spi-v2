// Criado por José Eduardo Santana Martins
// Este arquivo serve para cadastrar uma subtarefa em tela dedicada: título, descrição, prioridade, prazo e responsáveis.

import { Component, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';

import { AutenticacaoService } from '../../core/autenticacao/autenticacao.service';
import { EsqueletoComponent } from '../../shared/componentes/esqueleto/esqueleto.component';
import { DialogosService } from '../../shared/servicos/dialogos.service';
import { EditorRicoComponent } from '../contratacoes/editor-rico.component';
import { CabecalhoTarefasComponent } from './cabecalho-tarefas.component';
import { paraCampo } from './nova-tarefa.component';
import { TarefasApiService } from './tarefas-api.service';
import { PessoaCarga, PrioridadeTarefa, ROTULOS_PRIORIDADE, TarefaDetalhe } from './tarefas.models';

/**
 * Tela "Nova subtarefa" (`/tarefas/:numero/subtarefas/nova`): herda equipe e marcadores da mãe; título, descrição, prioridade, prazo (não passa do da mãe) e responsáveis.
 */
@Component({
  selector: 'app-nova-subtarefa',
  imports: [EsqueletoComponent, FormsModule, RouterLink, EditorRicoComponent, CabecalhoTarefasComponent],
  template: `
    @if (mae(); as m) {
      <app-cabecalho-tarefas titulo="Nova subtarefa"
        [trilha]="[{ rotulo: 'Tarefas', rota: '/tarefas' }, { rotulo: '#' + m.numero + ' ' + m.titulo, rota: ['/tarefas', m.numero] }, { rotulo: 'Nova subtarefa' }]"
        descricao="A subtarefa herda a equipe e os marcadores da tarefa mãe e tem andamento próprio." />

      <form class="cartao-dados formulario-tarefa" (submit)="$event.preventDefault(); salvar()">
        <div class="corpo">
          <section class="secao-tarefa">
            <h3><span>1</span> O que precisa ser feito</h3>
            <div class="grade-formulario">
              <div class="ocupa-duas"><label for="ns-titulo">Título *</label>
                <input id="ns-titulo" name="titulo" maxlength="200" required [(ngModel)]="titulo" placeholder="Ex.: Levantar as contas de serviço" /></div>
              <div class="ocupa-duas"><label for="ns-descricao">Descrição</label>
                @defer (on idle) { <app-editor-rico [(html)]="descricao" [colarFormatado]="true" rotulo="Descrição da subtarefa" /> } @placeholder { <app-esqueleto tipo="formulario" [linhas]="3" /> }</div>
            </div>
          </section>

          <section class="secao-tarefa">
            <h3><span>2</span> Prioridade e prazo</h3>
            <div class="grade-formulario">
              <div><label for="ns-prioridade">Prioridade</label>
                <select id="ns-prioridade" name="prioridade" [(ngModel)]="prioridade">
                  @for (p of prioridades; track p) { <option [value]="p">{{ rotulosPrioridade[p] }}</option> }
                </select></div>
              <div><label for="ns-prazo">Prazo *</label>
                <input id="ns-prazo" name="prazo" type="datetime-local" required [max]="prazoMaximo" [(ngModel)]="prazo" />
                <small class="dica-formulario">Não pode passar do prazo da tarefa mãe ({{ prazoMaeTexto }}).</small></div>
            </div>
          </section>

          <section class="secao-tarefa">
            <h3><span>3</span> Quem vai fazer</h3>
            <div class="lista-carga" role="group" aria-label="Responsáveis">
              @for (p of pessoas(); track p.id) {
                <label class="opcao-carga" [class.selecionada]="responsaveisIds().includes(p.id)">
                  <input type="checkbox" [name]="'responsavel-' + p.id" [checked]="responsaveisIds().includes(p.id)" [disabled]="herdado(p.id)" (change)="alternarResponsavel(p.id)" />
                  <span class="nome">{{ p.nome }}@if (herdado(p.id)) { <small> · herdado da mãe</small> }</span>
                  <span class="faixa-carga" [attr.data-faixa]="p.faixa">{{ p.faixa }}</span>
                  <small>{{ p.a_fazer }} a fazer · {{ p.em_andamento }} em andamento{{ p.atrasadas ? ' · ' + p.atrasadas + ' atrasada(s)' : '' }}</small>
                </label>
              }
            </div>
            <small class="dica-formulario">A subtarefa sempre tem os responsáveis da tarefa mãe (mudando lá, muda aqui). Marque outras pessoas para acrescentar.</small>
          </section>

          <div class="acoes-formulario acoes-fixas">
            <a class="acao-secundaria" [routerLink]="['/tarefas', m.numero]">Cancelar</a>
            <button [class.carregando]="salvando()" type="submit" class="acao-primaria" [disabled]="!titulo.trim() || !prazo || salvando()">Criar subtarefa</button>
          </div>
        </div>
      </form>
    } @else {
      <app-esqueleto tipo="formulario" [linhas]="6" />
    }
  `,
  styles: `
    .rotulo-oculto { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
  `,
})
export class NovaSubtarefaComponent implements OnInit {
  private readonly api = inject(TarefasApiService);
  private readonly dialogos = inject(DialogosService);
  private readonly roteador = inject(Router);
  private readonly rota = inject(ActivatedRoute);
  private readonly autenticacao = inject(AutenticacaoService);

  protected readonly prioridades: PrioridadeTarefa[] = ['baixa', 'normal', 'alta', 'critica'];
  protected readonly rotulosPrioridade = ROTULOS_PRIORIDADE;

  protected readonly mae = signal<TarefaDetalhe | null>(null);
  protected readonly pessoas = signal<PessoaCarga[]>([]);
  protected readonly responsaveisIds = signal<number[]>([]);
  protected readonly salvando = signal(false);

  protected titulo = '';
  protected descricao = '';
  protected prioridade: PrioridadeTarefa = 'normal';
  protected prazo = '';
  protected prazoMaximo = '';
  protected prazoMaeTexto = '';

  ngOnInit(): void {
    const numero = Number(this.rota.snapshot.paramMap.get('numero'));
    this.api.detalhe(numero).subscribe({
      next: (m) => {
        if (!m.pode_criar_subtarefa || !m.equipe) {
          this.dialogos.avisar('Não é possível criar subtarefa', 'Esta tarefa não aceita subtarefas (é uma subtarefa, está concluída, é de contrato ou você não pode editá-la).');
          void this.roteador.navigate(['/tarefas', numero], { replaceUrl: true });
          return;
        }
        const prazoMae = m.prazo ? new Date(m.prazo) : new Date(Date.now() + 30 * 24 * 3600 * 1000);
        this.prazoMaximo = paraCampo(prazoMae);
        this.prazo = this.prazoMaximo;
        this.prazoMaeTexto = prazoMae.toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' });
        this.prioridade = m.prioridade;
        this.mae.set(m);
        this.carregarEquipe(m);
      },
      error: (e) => { this.dialogos.mostrarErro(e); void this.roteador.navigate(['/tarefas']); },
    });
  }

  private carregarEquipe(m: TarefaDetalhe): void {
    this.api.pessoas(m.equipe!.id).subscribe({
      next: (lista) => {
        this.pessoas.set(lista);
        const daMae = new Set(m.responsaveis.map((r) => r.id));
        this.responsaveisIds.set(lista.filter((p) => daMae.has(p.id)).map((p) => p.id));
      },
      error: (e) => this.dialogos.mostrarErro(e),
    });
  }

  /** Os responsáveis da mãe valem sempre na subtarefa: ficam marcados e não podem ser desmarcados. */
  protected herdado(id: number): boolean {
    return !!this.mae()?.responsaveis.some((r) => r.id === id);
  }

  protected alternarResponsavel(id: number): void {
    if (this.herdado(id)) return;
    this.responsaveisIds.update((l) => (l.includes(id) ? l.filter((x) => x !== id) : [...l, id]));
  }

  protected salvar(): void {
    const m = this.mae();
    if (!m) return;
    const prazo = new Date(this.prazo);
    if (m.prazo && prazo.getTime() > new Date(m.prazo).getTime()) {
      this.dialogos.avisar('Prazo inválido', 'O prazo da subtarefa não pode passar do prazo da tarefa mãe.');
      return;
    }
    this.salvando.set(true);
    const eu = this.autenticacao.usuario()?.id;
    const dados = {
      titulo: this.titulo.trim(), descricao: this.descricao, prazo: prazo.toISOString(), prioridade: this.prioridade,
      responsaveis_ids: this.responsaveisIds().length ? this.responsaveisIds() : eu && !m.responsaveis.length ? [eu] : [],
    };
    this.dialogos.executar(this.api.criarSubtarefa(m.numero, dados), 'Criando a subtarefa…').subscribe({
      next: (t) => void this.roteador.navigate(['/tarefas', t.numero], { replaceUrl: true }),
      error: (e) => { this.salvando.set(false); this.dialogos.mostrarErro(e); },
    });
  }
}
