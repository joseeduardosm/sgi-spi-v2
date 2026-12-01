// Criado por José Eduardo Santana Martins
// Tela Administração › Setup Agent: infraestrutura, integrações, ambiente e banco. Só SuperRoot.

import { DatePipe, DecimalPipe, NgClass } from '@angular/common';
import { HttpClient } from '@angular/common/http';
import { Component, computed, inject, OnInit, signal } from '@angular/core';

import { ambiente } from '../../../environments/ambiente';
import { EsqueletoComponent } from '../../shared/componentes/esqueleto/esqueleto.component';
import { TrilhaComponent } from '../../shared/componentes/trilha/trilha.component';
import { DialogosService } from '../../shared/servicos/dialogos.service';

// ----- Tipos retornados pelo Setup Agent (via proxy /api/setup/**) -----

type EstadoServico = 'active' | 'inactive' | 'failed' | string;
interface StatusServicos { servicos: Record<string, EstadoServico> }
interface StatusGit { projeto: { commit: string; modificacoes: string }; vault: { commit: string; modificacoes: string } }
interface Backup { nome: string; tamanho_mb: number }
interface StatusManutencao { em_manutencao: boolean; progresso: number; mensagem: string }

// Abas disponíveis
type Aba = 'infraestrutura' | 'git' | 'nginx' | 'banco' | 'releases';

const API = `${ambiente.urlApi}/setup`;

