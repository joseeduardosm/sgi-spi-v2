// Criado por José Eduardo Santana Martins
// Este arquivo serve para a tela de detalhe de uma release: esteira visual, log em tempo real,
// botões de provisionar a homologação, aprovar, reprovar e fazer deploy em produção.
// As operações rodam no servidor em segundo plano: ao reabrir a página, o log é retomado.

import { DatePipe } from '@angular/common';
import { Component, computed, DestroyRef, inject, OnDestroy, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute } from '@angular/router';

import { EsqueletoComponent } from '../../shared/componentes/esqueleto/esqueleto.component';
import { TrilhaComponent } from '../../shared/componentes/trilha/trilha.component';
import { DialogosService } from '../../shared/servicos/dialogos.service';
import { COR_ESTADO, EstadoRelease, OperacaoEmAndamento, OperacaoRelease, Release, ROTULOS_ESTADO, ROTULOS_TESTES } from './releases.models';
import { ReleasesApiService } from './releases-api.service';

type Operacao = OperacaoRelease | null;

// Estados em que a homologação pode ser (re)provisionada e em que o deploy em produção pode ser (re)tentado
const ESTADOS_HOLOG: EstadoRelease[] = ['desenvolvimento', 'em_holog', 'reprovada', 'falha_holog'];
const ESTADOS_DEPLOY: EstadoRelease[] = ['aprovada', 'falha_producao'];

@Component({
  selector: 'app-detalhe-release',
  imports: [DatePipe, FormsModule, EsqueletoComponent, TrilhaComponent],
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
              <p>Atualiza o servidor de homologação (10.23.0.253) com o código deste branch e uma cópia do banco de produção. O sistema fica em manutenção enquanto isso.</p>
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
              (click)="provisionarHolog()"
            >
              {{ r.estado === 'falha_holog' ? 'Tentar novamente' : 'Provisionar holog' }}
            </button>
          </div>

          <!-- Aprovar / Reprovar -->
          @if (r.estado === 'em_holog' && operacaoAtiva() !== 'holog') {
            <div class="acao-release-bloco">
              <div>
                <strong>Aprovação</strong>
                <p>Aprovar permite o deploy em produção. Reprovar volta a release para desenvolvimento.</p>
                @if (r.testes_situacao !== 'aprovados') {
                  <p class="aviso-inline">Os testes automáticos não foram aprovados: mesmo aprovada, a release só vai para produção depois que eles passarem.</p>
                }
              </div>
              <div class="grupo-botoes-decisao">
                <button type="button" class="acao-perigo" [disabled]="bloqueado()" (click)="reprovar()">Reprovar</button>
                <button type="button" class="acao-positiva" [disabled]="bloqueado()" (click)="aprovar()">Aprovar</button>
              </div>
            </div>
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

        </div>
      </section>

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
        const opFalha: OperacaoRelease | null =
          r.estado === 'falha_holog' ? 'holog' : r.estado === 'falha_producao' ? 'prod' : null;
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

  protected provisionarHolog(): void {
    void this.dialogos.confirmar({
      titulo: 'Provisionar a homologação?',
      mensagem: `O servidor de homologação (10.23.0.253) vai entrar em manutenção, receber o código do branch "${this.release()?.ramo}" e ter o banco substituído por uma cópia da produção. Dados de teste feitos lá serão perdidos. Continua?`,
      rotuloConfirmar: 'Provisionar',
    }).then((ok) => {
      if (!ok) return;
      this.ligarStream('holog', (aoLinha, aoFim, aoErro) =>
        this.api.iniciarStream('provisionar-holog', this.releaseId, aoLinha, aoFim, aoErro));
    });
  }

  protected aprovar(): void {
    void this.dialogos.confirmar({
      titulo: 'Aprovar release?',
      mensagem: 'Ao aprovar, o botão de deploy em produção será habilitado. Confirma?',
      rotuloConfirmar: 'Aprovar',
    }).then((ok) => {
      if (!ok) return;
      this.api.aprovar(this.releaseId, '')
        .pipe(takeUntilDestroyed(this.destroyRef))
        .subscribe({
          next: (r) => this.release.set(r),
          error: (err) => void this.dialogos.confirmar({ titulo: 'Erro', mensagem: err?.error?.detalhe ?? 'Não foi possível aprovar.', rotuloConfirmar: 'OK' }),
        });
    });
  }

  protected reprovar(): void {
    void this.dialogos.confirmar({
      titulo: 'Reprovar release?',
      mensagem: 'Confirma a reprovação desta release?',
      rotuloConfirmar: 'Reprovar',
      perigo: true,
    }).then((ok) => {
      if (!ok) return;
      this.api.reprovar(this.releaseId, '')
        .pipe(takeUntilDestroyed(this.destroyRef))
        .subscribe({
          next: (r) => this.release.set(r),
          error: (err) => void this.dialogos.confirmar({ titulo: 'Erro', mensagem: err?.error?.detalhe ?? 'Não foi possível reprovar.', rotuloConfirmar: 'OK' }),
        });
    });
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
    if (op === 'commit') return 'Commit & Push';
    return '';
  }
}
