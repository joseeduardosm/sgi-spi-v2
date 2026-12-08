// Criado por José Eduardo Santana Martins
// Este arquivo serve para mostrar um chamado (descrição, linha do tempo e dados ao lado) e para responder, assumir e resolver.

import { Component, computed, DestroyRef, inject, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { debounceTime, filter, map, Observable, of, tap } from 'rxjs';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';

import { OpcaoUsuario } from '../../core/modelos/usuario.model';
import { EsqueletoComponent } from '../../shared/componentes/esqueleto/esqueleto.component';
import { SeletorUsuariosComponent } from '../../shared/componentes/seletor-usuarios/seletor-usuarios.component';
import { DialogosService } from '../../shared/servicos/dialogos.service';
import { EditorRicoComponent } from '../contratacoes/editor-rico.component';
import { BuscaBemComponent } from '../patrimonio/busca-bem.component';
import { PatrimonioApiService } from '../patrimonio/patrimonio-api.service';
import { Bem, Localizacao, PerifericoLeitura } from '../patrimonio/patrimonio.models';
import { ChamadosApiService } from './chamados-api.service';
import { ChamadosTempoRealService } from './chamados-tempo-real.service';
import {
  AlteracaoChamado, AnexoChamado, ServicoCatalogo, CategoriaItilResumo, ChamadoDetalhe, COR_STATUS, dataHora, ItemLinhaTempo, MarcadorChamado, nivelPrazo, PessoaResumo, PrazoSla, Prioridade,
  ROTULOS_PRIORIDADE, ROTULOS_STATUS, rotuloStatusSolicitante, SetorResumo, Substatus, tamanhoLegivel, textoPrazo, MotivoPendencia, NOTAS_SATISFACAO,
  RespostaPronta, TipoRelacaoChamado,
} from './chamados.models';
import { GravacaoArtigo, LivroResumo } from '../wiki/wiki.models';
import { WikiApiService } from '../wiki/wiki-api.service';
import { classeMarcador } from '../tarefas/marcadores.paleta';

const FORMATOS = '.pdf,.docx,.xlsx,.pptx,.odt,.ods,.odp,.doc,.xls,.ppt,.png,.jpg,.jpeg,.txt,.csv';
// Ícones da linha do tempo (balão de conversa, cadeado, engrenagem e visto)
const ICONES: Record<string, string> = {
  comentario: 'M4 4h16v11H8l-4 4z',
  privado: 'M7 11V8a5 5 0 0 1 10 0v3M6 11h12v9H6z',
  editada: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2v3M12 19v3M2 12h3M19 12h3',
  validada: 'M5 12l4 4 10-10',
};

/** Pessoa da API dos Chamados no formato do seletor de usuários. */
function paraOpcao(p: PessoaResumo): OpcaoUsuario {
  return { id: p.id, login: p.login ?? '', nome_completo: p.nome, cargo: p.cargo ?? '', ativo: true };
}

@Component({
  selector: 'app-detalhe-chamado',
  imports: [FormsModule, RouterLink, EditorRicoComponent, EsqueletoComponent, SeletorUsuariosComponent, BuscaBemComponent],
  host: { style: 'display:block;height:100%;overflow:hidden' },
  template: `
    <div class="modulo-chamados" style="height:100%;overflow:hidden">
      @if (recemAberto()) {
        <p class="aviso-formulario" role="status" style="position:absolute;top:0;left:0;right:0;z-index:10">
          Chamado aberto. {{ chamado()?.setor_nome }} já foi avisado.</p>
      }
      @if (mudouPorOutro()) {
        <p class="aviso-formulario" role="status" style="position:absolute;top:0;left:0;right:0;z-index:10">
          Este chamado foi atualizado enquanto você escrevia.
          <button type="button" class="acao-secundaria acao-pequena" (click)="atualizarAgora()">Ver a versão nova</button></p>
      }
      @if (!chamado()) {
        <div style="padding:30px"><app-esqueleto tipo="painel" /></div>
      } @else {
        @let c = chamado()!;
        <div class="detalhe-itsm">

          <!-- ════════════════════════════════════════════════════════
               SIDEBAR CONTEXTUAL ESQUERDA
               ════════════════════════════════════════════════════════ -->
          <aside class="sidebar-itsm" aria-label="Dados do chamado">

            <!-- TOPO: número + badge de status + situação -->
            <div class="sidebar-topo">
              <div class="sidebar-num-row">
                <h2>Chamado #{{ c.numero }}</h2>
                <span class="selo-status" [attr.data-chamado]="cor()">{{ status() }}</span>
                @if (c.importado) { <span class="selo-status" data-chamado="neutro" style="font-size:10px">GLPI</span> }
              </div>
              <div class="sidebar-situacao-row">
                <span class="dado-rotulo">Situação</span>
                <span class="situacao-texto">{{ c.status_nome || status() }}</span>
              </div>
              @if (c.pendente_desde) {
                <small style="display:block;margin-top:6px;font-size:11px;color:var(--spi-alerta)">Pendente desde {{ data(c.pendente_desde) }} — prazo pausado</small>
              }
              @if (c.reaberturas) {
                <small style="display:block;margin-top:4px;font-size:11px;color:var(--spi-apagado)">Reaberto {{ c.reaberturas }} vez(es)</small>
              }
            </div>

            <!-- SLA -->
            <section class="sidebar-secao">
              <div class="sidebar-secao-cabecalho">
                <span class="sidebar-icone-secao">📢</span>
                <h3>SLA</h3>
              </div>
              <div class="sla-item">
                <div class="sla-linha">
                  <span class="sla-nome">Atendimento</span>
                  <span class="sla-pct-badge" [attr.data-prazo]="nivel(c.atendimento)">
                    {{ c.atendimento.percentual != null ? c.atendimento.percentual + '% do prazo' : prazo(c.atendimento) }}
                  </span>
                </div>
                @if (c.atendimento.vence_em && !c.atendimento.cumprido_em) {
                  <small class="sla-vencimento">vence em {{ data(c.atendimento.vence_em) }}</small>
                }
                <div class="sla-barra">
                  <div class="sla-preenchimento" [attr.data-prazo]="nivel(c.atendimento)"
                    [style.width]="(c.atendimento.percentual != null ? c.atendimento.percentual : 0) + '%'"></div>
                </div>
              </div>
              <div class="sla-item">
                <div class="sla-linha">
                  <span class="sla-nome">Solução</span>
                  <span class="sla-pct-badge" [attr.data-prazo]="nivel(c.solucao)">
                    {{ c.solucao.percentual != null ? c.solucao.percentual + '% do prazo' : prazo(c.solucao) }}
                  </span>
                </div>
                @if (c.solucao.vence_em && !c.solucao.cumprido_em) {
                  <small class="sla-vencimento">vence em {{ data(c.solucao.vence_em) }}@if (c.solucao.alterado) { <span class="sla-alterado" title="Prazo alterado com justificativa (veja o acompanhamento)">· alterado</span> }</small>
                }
                @if (c.acoes.alterar_prazo) {
                  @if (!alterandoPrazo()) {
                    <button type="button" class="link-acao" (click)="abrirAlterarPrazo(c.solucao.vence_em)">Alterar prazo</button>
                  } @else {
                    <!-- Novo prazo de solução: data e hora no futuro + justificativa (o solicitante vê e é avisado) -->
                    <div class="form-prazo">
                      <label for="dc-novo-prazo">Novo prazo de solução</label>
                      <input id="dc-novo-prazo" type="datetime-local" name="novo-prazo" [min]="agoraLocal()" [(ngModel)]="novoPrazo" />
                      <label for="dc-justificativa-prazo">Justificativa <span style="color:var(--spi-erro)">*</span></label>
                      <textarea id="dc-justificativa-prazo" rows="3" maxlength="2000" name="justificativa-prazo" [(ngModel)]="justificativaPrazo"
                        placeholder="Por que o prazo muda (o solicitante verá)"></textarea>
                      @if (justificativaPrazo.trim().length > 0 && justificativaPrazo.trim().length < 10) {
                        <small class="dica-prazo">Pelo menos 10 caracteres.</small>
                      }
                      <footer class="acoes-formulario">
                        <button type="button" class="acao-secundaria acao-pequena" (click)="alterandoPrazo.set(false)">Cancelar</button>
                        <button type="button" class="acao-primaria acao-pequena" [disabled]="enviando() || !novoPrazo || justificativaPrazo.trim().length < 10"
                          (click)="salvarPrazo(c.versao)">Salvar prazo</button>
                      </footer>
                    </div>
                  }
                }
                <div class="sla-barra">
                  <div class="sla-preenchimento" [attr.data-prazo]="nivel(c.solucao)"
                    [style.width]="(c.solucao.percentual != null ? c.solucao.percentual : 0) + '%'"></div>
                </div>
              </div>
            </section>

            <!-- ATRIBUIÇÃO -->
            <section class="sidebar-secao">
              <div class="sidebar-secao-cabecalho">
                <span class="sidebar-icone-secao">👤</span>
                <h3>Atribuição</h3>
                @if (c.acoes.alterar) {
                  <button class="sidebar-btn-editar" type="button" title="Transferir chamado" (click)="abrirTransferencia()">✎</button>
                }
              </div>
              <div class="sidebar-dados-vert">
                <small class="dado-rotulo">Setor responsável</small>
                <span class="dado-valor">{{ c.setor_nome }}</span>
                <small class="dado-rotulo">Responsável</small>
                <span class="dado-valor">{{ c.responsavel_nome || 'Não atribuído' }}</span>
                <small class="dado-rotulo" style="margin-top:8px">Solicitante</small>
                <div class="dado-solicitante">
                  <div class="avatar-mini" aria-hidden="true">{{ c.solicitante_nome.charAt(0).toUpperCase() }}</div>
                  <span>{{ c.solicitante_nome }}</span>
                </div>
                @if (c.setor_solicitante_nome) {
                  <small class="dado-rotulo">Em nome de</small>
                  <span class="dado-valor">{{ c.setor_solicitante_nome }}</span>
                }
              </div>
              @if (c.em_copia.length || c.acoes.incluir_em_copia) {
                <div style="margin-top:10px;padding-top:10px;border-top:1px solid var(--spi-borda)">
                  <small class="dado-rotulo">Em cópia</small>
                  <div style="margin-top:4px;display:flex;flex-wrap:wrap;gap:4px">
                    @for (x of c.em_copia; track x.id) {
                      <span class="item-copia">{{ x.nome }}
                        @if (c.acoes.incluir_em_copia || x.usuario_id === null) {
                          <button type="button" class="acao-secundaria acao-pequena"
                            [attr.aria-label]="'Tirar ' + x.nome + ' da cópia'" (click)="removerEmCopia(x.id)">×</button>
                        }
                      </span>
                    }
                  </div>
                  @if (c.acoes.incluir_em_copia) {
                    <form class="formulario-linha-chamado" style="margin-top:8px" (submit)="$event.preventDefault(); incluirEmCopia()">
                      <div class="campo-linha"><label for="dc-copia-tipo">Pôr em cópia</label>
                        <select id="dc-copia-tipo" name="copia-tipo" [(ngModel)]="copiaTipo"
                          (ngModelChange)="alvoCopia = null; copiaPessoa = []; carregarSetores()">
                          <option value="pessoa">Uma pessoa</option><option value="setor">Um setor</option>
                        </select></div>
                      @if (copiaTipo === 'pessoa') {
                        <div class="campo-linha"><label for="dc-copia-pessoa">Pessoa</label>
                          <app-seletor-usuarios idCampo="dc-copia-pessoa" [multiplo]="false" [selecionados]="copiaPessoa"
                            (selecionadosChange)="copiaPessoa = $event; alvoCopia = $event[0] ? 'u' + $event[0].id : null"
                            [fonte]="fontePessoas" textoAjuda="Pesquisar usuário" /></div>
                      } @else {
                        <div class="campo-linha"><label for="dc-copia-setor">Setor</label>
                          <select id="dc-copia-setor" name="copia-setor" [(ngModel)]="alvoCopia">
                            <option [ngValue]="null">Escolha</option>
                            @for (s of setores(); track s.id) { <option [ngValue]="'s' + s.id">{{ s.caminho }}</option> }
                          </select></div>
                      }
                      <button type="submit" class="acao-secundaria acao-pequena" [disabled]="enviando() || !alvoCopia">Incluir</button>
                    </form>
                  }
                </div>
              }
            </section>

            <!-- CLASSIFICAÇÃO -->
            <section class="sidebar-secao">
              <div class="sidebar-secao-cabecalho">
                <span class="sidebar-icone-secao">🏷</span>
                <h3>Classificação</h3>
                @if (c.acoes.alterar) {
                  <button class="sidebar-btn-editar" type="button" title="Editar classificação"
                    (click)="alterando() ? alterando.set(false) : abrirAlteracao()">✎</button>
                }
              </div>
              <dl class="sidebar-classificacao-dl">
                <div>
                  <dt>Categoria</dt>
                  <dd>{{ c.servico_caminho }}</dd>
                </div>
                <div>
                  <dt>Prioridade</dt>
                  <dd>
                    <span class="ponto-prioridade" [attr.data-prioridade-chamado]="c.prioridade"></span>
                    {{ rotuloPrioridade() }}
                    @if (c.prioridade_origem === 'solicitante') { <small style="font-size:10px;color:var(--spi-apagado)">(impedimento)</small> }
                    @if (c.prioridade_origem === 'sla') { <small style="font-size:10px;color:var(--spi-perigo)">(SLA estourado)</small> }
                  </dd>
                </div>
                <div>
                  <dt>Marcadores</dt>
                  <dd>
                    <div class="marcadores-linha">
                      @for (m of c.marcadores; track m.id) {
                        <span [class]="classeMarcador(m.cor_indice)">{{ m.nome }}</span>
                      }
                      @if (!c.marcadores.length) { <span style="font-size:12px;color:var(--spi-apagado)">Nenhum</span> }
                      @if (c.acoes.alterar) {
                        <button type="button" class="acao-secundaria acao-pequena"
                          style="padding:1px 7px;min-width:auto;font-size:13px;line-height:1.4"
                          (click)="editandoMarcadores() ? editandoMarcadores.set(false) : abrirMarcadores()"
                          title="Editar marcadores">+</button>
                      }
                    </div>
                    @if (editandoMarcadores()) {
                      <div style="margin-top:8px;display:grid;gap:4px;padding-top:8px;border-top:1px solid var(--spi-borda)">
                        @for (m of marcadoresDisponiveis(); track m.id) {
                          <label class="linha-caixa">
                            <input type="checkbox" [checked]="temMarcador(m.id)" (change)="toggleMarcador(m.id)" [disabled]="enviando()" />
                            <span [class]="classeMarcador(m.cor_indice)">{{ m.nome }}</span>
                          </label>
                        } @empty {
                          @if (carregandoMarcadores()) { <span style="font-size:12px;color:var(--spi-apagado)">Carregando…</span> }
                          @else { <span style="font-size:12px;color:var(--spi-apagado)">Nenhum marcador cadastrado.</span> }
                        }
                      </div>
                    }
                  </dd>
                </div>
              </dl>

              <!-- Form de alteração (sub-status, serviço, prioridade, relação) — abre pelo lápis -->
              @if (alterando()) {
                <form class="formulario-linha-chamado" style="margin-top:12px;padding-top:12px;border-top:1px solid var(--spi-borda)"
                  (submit)="$event.preventDefault(); salvarAlteracao()">
                  @if (substatusDoStatus().length) {
                    <div class="campo-linha"><label for="dc-alt-sub">Sub-status</label>
                      <select id="dc-alt-sub" name="alt-sub" [(ngModel)]="alteracao.substatus_id">
                        <option [ngValue]="null">Nenhum</option>
                        @for (x of substatusDoStatus(); track x.id) { <option [ngValue]="x.id">{{ x.nome }}</option> }
                      </select></div>
                  }
                  <div class="campo-linha"><label for="dc-alt-cat">Serviço</label>
                    <select id="dc-alt-cat" name="alt-cat" [(ngModel)]="alteracao.servico_id">
                      @for (k of categorias(); track k.id) { <option [ngValue]="k.id">{{ k.caminho }}</option> }
                    </select></div>
                  <div class="campo-linha"><label for="dc-alt-prio">Prioridade</label>
                    <select id="dc-alt-prio" name="alt-prio" [(ngModel)]="alteracao.prioridade">
                      @for (p of prioridades; track p[0]) { <option [ngValue]="p[0]">{{ p[1] }}</option> }
                    </select></div>
                  @if (alteracao.prioridade !== c.prioridade) {
                    <div class="campo-linha"><label for="dc-alt-motivo">Por que a prioridade mudou?</label>
                      <input id="dc-alt-motivo" name="alt-motivo" maxlength="300" [(ngModel)]="alteracao.motivo_prioridade" /></div>
                  }
                  <div class="campo-linha"><label for="dc-alt-rel-tipo">Tipo de relação com chamado pai</label>
                    <select id="dc-alt-rel-tipo" name="alt-rel-tipo" [(ngModel)]="alteracao.tipo_relacao">
                      <option [ngValue]="null">Nenhum</option>
                      <option value="relacionado">Relacionado a</option>
                      <option value="duplicata_de">Duplicata de</option>
                      <option value="causado_por_problema">Causado por problema</option>
                    </select></div>
                  @if (alteracao.tipo_relacao) {
                    <div class="campo-linha"><label for="dc-alt-rel-id">Nº do chamado pai</label>
                      <input id="dc-alt-rel-id" name="alt-rel-id" type="number" min="1" placeholder="Ex: 1234"
                        [ngModel]="alteracao._relacionado_numero" (ngModelChange)="alteracao._relacionado_numero = $event" /></div>
                  }
                  <footer class="acoes-formulario">
                    <button type="button" class="acao-secundaria acao-pequena" (click)="alterando.set(false)">Cancelar</button>
                    <button type="submit" class="acao-primaria acao-pequena" [class.carregando]="enviando()" [disabled]="enviando()">Salvar</button>
                  </footer>
                </form>
              }

            </section>

            <!-- RELACIONAMENTOS -->
            <section class="sidebar-secao">
              <div class="sidebar-secao-cabecalho">
                <span class="sidebar-icone-secao">🔗</span>
                <h3>Relacionamentos</h3>
              </div>
              <ul class="sidebar-relacionamentos">
                @if (c.relacionado) {
                  <li>
                    <a class="rel-btn" [routerLink]="['/chamados', c.relacionado.numero]">
                      <span class="rel-icone">↗</span>
                      {{ c.tipo_relacao ? rotuloTipoRelacao(c.tipo_relacao) : 'Relacionado a' }} #{{ c.relacionado.numero }}
                    </a>
                  </li>
                }
                @if (c.bem) {
                  <li>
                    <span class="rel-btn" style="cursor:default">
                      <span class="rel-icone">🖥</span>{{ c.bem.rotulo }} — {{ c.bem.localizacao_nome }}
                    </span>
                  </li>
                }
                @if (c.acoes.alterar) {
                  <li>
                    <button type="button" class="botao acao-secundaria acao-pequena" (click)="abrirModalRelacao()">
                      🔗 Vincular chamado (relação)
                    </button>
                  </li>
                }
                @if (c.acoes.pedir_aprovacao) {
                  <li>
                    <button type="button" class="botao acao-secundaria acao-pequena" (click)="abrirPedidoAprovacao()">
                      ✅ Solicitar aprovação
                    </button>
                  </li>
                }
                @if (c.validacoes.length) {
                  <li>
                    <button type="button" class="rel-btn" (click)="abaAtiva.set('aprovacoes')">
                      <span class="rel-icone">📋</span> Ver {{ c.validacoes.length }} aprovação(ões)
                    </button>
                  </li>
                }
              </ul>

              <!-- Bem patrimonial: fluxo de vinculação inline -->
              @if (vincularBemAberto()) {
                <div style="margin-top:12px;padding-top:12px;border-top:1px solid var(--spi-borda)">
                  @if (c.bem) {
                    <small class="dado-rotulo">Bem atual</small>
                    <div style="font-size:12px;margin:4px 0 8px">
                      <strong>{{ c.bem.rotulo }}</strong> — {{ c.bem.descricao }}<br>
                      <span style="color:var(--spi-apagado)">{{ c.bem.localizacao_nome }}</span>
                      @if (c.aguarda_patrimonio_em) {
                        <span class="selo-status" data-chamado="alerta" style="margin-left:6px">Aguarda Patrimônio</span>
                      }
                    </div>
                    @if (c.acoes.solucionar && !c.aguarda_patrimonio_em) {
                      <button type="button" class="acao-secundaria acao-pequena" (click)="desvincularBem()">Desvincular</button>
                    }
                    <button type="button" class="acao-secundaria acao-pequena" style="margin-left:6px" (click)="fecharVincularBem()">Fechar</button>
                  } @else if (!bemSelecionado()) {
                    <app-busca-bem [(texto)]="bemTexto" (escolhido)="selecionarBem($event)" rotulo="Buscar por chapa, série ou descrição" />
                    <button type="button" class="acao-secundaria acao-pequena" style="margin-top:8px" (click)="fecharVincularBem()">Cancelar</button>
                  } @else if (!confirmandoLocal()) {
                    <div style="font-size:12px;margin-bottom:8px">
                      <strong>{{ bemSelecionado()!.rotulo }}</strong> — {{ bemSelecionado()!.descricao }}<br>
                      <small>Cadastrado em: {{ bemSelecionado()!.sala_rotulo }}</small>
                    </div>
                    <label style="display:block;margin-bottom:4px;font-size:11px;font-weight:600">Local atual do bem:</label>
                    <select [(ngModel)]="localizacaoIdBem" name="dc-bem-local" style="width:100%;margin-bottom:8px">
                      @for (l of localizacoes(); track l.id) {
                        @if (l.tipo === 'sala') { <option [value]="l.id">{{ l.rotulo }}</option> }
                      }
                    </select>
                    @if (perifericos().length) {
                      <div style="margin-bottom:8px;border-top:1px solid var(--spi-borda);padding-top:8px">
                        <small style="display:block;margin-bottom:4px;font-weight:600;font-size:11px">Periféricos — confirmar local junto?</small>
                        @for (pf of perifericos(); track pf.id) {
                          <label style="display:flex;align-items:center;gap:4px;margin-bottom:3px;font-size:12px;cursor:pointer">
                            <input type="checkbox" [checked]="perifericosConfirmados().has(pf.id)" (change)="togglePeriferico(pf.id)" />
                            {{ pf.rotulo }}
                          </label>
                        }
                      </div>
                    }
                    <button type="button" class="acao-primaria acao-pequena" (click)="iniciarVincularBem()" [disabled]="!localizacaoIdBem">Vincular</button>
                    <button type="button" class="acao-secundaria acao-pequena" style="margin-left:6px" (click)="fecharVincularBem()">Cancelar</button>
                  } @else {
                    <div style="font-size:12px;margin-bottom:8px">
                      <p style="margin:0 0 4px">Bem em <strong>{{ bemSelecionado()!.sala_rotulo }}</strong>, você informou <strong>{{ rotuloLocalizacao() }}</strong>. Uma movimentação será aberta para o Patrimônio validar.</p>
                      <label style="display:block;margin-bottom:4px">Observação (obrigatória):</label>
                      <textarea [(ngModel)]="motivoBem" name="dc-bem-motivo" rows="2" style="width:100%;margin-bottom:6px;font-size:12px"
                        placeholder="Ex.: Encontrei na sala 310."></textarea>
                    </div>
                    @if (countdown() > 0) {
                      <button type="button" class="acao-primaria acao-pequena" disabled>Confirmar ({{ countdown() }}s)</button>
                    } @else {
                      <button type="button" class="acao-primaria acao-pequena" (click)="confirmarVinculoBem()" [disabled]="!motivoBem.trim() || enviando()">Confirmar e vincular</button>
                    }
                    <button type="button" class="acao-secundaria acao-pequena" style="margin-left:6px" (click)="fecharVincularBem()">Cancelar</button>
                  }
                </div>
              }

            </section>

            <!-- Modal: Solicitar aprovação -->
            @if (pedindoAprovacao()) {
              <div class="fundo-modal" (click)="pedindoAprovacao.set(false)">
                <div class="modal-portal" (click)="$event.stopPropagation()">
                  <div class="modal-cabecalho">
                    <h2 class="modal-titulo">Solicitar aprovação</h2>
                    <button type="button" class="botao-fechar-modal" (click)="pedindoAprovacao.set(false)" aria-label="Fechar">✕</button>
                  </div>
                  <form class="modal-corpo formulario-linha-chamado" (submit)="$event.preventDefault(); pedirAprovacao()">
                    <div class="campo-linha"><label for="dc-aprov-tipo">Quem aprova</label>
                      <select id="dc-aprov-tipo" name="aprov-tipo" [(ngModel)]="alvoAprovacao.tipo"
                        (ngModelChange)="alvoAprovacao.id = null; aprovacaoPessoa = []">
                        <option value="pessoa">Uma pessoa</option><option value="setor">Um setor</option>
                      </select></div>
                    @if (alvoAprovacao.tipo === 'pessoa') {
                      <div class="campo-linha"><label for="dc-aprov-busca">Pessoa</label>
                        <app-seletor-usuarios idCampo="dc-aprov-busca" [multiplo]="false" [selecionados]="aprovacaoPessoa"
                          (selecionadosChange)="aprovacaoPessoa = $event; alvoAprovacao.id = $event[0]?.id ?? null"
                          [fonte]="fontePessoas" textoAjuda="Pesquisar usuário" /></div>
                    } @else {
                      <div class="campo-linha"><label for="dc-aprov-setor">Setor</label>
                        <select id="dc-aprov-setor" name="aprov-setor" [(ngModel)]="alvoAprovacao.id">
                          <option [ngValue]="null">Escolha</option>
                          @for (s of setores(); track s.id) { <option [ngValue]="s.id">{{ s.caminho }}</option> }
                        </select></div>
                    }
                    <div class="campo-linha"><label for="dc-aprov-pedido">O que precisa ser aprovado</label>
                      <textarea id="dc-aprov-pedido" name="aprov-pedido" rows="3" maxlength="2000" [(ngModel)]="pedidoAprovacao"></textarea></div>
                    <div class="modal-rodape">
                      <button type="button" class="botao acao-terciaria" (click)="pedindoAprovacao.set(false)">Cancelar</button>
                      <button type="submit" class="botao acao-primaria"
                        [disabled]="enviando() || !alvoAprovacao.id || pedidoAprovacao.trim().length < 3">Pedir aprovação</button>
                    </div>
                  </form>
                </div>
              </div>
            }

            <!-- SATISFAÇÃO / NÃO RESOLVEU / EXCLUIR -->
            @if (c.acoes.nao_resolveu || c.satisfacao?.pode_avaliar || (c.satisfacao?.nota && !c.satisfacao?.pode_avaliar) || c.acoes.excluir) {
              <section class="sidebar-secao">
                @if (c.acoes.nao_resolveu) {
                  <div class="sidebar-secao-cabecalho">
                    <span class="sidebar-icone-secao">↩</span>
                    <h3>Não resolveu?</h3>
                  </div>
                  <small class="dado-rotulo">Pode reabrir até {{ data(c.reabrir_ate) }}.</small>
                  <div class="campo-linha" style="margin-top:8px"><label for="dc-nao-resolveu">O que continua sem resolver?</label>
                    <textarea id="dc-nao-resolveu" rows="2" maxlength="2000" [(ngModel)]="motivoNaoResolveu" name="nao-resolveu"></textarea></div>
                  <button type="button" class="acao-recusar acao-pequena" style="margin-top:8px"
                    [disabled]="enviando() || motivoNaoResolveu.trim().length < 5" (click)="naoResolveu()">Não resolveu</button>
                }
                @if (c.satisfacao; as sat) {
                  <div [style.margin-top]="c.acoes.nao_resolveu ? '12px' : '0'">
                    <div class="sidebar-secao-cabecalho" style="margin-bottom:8px">
                      <span class="sidebar-icone-secao">⭐</span>
                      <h3>Avaliação</h3>
                    </div>
                    @if (sat.pode_avaliar) {
                      <button type="button" class="botao acao-secundaria acao-pequena" (click)="modalSatisfacaoAberto.set(true)">
                        {{ sat.nota ? 'Alterar avaliação' : 'Como foi o atendimento?' }}
                      </button>
                      @if (sat.nota) {
                        <small class="dado-rotulo" style="margin-top:4px;display:block">Atual: {{ sat.rotulo }}</small>
                      }
                    } @else if (sat.nota) {
                      <small class="dado-rotulo">Nota: {{ sat.rotulo }}</small>
                      @if (sat.comentario) { <p style="font-size:12px;margin:4px 0 0;font-style:italic">"{{ sat.comentario }}"</p> }
                    }
                  </div>
                }
                @if (c.acoes.excluir) {
                  <div style="margin-top:12px;padding-top:12px;border-top:1px solid var(--spi-borda);display:flex;flex-direction:column;align-items:flex-start;gap:6px">
                    <button type="button" class="acao-recusar acao-pequena" [disabled]="enviando()" (click)="excluirChamado()">Excluir chamado</button>
                    <small class="dica-formulario">Ação irreversível.</small>
                  </div>
                }
              </section>
            }
          </aside>

          <!-- ════════════════════════════════════════════════════════
               ÁREA PRINCIPAL
               ════════════════════════════════════════════════════════ -->
          <div class="principal-itsm">

            <!-- TOPO FIXO -->
            <div class="principal-topo">
              <!-- Breadcrumb + título -->
              <div class="chamado-titulo-linha">
                <a class="chamado-titulo-voltar" routerLink="/chamados">← Chamados</a>
                <h1>{{ c.titulo }}</h1>
              </div>
              <p class="chamado-meta">
                {{ c.servico_caminho }} · Aberto em {{ data(c.aberto_em) }} por {{ c.solicitante_nome }}
              </p>

              <!-- Barra de ações operacionais -->
              <div class="acoes-chamado">
                @if (c.acoes.assumir) {
                  <button type="button" class="acao-primaria acao-pequena" [class.carregando]="enviando()"
                    [disabled]="enviando()" (click)="assumir()">Assumir o chamado</button>
                }
                <!-- Transferir: dropdown inline com setor + responsável -->
                @if (c.acoes.alterar) {
                  <div class="menu-acao-dropdown">
                    <button type="button" class="acao-secundaria acao-pequena"
                      (click)="abrirTransferencia()">Transferir ▾</button>
                    @if (transferindoAberto()) {
                      <div class="dropdown-acoes-lista">
                        <form class="transferir-form" (submit)="$event.preventDefault(); salvarTransferencia()">
                          <div class="campo-linha"><label for="dc-tr-resp">Responsável pelo atendimento</label>
                            <app-seletor-usuarios idCampo="dc-tr-resp" [multiplo]="false" [selecionados]="responsavelEscolhido"
                              (selecionadosChange)="responsavelEscolhido = $event; alteracao.responsavel_id = $event[0]?.id ?? null"
                              [fonte]="fonteResponsaveis" textoAjuda="Pesquisar alguém do setor" /></div>
                          <div class="campo-linha"><label for="dc-tr-setor">Setor responsável</label>
                            <select id="dc-tr-setor" name="tr-setor" [(ngModel)]="alteracao.setor_id">
                              @for (s of setores(); track s.id) { <option [ngValue]="s.id">{{ s.caminho }}</option> }
                            </select></div>
                          <footer class="acoes-formulario">
                            <button type="button" class="acao-secundaria acao-pequena" (click)="transferindoAberto.set(false)">Cancelar</button>
                            <button type="submit" class="acao-primaria acao-pequena" [class.carregando]="enviando()" [disabled]="enviando()">Transferir</button>
                          </footer>
                        </form>
                      </div>
                    }
                  </div>
                }
                @if (c.acoes.pendente) {
                  @if (!pondoPendente()) {
                    <button type="button" class="acao-secundaria acao-pequena" (click)="pondoPendente.set(true)">Pôr em pendente</button>
                  } @else {
                    <div class="menu-acao-dropdown">
                      <div class="dropdown-acoes-lista" style="position:relative;top:auto;left:auto;min-width:320px;padding:16px;border:1px solid var(--spi-borda);border-radius:var(--spi-raio-g);background:var(--spi-superficie);display:grid;gap:12px">
                        <fieldset style="border:none;padding:0;margin:0;display:grid;gap:8px">
                          <legend style="font-weight:600;font-size:13px;margin-bottom:4px">Tipo de retorno</legend>
                          <label style="display:flex;align-items:center;gap:8px;cursor:pointer">
                            <input type="radio" name="tipo-pendente" value="aguardar_resposta" [(ngModel)]="tipoPendente" />
                            Aguardando resposta do usuário
                          </label>
                          <label style="display:flex;align-items:center;gap:8px;cursor:pointer">
                            <input type="radio" name="tipo-pendente" value="retorno_agendado" [(ngModel)]="tipoPendente" />
                            Retorno agendado
                          </label>
                          @if (tipoPendente === 'retorno_agendado') {
                            <div class="campo-linha" style="padding-left:24px">
                              <label for="dc-retorno-agendado">Data e hora do retorno</label>
                              <input id="dc-retorno-agendado" type="datetime-local" [(ngModel)]="retornoAgendado" name="retorno-agendado" style="width:100%" />
                            </div>
                          }
                          <label style="display:flex;align-items:center;gap:8px;cursor:pointer">
                            <input type="radio" name="tipo-pendente" value="retorno_manual" [(ngModel)]="tipoPendente" />
                            Retorno manual
                          </label>
                        </fieldset>
                        @if (motivos().length) {
                          <div class="campo-linha"><label for="dc-motivo">Motivo predefinido</label>
                            <select id="dc-motivo" name="motivo" [ngModel]="''" (ngModelChange)="motivoPendente = $event">
                              <option value="">Escolha ou escreva abaixo</option>
                              @for (m of motivos(); track m.id) { <option [value]="m.nome">{{ m.nome }}</option> }
                            </select></div>
                        }
                        <div class="campo-linha"><label for="dc-pendente">Justificativa <span style="color:var(--spi-erro)">*</span></label>
                          <input id="dc-pendente" maxlength="300" [(ngModel)]="motivoPendente" name="motivo-pendente" placeholder="Obrigatório" required /></div>
                        <footer class="acoes-formulario">
                          <button type="button" class="acao-secundaria acao-pequena" (click)="pondoPendente.set(false)">Cancelar</button>
                          <button type="button" class="acao-primaria acao-pequena"
                            [disabled]="enviando() || !motivoPendente.trim() || (tipoPendente === 'retorno_agendado' && !retornoAgendado)"
                            (click)="porPendente()">Pôr em pendente</button>
                        </footer>
                      </div>
                    </div>
                  }
                }
                @if (c.acoes.retomar) {
                  <button type="button" class="acao-secundaria acao-pequena" [disabled]="enviando()" (click)="retomar()">Retomar atendimento</button>
                }
                <!-- Mais ações -->
                <div class="menu-acao-dropdown alinhar-direita" style="margin-left:auto">
                  <button type="button" class="acao-secundaria acao-pequena"
                    (click)="maisAcoesAberto.set(!maisAcoesAberto())">Mais ações ▾</button>
                  @if (maisAcoesAberto()) {
                    <div class="dropdown-acoes-lista">
                      @if (c.acoes.excluir) {
                        <button type="button" class="perigo" (click)="maisAcoesAberto.set(false); excluirChamado()">Excluir chamado</button>
                      }
                    </div>
                  }
                </div>
              </div>

              <!-- Abas -->
              <div class="abas-itsm" role="tablist">
                <button type="button" class="aba-itsm" role="tab" [class.ativa]="abaAtiva() === 'atendimento'"
                  [attr.aria-selected]="abaAtiva() === 'atendimento'" (click)="abaAtiva.set('atendimento')">
                  Atendimento
                  <span class="contador-aba">{{ c.linha_do_tempo.length }}</span>
                </button>
                <button type="button" class="aba-itsm" role="tab" [class.ativa]="abaAtiva() === 'historico'"
                  [attr.aria-selected]="abaAtiva() === 'historico'" (click)="abaAtiva.set('historico')">
                  Histórico
                </button>
                <button type="button" class="aba-itsm" role="tab" [class.ativa]="abaAtiva() === 'anexos'"
                  [attr.aria-selected]="abaAtiva() === 'anexos'" (click)="abaAtiva.set('anexos')">
                  Anexos
                  @let totalAnx = c.anexos.length + c.linha_do_tempo.reduce((s, i) => s + i.anexos.length, 0);
                  @if (totalAnx) { <span class="contador-aba">{{ totalAnx }}</span> }
                </button>
                @if (c.validacoes.length) {
                  <button type="button" class="aba-itsm" role="tab" [class.ativa]="abaAtiva() === 'aprovacoes'"
                    [attr.aria-selected]="abaAtiva() === 'aprovacoes'" (click)="abaAtiva.set('aprovacoes')">
                    Aprovações
                    <span class="contador-aba">{{ c.validacoes.length }}</span>
                  </button>
                }
              </div>
            </div>

            <!-- CORPO ROLÁVEL -->
            <div class="principal-corpo" role="tabpanel">

              <!-- ABA ATENDIMENTO -->
              @if (abaAtiva() === 'atendimento') {

                <!-- Descrição como 1º evento -->
                <ol class="linha-do-tempo-itsm" aria-label="Linha do tempo do chamado">
                  <li class="evento-itsm">
                    <div class="evento-avatar" [attr.data-solicitante]="true" aria-hidden="true">
                      {{ c.solicitante_nome.charAt(0).toUpperCase() }}
                    </div>
                    <div class="evento-corpo">
                      <div class="evento-topo">
                        <strong>{{ c.solicitante_nome }}</strong>
                        <span class="selo-status" data-chamado="neutro" style="font-size:10px">Solicitante</span>
                        <time [attr.datetime]="c.aberto_em">{{ data(c.aberto_em) }}</time>
                      </div>
                      <div class="texto-evento texto-evento-html" [innerHTML]="c.descricao"></div>
                      @if (c.anexos.length) {
                        <ul class="lista-anexos-evento">
                          @for (a of c.anexos; track a.id) {
                            <li><button type="button" class="acao-secundaria acao-pequena" (click)="baixar(a)">{{ a.nome }} ({{ tamanho(a.tamanho) }})</button></li>
                          }
                        </ul>
                      }
                    </div>
                  </li>

                  @if (c.campos.length) {
                    <li class="evento-itsm">
                      <div class="evento-avatar" [attr.data-automatico]="true" aria-hidden="true">ℹ</div>
                      <div class="evento-corpo">
                        <div class="evento-topo"><strong>Informações adicionais</strong></div>
                        <dl class="grade-informacoes" style="margin-top:8px">
                          @for (v of c.campos; track v.campo_id) {
                            <div><dt>{{ v.rotulo }}</dt><dd>
                              <span [class.texto-codigo]="v.dado_pessoal">{{ revelados()[v.campo_id] ?? v.valor }}</span>
                              @if (v.pode_revelar && !revelados()[v.campo_id]) {
                                <button type="button" class="acao-secundaria acao-pequena" (click)="revelar(v.campo_id)">Mostrar</button>
                              }
                            </dd></div>
                          }
                        </dl>
                      </div>
                    </li>
                  }

                  @for (i of c.linha_do_tempo; track i.id) {
                    <li class="evento-itsm" [attr.data-privado]="i.privado || null" [attr.data-automatico]="i.automatico || null">
                      <div class="evento-avatar" [attr.data-automatico]="i.automatico || null" aria-hidden="true">
                        @if (i.automatico) { ⚙ } @else { {{ (i.autor_nome || '?').charAt(0).toUpperCase() }} }
                      </div>
                      <div class="evento-corpo">
                        <div class="evento-topo">
                          <strong>{{ tituloItem(i) }}</strong>
                          @if (i.privado) { <span class="selo-status" data-chamado="alerta" style="font-size:10px">Privado</span> }
                          @if (!i.automatico) { <span style="font-size:12px;color:var(--spi-apagado)">{{ i.autor_nome }}</span> }
                          <time [attr.datetime]="i.criado_em">{{ data(i.criado_em) }}</time>
                        </div>
                        @if (!i.automatico) {
                          <div class="texto-evento texto-evento-html" [innerHTML]="i.texto"></div>
                        } @else {
                          <small>{{ textoPuro(i.texto) }}</small>
                        }
                        @if (i.anexos.length) {
                          <ul class="lista-anexos-evento">
                            @for (a of i.anexos; track a.id) {
                              <li><button type="button" class="acao-secundaria acao-pequena" (click)="baixar(a)">{{ a.nome }} ({{ tamanho(a.tamanho) }})</button></li>
                            }
                          </ul>
                        }
                      </div>
                    </li>
                  }
                </ol>

                @if (c.status_base === 'solucionado') {
                  <p class="dica-formulario" style="margin-top:16px">Chamado resolvido em {{ data(c.solucionado_em) }}.</p>
                }
              }

              <!-- ABA HISTÓRICO: apenas eventos automáticos -->
              @if (abaAtiva() === 'historico') {
                <ol class="linha-do-tempo-itsm" aria-label="Histórico de eventos automáticos">
                  @for (i of c.linha_do_tempo; track i.id) {
                    @if (i.automatico) {
                      <li class="evento-itsm" data-automatico>
                        <div class="evento-avatar" data-automatico aria-hidden="true">⚙</div>
                        <div class="evento-corpo">
                          <div class="evento-topo">
                            <strong>{{ tituloItem(i) }}</strong>
                            <time [attr.datetime]="i.criado_em">{{ data(i.criado_em) }}</time>
                          </div>
                          <small>{{ textoPuro(i.texto) }}</small>
                        </div>
                      </li>
                    }
                  } @empty {
                    <li style="padding:16px 0;color:var(--spi-apagado);font-size:13px">Nenhum evento automático ainda.</li>
                  }
                </ol>
              }

              <!-- ABA ANEXOS -->
              @if (abaAtiva() === 'anexos') {
                @let todosAnexos = c.anexos;
                @if (todosAnexos.length) {
                  <ul class="lista-anexos-evento" style="flex-direction:column;gap:8px">
                    @for (a of todosAnexos; track a.id) {
                      <li><button type="button" class="acao-secundaria acao-pequena" (click)="baixar(a)">{{ a.nome }} ({{ tamanho(a.tamanho) }})</button></li>
                    }
                  </ul>
                  <p style="margin-top:16px;font-size:12px;color:var(--spi-apagado)">Outros anexos estão em cada resposta na aba Atendimento.</p>
                } @else {
                  <p class="estado-vazio-chamado">Nenhum anexo neste chamado.</p>
                }
              }

              <!-- ABA APROVAÇÕES -->
              @if (abaAtiva() === 'aprovacoes') {
                @for (v of c.validacoes; track v.id) {
                  <div class="aprovacao-chamado" style="margin-bottom:16px">
                    <div class="selos-chamado">
                      <span class="selo-status" [attr.data-chamado]="v.status === 'aguardando' ? 'alerta' : v.status === 'aprovada' ? 'sucesso' : 'neutro'">
                        {{ v.status === 'aguardando' ? 'Aguardando ' + v.alvo_nome : v.status === 'aprovada' ? 'Aprovada por ' + v.respondida_por_nome : 'Não aprovada por ' + v.respondida_por_nome }}
                      </span>
                    </div>
                    <p>{{ v.pedido }}<small> · pedida por {{ v.solicitante_nome }} em {{ data(v.criado_em) }}</small></p>
                    @if (v.resposta) { <p><strong>Resposta:</strong> {{ v.resposta }}</p> }
                    @if (v.posso_responder) {
                      <div class="campo-linha"><label [for]="'dc-resp-' + v.id">Sua resposta (obrigatória para não aprovar)</label>
                        <textarea [id]="'dc-resp-' + v.id" rows="2" maxlength="2000" [(ngModel)]="respostaAprovacao" [name]="'resp-' + v.id"></textarea></div>
                      <footer class="acoes-formulario">
                        <button type="button" class="acao-recusar" [disabled]="enviando() || respostaAprovacao.trim().length < 5"
                          (click)="responderAprovacao(v.id, false)">Não aprovar</button>
                        <button type="button" class="acao-positiva" [disabled]="enviando()"
                          (click)="responderAprovacao(v.id, true)">Aprovar</button>
                      </footer>
                    }
                  </div>
                }
              }
            </div>

            <!-- EDITOR FIXO -->
            @if (c.acoes.responder || c.acoes.solucionar) {
              <div class="principal-editor">
                @if (c.acoes.solucionar) {
                  <div class="abas-itsm" style="border-bottom-width:1px;margin-bottom:12px" role="tablist">
                    <button type="button" class="aba-itsm" role="tab" [class.ativa]="modo() === 'responder'"
                      [attr.aria-selected]="modo() === 'responder'" (click)="modo.set('responder')">Responder</button>
                    <button type="button" class="aba-itsm" role="tab" [class.ativa]="modo() === 'resolver'"
                      [attr.aria-selected]="modo() === 'resolver'" (click)="modo.set('resolver')">Resolver</button>
                  </div>
                }
                @if (c.acoes.responder_privado && respostasProntas().length) {
                  <div class="campo-linha" style="margin-bottom:8px"><label for="dc-pronta">Resposta pronta</label>
                    <select id="dc-pronta" name="pronta" [ngModel]="''" (ngModelChange)="inserirPronta($event)">
                      <option value="">Inserir uma resposta pronta…</option>
                      @for (r of respostasProntas(); track r.id) { <option [value]="r.id">{{ r.titulo }}</option> }
                    </select></div>
                }
                <!-- Fluxo de vincular ativo (bloqueia textarea quando exige_patrimonio + sem bem) -->
                @if (modo() === 'resolver' && c.exige_patrimonio && !c.bem) {
                  <div class="vincular-ativo-editor">
                    <p class="vincular-ativo-aviso">
                      <strong>Ativo patrimonial obrigatório de {{ c.solicitante_nome }}</strong> — Analista, verifique in loco.
                    </p>
                    @if (!bemSelecionado()) {
                      <app-busca-bem [(texto)]="bemTexto" (escolhido)="selecionarBem($event)"
                        rotulo="Buscar por chapa, série, descrição, marca, modelo, local…" />
                    } @else if (!confirmandoLocal()) {
                      <div class="bem-selecionado-preview">
                        <strong>{{ bemSelecionado()!.rotulo }}</strong> — {{ bemSelecionado()!.descricao }}
                        <small>Cadastrado em: {{ bemSelecionado()!.sala_rotulo }}</small>
                      </div>
                      <label style="display:block;font-size:12px;font-weight:600;margin-bottom:4px">Local atual do bem:</label>
                      <select [(ngModel)]="localizacaoIdBem" name="dc-bem-local-editor" style="width:100%;margin-bottom:8px">
                        @for (l of localizacoes(); track l.id) {
                          @if (l.tipo === 'sala') { <option [value]="l.id">{{ l.rotulo }}</option> }
                        }
                      </select>
                      @if (perifericos().length) {
                        <div style="margin-bottom:8px;border-top:1px solid var(--spi-borda);padding-top:8px">
                          <small style="display:block;margin-bottom:4px;font-weight:600;font-size:11px">Periféricos — confirmar localização junto?</small>
                          @for (pf of perifericos(); track pf.id) {
                            <label style="display:flex;align-items:center;gap:4px;margin-bottom:3px;font-size:12px;cursor:pointer">
                              <input type="checkbox" [checked]="perifericosConfirmados().has(pf.id)" (change)="togglePeriferico(pf.id)" />
                              {{ pf.rotulo }} — {{ pf.descricao }}
                            </label>
                          }
                        </div>
                      }
                      <div style="display:flex;gap:8px">
                        <button type="button" class="acao-secundaria acao-pequena" (click)="fecharVincularBem()">Cancelar</button>
                        <button type="button" class="acao-primaria acao-pequena" (click)="iniciarVincularBem()" [disabled]="!localizacaoIdBem">Confirmar localização</button>
                      </div>
                    } @else {
                      <div style="font-size:12px;margin-bottom:8px">
                        <p style="margin:0 0 4px">Bem em <strong>{{ bemSelecionado()!.sala_rotulo }}</strong>, você informou <strong>{{ rotuloLocalizacao() }}</strong>. Uma movimentação será aberta para o Patrimônio validar.</p>
                        <label style="display:block;margin-bottom:4px">Observação (obrigatória):</label>
                        <textarea [(ngModel)]="motivoBem" name="dc-bem-motivo-editor" rows="2"
                          style="width:100%;margin-bottom:6px;font-size:12px" placeholder="Ex.: Encontrei na sala 310."></textarea>
                      </div>
                      <div style="display:flex;gap:8px">
                        <button type="button" class="acao-secundaria acao-pequena" (click)="fecharVincularBem()">Cancelar</button>
                        @if (countdown() > 0) {
                          <button type="button" class="acao-primaria acao-pequena" disabled>Confirmar ({{ countdown() }}s)</button>
                        } @else {
                          <button type="button" class="acao-primaria acao-pequena"
                            (click)="confirmarVinculoBem()" [disabled]="!motivoBem.trim() || enviando()">Confirmar e vincular</button>
                        }
                      </div>
                    }
                  </div>
                } @else {
                  <!-- Bem já confirmado: linha compacta com opção de trocar -->
                  @if (modo() === 'resolver' && c.exige_patrimonio && c.bem) {
                    <div class="bem-vinculado-resolver">
                      <span class="rel-icone">🖥</span>
                      <span class="bem-vinculado-nome">{{ c.bem.rotulo }} — {{ c.bem.localizacao_nome }}</span>
                      @if (c.acoes.solucionar && !c.aguarda_patrimonio_em) {
                        <button type="button" class="acao-secundaria acao-pequena" style="margin-left:auto"
                          (click)="desvincularBem()">Trocar</button>
                      }
                    </div>
                  }
                  <form (submit)="$event.preventDefault(); enviar()">
                    <div class="editor-chamado" [class.editor-nota-interna]="privado">
                      @defer (on viewport) {
                        <app-editor-rico [(html)]="texto" [rotulo]="modo() === 'resolver' ? 'Solução' : 'Resposta'"
                          [colarFormatado]="true" (imagemColada)="colarImagem($event)" />
                      }
                      @placeholder { <app-esqueleto tipo="formulario" [linhas]="2" /> }
                    </div>
                    @if (modo() === 'responder' && c.acoes.responder_privado) {
                      <label class="linha-caixa" style="margin-top:8px"><input type="checkbox" name="privado" [(ngModel)]="privado" />
                        Mensagem privada (só a equipe vê)</label>
                    }
                    @if (modo() === 'resolver') {
                      <label class="linha-caixa" style="margin-top:8px">
                        <input type="checkbox" name="exigiu-retorno" [ngModel]="!fcr" (ngModelChange)="fcr = !$event" />
                        Exigiu retorno ao solicitante <small>(se marcado, não conta como FCR)</small></label>
                    }
                    @if (arquivos().length) {
                      <ul class="arquivos-chamado" style="margin-top:8px">
                        @for (a of arquivos(); track $index) {
                          <li>{{ a.name }} <small>{{ tamanho(a.size) }}</small>
                            <button type="button" class="acao-secundaria acao-pequena" [attr.aria-label]="'Remover ' + a.name"
                              (click)="remover($index)">Remover</button></li>
                        }
                      </ul>
                    }
                    <footer class="acoes-formulario" style="margin-top:8px">
                      <label class="acao-secundaria botao-arquivo">Anexar
                        <input type="file" multiple [accept]="formatos" (change)="escolherArquivos($event)" /></label>
                      @if (modo() === 'resolver') {
                        <button type="submit" class="acao-positiva" [class.carregando]="enviando()"
                          [disabled]="enviando() || !temTexto()">Resolver chamado</button>
                      } @else {
                        <button type="submit" class="acao-primaria" [class.carregando]="enviando()"
                          [disabled]="enviando() || !temTexto()">Enviar resposta</button>
                      }
                    </footer>
                  </form>
                }
              </div>
            }
          </div>

          @if (promptPublicar()) {
            <div class="modal-publicar-artigo">
              <h3>Publicar como artigo da Wiki?</h3>
              <p>Outros podem encontrar esta solução antes de abrir um chamado.</p>
              <div class="grade-formulario">
                <label>Título
                  <input name="art-titulo" [(ngModel)]="publicarArtigo.titulo" maxlength="300" /></label>
                <label>Livro
                  <select name="art-livro" [(ngModel)]="publicarArtigo.livro_id">
                    <option [value]="null">— Sem livro —</option>
                    @for (l of livrosWiki(); track l.id) {
                      <option [value]="l.id">{{ l.titulo }}</option>
                    }
                  </select>
                </label>
                <label>Visibilidade
                  <select name="art-vis" [(ngModel)]="publicarArtigo.visibilidade">
                    <option value="setor">Restrita ao setor</option>
                    <option value="interna">Interna (só analistas)</option>
                    <option value="publica">Pública</option>
                  </select>
                </label>
              </div>
              <div class="acoes-formulario">
                <button class="acao-secundaria" type="button" (click)="promptPublicar.set(null)">Pular</button>
                <button class="acao-primaria" type="button" (click)="confirmarPublicacao()" [disabled]="!publicarArtigo.titulo.trim()">Publicar artigo</button>
              </div>
            </div>
          }

        </div>
      }

        <!-- Modal: Vincular chamado (relação) -->
        @if (modalRelacaoAberto()) {
          @let c = chamado()!;
          <div class="fundo-modal" (click)="modalRelacaoAberto.set(false); alterando.set(false)">
            <div class="modal-portal" (click)="$event.stopPropagation()">
              <div class="modal-cabecalho">
                <h2 class="modal-titulo">Vincular chamado (relação)</h2>
                <button type="button" class="botao-fechar-modal" (click)="modalRelacaoAberto.set(false); alterando.set(false)" aria-label="Fechar">✕</button>
              </div>
              <form class="modal-corpo formulario-linha-chamado" (submit)="$event.preventDefault(); salvarAlteracao(); modalRelacaoAberto.set(false)">
                <div class="campo-linha"><label for="dc-rel-tipo">Tipo de relação</label>
                  <select id="dc-rel-tipo" name="rel-tipo" [(ngModel)]="alteracao.tipo_relacao">
                    <option [ngValue]="null">Nenhum</option>
                    <option value="relacionado">Relacionado a</option>
                    <option value="duplicata_de">Duplicata de</option>
                    <option value="causado_por_problema">Causado por problema</option>
                  </select></div>
                @if (alteracao.tipo_relacao) {
                  <div class="campo-linha"><label for="dc-rel-num">Nº do chamado pai</label>
                    <input id="dc-rel-num" name="rel-num" type="number" min="1" placeholder="Ex: 1234"
                      [ngModel]="alteracao._relacionado_numero" (ngModelChange)="alteracao._relacionado_numero = $event" /></div>
                }
                <div class="modal-rodape">
                  <button type="button" class="botao acao-terciaria" (click)="modalRelacaoAberto.set(false); alterando.set(false)">Cancelar</button>
                  <button type="submit" class="botao acao-primaria" [disabled]="enviando()">Salvar</button>
                </div>
              </form>
            </div>
          </div>
        }

        <!-- Modal: Como foi o atendimento? (satisfação) -->
        @if (modalSatisfacaoAberto()) {
          @if (chamado()?.satisfacao; as sat) {
            <div class="fundo-modal" (click)="modalSatisfacaoAberto.set(false)">
              <div class="modal-portal modal-portal-pequeno" (click)="$event.stopPropagation()">
                <div class="modal-cabecalho">
                  <h2 class="modal-titulo">Como foi o atendimento?</h2>
                  <button type="button" class="botao-fechar-modal" (click)="modalSatisfacaoAberto.set(false)" aria-label="Fechar">✕</button>
                </div>
                <div class="modal-corpo">
                  <div class="botoes-linha notas-satisfacao" role="group" aria-label="Nota do atendimento">
                    @for (n of notas; track n[0]) {
                      <button type="button" class="botao acao-secundaria" [class.nota-escolhida]="sat.nota === n[0]"
                        [attr.aria-pressed]="sat.nota === n[0]" [disabled]="enviando()" (click)="avaliar(n[0])">{{ n[1] }}</button>
                    }
                  </div>
                  @if (sat.nota) {
                    <div class="campo-linha" style="margin-top:12px">
                      <label for="dc-comentario-nota2">Comentário <small>(opcional)</small></label>
                      <textarea id="dc-comentario-nota2" rows="3" maxlength="2000" [(ngModel)]="comentarioNota" name="comentario-nota2"></textarea>
                    </div>
                  }
                </div>
                <div class="modal-rodape">
                  <button type="button" class="botao acao-terciaria" (click)="modalSatisfacaoAberto.set(false)">Fechar</button>
                  @if (sat.nota) {
                    <button type="button" class="botao acao-primaria" [disabled]="enviando()" (click)="avaliar(sat.nota); modalSatisfacaoAberto.set(false)">Enviar avaliação</button>
                  }
                </div>
              </div>
            </div>
          }
        }
    </div>
  `,
})
export class DetalheChamadoComponent implements OnInit {
  private readonly api = inject(ChamadosApiService);
  private readonly wikiApi = inject(WikiApiService);
  private readonly dialogos = inject(DialogosService);
  private readonly rota = inject(ActivatedRoute);

  protected readonly numero = Number(this.rota.snapshot.paramMap.get('numero'));
  protected readonly recemAberto = signal(this.rota.snapshot.queryParamMap.has('aberto'));
  protected readonly chamado = signal<ChamadoDetalhe | null>(null);
  protected readonly enviando = signal(false);
  protected readonly modo = signal<'responder' | 'resolver'>('responder');
  protected readonly arquivos = signal<File[]>([]);
  protected readonly formatos = FORMATOS;
  protected texto = '';
  protected privado = false;
  // FCR: true = resolvido no primeiro contato (padrão); false = exigiu retorno
  protected fcr = true;
  protected data = dataHora;
  protected tamanho = tamanhoLegivel;

  // Prompt pós-resolução: propõe publicar a solução como artigo da Wiki
  protected readonly promptPublicar = signal<{ titulo: string; servico_id: string } | null>(null);
  protected readonly livrosWiki = signal<LivroResumo[]>([]);
  protected publicarArtigo: GravacaoArtigo = { livro_id: null, titulo: '', corpo: '', tags: [], visibilidade: 'setor', status: 'publicado', proprietario_id: null, revisar_ate: null, chamado_origem_numero: null, autores_ids: [] };

  // Quem atende vê os nomes técnicos do status; quem pediu, a linguagem simples
  protected readonly status = computed(() => {
    const c = this.chamado();
    if (!c) return '';
    return c.acoes.solucionar || c.acoes.responder_privado ? c.status_nome || ROTULOS_STATUS[c.status_base] : rotuloStatusSolicitante(c);
  });
  protected readonly cor = computed(() => {
    const c = this.chamado();
    if (!c) return 'info';
    return c.acoes.responder_privado ? c.status_cor || COR_STATUS[c.status_base] : COR_STATUS[c.status_base];
  });
  /** Sub-status ativos do status-base atual (para o "alterar"). */
  protected readonly substatusDoStatus = computed(() => this.listaSubstatus().filter((x) => x.ativo && x.status_base === this.chamado()?.status_base));
  protected readonly listaSubstatus = signal<Substatus[]>([]);
  protected readonly rotuloPrioridade = computed(() => (this.chamado() ? ROTULOS_PRIORIDADE[this.chamado()!.prioridade] : ''));

  // Marco 2: estado dos formulários da tela
  private readonly roteador = inject(Router);
  protected readonly revelados = signal<Record<string, string>>({});
  protected readonly responsaveis = signal<PessoaResumo[]>([]);
  protected readonly setores = signal<SetorResumo[]>([]);
  protected readonly categorias = signal<ServicoCatalogo[]>([]);
  protected readonly marcadoresDisponiveis = signal<MarcadorChamado[]>([]);
  protected readonly editandoMarcadores = signal(false);
  protected readonly carregandoMarcadores = signal(false);
  protected readonly classeMarcador = classeMarcador;
  protected readonly pondoPendente = signal(false);
  /** Formulário "Alterar prazo" (prazo de solução) aberto. */
  protected readonly alterandoPrazo = signal(false);
  protected novoPrazo = '';
  protected justificativaPrazo = '';
  protected readonly pedindoAprovacao = signal(false);
  protected readonly alterando = signal(false);
  protected readonly modalRelacaoAberto = signal(false);
  protected readonly modalSatisfacaoAberto = signal(false);
  // Application Shell: controle de abas e dropdowns
  protected readonly abaAtiva = signal<'atendimento' | 'historico' | 'anexos' | 'aprovacoes'>('atendimento');
  protected readonly maisAcoesAberto = signal(false);
  protected readonly transferindoAberto = signal(false);
  protected readonly prioridades = Object.entries(ROTULOS_PRIORIDADE) as [Prioridade, string][];
  protected readonly tarefasFeitas = computed(() => this.chamado()?.tarefas.filter((t) => t.estado === 'feita').length ?? 0);
  protected motivoPendente = '';
  protected tipoPendente: 'aguardar_resposta' | 'retorno_agendado' | 'retorno_manual' = 'aguardar_resposta';
  protected retornoAgendado = '';
  // Marco 6: nota de satisfação, respostas prontas e motivos de pendência
  protected readonly notas = NOTAS_SATISFACAO;
  protected comentarioNota = '';
  protected readonly respostasProntas = signal<RespostaPronta[]>([]);
  protected readonly categoriasItil = signal<CategoriaItilResumo[]>([]);
  protected readonly motivos = signal<MotivoPendencia[]>([]);
  private extrasCarregados = false;
  protected motivoNaoResolveu = '';
  protected novaTarefa = '';
  // Escolhas de pessoa: sempre pelo seletor de usuários (o mesmo da Equipe do contrato)
  protected tarefaPessoa: OpcaoUsuario[] = [];
  protected aprovacaoPessoa: OpcaoUsuario[] = [];
  protected copiaPessoa: OpcaoUsuario[] = [];
  protected responsavelEscolhido: OpcaoUsuario[] = [];
  protected copiaTipo: 'pessoa' | 'setor' = 'pessoa';
  /** Qualquer usuário ativo (aprovação e em cópia). */
  protected readonly fontePessoas = (busca: string): Observable<OpcaoUsuario[]> => this.api.pessoas(busca).pipe(map((l) => l.map(paraOpcao)));
  /** Só quem é do setor responsável (tarefa e responsável), filtrado aqui pelo texto. */
  protected readonly fonteResponsaveis = (busca: string): Observable<OpcaoUsuario[]> => {
    const termo = busca.trim().toLowerCase();
    const lista$ = this.responsaveis().length ? of(this.responsaveis()) : this.api.responsaveis(this.numero).pipe(tap((r) => this.responsaveis.set(r)));
    return lista$.pipe(map((l) => l.filter((p) => !termo || p.nome.toLowerCase().includes(termo) || (p.login ?? '').toLowerCase().includes(termo)).map(paraOpcao)));
  };
  protected respostaAprovacao = '';
  protected pedidoAprovacao = '';
  protected alvoAprovacao: { tipo: 'pessoa' | 'setor'; id: number | null } = { tipo: 'pessoa', id: null };
  protected alvoCopia: string | null = null;
  protected alteracao: AlteracaoChamado & { responsavel_id: number | null; _relacionado_numero?: number | null } = { versao: 0, responsavel_id: null };

  protected rotuloTipoRelacao(tipo: string): string {
    const r: Record<string, string> = { duplicata_de: 'Duplicata de', causado_por_problema: 'Causado por problema', relacionado: 'Relacionado a' };
    return r[tipo] ?? 'Relacionado';
  }
  // --- Bem patrimonial ---
  private readonly patrimonioApi = inject(PatrimonioApiService);
  protected readonly vincularBemAberto = signal(false);
  protected readonly bemSelecionado = signal<Bem | null>(null);
  protected readonly confirmandoLocal = signal(false);
  protected readonly localizacoes = signal<Localizacao[]>([]);
  protected readonly countdown = signal(0);
  protected localizacaoIdBem = '';
  protected motivoBem = '';
  protected bemTexto = '';
  protected readonly perifericos = signal<PerifericoLeitura[]>([]);
  protected readonly perifericosConfirmados = signal<Set<string>>(new Set());
  private countdownTimer?: ReturnType<typeof setInterval>;

  private readonly tempoReal = inject(ChamadosTempoRealService);
  private readonly destruir = inject(DestroyRef);
  /** Mudou enquanto a pessoa digitava: avisa em vez de recarregar (o texto em edição não se perde). */
  protected readonly mudouPorOutro = signal(false);

  ngOnInit(): void {
    this.carregar();
    this.tempoReal.eventos$.pipe(filter((e) => e.numero === this.numero), debounceTime(600), takeUntilDestroyed(this.destruir)).subscribe(() => {
      if (this.enviando()) return; // a própria ação já traz a versão nova
      if (this.temTexto()) this.mudouPorOutro.set(true);
      else this.carregar();
    });
  }

  protected atualizarAgora(): void {
    this.mudouPorOutro.set(false);
    this.carregar();
  }

  /** Aplica a resposta de uma ação; `null` = a pessoa deixou de ver o chamado (volta para a lista). */
  private aplicar(c: ChamadoDetalhe | null): void {
    this.enviando.set(false);
    if (!c) {
      void this.roteador.navigate(['/chamados/fila']);
      return;
    }
    this.chamado.set(c);
  }

  private executar(pedido: Observable<ChamadoDetalhe | null>, erro: string, depois?: () => void): void {
    this.enviando.set(true);
    pedido.subscribe({
      next: (c) => {
        this.aplicar(c);
        depois?.();
      },
      error: (e) => {
        this.enviando.set(false);
        this.dialogos.mostrarErro(e, erro);
        // 409: outra pessoa mexeu antes; a tela mostra como o chamado está agora
        this.carregar();
      },
    });
  }

  protected revelar(campoId: string): void {
    this.api.dadoPessoal(this.numero, campoId).subscribe({
      next: (r) => this.revelados.update((v) => ({ ...v, [campoId]: r.valor })),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível mostrar o dado'),
    });
  }

  protected porPendente(): void {
    const retornoIso = this.tipoPendente === 'retorno_agendado' && this.retornoAgendado
      ? new Date(this.retornoAgendado).toISOString()
      : null;
    this.executar(this.api.pendente(this.numero, this.motivoPendente, this.tipoPendente, retornoIso), 'Não foi possível pôr em pendente', () => {
      this.motivoPendente = '';
      this.tipoPendente = 'aguardar_resposta';
      this.retornoAgendado = '';
      this.pondoPendente.set(false);
    });
  }

  /** Data e hora local no formato do campo datetime-local ("2026-12-08T14:30"). */
  private paraCampoLocal(valor: Date): string {
    const d = new Date(valor.getTime() - valor.getTimezoneOffset() * 60_000);
    return d.toISOString().slice(0, 16);
  }

  protected agoraLocal(): string {
    return this.paraCampoLocal(new Date());
  }

  /** Abre o formulário já com o prazo atual (ou amanhã, se não houver). */
  protected abrirAlterarPrazo(venceEm: string | null): void {
    const atual = venceEm ? new Date(venceEm) : new Date(Date.now() + 86_400_000);
    this.novoPrazo = this.paraCampoLocal(atual < new Date() ? new Date(Date.now() + 86_400_000) : atual);
    this.justificativaPrazo = '';
    this.alterandoPrazo.set(true);
  }

  protected salvarPrazo(versao: number): void {
    const prazo = new Date(this.novoPrazo).toISOString();
    this.executar(this.api.alterarPrazoSolucao(this.numero, prazo, this.justificativaPrazo.trim(), versao), 'Não foi possível alterar o prazo', () => {
      this.alterandoPrazo.set(false);
      this.justificativaPrazo = '';
    });
  }

  protected retomar(): void {
    this.executar(this.api.retomar(this.numero), 'Não foi possível retomar o atendimento');
  }

  protected avaliar(nota: number): void {
    this.executar(this.api.avaliar(this.numero, nota, this.comentarioNota), 'Não foi possível gravar a nota', () => undefined);
  }

  /** Acrescenta o texto da resposta pronta ao que já está escrito. */
  protected inserirPronta(id: string): void {
    const r = this.respostasProntas().find((x) => x.id === id);
    if (r) this.texto = (this.texto || '') + r.texto;
  }

  /** Quem atende: carrega uma vez as respostas prontas e os motivos de pendência. */
  private carregarExtras(c: ChamadoDetalhe): void {
    if (c.acoes.classificar && !this.categoriasItil().length) this.api.categoriasItilAtivas().subscribe({ next: (x) => this.categoriasItil.set(x), error: () => undefined });
    if (this.extrasCarregados || !c.acoes.responder_privado) return;
    this.extrasCarregados = true;
    this.api.respostasProntas().subscribe({ next: (x) => this.respostasProntas.set(x), error: () => undefined });
    this.api.motivosPendencia().subscribe({ next: (x) => this.motivos.set(x), error: () => undefined });
  }

  protected abrirMarcadores(): void {
    this.editandoMarcadores.set(true);
    if (!this.marcadoresDisponiveis().length) {
      this.carregandoMarcadores.set(true);
      this.api.marcadoresDisponiveisDoChamado(this.numero).subscribe({
        next: (x) => { this.marcadoresDisponiveis.set(x); this.carregandoMarcadores.set(false); },
        error: () => this.carregandoMarcadores.set(false),
      });
    }
  }

  protected temMarcador(id: string): boolean {
    return this.chamado()?.marcadores.some((m) => m.id === id) ?? false;
  }

  protected toggleMarcador(id: string): void {
    const c = this.chamado();
    if (!c) return;
    const atuais = c.marcadores.map((m) => m.id);
    const novos = atuais.includes(id) ? atuais.filter((x) => x !== id) : [...atuais, id];
    this.executar(this.api.atualizarMarcadoresChamado(this.numero, novos), 'Não foi possível atualizar os marcadores');
  }

  /** Escolheu a categoria ITIL (ou "Pendente"): grava na hora; a linha do tempo ganha uma nota privada. */
  protected classificar(categoriaItilId: string | null): void {
    const c = this.chamado();
    if (!c || categoriaItilId === (c.categoria_itil_id ?? null)) return;
    this.executar(this.api.classificar(this.numero, c.versao, categoriaItilId), 'Não foi possível classificar o chamado');
  }

  protected naoResolveu(): void {
    this.executar(this.api.naoResolveu(this.numero, this.motivoNaoResolveu), 'Não foi possível reabrir o chamado', () => (this.motivoNaoResolveu = ''));
  }

  protected carregarSetores(): void {
    if (!this.setores().length) this.api.setoresAtivos().subscribe((s) => this.setores.set(s));
  }

  protected carregarResponsaveis(): void {
    if (!this.responsaveis().length) this.api.responsaveis(this.numero).subscribe((r) => this.responsaveis.set(r));
  }

  protected criarTarefa(): void {
    this.executar(this.api.criarTarefa(this.numero, this.novaTarefa, this.tarefaPessoa[0]?.id ?? null, true), 'Não foi possível criar a tarefa', () => {
      this.novaTarefa = '';
      this.tarefaPessoa = [];
    });
  }

  protected marcarTarefa(id: string, feita: boolean): void {
    this.executar(this.api.marcarTarefa(this.numero, id, feita), 'Não foi possível marcar a tarefa');
  }

  protected abrirModalRelacao(): void {
    // Pré-carrega os dados de alteração e abre modal específico de vincular relação
    this.abrirAlteracao();
    this.modalRelacaoAberto.set(true);
  }

  protected abrirPedidoAprovacao(): void {
    this.pedindoAprovacao.set(true);
    if (!this.setores().length) this.api.setoresAtivos().subscribe((s) => this.setores.set(s));
  }

  protected pedirAprovacao(): void {
    const alvo = this.alvoAprovacao.tipo === 'pessoa' ? { alvo_usuario_id: this.alvoAprovacao.id! } : { alvo_setor_id: this.alvoAprovacao.id! };
    this.executar(this.api.pedirAprovacao(this.numero, alvo, this.pedidoAprovacao), 'Não foi possível pedir a aprovação', () => {
      this.pedidoAprovacao = '';
      this.alvoAprovacao = { tipo: 'pessoa', id: null };
      this.aprovacaoPessoa = [];
      this.pedindoAprovacao.set(false);
    });
  }

  protected responderAprovacao(id: string, aprovar: boolean): void {
    this.executar(this.api.responderAprovacao(id, aprovar, this.respostaAprovacao), 'Não foi possível responder a aprovação', () => (this.respostaAprovacao = ''));
  }

  protected incluirEmCopia(): void {
    const valor = this.alvoCopia ?? '';
    const alvo = valor.startsWith('u') ? { usuario_id: Number(valor.slice(1)) } : { setor_id: Number(valor.slice(1)) };
    this.executar(this.api.incluirEmCopia(this.numero, alvo), 'Não foi possível pôr em cópia', () => {
      this.alvoCopia = null;
      this.copiaPessoa = [];
    });
  }

  protected removerEmCopia(atorId: string): void {
    this.executar(this.api.removerEmCopia(this.numero, atorId), 'Não foi possível tirar da cópia');
  }

  protected abrirTransferencia(): void {
    const c = this.chamado()!;
    this.alteracao = { versao: c.versao, responsavel_id: c.responsavel_id, setor_id: c.setor_id };
    this.responsavelEscolhido = c.responsavel_id ? [{ id: c.responsavel_id, login: '', nome_completo: c.responsavel_nome, cargo: '', ativo: true }] : [];
    this.carregarResponsaveis();
    if (!this.setores().length) this.api.setoresAtivos().subscribe((s) => this.setores.set(s));
    this.transferindoAberto.set(true);
  }

  protected salvarTransferencia(): void {
    const c = this.chamado()!;
    const dados: AlteracaoChamado = { versao: c.versao };
    if (this.alteracao.setor_id !== c.setor_id) dados.setor_id = this.alteracao.setor_id;
    if (this.alteracao.responsavel_id !== c.responsavel_id) dados.responsavel_id = this.alteracao.responsavel_id;
    this.executar(this.api.alterar(this.numero, dados), 'Não foi possível transferir o chamado', () => {
      this.transferindoAberto.set(false);
      this.responsaveis.set([]);
    });
  }

  protected abrirAlteracao(): void {
    const c = this.chamado()!;
    this.alteracao = { versao: c.versao, responsavel_id: c.responsavel_id, setor_id: c.setor_id, servico_id: c.servico_id, prioridade: c.prioridade, motivo_prioridade: '',
      substatus_id: c.substatus_id, tipo_relacao: c.tipo_relacao ?? null, _relacionado_numero: c.relacionado?.numero ?? null };
    this.responsavelEscolhido = c.responsavel_id ? [{ id: c.responsavel_id, login: '', nome_completo: c.responsavel_nome, cargo: '', ativo: true }] : [];
    if (!this.listaSubstatus().length) this.api.substatus().subscribe((x) => this.listaSubstatus.set(x));
    this.carregarResponsaveis();
    if (!this.setores().length) this.api.setoresAtivos().subscribe((s) => this.setores.set(s));
    if (!this.categorias().length) this.api.catalogo().subscribe((k) => this.categorias.set(k));
    this.alterando.set(true);
  }

  /** Manda só o que mudou (o servidor reaplica setor, SLAs e prioridade quando a categoria muda). */
  protected salvarAlteracao(): void {
    const c = this.chamado()!;
    const dados: AlteracaoChamado = { versao: c.versao };
    if (this.alteracao.servico_id !== c.servico_id) dados.servico_id = this.alteracao.servico_id;
    if (this.alteracao.setor_id !== c.setor_id) dados.setor_id = this.alteracao.setor_id;
    if (this.alteracao.responsavel_id !== c.responsavel_id) dados.responsavel_id = this.alteracao.responsavel_id;
    if ((this.alteracao.substatus_id ?? null) !== c.substatus_id) dados.substatus_id = this.alteracao.substatus_id ?? null;
    if (this.alteracao.prioridade !== c.prioridade) {
      dados.prioridade = this.alteracao.prioridade;
      dados.motivo_prioridade = this.alteracao.motivo_prioridade;
    }
    // itsm-5: tipo_relacao mudou — busca o chamado pai pelo número para obter o UUID
    const novoTipo = this.alteracao.tipo_relacao ?? null;
    const tipoMudou = novoTipo !== (c.tipo_relacao ?? null);
    const numMudou = this.alteracao._relacionado_numero !== (c.relacionado?.numero ?? null);
    if (tipoMudou || numMudou) {
      if (!novoTipo || !this.alteracao._relacionado_numero) {
        dados.tipo_relacao = null;
        dados.relacionado_id = null;
        this.executar(this.api.alterar(this.numero, dados), 'Não foi possível alterar o chamado', () => { this.alterando.set(false); this.responsaveis.set([]); });
      } else {
        this.api.detalhe(this.alteracao._relacionado_numero!).subscribe({
          next: (pai) => {
            dados.tipo_relacao = novoTipo;
            dados.relacionado_id = pai.id;
            this.executar(this.api.alterar(this.numero, dados), 'Não foi possível alterar o chamado', () => { this.alterando.set(false); this.responsaveis.set([]); });
          },
          error: () => this.dialogos.mostrarErro({ status: 404 } as any, `Chamado #${this.alteracao._relacionado_numero} não encontrado`),
        });
      }
      return;
    }
    this.executar(this.api.alterar(this.numero, dados), 'Não foi possível alterar o chamado', () => {
      this.alterando.set(false);
      this.responsaveis.set([]);
    });
  }

  private carregar(): void {
    this.api.detalhe(this.numero).subscribe({
      next: (c) => { this.chamado.set(c); this.carregarExtras(c); this.comentarioNota = c.satisfacao?.comentario ?? ''; },
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível abrir o chamado'),
    });
  }

  protected tipoItem(i: ItemLinhaTempo): string {
    if (i.tipo === 'solucao') return 'validada';
    return i.automatico ? 'editada' : 'comentario';
  }

  protected icone(i: ItemLinhaTempo): string {
    return ICONES[i.privado ? 'privado' : this.tipoItem(i)];
  }

  protected tituloItem(i: ItemLinhaTempo): string {
    if (i.tipo === 'solucao') return 'Solução';
    if (i.automatico) return 'Registro automático';
    return i.privado ? 'Mensagem privada da equipe' : 'Resposta';
  }

  protected textoPuro(html: string): string {
    return html.replace(/<[^>]*>/g, '');
  }

  protected nivel(p: PrazoSla): string {
    return nivelPrazo(p);
  }

  protected prazo(p: PrazoSla): string {
    return textoPrazo(p);
  }

  protected temTexto(): boolean {
    return this.texto.replace(/<[^>]*>/g, '').trim().length > 0 || /<img\b/i.test(this.texto);
  }

  protected escolherArquivos(evento: Event): void {
    const campo = evento.target as HTMLInputElement;
    this.arquivos.update((lista) => [...lista, ...Array.from(campo.files ?? [])].slice(0, 10));
    campo.value = '';
  }

  protected remover(indice: number): void {
    this.arquivos.update((lista) => lista.filter((_, i) => i !== indice));
  }

  protected colarImagem(arquivo: File): void {
    this.arquivos.update((lista) => (lista.length < 10 ? [...lista, arquivo] : lista));
  }

  protected async excluirChamado(): Promise<void> {
    const c = this.chamado();
    if (!c) return;
    const confirmado = await this.dialogos.confirmar({
      titulo: 'Excluir chamado',
      mensagem: `O chamado #${c.numero} "${c.titulo}" e toda a sua linha do tempo serão apagados permanentemente. Essa ação não pode ser desfeita.`,
      rotuloConfirmar: 'Excluir',
      perigo: true,
      segundos: 5,
    });
    if (!confirmado) return;
    this.enviando.set(true);
    this.api.excluirChamado(this.numero).subscribe({
      next: () => void this.roteador.navigate(['/chamados']),
      error: (e) => { this.enviando.set(false); this.dialogos.mostrarErro(e, 'Não foi possível excluir o chamado'); },
    });
  }

  protected baixar(a: AnexoChamado): void {
    this.api.baixarAnexo(this.numero, a.id, a.nome).subscribe({ error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível baixar o arquivo') });
  }

  protected assumir(): void {
    const c = this.chamado();
    if (!c) return;
    this.enviando.set(true);
    this.api.assumir(this.numero, c.versao).subscribe({
      next: (novo) => {
        this.enviando.set(false);
        this.chamado.set(novo);
      },
      error: (e) => {
        this.enviando.set(false);
        this.dialogos.mostrarErro(e, 'Não foi possível assumir o chamado');
        // 409: outra pessoa mexeu antes; a tela mostra como o chamado está agora
        this.carregar();
      },
    });
  }

  protected enviar(): void {
    this.enviando.set(true);
    this.recemAberto.set(false);
    const pedido = this.modo() === 'resolver'
      ? this.api.solucionar(this.numero, this.texto, this.arquivos(), this.fcr)
      : this.api.responder(this.numero, this.texto, this.privado, this.arquivos());
    const textoResolucao = this.texto;
    const modoAtual = this.modo();
    pedido.subscribe({
      next: (c) => {
        this.enviando.set(false);
        this.chamado.set(c);
        this.texto = '';
        this.privado = false;
        this.fcr = true;
        this.arquivos.set([]);
        this.modo.set('responder');
        // Após resolver: propõe publicar como artigo na Wiki
        if (modoAtual === 'resolver') {
          this.publicarArtigo = {
            livro_id: null,
            titulo: c.titulo, corpo: textoResolucao,
            tags: [], visibilidade: 'setor',
            status: 'publicado',
            proprietario_id: null,
            revisar_ate: null,
            chamado_origem_numero: c.numero,
            autores_ids: [],
          };
          // Carrega livros disponíveis para o seletor
          this.wikiApi.listarLivros().subscribe(l => this.livrosWiki.set(l));
          this.promptPublicar.set({ titulo: c.titulo, servico_id: c.servico_id ?? '' });
        }
      },
      error: (e) => {
        this.enviando.set(false);
        this.dialogos.mostrarErro(e, 'Não foi possível enviar');
      },
    });
  }

  protected confirmarPublicacao(): void {
    this.wikiApi.criarArtigo(this.publicarArtigo).subscribe({
      next: () => this.promptPublicar.set(null),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível publicar o artigo'),
    });
  }

  // --- Bem patrimonial ---

  protected abrirVincularBem(): void {
    this.vincularBemAberto.set(true);
    if (!this.localizacoes().length) {
      this.patrimonioApi.localizacoes().subscribe((l) => this.localizacoes.set(l));
    }
  }

  protected fecharVincularBem(): void {
    clearInterval(this.countdownTimer);
    this.vincularBemAberto.set(false);
    this.bemSelecionado.set(null);
    this.confirmandoLocal.set(false);
    this.countdown.set(0);
    this.localizacaoIdBem = '';
    this.motivoBem = '';
    this.bemTexto = '';
    this.perifericos.set([]);
    this.perifericosConfirmados.set(new Set());
  }

  protected selecionarBem(bem: Bem): void {
    this.bemSelecionado.set(bem);
    this.localizacaoIdBem = bem.localizacao_id;
    this.bemTexto = bem.rotulo;
    // Carrega localizações se ainda não foram (fluxo do editor footer não passa por abrirVincularBem)
    if (!this.localizacoes().length) {
      this.patrimonioApi.localizacoes().subscribe((l) => this.localizacoes.set(l));
    }
    this.perifericos.set([]);
    this.perifericosConfirmados.set(new Set());
    if (bem.qtd_perifericos > 0) {
      this.patrimonioApi.perifericos(bem.id).subscribe((p) => {
        this.perifericos.set(p);
        // Pré-selecionar periféricos que já estão no mesmo local que o bem principal
        this.perifericosConfirmados.set(new Set(p.filter((x) => x.localizacao_id === bem.localizacao_id).map((x) => x.id)));
      });
    }
  }

  protected iniciarVincularBem(): void {
    const bem = this.bemSelecionado();
    if (!bem || !this.localizacaoIdBem) return;
    if (this.localizacaoIdBem !== bem.localizacao_id) {
      // Localização diverge: exige confirmação com countdown de 5 segundos
      this.confirmandoLocal.set(true);
      this.countdown.set(5);
      this.countdownTimer = setInterval(() => {
        const v = this.countdown() - 1;
        this.countdown.set(v);
        if (v <= 0) clearInterval(this.countdownTimer);
      }, 1000);
    } else {
      this.chamarVincularBem();
    }
  }

  protected confirmarVinculoBem(): void {
    if (!this.motivoBem.trim()) return;
    this.chamarVincularBem();
  }

  private chamarVincularBem(): void {
    const bem = this.bemSelecionado();
    if (!bem) return;
    this.enviando.set(true);
    const confirmados = [...this.perifericosConfirmados()];
    this.api.vincularBem(this.numero, bem.id, this.localizacaoIdBem, this.motivoBem, confirmados)
      .subscribe({
        next: (c) => { this.chamado.set(c); this.fecharVincularBem(); this.enviando.set(false); },
        error: (e) => { this.enviando.set(false); this.dialogos.mostrarErro(e, 'Não foi possível vincular o bem'); },
      });
  }

  protected desvincularBem(): void {
    this.api.desvincularBem(this.numero).subscribe({ next: (c) => this.chamado.set(c), error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível desvincular') });
  }

  protected togglePeriferico(id: string): void {
    const atual = new Set(this.perifericosConfirmados());
    if (atual.has(id)) atual.delete(id); else atual.add(id);
    this.perifericosConfirmados.set(atual);
  }

  protected rotuloLocalizacao(): string {
    return this.localizacoes().find((l) => l.id === this.localizacaoIdBem)?.rotulo ?? this.localizacaoIdBem;
  }
}
