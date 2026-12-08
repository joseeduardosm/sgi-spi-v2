// Criado por José Eduardo Santana Martins
// Este arquivo serve para a tela de detalhe de uma release: esteira visual, log em tempo real,
// envio para a homologação com os aprovadores, acompanhamento da aprovação e deploy em produção.
// As operações rodam no servidor em segundo plano: ao reabrir a página, o log é retomado.

import { DatePipe } from '@angular/common';
import { Component, computed, DestroyRef, inject, OnDestroy, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { forkJoin } from 'rxjs';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute } from '@angular/router';

import { OpcaoUsuario } from '../../core/modelos/usuario.model';
import { EsqueletoComponent } from '../../shared/componentes/esqueleto/esqueleto.component';
import { SeletorUsuariosComponent } from '../../shared/componentes/seletor-usuarios/seletor-usuarios.component';
import { EditorRicoComponent } from '../contratacoes/editor-rico.component';
import { UsuariosApiService } from '../usuarios/usuarios-api.service';
import { TrilhaComponent } from '../../shared/componentes/trilha/trilha.component';
import { DialogosService } from '../../shared/servicos/dialogos.service';
import {
  AprovadorRelease, COR_ESTADO, EstadoRelease, EventoHistoricoRelease, OperacaoEmAndamento, OperacaoRelease, Release, ROTULOS_APROVADOR, ROTULOS_ESTADO,
  ROTULOS_TESTES,
} from './releases.models';
import { ReleasesApiService } from './releases-api.service';

type Operacao = OperacaoRelease | null;

// Estados em que a homologação pode ser (re)provisionada e em que o deploy em produção pode ser (re)tentado
const ESTADOS_HOLOG: EstadoRelease[] = ['desenvolvimento', 'em_holog', 'reprovada', 'falha_holog'];
const ESTADOS_DEPLOY: EstadoRelease[] = ['aprovada', 'falha_producao'];
// Subida direta (exceção): qualquer etapa antes da produção
const ESTADOS_DIRETA: EstadoRelease[] = ['desenvolvimento', 'em_holog', 'reprovada', 'falha_holog', 'aprovada', 'falha_producao'];
const MINIMO_JUSTIFICATIVA_DIRETA = 10;

