// Criado por José Eduardo Santana Martins
// Este arquivo serve para a aba "Correções de itens": corrigir preço e quantidades depois de geradas as competências.
// Fluxo: o autor propõe → todos os demais membros da equipe vigente votam (ou um controle_total aprova sozinho) → item corrigido.
// Uma reprova cancela imediatamente. Contrato fica suspenso para medição, reajuste e repactuação enquanto houver correção pendente.

import { EtapaTrilha, TrilhaEtapasComponent } from '../../../shared/componentes/trilha-etapas/trilha-etapas.component';
import { DatePipe } from '@angular/common';
import { Component, inject, input, OnInit, output, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';

import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { CorrecaoItens, HistoricoItemContrato, ItemContrato, PreviaCorrecao } from '../compartilhado/contratos.models';
import { ExecucaoApiService } from '../compartilhado/execucao-api.service';
import { LinkificarPipe } from '../../../shared/utilitarios/linkificar.pipe';

const ROTULOS_CAMPO: Record<string, string> = {
  valor_unitario: 'Valor unitário', quantidade_mensal: 'Quantidade mensal', quantidade_total: 'Quantidade total (teto)', unidade_fornecimento: 'Unidade',
  codigo_classe: 'Classe', codigo_natureza_despesa: 'Natureza da despesa', codigo_siafisico: 'Siafísico', codigo_catmat_catser: 'CATMAT/CATSER',
  calcula_pro_rata: 'Regra de pró-rata', tipo: 'Tipo do item',
};
const ROTULOS_SITUACAO = { pendente: 'Aguardando votação', aplicada: 'Aplicada', recusada: 'Recusada', cancelada: 'Cancelada' };

interface LinhaEdicao {
  item: ItemContrato;
  tipo: string | null;
  valor_unitario: string;
  quantidade_mensal: string;
  quantidade_total: string;
  /** Novo valor de calcula_pro_rata; null significa "não alterar". */
  calcula_pro_rata: boolean | null;
}

/** Estado do painel de votação para uma correção específica. */
interface PainelVoto {
  /** Decisão sendo registrada: aprovado ou reprovado. */
  decisao: 'aprovado' | 'reprovado' | null;
  justificativa: string;
}

/**
 * Corrigir erro de cadastro dos itens com as competências já geradas. As competências abertas (medição não concluída) seguem o cadastro;
 * as concluídas nunca mudam. O autor propõe e **todos os demais membros da equipe vigente aprovam** (ou um controle_total aprova sozinho).
 * Uma reprova cancela imediatamente. Contrato fica suspenso até a votação ser concluída.
 */
@Component({
  selector: 'app-aba-correcoes',
  imports: [TrilhaEtapasComponent, LinkificarPipe, FormsModule, DatePipe],
  template: `
    <section class="cartao-dados" aria-labelledby="titulo-correcoes">
      <header>
        <div><h2 id="titulo-correcoes">Correções de itens</h2>
          <small>As competências ainda sem medição concluída seguem o cadastro; as concluídas não mudam. Todos os membros da equipe precisam aprovar (ou um controle total aprova sozinho).</small></div>
        @if (lista()?.pode_propor) { <button type="button" class="acao-primaria" (click)="abrir()"><span>+</span> Corrigir itens</button> }
      </header>
      <div class="corpo">
        @if (lista()?.ha_pendente) {
          <div class="aviso-formulario" style="margin-bottom: 12px">
            ⚠️ <strong>Contrato suspenso:</strong> há uma correção de itens aguardando votação. Medição, reajuste e repactuação ficam bloqueados até a votação ser concluída.
          </div>
        }
        <p class="dica-formulario">Para uma <b>mudança contratual a partir de um mês</b> (repactuação de preço, aditamento ou supressão), use as telas de Reajuste e de Aditamento/Supressão.</p>
        @for (c of lista()?.itens ?? []; track c.id) {
          <article class="indicador cartao-dobravel" style="margin-bottom: 12px">
            <button type="button" class="cabecalho-dobravel" [attr.aria-expanded]="aberta(c)" (click)="alternar(c)">
              <span class="seta" [class.aberta]="aberta(c)" aria-hidden="true">▸</span>
              <strong style="font-size: 14px">{{ c.mudancas.length }} item(ns) · proposta de {{ c.autor_nome }}</strong>
              <small>{{ c.criado_em | date: 'dd/MM/yyyy HH:mm' }}</small>
              <span class="selo-situacao" [class.inativo]="c.situacao !== 'pendente' && c.situacao !== 'aplicada'">{{ situacoes[c.situacao] }}</span>
            </button>
            @if (aberta(c)) {
              <app-trilha-etapas [etapas]="trilha(c)" ariaLabel="Etapas da correção" [compacta]="true" />
              <p style="margin: 8px 0 4px; font-size: 13px"><b>Justificativa do autor:</b> <span [innerHTML]="c.justificativa | linkificar"></span></p>
              @for (m of c.mudancas; track m.item_id) {
                <div style="font-size: 12.5px; margin: 6px 0"><b>{{ m.descricao }}</b>
                  <ul style="margin: 2px 0 0; padding-left: 20px">
                    @for (campo of chaves(m.campos); track campo) { <li>{{ rotulos[campo] }}: <s>{{ m.campos[campo].de }}</s> → <b>{{ m.campos[campo].para }}</b></li> }
                  </ul></div>
              }
              @if (c.previa.competencias_abertas.length) {
                <details style="margin: 8px 0"><summary>Competências abertas afetadas ({{ c.previa.competencias_abertas.length }}) · variação {{ c.previa.variacao_total }}</summary>
                  <ul style="font-size: 12px">@for (p of c.previa.competencias_abertas; track p.identificador) { <li>{{ p.competencia }}: {{ p.valor_antes }} → {{ p.valor_depois }} ({{ p.variacao }})@if (p.ciencias_invalidadas) { · ciências invalidadas }</li> }</ul></details>
              }

              <!-- Painel de votos (apenas se há votos ou se está pendente) -->
              @if (c.situacao === 'pendente' || c.votos.length) {
                <div class="grade-formulario" style="margin-top: 10px; gap: 6px">
                  @if (c.votos.length) {
                    <div>
                      <small style="font-weight: 600; display: block; margin-bottom: 4px">Votos registrados:</small>
                      @for (v of c.votos; track v.usuario_nome) {
                        <div style="font-size: 12.5px; padding: 4px 0; border-bottom: 1px solid var(--separador-cor, #eee)">
                          <span [style.color]="v.decisao === 'aprovado' ? 'var(--verde-acao, #2d6e2d)' : 'var(--vermelho-acao, #c0392b)'">
                            {{ v.decisao === 'aprovado' ? '✓' : '✗' }} {{ v.usuario_nome }}
                          </span>
                          <span style="color: var(--texto-suave); margin-left: 6px">{{ v.criado_em | date: 'dd/MM HH:mm' }}</span>
                          @if (v.justificativa) { <div style="font-size: 12px; color: var(--texto-suave); margin-left: 14px" [innerHTML]="v.justificativa | linkificar"></div> }
                        </div>
                      }
                    </div>
                  }
                  @if (c.faltam_votar.length) {
                    <div><small style="font-weight: 600">Aguardando voto de:</small> <span style="font-size: 12.5px">{{ c.faltam_votar.join(', ') }}</span></div>
                  }
                </div>
              }

              @if (c.decidido_por_nome && c.situacao !== 'pendente') {
                <small>{{ situacoes[c.situacao] }} por {{ c.decidido_por_nome }} em {{ c.decidido_em | date: 'dd/MM/yyyy HH:mm' }}@if (c.motivo_decisao) { · {{ c.motivo_decisao }} }</small>
              }

              <!-- Área de votação do usuário logado -->
              @if (c.pode_votar) {
                @if (painelVoto()[c.id]?.decisao == null) {
                  <!-- Botões de escolha inicial -->
                  <div class="acoes-cartao esquerda" style="margin-top: 8px">
                    <button type="button" class="acao-positiva acao-pequena" (click)="abrirVoto(c.id, 'aprovado')">Aprovar</button>
                    <button type="button" class="acao-recusar acao-pequena" (click)="abrirVoto(c.id, 'reprovado')">Reprovar</button>
                  </div>
                } @else {
                  <!-- Formulário de justificativa do voto -->
                  <div class="grade-formulario uma-coluna" style="margin-top: 10px">
                    <div>
                      <label [for]="'voto-just-' + c.id">
                        Justificativa para <strong>{{ painelVoto()[c.id].decisao === 'aprovado' ? 'aprovar' : 'reprovar' }}</strong> *
                      </label>
                      <textarea [id]="'voto-just-' + c.id" rows="3" maxlength="2000"
                        [ngModel]="painelVoto()[c.id].justificativa"
                        (ngModelChange)="atualizarJustificativa(c.id, $event)"
                        [placeholder]="painelVoto()[c.id].decisao === 'aprovado' ? 'Por que você aprova esta correção?' : 'Por que você reprova esta correção?'">
                      </textarea>
                    </div>
                  </div>
                  <div class="acoes-cartao esquerda" style="margin-top: 6px">
                    <button type="button" class="acao-secundaria acao-pequena" (click)="fecharVoto(c.id)">Voltar</button>
                    <button type="button"
                      [class]="painelVoto()[c.id].decisao === 'aprovado' ? 'acao-positiva acao-pequena' : 'acao-recusar acao-pequena'"
                      [disabled]="(painelVoto()[c.id].justificativa.length < 10) || ocupado()"
                      (click)="confirmarVoto(c)">
                      Confirmar {{ painelVoto()[c.id].decisao === 'aprovado' ? 'aprovação' : 'reprovação' }}
                    </button>
                  </div>
                }
              }

              @if (c.pode_cancelar) {
                <div class="acoes-cartao esquerda" style="margin-top: 4px">
                  <button type="button" class="acao-secundaria acao-pequena" (click)="cancelar(c)">Cancelar proposta</button>
                </div>
              }
            }
          </article>
        } @empty {
          <p class="estado-vazio">Nenhuma correção proposta.</p>
        }

        @if (historico().length) {
          <h3 style="margin: 18px 0 6px; font-size: 14px">Histórico dos itens</h3>
          <div class="tabela-gestao-envoltorio"><table class="tabela-gestao">
            <thead><tr><th>Quando</th><th>Item</th><th>O que mudou</th><th>Quem</th><th>Versão</th></tr></thead>
            <tbody>@for (h of historico(); track h.id) {
              <tr><td>{{ h.criado_em | date: 'dd/MM/yyyy HH:mm' }}</td><td>{{ h.descricao_item }}</td>
                <td>@for (campo of chaves(h.campos); track campo) { <div>{{ rotulos[campo] ?? campo }}: <s>{{ h.campos[campo].de }}</s> → <b>{{ h.campos[campo].para }}</b></div> }</td>
                <td>{{ h.autor_nome }}<small style="display:block" [innerHTML]="h.motivo | linkificar"></small></td><td>{{ h.versao_cadastro }}</td></tr> }</tbody></table></div>
        }
      </div>
    </section>

    @if (aberto()) {
      <div animate.leave="mov-fundo-sai" class="fundo-modal" role="presentation" (click)="aberto.set(false)"></div>
      <section animate.leave="mov-modal-sai" class="modal-portal modal-largo modal-checklist" role="dialog" aria-modal="true" aria-labelledby="titulo-corrigir">
        <header>
          <div><span class="modal-sobretitulo">Contrato</span><h2 id="titulo-corrigir">Corrigir itens</h2></div>
          <button type="button" aria-label="Fechar" (click)="aberto.set(false)">×</button>
        </header>
        <form (ngSubmit)="propor()">
          <div class="corpo" style="overflow-y: auto; max-height: 70vh">
            <p class="dica-formulario" style="margin-bottom: 8px">Preencha apenas os campos que precisam ser corrigidos. Os demais ficam como estão.</p>
            <div class="tabela-gestao-envoltorio">
              <table class="tabela-gestao">
                <thead>
                  <tr><th>Item</th><th>Tipo</th><th>Valor unitário</th><th>Qtd. mensal</th><th>Qtd. total (sob demanda)</th><th>Pró-rata</th></tr>
                </thead>
                <tbody>
                  @for (l of linhas; track l.item.id) {
                    <tr>
                      <td>{{ l.item.descricao }}</td>
                      <td>
                        <!-- Tipo: null = não alterar; selecionar um novo valor = proposta de mudança (requer aprovação da equipe) -->
                        <select class="campo-tabela" [(ngModel)]="l.tipo" [name]="'tp-' + l.item.id">
                          <option [value]="null">{{ l.item.tipo === 'continuo' ? 'Contínuo (atual)' : 'Sob demanda (atual)' }}</option>
                          @if (l.item.tipo !== 'continuo') { <option value="continuo">→ Contínuo</option> }
                          @if (l.item.tipo !== 'sob_demanda') { <option value="sob_demanda">→ Sob demanda</option> }
                        </select>
                      </td>
                      <td><input type="text" class="campo-tabela" [(ngModel)]="l.valor_unitario" [name]="'vu-' + l.item.id" placeholder="{{ l.item.valor_unitario }}"></td>
                      <td><input type="text" class="campo-tabela" [(ngModel)]="l.quantidade_mensal" [name]="'qm-' + l.item.id" [disabled]="(l.tipo ?? l.item.tipo) !== 'continuo'" placeholder="{{ l.item.quantidade_mensal }}"></td>
                      <td><input type="text" class="campo-tabela" [(ngModel)]="l.quantidade_total" [name]="'qt-' + l.item.id" [disabled]="(l.tipo ?? l.item.tipo) !== 'sob_demanda'" placeholder="{{ l.item.quantidade_total }}"></td>
                      <td>
                        <label style="display:inline-flex;gap:4px;cursor:pointer">
                          <input type="radio" [name]="'pr-' + l.item.id" [value]="true" [(ngModel)]="l.calcula_pro_rata">
                          proporcional
                        </label>
                        <label style="display:inline-flex;gap:4px;cursor:pointer;margin-left:8px">
                          <input type="radio" [name]="'pr-' + l.item.id" [value]="false" [(ngModel)]="l.calcula_pro_rata">
                          integral
                        </label>
                        <label style="display:inline-flex;gap:4px;cursor:pointer;margin-left:8px">
                          <input type="radio" [name]="'pr-' + l.item.id" [value]="null" [(ngModel)]="l.calcula_pro_rata">
                          não alterar
                        </label>
                      </td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
            <div class="grade-formulario uma-coluna" style="margin-top: 12px">
              <div><label for="corr-just">Justificativa * (mínimo 20 caracteres)</label>
                <textarea id="corr-just" name="justificativa" rows="3" maxlength="4000" [(ngModel)]="justificativa" placeholder="Por que o cadastro está errado?"></textarea></div>
            </div>
            @if (previa(); as p) {
              <div class="avisos-importacao" style="margin-top: 10px">
                <strong>Prévia</strong>: {{ p.competencias_abertas.length }} competência(s) aberta(s) mudam · variação do valor previsto {{ p.variacao_total }} · {{ p.congeladas }} concluída(s) não mudam.
                <ul>@for (a of p.avisos; track a) { <li>{{ a }}</li> }</ul>
              </div>
            }
            <footer>
              <small class="dica-formulario resumo-checklist">A correção só vale depois que todos os membros da equipe aprovarem (ou um controle total aprovar sozinho). O contrato fica suspenso enquanto aguarda.</small>
              <button type="button" class="acao-secundaria" (click)="aberto.set(false)">Cancelar</button>
              <button type="button" class="acao-secundaria" [disabled]="!podeEnviar() || ocupado()" (click)="verPrevia()">Ver prévia</button>
              <button type="submit" class="acao-primaria" [disabled]="!podeEnviar() || ocupado()">Propor correção</button>
            </footer>
          </div>
        </form>
      </section>
    }
  `,
})
export class AbaCorrecoesComponent implements OnInit {
  /** Trilha de etapas para uma correção — agora mostra "Votação da equipe" em vez de "Confirmação por outra pessoa". */
  protected trilha(c: { situacao: string; autor_nome: string; decidido_por_nome: string; votos: { decisao: string; usuario_nome: string }[]; faltam_votar: string[] }): EtapaTrilha[] {
    const aplicada = c.situacao === 'aplicada';
    const encerrada = c.situacao === 'recusada' || c.situacao === 'cancelada';
    const aprovados = c.votos.filter(v => v.decisao === 'aprovado').map(v => v.usuario_nome).join(', ');
    const subtituloVotacao = encerrada
      ? c.situacao
      : aplicada
        ? `por ${c.decidido_por_nome}`
        : c.votos.length
          ? `${c.votos.length} voto(s) · faltam: ${c.faltam_votar.join(', ') || 'ninguém'}`
          : 'aguardando votos da equipe';
    return [
      { id: 'proposta', rotulo: 'Proposta', estado: 'concluida', subtitulo: `por ${c.autor_nome}` },
      { id: 'votacao', rotulo: 'Votação da equipe', estado: aplicada ? 'concluida' : encerrada ? 'recusada' : 'atual', subtitulo: subtituloVotacao },
      { id: 'aplicada', rotulo: 'Aplicada', estado: aplicada ? 'concluida' : 'bloqueada', subtitulo: aplicada ? 'competências sincronizadas' : undefined },
    ];
  }

  readonly contratoId = input.required<string>();
  readonly itens = input.required<ItemContrato[]>();
  /** Avisa a tela quando uma correção foi aplicada (para recarregar os itens do contrato). */
  readonly aplicada = output<void>();

  private readonly api = inject(ExecucaoApiService);
  private readonly dialogos = inject(DialogosService);

  protected readonly lista = signal<{ pode_propor: boolean; ha_pendente: boolean; itens: CorrecaoItens[] } | null>(null);
  protected readonly historico = signal<HistoricoItemContrato[]>([]);
  protected readonly aberto = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly previa = signal<PreviaCorrecao | null>(null);
  /** Estado do painel de votação para cada correção: correcaoId → { decisao, justificativa }. */
  protected readonly painelVoto = signal<Record<string, PainelVoto>>({});
  private readonly abertas = signal<Record<string, boolean>>({});
  protected readonly rotulos = ROTULOS_CAMPO;
  protected readonly situacoes = ROTULOS_SITUACAO;
  protected linhas: LinhaEdicao[] = [];
  protected justificativa = '';

  ngOnInit(): void {
    this.carregar();
  }

  private carregar(): void {
    this.api.correcoes(this.contratoId()).subscribe({ next: (l) => this.lista.set(l), error: (e) => this.dialogos.mostrarErro(e) });
    this.api.historicoItens(this.contratoId()).subscribe({ next: (h) => this.historico.set(h), error: () => this.historico.set([]) });
  }

  protected chaves(campos: Record<string, unknown>): string[] {
    return Object.keys(campos);
  }

  protected aberta(c: CorrecaoItens): boolean {
    return this.abertas()[c.id] ?? c.situacao === 'pendente';
  }

  protected alternar(c: CorrecaoItens): void {
    this.abertas.update((a) => ({ ...a, [c.id]: !this.aberta(c) }));
  }

  protected abrir(): void {
    this.linhas = this.itens().map((item) => ({ item, tipo: null, valor_unitario: item.valor_unitario, quantidade_mensal: item.quantidade_mensal, quantidade_total: item.quantidade_total, calcula_pro_rata: null }));
    this.justificativa = '';
    this.previa.set(null);
    this.aberto.set(true);
  }

  /** Abre o painel de votação para uma correção, com a decisão escolhida. */
  protected abrirVoto(correcaoId: string, decisao: 'aprovado' | 'reprovado'): void {
    this.painelVoto.update((p) => ({ ...p, [correcaoId]: { decisao, justificativa: '' } }));
  }

  /** Fecha o painel de votação sem confirmar. */
  protected fecharVoto(correcaoId: string): void {
    this.painelVoto.update((p) => { const r = { ...p }; delete r[correcaoId]; return r; });
  }

  /** Atualiza a justificativa enquanto o usuário digita. */
  protected atualizarJustificativa(correcaoId: string, texto: string): void {
    this.painelVoto.update((p) => ({ ...p, [correcaoId]: { ...p[correcaoId], justificativa: texto } }));
  }

  /** Envia o voto com justificativa. */
  protected confirmarVoto(c: CorrecaoItens): void {
    const painel = this.painelVoto()[c.id];
    if (!painel || painel.justificativa.length < 10) return;
    const isReprovado = painel.decisao === 'reprovado';
    this.dialogos.confirmar({
      titulo: isReprovado ? 'Reprovar a correção?' : 'Aprovar a correção?',
      mensagem: isReprovado
        ? 'A reprovação cancela imediatamente a proposta. Esta ação não pode ser desfeita.'
        : `Sua aprovação será registrada. ${c.faltam_votar.length > 1 ? `Ainda faltam votos de: ${c.faltam_votar.filter(n => true).join(', ')}.` : 'Após todos aprovarem, o cadastro será corrigido.'}`,
      rotuloConfirmar: isReprovado ? 'Reprovar' : 'Aprovar',
      segundos: isReprovado ? 3 : 0,
    }).then((ok) => {
      if (!ok) return;
      this.ocupado.set(true);
      this.api.votarCorrecao(this.contratoId(), c.id, painel.decisao!, painel.justificativa).subscribe({
        next: (resultado) => {
          this.ocupado.set(false);
          this.fecharVoto(c.id);
          this.carregar();
          if (resultado.situacao === 'aplicada') this.aplicada.emit();
        },
        error: (e) => { this.ocupado.set(false); this.dialogos.mostrarErro(e, 'Não foi possível registrar o voto'); },
      });
    });
  }

  /** Cancela a proposta (autor, equipe ou SuperRoot). */
  protected async cancelar(c: CorrecaoItens): Promise<void> {
    const ok = await this.dialogos.confirmar({ titulo: 'Cancelar a proposta?', mensagem: 'A proposta deixa de valer.', rotuloConfirmar: 'Cancelar proposta' });
    if (!ok) return;
    this.api.cancelarCorrecao(this.contratoId(), c.id).subscribe({
      next: () => this.carregar(),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível cancelar'),
    });
  }

  /** Só os campos que mudaram em relação ao cadastro vão para a API. */
  private corpo(): { justificativa: string; itens: Record<string, string | boolean>[] } {
    const itens = this.linhas.flatMap((l) => {
      const mudou: Record<string, string | boolean> = {};
      for (const c of ['valor_unitario', 'quantidade_mensal', 'quantidade_total'] as const) {
        const novo = String(l[c]).trim().replace(',', '.');
        if (novo !== '' && Number(novo) !== Number(l.item[c])) mudou[c] = novo;
      }
      // Inclui calcula_pro_rata só se o usuário explicitamente alterou (l.calcula_pro_rata !== null)
      if (l.calcula_pro_rata !== null && l.calcula_pro_rata !== l.item.calcula_pro_rata) {
        mudou['calcula_pro_rata'] = l.calcula_pro_rata;
      }
      // Inclui tipo só se selecionou um diferente do atual (l.tipo !== null)
      if (l.tipo !== null && l.tipo !== l.item.tipo) {
        mudou['tipo'] = l.tipo;
      }
      return Object.keys(mudou).length ? [{ id: l.item.id, ...mudou }] : [];
    });
    return { justificativa: this.justificativa.trim(), itens };
  }

  protected podeEnviar(): boolean {
    const c = this.corpo();
    return c.itens.length > 0 && c.justificativa.length >= 20;
  }

  protected verPrevia(): void {
    this.ocupado.set(true);
    this.api.previaCorrecao(this.contratoId(), this.corpo()).subscribe({
      next: (p) => { this.ocupado.set(false); this.previa.set(p); },
      error: (e) => { this.ocupado.set(false); this.dialogos.mostrarErro(e, 'Não foi possível calcular a prévia'); },
    });
  }

  protected propor(): void {
    if (!this.podeEnviar()) return;
    this.ocupado.set(true);
    this.api.proporCorrecao(this.contratoId(), this.corpo()).subscribe({
      next: () => { this.ocupado.set(false); this.aberto.set(false); this.carregar(); this.dialogos.avisar('Proposta registrada', 'A equipe foi avisada. O contrato fica suspenso para medição, reajuste e repactuação até a votação ser concluída.'); },
      error: (e) => { this.ocupado.set(false); this.dialogos.mostrarErro(e, 'Não foi possível propor a correção'); },
    });
  }
}