/** Setup Admin: painel de administração do SGI Setup Agent, acessível a SuperRoot. */
@Component({
  selector: 'app-setup-admin',
  imports: [EsqueletoComponent, TrilhaComponent, NgClass, DatePipe, DecimalPipe],
  template: `
    <div class="cabecalho-pagina">
      <div>
        <app-trilha [itens]="[{ rotulo: 'Administração' }, { rotulo: 'Setup Agent' }]" />
        <h1>Setup Agent</h1>
        <small>Camada administrativa independente: serviços, infraestrutura, banco e CI/CD. Acessível diretamente em <span class="texto-codigo">:8080</span> mesmo com o SGI fora do ar.</small>
      </div>
    </div>

    <!-- Alerta de agente indisponível -->
    @if (agenteIndisponivel()) {
      <p class="aviso-bloco erro" role="alert">
        Setup Agent indisponível. Acesse diretamente em <strong>:8080</strong> ou verifique o serviço <span class="texto-codigo">sgi-setup-agent</span>.
      </p>
    }

    <!-- Abas -->
    <div class="abas-secundarias">
      @for (a of abas; track a.id) {
        <button type="button" class="aba-secundaria" [class.ativa]="abaAtiva() === a.id" (click)="trocarAba(a.id)">
          {{ a.rotulo }}
        </button>
      }
    </div>

    <!-- ABA: INFRAESTRUTURA -->
    @if (abaAtiva() === 'infraestrutura') {
      @if (servicos()) {
        <section class="painel-gestao" aria-labelledby="titulo-servicos">
          <div class="barra-ferramentas">
            <div><h2 id="titulo-servicos">Serviços systemd</h2></div>
            <button type="button" class="acao-secundaria" [class.carregando]="carregandoServicos()" (click)="carregarServicos()">↻ Atualizar</button>
          </div>
          <div class="tabela-gestao-envoltorio">
            <table class="tabela-gestao">
              <thead><tr><th>Serviço</th><th>Estado</th><th></th></tr></thead>
              <tbody>
                @for (item of servicosLista(); track item.nome) {
                  <tr>
                    <td><span class="texto-codigo">{{ item.nome }}</span></td>
                    <td>
                      <span class="selo-status" [attr.data-chamado]="item.estado === 'active' ? 'resolvido' : item.estado === 'failed' ? 'cancelado' : 'em-andamento'">
                        {{ item.estado }}
                      </span>
                    </td>
                    <td class="acoes-linha">
                      <button type="button" class="acao-terciaria" [class.carregando]="acaoEmAndamento() === item.nome + ':reiniciar'"
                              (click)="executarAcaoServico(item.nome, 'reiniciar')">Reiniciar</button>
                      <button type="button" class="acao-terciaria" [class.carregando]="acaoEmAndamento() === item.nome + ':iniciar'"
                              (click)="executarAcaoServico(item.nome, 'iniciar')">Iniciar</button>
                      <button type="button" class="acao-terciaria acao-perigo" [class.carregando]="acaoEmAndamento() === item.nome + ':parar'"
                              (click)="executarAcaoServico(item.nome, 'parar')">Parar</button>
                    </td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        </section>
      } @else {
        <app-esqueleto [linhas]="4" />
      }

      <!-- Status de manutenção -->
      @if (manutencao(); as m) {
        <section class="painel-gestao" style="margin-top: 16px">
          <div class="barra-ferramentas">
            <div><h2>Modo de manutenção</h2></div>
          </div>
          <p class="dica-formulario">
            @if (m.em_manutencao) {
              <span class="selo-status" data-chamado="cancelado">Em manutenção</span>
              {{ m.mensagem }} — {{ m.progresso }}% concluído
            } @else {
              <span class="selo-status" data-chamado="resolvido">Sistema operacional</span>
              Nenhuma manutenção em andamento.
            }
          </p>
        </section>
      }
    }

    <!-- ABA: GIT -->
    @if (abaAtiva() === 'git') {
      <section class="painel-gestao" aria-labelledby="titulo-git">
        <div class="barra-ferramentas">
          <div><h2 id="titulo-git">Repositórios Git</h2>
            <p>Estado dos repositórios <span class="texto-codigo">/projeto</span> e <span class="texto-codigo">/vault</span>.</p>
          </div>
          <button type="button" class="acao-secundaria" [class.carregando]="carregandoGit()" (click)="carregarGit()">↻ Atualizar</button>
        </div>
        @if (git(); as g) {
          <div class="tabela-gestao-envoltorio">
            <table class="tabela-gestao">
              <thead><tr><th>Repositório</th><th>Commit</th><th>Status</th></tr></thead>
              <tbody>
                @for (repo of gitLista(g); track repo.nome) {
                  <tr>
                    <td><span class="texto-codigo">{{ repo.nome }}</span></td>
                    <td><span class="texto-codigo">{{ repo.commit }}</span></td>
                    <td><span class="texto-pre">{{ repo.modificacoes }}</span></td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        } @else {
          <app-esqueleto [linhas]="2" />
        }
      </section>
    }

    <!-- ABA: NGINX -->
    @if (abaAtiva() === 'nginx') {
      <section class="painel-gestao" aria-labelledby="titulo-nginx">
        <div class="barra-ferramentas">
          <div><h2 id="titulo-nginx">Nginx</h2>
            <p>Validar a configuração atual ou recarregar o nginx sem interrupção do serviço.</p>
          </div>
        </div>
        <div style="display: flex; gap: 10px; flex-wrap: wrap">
          <button type="button" class="acao-secundaria" [class.carregando]="acaoEmAndamento() === 'nginx:validar'" (click)="validarNginx()">
            Validar (nginx -t)
          </button>
          <button type="button" class="acao-primaria" [class.carregando]="acaoEmAndamento() === 'nginx:recarregar'" (click)="recarregarNginx()">
            Recarregar
          </button>
        </div>
        @if (resultadoNginx()) {
          <pre class="texto-codigo" style="margin-top: 14px; white-space: pre-wrap; padding: 12px; background: var(--fundo-codigo, #1a1a2e); border-radius: 6px; font-size: 0.85rem">{{ resultadoNginx() }}</pre>
        }
      </section>
    }

    <!-- ABA: BANCO -->
    @if (abaAtiva() === 'banco') {
      <section class="painel-gestao" aria-labelledby="titulo-banco">
        <div class="barra-ferramentas">
          <div><h2 id="titulo-banco">Backups do banco</h2>
            <p>Backups gerados pelo Release Engine antes de cada implantação.</p>
          </div>
          <button type="button" class="acao-secundaria" [class.carregando]="carregandoBanco()" (click)="carregarBanco()">↻ Atualizar</button>
        </div>
        @if (backups(); as lista) {
          @if (lista.length) {
            <div class="tabela-gestao-envoltorio">
              <table class="tabela-gestao">
                <thead><tr><th>Arquivo</th><th class="num">Tamanho</th></tr></thead>
                <tbody>
                  @for (b of lista; track b.nome) {
                    <tr>
                      <td><span class="texto-codigo">{{ b.nome }}</span></td>
                      <td class="num">{{ b.tamanho_mb | number: '1.1-1' }} MB</td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
          } @else {
            <p class="dica-formulario">Nenhum backup disponível ainda. Os backups são gerados automaticamente antes de cada implantação.</p>
          }
        } @else {
          <app-esqueleto [linhas]="3" />
        }
      </section>
    }

    <!-- ABA: RELEASES (placeholder Fases 5–6) -->
    @if (abaAtiva() === 'releases') {
      <section class="painel-gestao" aria-labelledby="titulo-releases">
        <div class="barra-ferramentas">
          <div><h2 id="titulo-releases">Releases e CI/CD</h2></div>
        </div>
        <p class="dica-formulario aviso-bloco informativo">
          <strong>Em desenvolvimento</strong> — disponível na Fase 5 do Setup Agent (gestão de releases, pipeline CI e aprovações).
        </p>
      </section>
    }
  `,
})
export class SetupAdminComponent implements OnInit {
  private http = inject(HttpClient);
  private dialogos = inject(DialogosService);