@Component({
  selector: 'app-detalhe-release',
  imports: [DatePipe, FormsModule, EsqueletoComponent, TrilhaComponent, SeletorUsuariosComponent, EditorRicoComponent],
  template: `
    <div class="cabecalho-pagina">
      <div>
        <app-trilha [itens]="[{ rotulo: 'Administração' }, { rotulo: 'Releases', rota: '/admin/releases' }, { rotulo: release()?.nome ?? 'Carregando…' }]" />
        <h1>{{ release()?.nome ?? 'Carregando…' }}</h1>
        @if (release()?.descricao) {
          <small>{{ release()!.descricao }}</small>
        }
      </div>
    </div>

    @if (carregando()) {
      <app-esqueleto [linhas]="8" />
    } @else if (erro()) {
      <p class="aviso-bloco erro" role="alert">{{ erro() }}</p>
    } @else if (release(); as r) {

      <!-- Esteira visual -->
      <section class="painel-gestao painel-release" aria-label="Esteira de estados">
        <div class="barra-ferramentas">
          <div><h2>Esteira</h2></div>
          <span class="chip-estado" [attr.data-estado]="corEstado(r.estado)">{{ rotuloEstado(r.estado) }}</span>
        </div>

        <div class="corpo-release">
        <div class="esteira-cicd">
          @for (etapa of ETAPAS; track etapa.estado) {
            <div
              class="esteira-etapa"
              [class.etapa-atual]="posicao(r.estado) === etapa.estado && !falhou(r.estado)"
              [class.etapa-falha]="posicao(r.estado) === etapa.estado && falhou(r.estado)"
              [class.etapa-concluida]="etapaPassou(r.estado, etapa.estado)"
            >
              <div class="etapa-bolinha">
                @if (etapaPassou(r.estado, etapa.estado)) { ✓ }
                @else if (posicao(r.estado) === etapa.estado) { {{ falhou(r.estado) ? '✕' : '●' }} }
                @else { ○ }
              </div>
              <span class="etapa-rotulo">{{ etapa.rotulo }}</span>
            </div>
          }
        </div>

        <dl class="grade-info">
          <dt>Branch</dt>
          <dd><code class="codigo-inline">{{ r.ramo }}</code></dd>
          <dt>Criada por</dt>
          <dd>{{ r.criador?.nome ?? '—' }} em {{ r.criado_em | date:'dd/MM/yyyy HH:mm' }}</dd>
          @if (r.aprovador) {
            <dt>{{ r.estado === 'reprovada' ? 'Reprovada' : 'Aprovada' }} por</dt>
            <dd>{{ r.aprovador.nome }} em {{ r.aprovado_em | date:'dd/MM/yyyy HH:mm' }}</dd>
          }
          @if (r.comentario) {
            <dt>Comentário</dt>
            <dd>{{ r.comentario }}</dd>
          }
        </dl>
        </div>
      </section>

      <!-- Commit & Push -->
      @if (['desenvolvimento', 'reprovada', 'falha_holog'].includes(r.estado)) {
        <section class="painel-gestao painel-release" aria-label="Commit e push">
          <div class="barra-ferramentas">
            <div><h2>Commit &amp; Push</h2><p>Salva as mudanças do srvdev no branch <code class="codigo-inline">{{ r.ramo }}</code> do GitHub.</p></div>
          </div>
          <div class="corpo-release commit-push-form">
            <textarea
              class="campo-texto"
              rows="3"
              placeholder="Mensagem do commit (obrigatório)"
              [(ngModel)]="mensagemCommit"
              [disabled]="bloqueado()"
            ></textarea>
            <button
              type="button"
              class="acao-primaria"
              [class.carregando]="operacaoAtiva() === 'commit'"
              [disabled]="bloqueado() || !mensagemCommit.trim()"
              (click)="fazerCommitPush()"
            >
              Commit &amp; Push
            </button>
          </div>
        </section>
      }

      @if (outraOperacao(); as o) {
        <p class="aviso-bloco informativo aviso-release" role="status">
          Outra release está sendo {{ o.operacao === 'prod' ? 'publicada em produção' : 'provisionada na homologação' }} agora.
          Só uma atualização roda por vez: aguarde ela terminar.
        </p>
      }

      <!-- Ações -->
      <section class="painel-gestao painel-release" aria-label="Ações disponíveis">
        <div class="barra-ferramentas">
          <div><h2>Ações</h2></div>
        </div>

        <div class="corpo-release grupo-acoes-releases">

          <!-- Provisionar Holog -->
          <div class="acao-release-bloco">
            <div>
              <strong>Homologação</strong>
              <p>Atualiza o servidor de homologação (10.23.0.253) com o código deste branch e uma cópia do banco de produção. O sistema fica em manutenção enquanto isso.
                Se a atualização der certo, cada aprovador recebe um e-mail com o link da homologação e o que validar.</p>
              @if (r.estado === 'falha_holog') {
                <p class="aviso-inline">A última tentativa falhou. Veja o log abaixo e tente de novo.</p>
              } @else if (!podeHolog(r.estado)) {
                <p class="aviso-inline">Esta release já passou da etapa de homologação.</p>
              }
              @if (r.testes_situacao) {
                <p class="testes-release" [class.testes-ok]="r.testes_situacao === 'aprovados'"
                   [class.testes-falha]="r.testes_situacao !== 'aprovados'" role="status">
                  <strong>Testes automáticos: {{ rotuloTestes(r) }}</strong>
                  @if (r.testes_resumo) { <span>{{ r.testes_resumo }}</span> }
                  @if (r.testes_commit) { <span>Commit testado: <code class="codigo-inline">{{ r.testes_commit.slice(0, 7) }}</code></span> }
                  @if (r.testes_situacao !== 'aprovados') {
                    <span>A homologação continua disponível para validação, mas o deploy em produção fica bloqueado até os testes passarem.</span>
                  }
                </p>
              } @else if (r.estado === 'em_holog' && operacaoAtiva() === 'holog') {
                <p class="dica-formulario">Os testes automáticos rodam depois que a homologação sobe; o resultado aparece aqui.</p>
              }
            </div>
            <button
              type="button"
              class="acao-primaria"
              [class.carregando]="operacaoAtiva() === 'holog'"
              [disabled]="bloqueado() || !podeHolog(r.estado)"
              (click)="abrirEnvio(r)"
            >
              {{ r.estado === 'falha_holog' ? 'Tentar novamente' : 'Enviar para homologação' }}
            </button>
          </div>

          @if (envioAberto()) {
            <form class="formulario-envio-holog" (ngSubmit)="provisionarHolog()">
              <div>
                <label for="aprovadores-release">Aprovadores *</label>
                <app-seletor-usuarios idCampo="aprovadores-release" [(selecionados)]="aprovadores" [fonte]="buscarUsuarios"
                                      textoAjuda="Quem valida a release (todos precisam aprovar)" />
              </div>
              <div>
                <label>O que os aprovadores devem testar *</label>
                <app-editor-rico [(html)]="instrucoes" rotulo="O que testar" [colarFormatado]="true" />
              </div>
              <div>
                <label for="prazo-release">Prazo para testar (data e hora) *</label>
                <input id="prazo-release" name="prazo" type="datetime-local" class="campo-texto" [(ngModel)]="prazo" />
                <p class="dica-formulario">Um dia antes e no prazo, quem ainda não respondeu recebe um lembrete por e-mail.</p>
              </div>
              @if (pendenciasEnvio().length) {
                <p class="aviso-inline">{{ pendenciasEnvio().join(' · ') }}</p>
              }
              <div class="grupo-botoes-decisao">
                <button type="button" class="acao-secundaria" (click)="envioAberto.set(false)">Cancelar</button>
                <button type="submit" class="acao-primaria" [disabled]="bloqueado() || pendenciasEnvio().length > 0">Enviar para homologação</button>
              </div>
            </form>
          }

          <!-- Deploy Produção -->
          @if (podeDeploy(r.estado)) {
            <div class="acao-release-bloco" [class.destaque-verde]="r.estado === 'aprovada'">
              <div>
                <strong>Deploy em produção</strong>
                <p>Atualiza o servidor de produção (10.23.0.254) com o branch <code class="codigo-inline">{{ r.ramo }}</code>. Antes, faz backup do código e do banco; se a API não subir, tudo é desfeito automaticamente. O sistema fica em manutenção enquanto isso.</p>
                @if (r.estado === 'falha_producao') {
                  <p class="aviso-inline">O último deploy falhou. Veja o log abaixo antes de tentar de novo.</p>
                }
                @if (r.testes_situacao === 'aprovados' && r.testes_commit) {
                  <p class="dica-formulario">Instala o commit <code class="codigo-inline">{{ r.testes_commit.slice(0, 7) }}</code>, o mesmo aprovado nos testes da homologação.</p>
                } @else {
                  <p class="aviso-inline">Bloqueado: os testes automáticos da homologação precisam estar aprovados.</p>
                }
              </div>
              <button
                type="button"
                class="acao-primaria"
                [class.carregando]="operacaoAtiva() === 'prod'"
                [disabled]="bloqueado() || r.testes_situacao !== 'aprovados'"
                (click)="deployProducao()"
              >
                {{ r.estado === 'falha_producao' ? 'Tentar deploy novamente' : 'Deploy em produção' }}
              </button>
            </div>
          }

          <!-- Subida direta para a produção (exceção do root) -->
          @if (podeDireta(r.estado)) {
            <div class="acao-release-bloco destaque-perigo">
              <div>
                <strong>Subir direto para produção (exceção)</strong>
                <p>Instala na produção (10.23.0.254) o commit mais recente do branch <code class="codigo-inline">{{ r.ramo }}</code> <strong>sem homologação, sem aprovação e sem testes</strong>. Faz backup do código e do banco, e desfaz tudo se a API não subir. A rodada de aprovação aberta é encerrada sem avisar os aprovadores.</p>
              </div>
              @if (!formDireta()) {
                <button type="button" class="acao-perigo" [disabled]="bloqueado()" (click)="abrirDireta()">Subir direto…</button>
              }
            </div>
            @if (formDireta()) {
              <div class="formulario-envio-holog formulario-producao-direta">
                <label for="justificativa-direta">Por que subir sem homologação e aprovação? * <small>(mínimo {{ minimoJustificativa }} caracteres)</small></label>
                <textarea id="justificativa-direta" class="campo-texto" rows="3" maxlength="2000" [(ngModel)]="justificativaDireta"></textarea>
                <label for="nome-direta">Para confirmar, digite o nome da release: <code class="codigo-inline">{{ r.nome }}</code></label>
                <input id="nome-direta" class="campo-texto" autocomplete="off" [(ngModel)]="nomeDireta" />
                <div class="grupo-botoes-decisao">
                  <button type="button" class="acao-secundaria" (click)="formDireta.set(false)">Cancelar</button>
                  <button type="button" class="acao-perigo" [class.carregando]="operacaoAtiva() === 'prod_direta'"
                          [disabled]="!podeConfirmarDireta(r)" (click)="subirDireto()">Subir para produção</button>
                </div>
              </div>
            }
          }

        </div>
      </section>

      <!-- Aprovação -->
      @if (r.rodada > 0) {
        <section class="painel-gestao painel-release" aria-label="Aprovação">
          <div class="barra-ferramentas">
            <div>
              <h2>Aprovação · rodada {{ r.rodada }}</h2>
              <p>Prazo para testar: {{ r.prazo_teste | date:'dd/MM/yyyy HH:mm' }}
                @if (prazoVencido(r)) { <span class="texto-erro">(vencido)</span> }
                · a release só fica aprovada quando todos aprovam; uma reprovação devolve ao desenvolvimento.</p>
            </div>
          </div>
          <div class="corpo-release">
            @if (r.estado === 'em_holog' && !convitesEnviados(r)) {
              <p class="dica-formulario">Os aprovadores recebem o convite quando a atualização da homologação terminar com sucesso.</p>
            }
            <table class="tabela-gestao">
              <thead><tr><th>Aprovador</th><th>Situação</th><th>Quando</th><th>Justificativa</th><th></th></tr></thead>
              <tbody>
                @for (a of r.aprovadores_atuais; track a.id) {
                  <tr>
                    <td>{{ a.usuario.nome }}</td>
                    <td>{{ rotuloAprovador(a) }}@if (a.respondido_por) { <small> (pelo root)</small> }
                      @if (a.situacao === 'pendente' && r.rodada_liberada && !a.email_enviado_em) { <br /><small class="texto-erro">Convite não saiu: use "Cobrar" para reenviar</small> }</td>
                    <td>{{ a.respondido_em | date:'dd/MM/yyyy HH:mm' }}</td>
                    <td>{{ a.justificativa ?? '' }}</td>
                    <td>
                      @if (a.situacao === 'pendente' && r.estado === 'em_holog') {
                        <div class="grupo-botoes-decisao">
                          <button type="button" class="acao-secundaria acao-pequena" [disabled]="bloqueado() || !convitesEnviados(r)" (click)="cobrar(a)">Cobrar</button>
                          <button type="button" class="acao-secundaria acao-pequena" [disabled]="bloqueado()" (click)="abrirAcao(a, 'trocar')">Trocar</button>
                          @if (prazoVencido(r)) {
                            <button type="button" class="acao-secundaria acao-pequena" [disabled]="bloqueado()" (click)="abrirAcao(a, 'aprovar')">Aprovar no lugar</button>
                          }
                        </div>
                      }
                    </td>
                  </tr>
                }
              </tbody>
            </table>
            @if (acaoAprovador(); as acao) {
              <div class="formulario-envio-holog">
                @if (acao.tipo === 'trocar') {
                  <label for="novo-aprovador">Trocar {{ acao.aprovador.usuario.nome }} por</label>
                  <app-seletor-usuarios idCampo="novo-aprovador" [multiplo]="false" [(selecionados)]="substituto" [fonte]="buscarUsuarios" />
                } @else {
                  <label for="justificativa-em-nome">Por que aprovar no lugar de {{ acao.aprovador.usuario.nome }}? *</label>
                  <textarea id="justificativa-em-nome" class="campo-texto" rows="3" maxlength="2000" [(ngModel)]="justificativaEmNome"></textarea>
                }
                <div class="grupo-botoes-decisao">
                  <button type="button" class="acao-secundaria" (click)="acaoAprovador.set(null)">Cancelar</button>
                  <button type="button" class="acao-primaria" [disabled]="acao.tipo === 'trocar' ? !substituto().length : justificativaEmNome.trim().length < 5"
                          (click)="confirmarAcao()">{{ acao.tipo === 'trocar' ? 'Trocar aprovador' : 'Aprovar no lugar' }}</button>
                </div>
              </div>
            }
            @if (r.instrucoes_teste) {
              <details>
                <summary>O que testar</summary>
                <div class="conteudo-rico" [innerHTML]="r.instrucoes_teste"></div>
              </details>
            }
            @if (historico().length) {
              <details>
                <summary>Histórico da aprovação ({{ historico().length }})</summary>
                <ol class="historico-release">
                  @for (h of historico(); track $index) {
                    <li>
                      <strong>{{ h.em | date:'dd/MM/yyyy HH:mm' }}</strong> · rodada {{ h.rodada }} · {{ rotuloEvento(h) }}
                      @if (h.evento !== 'enviada' && h.texto) { — {{ h.texto }} }
                    </li>
                  }
                </ol>
              </details>
            }
          </div>
        </section>
      } @else if (historico().length) {
        <!-- Sem rodada de aprovação (ex.: subida direta a partir do desenvolvimento): só o histórico -->
        <section class="painel-gestao painel-release" aria-label="Histórico">
          <details open>
            <summary>Histórico ({{ historico().length }})</summary>
            <ol class="historico-release">
              @for (h of historico(); track $index) {
                <li><strong>{{ h.em | date:'dd/MM/yyyy HH:mm' }}</strong> · {{ rotuloEvento(h) }} @if (h.texto) { — {{ h.texto }} }</li>
              }
            </ol>
          </details>
        </section>
      }

      <!-- Log em tempo real -->
      @if (linhasLog().length || operacaoAtiva()) {
        <section class="painel-gestao painel-terminal" aria-label="Log de execução">
          <div class="barra-ferramentas">
            <div>
              <h2>Log de execução</h2>
              @if (operacaoAtiva()) {
                <p>{{ rotuloOperacao(operacaoAtiva()!) }} em andamento…</p>
              }
            </div>
            @if (!operacaoAtiva() && linhasLog().length) {
              <button type="button" class="acao-secundaria acao-pequena" (click)="limparLog()">Limpar log</button>
            }
          </div>
          <div class="corpo-release">
            <pre class="terminal-log" #logEl>{{ linhasLog().join('\n') }}</pre>
          </div>
        </section>
      }

    }
  `,
})
export class DetalheReleaseComponent implements OnInit, OnDestroy {
  private readonly api = inject(ReleasesApiService);
  private readonly route = inject(ActivatedRoute);
  private readonly dialogos = inject(DialogosService);
  private readonly destroyRef = inject(DestroyRef);

  protected readonly release = signal<Release | null>(null);
  protected readonly carregando = signal(true);
  protected readonly erro = signal<string | null>(null);
  protected readonly operacaoAtiva = signal<Operacao>(null);
  /** Provisionamento/deploy de OUTRA release em andamento (bloqueia os botões desta) */
  protected readonly outraOperacao = signal<OperacaoEmAndamento | null>(null);
  protected readonly linhasLog = signal<string[]>([]);
  protected readonly bloqueado = computed(() => !!this.operacaoAtiva() || !!this.outraOperacao());
  protected mensagemCommit = '';
  protected readonly formDireta = signal(false);
  protected readonly minimoJustificativa = MINIMO_JUSTIFICATIVA_DIRETA;
  protected justificativaDireta = '';
  protected nomeDireta = '';

  // Envio para a homologação: aprovadores, o que testar e prazo (data e hora local)
  private readonly usuariosApi = inject(UsuariosApiService);
  protected readonly buscarUsuarios = this.usuariosApi.opcoes;
  protected readonly envioAberto = signal(false);
  protected readonly aprovadores = signal<OpcaoUsuario[]>([]);
  protected readonly instrucoes = signal('');
  protected prazo = '';
  // Ações sobre um aprovador pendente (trocar / aprovar no lugar) e histórico
  protected readonly acaoAprovador = signal<{ tipo: 'trocar' | 'aprovar'; aprovador: AprovadorRelease } | null>(null);
  protected readonly substituto = signal<OpcaoUsuario[]>([]);
  protected justificativaEmNome = '';
  protected readonly historico = signal<EventoHistoricoRelease[]>([]);