  // Abas da tela
  readonly abas: { id: Aba; rotulo: string }[] = [
    { id: 'infraestrutura', rotulo: 'Infraestrutura' },
    { id: 'git', rotulo: 'Git' },
    { id: 'nginx', rotulo: 'Nginx' },
    { id: 'banco', rotulo: 'Banco' },
    { id: 'releases', rotulo: 'Releases' },
  ];
  abaAtiva = signal<Aba>('infraestrutura');

  // Estados
  servicos = signal<StatusServicos | null>(null);
  git = signal<StatusGit | null>(null);
  backups = signal<Backup[] | null>(null);
  manutencao = signal<StatusManutencao | null>(null);
  resultadoNginx = signal<string | null>(null);
  agenteIndisponivel = signal(false);

  // Flags de carregamento
  carregandoServicos = signal(false);
  carregandoGit = signal(false);
  carregandoBanco = signal(false);
  acaoEmAndamento = signal<string | null>(null);

  // Lista computada dos serviços
  servicosLista = computed(() => {
    const s = this.servicos();
    if (!s) return [];
    return Object.entries(s.servicos).map(([nome, estado]) => ({ nome, estado }));
  });

  ngOnInit() {
    this.carregarServicos();
    this.carregarManutencao();
  }

  trocarAba(aba: Aba) {
    this.abaAtiva.set(aba);
    // Carrega dados da aba na primeira visita
    if (aba === 'git' && !this.git()) this.carregarGit();
    if (aba === 'banco' && !this.backups()) this.carregarBanco();
  }

  carregarServicos() {
    this.carregandoServicos.set(true);
    this.http.get<StatusServicos>(`${API}/infra/servicos`).subscribe({
      next: (d) => { this.servicos.set(d); this.agenteIndisponivel.set(false); },
      error: () => { this.agenteIndisponivel.set(true); },
      complete: () => this.carregandoServicos.set(false),
    });
  }

  carregarGit() {
    this.carregandoGit.set(true);
    this.http.get<StatusGit>(`${API}/infra/git/status`).subscribe({
      next: (d) => this.git.set(d),
      complete: () => this.carregandoGit.set(false),
    });
  }

  carregarBanco() {
    this.carregandoBanco.set(true);
    this.http.get<{ dados: Backup[] }>(`${API}/infra/backups`).subscribe({
      next: (d) => this.backups.set(d.dados ?? []),
      error: () => this.backups.set([]),
      complete: () => this.carregandoBanco.set(false),
    });
  }

  carregarManutencao() {
    // /status é público no agente mas passa pelo proxy autenticado do SGI aqui
    this.http.get<StatusManutencao>(`${API}/status`).subscribe({
      next: (d) => this.manutencao.set(d),
      error: () => this.manutencao.set({ em_manutencao: false, progresso: 0, mensagem: '' }),
    });
  }

  async executarAcaoServico(nome: string, acao: 'reiniciar' | 'iniciar' | 'parar') {
    if (acao === 'parar') {
      const confirmado = await this.dialogos.confirmar({
        titulo: `Parar ${nome}?`,
        mensagem: `O serviço ficará indisponível até ser iniciado novamente.`,
        rotuloConfirmar: 'Parar mesmo assim',
        perigo: true,
      });
      if (!confirmado) return;
    }
    this._executarAcaoServico(nome, acao);
  }

  private _executarAcaoServico(nome: string, acao: string) {
    this.acaoEmAndamento.set(`${nome}:${acao}`);
    this.http.post<{ mensagem: string }>(`${API}/infra/servicos/${nome}/${acao}`, {}).subscribe({
      next: () => setTimeout(() => this.carregarServicos(), 1500),
      error: (err) => this.dialogos.mostrarErro(err, `Falha ao ${acao} o serviço`),
      complete: () => this.acaoEmAndamento.set(null),
    });
  }

  validarNginx() {
    this.acaoEmAndamento.set('nginx:validar');
    this.resultadoNginx.set(null);
    this.http.post<{ valido: boolean; saida: string }>(`${API}/infra/nginx/validar`, {}).subscribe({
      next: (d) => this.resultadoNginx.set(d.saida),
      error: (err) => this.resultadoNginx.set(err?.error?.detail ?? 'Erro ao validar'),
      complete: () => this.acaoEmAndamento.set(null),
    });
  }

  recarregarNginx() {
    this.acaoEmAndamento.set('nginx:recarregar');
    this.http.post<{ mensagem: string }>(`${API}/infra/nginx/recarregar`, {}).subscribe({
      next: (d) => this.resultadoNginx.set(d.mensagem),
      error: (err) => this.resultadoNginx.set(err?.error?.detail ?? 'Erro ao recarregar'),
      complete: () => this.acaoEmAndamento.set(null),
    });
  }

  gitLista(g: StatusGit) {
    return [
      { nome: '/projeto', commit: g.projeto?.commit ?? '?', modificacoes: g.projeto?.modificacoes ?? '' },
      { nome: '/vault', commit: g.vault?.commit ?? '?', modificacoes: g.vault?.modificacoes ?? '' },
    ];
  }
}