  private cancelarStream: (() => void) | null = null;
  private releaseId = '';

  protected readonly ETAPAS = [
    { estado: 'desenvolvimento', rotulo: 'Desenvolvimento' },
    { estado: 'em_holog',        rotulo: 'Homologação' },
    { estado: 'aprovada',        rotulo: 'Aprovada' },
    { estado: 'em_producao',     rotulo: 'Em produção' },
    { estado: 'concluida',       rotulo: 'Concluída' },
  ];

  ngOnInit(): void {
    this.releaseId = this.route.snapshot.paramMap.get('id') ?? '';
    this.carregarRelease(true);
  }

  ngOnDestroy(): void {
    this.cancelarStream?.();
  }

  /** Carrega a release; na abertura, retoma a operação em andamento ou mostra o log da última falha. */
  private carregarRelease(abertura = false): void {
    this.api.obter(this.releaseId)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (r) => {
          this.release.set(r);
          this.carregando.set(false);
          if (abertura) this.retomar(r);
          // Também sem rodada: a subida direta a partir do desenvolvimento fica no histórico
          this.api.historico(this.releaseId).pipe(takeUntilDestroyed(this.destroyRef)).subscribe((h) => this.historico.set(h));
        },
        error: () => {
          this.erro.set('Release não encontrada.');
          this.carregando.set(false);
        },
      });
  }

  private retomar(r: Release): void {
    this.api.operacaoEmAndamento()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe((andamento) => {
        if (andamento?.release_id === this.releaseId) {
          this.acompanhar(andamento.operacao);
          return;
        }
        this.outraOperacao.set(andamento);
        if (r.estado === 'falha_producao') {
          // A falha pode ter sido do deploy normal ou da subida direta: mostra o log mais recente dos dois
          forkJoin([this.api.obterLog(this.releaseId, 'prod'), this.api.obterLog(this.releaseId, 'prod_direta')])
            .pipe(takeUntilDestroyed(this.destroyRef))
            .subscribe(([normal, direta]) => this.linhasLog.set(logMaisRecente(normal.linhas, direta.linhas)));
          return;
        }
        const opFalha: OperacaoRelease | null = r.estado === 'falha_holog' ? 'holog' : null;
        if (opFalha) {
          this.api.obterLog(this.releaseId, opFalha)
            .pipe(takeUntilDestroyed(this.destroyRef))
            .subscribe((log) => this.linhasLog.set(log.linhas));
        }
      });
  }

  /** Liga o painel de log a um stream (novo ou retomado). */
  private ligarStream(op: OperacaoRelease, abrir: (aoLinha: (l: string) => void, aoFim: () => void, aoErro: (m: string) => void) => () => void): void {
    this.operacaoAtiva.set(op);
    this.linhasLog.set([]);
    this.cancelarStream = abrir(
      (linha) => this.linhasLog.update(l => [...l, linha]),
      () => {
        this.operacaoAtiva.set(null);
        this.cancelarStream = null;
        if (op === 'commit') this.mensagemCommit = '';
        this.carregarRelease();
      },
      (msg) => {
        this.linhasLog.update(l => [...l, `ERRO: ${msg}`]);
        this.operacaoAtiva.set(null);
        this.cancelarStream = null;
        this.carregarRelease();
      },
    );
  }

  private acompanhar(op: OperacaoRelease): void {
    this.ligarStream(op, (aoLinha, aoFim, aoErro) => this.api.acompanhar(this.releaseId, op, aoLinha, aoFim, aoErro));
  }

  /** Abre o formulário de envio, já com os aprovadores e o roteiro da rodada anterior (se houver). */
  protected abrirEnvio(r: Release): void {
    if (!this.envioAberto()) {
      this.aprovadores.set(r.aprovadores_atuais.map((a) => ({ id: a.usuario.id, login: '', nome_completo: a.usuario.nome, cargo: '', ativo: true })));
      this.instrucoes.set(r.instrucoes_teste ?? '');
      this.prazo = '';
    }
    this.envioAberto.set(true);
  }

  /** O que falta para enviar (aprovadores, o que testar, prazo futuro). */
  protected pendenciasEnvio(): string[] {
    const falta: string[] = [];
    if (!this.aprovadores().length) falta.push('Escolha ao menos um aprovador');
    if (!this.instrucoes().replace(/<[^>]*>/g, '').replace(/&nbsp;/g, ' ').trim()) falta.push('Descreva o que testar');
    const prazo = this.prazo ? new Date(this.prazo) : null;
    if (!prazo || Number.isNaN(prazo.getTime())) falta.push('Informe o prazo (data e hora)');
    else if (prazo.getTime() <= Date.now()) falta.push('O prazo precisa ser no futuro');
    return falta;
  }

  protected provisionarHolog(): void {
    if (this.pendenciasEnvio().length) return;
    const nomes = this.aprovadores().map((u) => u.nome_completo).join(', ');
    void this.dialogos.confirmar({
      titulo: 'Enviar para homologação?',
      mensagem: `O servidor de homologação (10.23.0.253) vai entrar em manutenção, receber o código do branch "${this.release()?.ramo}" e ter o banco substituído por uma cópia da produção. Dados de teste feitos lá serão perdidos.\n\nSe a atualização der certo, ${nomes} ${this.aprovadores().length > 1 ? 'recebem' : 'recebe'} o e-mail para testar e aprovar. Continua?`,
      rotuloConfirmar: 'Enviar',
    }).then((ok) => {
      if (!ok) return;
      const corpo = { aprovadores_ids: this.aprovadores().map((u) => u.id), instrucoes: this.instrucoes(), prazo: new Date(this.prazo).toISOString() };
      this.envioAberto.set(false);
      this.ligarStream('holog', (aoLinha, aoFim, aoErro) =>
        this.api.iniciarStream('provisionar-holog', this.releaseId, aoLinha, aoFim, aoErro, corpo));
    });
  }

  protected cobrar(a: AprovadorRelease): void {
    this.api.cobrar(this.releaseId, a.id).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (r) => {
        this.release.set(r);
        this.carregarRelease();
      },
      error: (e) => this.dialogos.mostrarErro(e),
    });
  }

  protected abrirAcao(a: AprovadorRelease, tipo: 'trocar' | 'aprovar'): void {
    this.substituto.set([]);
    this.justificativaEmNome = '';
    this.acaoAprovador.set({ tipo, aprovador: a });
  }

  protected confirmarAcao(): void {
    const acao = this.acaoAprovador();
    if (!acao) return;
    const pedido = acao.tipo === 'trocar'
      ? this.api.trocarAprovador(this.releaseId, acao.aprovador.id, this.substituto()[0].id)
      : this.api.aprovarEmNome(this.releaseId, acao.aprovador.id, this.justificativaEmNome.trim());
    pedido.pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: () => {
        this.acaoAprovador.set(null);
        this.carregarRelease();
      },
      error: (e) => this.dialogos.mostrarErro(e),
    });
  }

  protected prazoVencido(r: Release): boolean {
    return !!r.prazo_teste && new Date(r.prazo_teste).getTime() <= Date.now();
  }

  /** Holog desta rodada no ar: dá para cobrar (reenviar o convite) e os aprovadores podem responder. */
  protected convitesEnviados(r: Release): boolean {
    return !!r.rodada_liberada;
  }

  protected rotuloAprovador(a: AprovadorRelease): string {
    return ROTULOS_APROVADOR[a.situacao] ?? a.situacao;
  }

  /** Texto de cada evento do histórico. */
  protected rotuloEvento(h: EventoHistoricoRelease): string {
    const d = h.dados as Record<string, string | string[] | boolean | undefined>;
    const lista = (v: unknown) => (Array.isArray(v) ? v.join(', ') : '');
    switch (h.evento) {
      case 'enviada': return `${h.autor_nome} enviou para a homologação · aprovadores: ${lista(d['aprovadores'])}`;
      case 'convites_enviados': return `Homologação no ar · convites enviados: ${lista(d['enviados']) || 'nenhum'}${lista(d['falharam']) ? ` · não saíram: ${lista(d['falharam'])}` : ''}${lista(d['erros']) ? ` (${lista(d['erros'])})` : ''}`;
      case 'holog_falhou': return 'A atualização da homologação falhou; ninguém foi avisado';
      case 'aprovado': return `${h.autor_nome} aprovou`;
      case 'reprovado': return `${h.autor_nome} reprovou`;
      case 'aprovado_em_nome': return `${h.autor_nome} aprovou no lugar de ${d['aprovador']}`;
      case 'release_aprovada': return 'Release aprovada por todos';
      case 'cobranca': return `${h.autor_nome} cobrou ${d['aprovador']}${d['enviado'] ? '' : ` (o e-mail não saiu${d['erro'] ? `: ${d['erro']}` : ''})`}`;
      case 'lembrete': return `Lembrete ${d['tipo'] === 'venceu' ? 'do prazo vencido' : 'da véspera'} para ${d['aprovador']}${d['enviado'] ? '' : ` (o e-mail não saiu${d['erro'] ? `: ${d['erro']}` : ''})`}`;
      case 'aprovador_trocado': return `${h.autor_nome} trocou ${d['saiu']} por ${d['entrou']}${d['convite_enviado'] === false ? ` (o convite não saiu${d['erro'] ? `: ${d['erro']}` : ''})` : ''}`;
      case 'producao_direta': return `${h.autor_nome} subiu direto para produção o commit ${String(d['commit'] ?? '').slice(0, 7)}, sem homologação, aprovação nem testes${d['aprovadores_encerrados'] ? ` (rodada encerrada: ${d['aprovadores_encerrados']} aprovador(es) sem resposta)` : ''}`;
      default: return h.evento;
    }
  }

  protected deployProducao(): void {
    void this.dialogos.confirmar({
      titulo: 'Deploy em produção?',
      mensagem: `O servidor de produção (10.23.0.254) vai entrar em manutenção e receber o código do branch "${this.release()?.ramo}". Antes é feito backup do código e do banco; se a API não subir, tudo é desfeito automaticamente. Continua?`,
      rotuloConfirmar: 'Deploy',
      perigo: true,
    }).then((ok) => {
      if (!ok) return;
      this.ligarStream('prod', (aoLinha, aoFim, aoErro) =>
        this.api.iniciarStream('deploy-prod', this.releaseId, aoLinha, aoFim, aoErro));
    });
  }

  protected podeDireta(estado: EstadoRelease): boolean {
    return ESTADOS_DIRETA.includes(estado);
  }

  protected abrirDireta(): void {
    this.justificativaDireta = '';
    this.nomeDireta = '';
    this.formDireta.set(true);
  }

  /** Só com a justificativa mínima e o nome da release digitado exatamente. */
  protected podeConfirmarDireta(r: Release): boolean {
    return !this.bloqueado() && this.justificativaDireta.trim().length >= MINIMO_JUSTIFICATIVA_DIRETA && this.nomeDireta.trim() === r.nome;
  }

  protected subirDireto(): void {
    const r = this.release();
    if (!r || !this.podeConfirmarDireta(r)) return;
    const corpo = { justificativa: this.justificativaDireta.trim(), nome_confirmado: this.nomeDireta.trim() };
    this.formDireta.set(false);
    this.ligarStream('prod_direta', (aoLinha, aoFim, aoErro) =>
      this.api.iniciarStream('producao-direta', this.releaseId, aoLinha, aoFim, aoErro, corpo));
  }

  protected fazerCommitPush(): void {
    const msg = this.mensagemCommit.trim();
    if (!msg) return;
    this.ligarStream('commit', (aoLinha, aoFim, aoErro) =>
      this.api.iniciarStream('commit-push', this.releaseId, aoLinha, aoFim, aoErro, { mensagem: msg }));
  }

  protected limparLog(): void {
    this.linhasLog.set([]);
  }

  protected podeHolog(estado: EstadoRelease): boolean {
    return ESTADOS_HOLOG.includes(estado);
  }

  protected rotuloTestes(r: Release): string {
    return r.testes_situacao ? ROTULOS_TESTES[r.testes_situacao] : '';
  }

  protected podeDeploy(estado: EstadoRelease): boolean {
    return ESTADOS_DEPLOY.includes(estado);
  }

  protected falhou(estado: EstadoRelease): boolean {
    return estado === 'falha_holog' || estado === 'falha_producao';
  }

  /** Etapa da esteira em que a release está (falhas e reprovação ficam na etapa onde pararam). */
  protected posicao(estado: EstadoRelease): string {
    if (estado === 'falha_holog' || estado === 'reprovada') return 'em_holog';
    if (estado === 'falha_producao') return 'em_producao';
    return estado;
  }

  protected rotuloEstado(estado: EstadoRelease): string {
    return ROTULOS_ESTADO[estado] ?? estado;
  }

  protected corEstado(estado: EstadoRelease): string {
    return COR_ESTADO[estado] ?? 'neutro';
  }

  protected etapaPassou(estadoAtual: EstadoRelease, estadoEtapa: string): boolean {
    const ordemLinear = ['desenvolvimento', 'em_holog', 'aprovada', 'em_producao', 'concluida'];
    const iAtual = ordemLinear.indexOf(this.posicao(estadoAtual));
    const iEtapa = ordemLinear.indexOf(estadoEtapa);
    return iAtual > iEtapa && iAtual >= 0 && iEtapa >= 0;
  }

  protected rotuloOperacao(op: Operacao): string {
    if (op === 'holog') return 'Provisionamento da homologação';
    if (op === 'prod') return 'Deploy em produção';
    if (op === 'prod_direta') return 'Subida direta para produção';
    if (op === 'commit') return 'Commit & Push';
    return '';
  }
}

/** Entre dois logs, o que começou por último (a 1ª linha é "$ <operação> iniciado em dd/mm/aaaa hh:mm:ss"). */
export function logMaisRecente(a: string[], b: string[]): string[] {
  const inicio = (linhas: string[]): string => {
    const m = /(\d{2})\/(\d{2})\/(\d{4}) (\d{2}:\d{2}:\d{2})/.exec(linhas[0] ?? '');
    return m ? `${m[3]}-${m[2]}-${m[1]} ${m[4]}` : '';
  };
  return inicio(b) > inicio(a) ? b : a;
}
