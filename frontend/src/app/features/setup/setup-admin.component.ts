// Criado por José Eduardo Santana Martins
// Tela Administração › Setup Agent: infraestrutura, integrações, ambiente e banco. Só SuperRoot.

import { DatePipe, DecimalPipe, NgClass } from '@angular/common';
import { HttpClient } from '@angular/common/http';
import { Component, computed, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';

import { ambiente } from '../../../environments/ambiente';
import { EsqueletoComponent } from '../../shared/componentes/esqueleto/esqueleto.component';
import { TrilhaComponent } from '../../shared/componentes/trilha/trilha.component';
import { DialogosService } from '../../shared/servicos/dialogos.service';

// ----- Tipos retornados pelo Setup Agent (via proxy /api/setup/**) -----

type EstadoServico = 'active' | 'inactive' | 'failed' | string;
interface StatusServicos { servicos: Record<string, EstadoServico> }
interface StatusGit { projeto: { commit: string; modificacoes: string }; vault: { commit: string; modificacoes: string } }
interface CommitInfo { hash: string; hash_curto: string; data: string; autor: string; mensagem: string }
interface ArquivoGit { operacao: string; arquivo: string }
interface StatusGitRico {
  projeto: { branch: string; commit: string; commit_curto: string; ahead: number; behind: number; n_modificacoes: number; status_texto: string; ultimo_deploy_commit: string | null };
  vault:   { branch: string; commit: string; commit_curto: string; ahead: number; behind: number; n_modificacoes: number; status_texto: string; ultimo_deploy_commit: string | null };
  migracoes_novas: number;
}
interface ComparacaoGit {
  ok: boolean; mensagem: string;
  commit_local: string; commit_parceiro: string; em_comum: boolean;
  commits_a_frente: CommitInfo[]; arquivos_modificados: ArquivoGit[]; migracoes_novas: string[];
}
interface Release {
  id: number; titulo: string; descricao_objetivo: string; estado: string;
  commit_projeto: string; commit_vault: string; revisao_atual: number;
  hash_pacote: string | null; responsavel_id: string; criado_em: string;
}
interface RevisaoRelease {
  id: number; numero: number; commit_hash_projeto: string; commit_hash_vault: string;
  hash_pacote_sha256: string | null; providencias_sobre_reprovacao: string; criado_em: string;
  manifestacoes: { usuario_id: string; decisao: string; justificativa: string; em: string }[];
}
interface ReleaseDetalhe extends Release {
  revisoes: RevisaoRelease[];
  aprovadores: { id: number; usuario_id: string; usuario_nome: string; papel: string }[];
}
interface Pipeline {
  id: number; revisao_id: number; estado: string; etapa_atual: string;
  log: string; hash_pacote: string | null; iniciado_em: string; concluido_em: string | null;
}
interface Backup { nome: string; tamanho_mb: number }
interface StatusManutencao { em_manutencao: boolean; progresso: number; mensagem: string }
interface EstadoManutencao { ativo: boolean; motivo: string }
interface SincronizacaoBanco { id: number; parceiro_nome: string; estado: string; iniciada_em: string; concluida_em: string | null; iniciada_por: string }
interface SincronizacaoDetalhe extends SincronizacaoBanco { log: string }
interface Implantacao { id: number; release_id: number; modalidade: string; estado: string; iniciada_em: string; concluida_em: string | null }
interface ImplantacaoDetalhe extends Implantacao { log_texto: string; logs: { etapa: string; mensagem: string; nivel: string; em: string }[] }
interface ConfiguracaoSgi { campos: Record<string, string> }
interface ServidorParceiro {
  id: number; nome: string; ip: string; usuario_ssh: string;
  path_projeto: string; path_vault: string; modo: string; ativo: boolean;
  estado_ssh: 'ok' | 'erro' | 'pendente' | 'desconhecido'; mensagem_ssh: string; verificado_em: string | null;
}

// Abas disponíveis
type Aba = 'infraestrutura' | 'git' | 'nginx' | 'banco' | 'ambiente' | 'releases';

const API = `${ambiente.urlApi}/setup`;

/** Setup Admin: painel de administração do SGI Setup Agent, acessível a SuperRoot. */
@Component({
  selector: 'app-setup-admin',
  imports: [EsqueletoComponent, TrilhaComponent, NgClass, DatePipe, DecimalPipe, FormsModule],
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
    <div class="abas">
      @for (a of abas; track a.id) {
        <button type="button" [class.ativa]="abaAtiva() === a.id" (click)="trocarAba(a.id)">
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
      <section class="painel-gestao" style="margin-top: 16px" aria-labelledby="titulo-manutencao">
        <div class="barra-ferramentas">
          <div><h2 id="titulo-manutencao">Modo de manutenção</h2>
            <p>Ativa o lock file que faz o nginx servir a página de manutenção.</p>
          </div>
          <div style="display:flex; gap:8px">
            @if (estadoManutencaoSetup()?.ativo) {
              <button type="button" class="acao-primaria" (click)="desativarManutencao()">Desativar</button>
            } @else {
              <button type="button" class="acao-terciaria acao-perigo" (click)="ativarManutencao()">Ativar manual</button>
            }
            <button type="button" class="acao-terciaria" (click)="carregarEstadoManutencao()">↻</button>
          </div>
        </div>
        <div class="formulario-perfil">
          @if (estadoManutencaoSetup(); as m) {
            <p class="dica-formulario" style="margin-top: 0">
              @if (m.ativo) {
                <span class="selo-status" data-chamado="cancelado">Em manutenção</span>
                Motivo: {{ m.motivo || 'ativado manualmente' }}
              } @else {
                <span class="selo-status" data-chamado="resolvido">Sistema operacional</span>
                Nenhuma manutenção ativa.
              }
            </p>
          }
          @if (manutencao(); as m) {
            @if (m.em_manutencao) {
              <p style="font-size:.82rem; color:var(--spi-texto-secundario); margin: 0">{{ m.mensagem }} — {{ m.progresso }}%</p>
            }
          }
        </div>
      </section>
    }

    <!-- ABA: GIT -->
    @if (abaAtiva() === 'git') {
      @if (statusGitRico(); as sg) {
        <!-- Banner de migrações pendentes -->
        @if (sg.migracoes_novas > 0) {
          <div role="alert" style="margin-bottom:12px; padding:10px 14px; border-radius:var(--spi-raio-m,6px); background:var(--spi-alerta-suave,#fff7e0); border:1px solid var(--spi-alerta,#f5a623); font-size:.875rem">
            <strong>⚠ {{ sg.migracoes_novas }} migração(ões) nova(s)</strong> detectada(s) desde o último deploy.
            Execute <span class="texto-codigo">alembic upgrade head</span> no servidor de destino.
          </div>
        }

        <!-- Cards dos repositórios -->
        <div style="display:grid; gap:16px; grid-template-columns: repeat(auto-fill, minmax(400px,1fr)); margin-bottom:16px">
          @for (info of gitRepos(sg); track info.nome) {
            <section class="painel-gestao" aria-labelledby="titulo-git-{{ info.nome }}" style="margin-bottom:0">
              <div class="barra-ferramentas">
                <div>
                  <h2 id="titulo-git-{{ info.nome }}" style="font-size:1rem">
                    <span class="texto-codigo">{{ info.nome }}</span>
                    <span class="selo-status" style="margin-left:6px" [attr.data-chamado]="info.n_modificacoes > 0 ? 'alerta' : 'resolvido'">
                      {{ info.branch }}
                    </span>
                    @if (info.ahead > 0) {
                      <span class="dica-formulario" style="font-size:.75rem; margin-left:4px">↑{{ info.ahead }} ahead</span>
                    }
                    @if (info.behind > 0) {
                      <span class="dica-formulario" style="font-size:.75rem; margin-left:4px; color:var(--cor-erro)">↓{{ info.behind }} behind</span>
                    }
                  </h2>
                  <p style="margin:0; font-size:.82rem">
                    HEAD: <span class="texto-codigo">{{ info.commit_curto }}</span>
                    @if (info.ultimo_deploy_commit) {
                      · deploy: <span class="texto-codigo">{{ info.ultimo_deploy_commit.slice(0,8) }}</span>
                    } @else {
                      · <em>sem deploy registrado</em>
                    }
                  </p>
                </div>
                <button type="button" class="acao-terciaria"
                  [class.carregando]="acaoEmAndamento() === 'git:marcar:' + info.repo"
                  (click)="marcarDeploy(info.repo)">Marcar deploy</button>
              </div>

              <!-- Commits recentes -->
              @if (logGit()[info.repo].length) {
                <div class="tabela-gestao-envoltorio" style="max-height:220px; overflow-y:auto">
                  <table class="tabela-gestao" style="font-size:.8rem">
                    <thead><tr><th>Hash</th><th>Data</th><th>Mensagem</th></tr></thead>
                    <tbody>
                      @for (c of logGit()[info.repo]; track c.hash) {
                        <tr>
                          <td><span class="texto-codigo">{{ c.hash_curto }}</span></td>
                          <td style="white-space:nowrap">{{ c.data | date:'dd/MM HH:mm' }}</td>
                          <td>{{ c.mensagem }}</td>
                        </tr>
                      }
                    </tbody>
                  </table>
                </div>
              } @else {
                <p class="dica-formulario">Carregando commits…</p>
              }
            </section>
          }
        </div>

        <!-- Comparação com parceiro -->
        @if (servidores() && servidores()!.length) {
          <section class="painel-gestao" aria-labelledby="titulo-comparar">
            <div class="barra-ferramentas">
              <div><h2 id="titulo-comparar">Comparar com parceiro</h2>
                <p>Commits exclusivos do local que o parceiro ainda não tem.</p>
              </div>
              <div style="display:flex; gap:8px; flex-wrap:wrap">
                @for (s of servidores()!; track s.id) {
                  <button type="button" class="acao-secundaria"
                    [class.carregando]="acaoEmAndamento() === 'git:comparar' && parceiroSelecionado() === s.id"
                    (click)="compararComParceiro(s.id)">
                    {{ s.nome }} ({{ s.modo }})
                  </button>
                }
              </div>
            </div>

            @if (comparacaoGit(); as cmp) {
              <div style="margin-top:12px">
                @if (!cmp.ok) {
                  <p style="color:var(--cor-erro,#c0392b); font-size:.875rem">{{ cmp.mensagem }}</p>
                } @else {
                  <p style="font-size:.85rem">
                    Local: <span class="texto-codigo">{{ cmp.commit_local }}</span> ·
                    Parceiro: <span class="texto-codigo">{{ cmp.commit_parceiro }}</span> ·
                    <strong>{{ cmp.commits_a_frente.length }} commit(s) a frente</strong>
                    @if (cmp.migracoes_novas.length) {
                      · <span style="color:var(--cor-aviso)">{{ cmp.migracoes_novas.length }} migração(ões)</span>
                    }
                  </p>
                  @if (cmp.commits_a_frente.length) {
                    <div class="tabela-gestao-envoltorio" style="max-height:200px; overflow-y:auto">
                      <table class="tabela-gestao" style="font-size:.8rem">
                        <thead><tr><th>Hash</th><th>Data</th><th>Mensagem</th></tr></thead>
                        <tbody>
                          @for (c of cmp.commits_a_frente; track c.hash) {
                            <tr>
                              <td><span class="texto-codigo">{{ c.hash_curto }}</span></td>
                              <td style="white-space:nowrap">{{ c.data | date:'dd/MM HH:mm' }}</td>
                              <td>{{ c.mensagem }}</td>
                            </tr>
                          }
                        </tbody>
                      </table>
                    </div>
                  }
                  @if (cmp.arquivos_modificados.length) {
                    <details style="margin-top:8px; font-size:.82rem">
                      <summary>{{ cmp.arquivos_modificados.length }} arquivo(s) modificado(s)</summary>
                      <ul style="margin:4px 0 0 16px; padding:0">
                        @for (a of cmp.arquivos_modificados; track a.arquivo) {
                          <li><span class="texto-codigo">{{ a.operacao }}</span> {{ a.arquivo }}</li>
                        }
                      </ul>
                    </details>
                  }
                }
              </div>
            }
          </section>
        }

        <div style="text-align:right; margin-top:8px">
          <button type="button" class="acao-secundaria" [class.carregando]="carregandoGit()" (click)="carregarGit()">↻ Atualizar</button>
        </div>
      } @else {
        <app-esqueleto [linhas]="4" />
      }
    }

    <!-- ABA: NGINX -->
    @if (abaAtiva() === 'nginx') {
      <section class="painel-gestao" aria-labelledby="titulo-nginx">
        <div class="barra-ferramentas">
          <div><h2 id="titulo-nginx">Nginx</h2>
            <p>Validar a configuração atual ou recarregar o nginx sem interrupção do serviço.</p>
          </div>
        </div>
        <div class="formulario-perfil">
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
        </div>
      </section>
    }

    <!-- ABA: AMBIENTE -->
    @if (abaAtiva() === 'ambiente') {
      @if (configSgi(); as cfg) {
        <!-- Configuração do backend/.env -->
        <section class="painel-gestao" aria-labelledby="titulo-cfg-sgi">
          <div class="barra-ferramentas">
            <div><h2 id="titulo-cfg-sgi">Configuração do SGI</h2>
              <p>Campos seguros do <span class="texto-codigo">backend/.env</span>. Alterar reinicia o SGI automaticamente.</p>
            </div>
            <button type="button" class="acao-secundaria" [class.carregando]="carregandoAmbiente()" (click)="carregarAmbiente()">↻ Atualizar</button>
          </div>
          <div class="tabela-gestao-envoltorio">
            <table class="tabela-gestao">
              <thead><tr><th>Variável</th><th>Valor atual</th><th></th></tr></thead>
              <tbody>
                @for (item of camposCfg(cfg); track item.chave) {
                  <tr>
                    <td><span class="texto-codigo">{{ item.chave }}</span></td>
                    <td>
                      @if (item.chave === 'MODO_HOMOLOGACAO') {
                        <span class="selo-status" [attr.data-chamado]="item.valor === 'true' ? 'alerta' : 'resolvido'">
                          {{ item.valor === 'true' ? 'Homologação' : 'Produção' }}
                        </span>
                      } @else {
                        <span class="texto-codigo">{{ item.valor }}</span>
                      }
                    </td>
                    <td class="acoes-linha">
                      <button type="button" class="acao-terciaria"
                              [class.carregando]="acaoEmAndamento() === 'env:' + item.chave"
                              (click)="alterarCampoEnv(item.chave, item.valor)">Alterar</button>
                    </td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        </section>

        <!-- Servidores parceiros -->
        <section class="painel-gestao" style="margin-top: 16px" aria-labelledby="titulo-servidores">
          <div class="barra-ferramentas">
            <div><h2 id="titulo-servidores">Servidores parceiros</h2>
              <p>Produção conhece a homologação; homologação conhece a produção. Usado pelo Release Engine (Fase 6).</p>
            </div>
            <button type="button" class="acao-primaria" (click)="mostrarFormServidor.set(true)">+ Adicionar</button>
          </div>

          <!-- Formulário de novo servidor -->
          @if (mostrarFormServidor()) {
            <div class="formulario-secao" style="margin: 0 24px 14px; padding: 14px; background: var(--fundo-painel, #f5f5f5); border-radius: 8px; display: grid; gap: 10px; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr))">
              <div><label class="rotulo-formulario">Nome *</label>
                <input type="text" class="campo-texto" [(ngModel)]="novoServidorForm.nome" placeholder="ex.: Homologação"></div>
              <div><label class="rotulo-formulario">IP ou hostname *</label>
                <input type="text" class="campo-texto" [(ngModel)]="novoServidorForm.ip" placeholder="192.168.1.10"></div>
              <div><label class="rotulo-formulario">Usuário SSH *</label>
                <input type="text" class="campo-texto" [(ngModel)]="novoServidorForm.usuario_ssh" placeholder="administrador"></div>
              <div><label class="rotulo-formulario">Modo</label>
                <select class="campo-texto" [(ngModel)]="novoServidorForm.modo">
                  <option value="producao">Produção</option>
                  <option value="homologacao">Homologação</option>
                </select></div>
              <div style="grid-column: 1/-1; display: flex; gap: 8px">
                <button type="button" class="acao-primaria" (click)="salvarNovoServidor()">Salvar</button>
                <button type="button" class="acao-secundaria" (click)="mostrarFormServidor.set(false)">Cancelar</button>
              </div>
            </div>
          }

          @if (servidores(); as lista) {
            @if (lista.length) {
              <div class="tabela-gestao-envoltorio">
                <table class="tabela-gestao">
                  <thead><tr><th>Nome</th><th>IP</th><th>Modo</th><th>SSH</th><th></th></tr></thead>
                  <tbody>
                    @for (s of lista; track s.id) {
                      <tr>
                        <td>{{ s.nome }}</td>
                        <td><span class="texto-codigo">{{ s.usuario_ssh }}@{{ s.ip }}</span></td>
                        <td><span class="selo-status" [attr.data-chamado]="s.modo === 'producao' ? 'info' : 'alerta'">{{ s.modo }}</span></td>
                        <td>
                          <span class="selo-status"
                            [attr.data-chamado]="s.estado_ssh === 'ok' ? 'resolvido' : s.estado_ssh === 'erro' ? 'cancelado' : 'em-andamento'">
                            {{ s.estado_ssh }}
                          </span>
                        </td>
                        <td class="acoes-linha">
                          <button type="button" class="acao-terciaria"
                                  [class.carregando]="acaoEmAndamento() === 'ssh:' + s.id"
                                  (click)="verificarSsh(s.id)">Testar SSH</button>
                          <button type="button" class="acao-terciaria acao-perigo" (click)="removerServidor(s.id)">Remover</button>
                        </td>
                      </tr>
                    }
                  </tbody>
                </table>
              </div>
            } @else {
              <p class="dica-formulario" style="padding: 0 24px; margin-top: 0">Nenhum servidor parceiro registrado. Registre a homologação aqui para habilitar o Release Engine.</p>
            }
          } @else {
            <app-esqueleto [linhas]="2" />
          }
        </section>
      } @else {
        <app-esqueleto [linhas]="4" />
      }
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
            <p class="dica-formulario" style="padding: 0 24px; margin-top: 0">Nenhum backup disponível ainda. Os backups são gerados automaticamente antes de cada implantação.</p>
          }
        } @else {
          <app-esqueleto [linhas]="3" />
        }
      </section>

      <!-- Sincronização DB (somente homologação) -->
      @if (eHomologacao()) {
        <section class="painel-gestao" style="margin-top:16px" aria-labelledby="titulo-sync">
          <div class="barra-ferramentas">
            <div>
              <h2 id="titulo-sync">Sincronizar com produção</h2>
              <p>Sobrescreve o banco desta homologação com um dump de produção.</p>
            </div>
            <div style="display:flex; gap:8px">
              <button type="button" class="acao-terciaria acao-perigo" (click)="iniciarSync()">⬇ Sincronizar agora</button>
              <button type="button" class="acao-terciaria" (click)="carregarSyncInfo()">↻</button>
            </div>
          </div>

          <!-- Log da sync em andamento -->
          @if (syncAtiva(); as sa) {
            <div style="margin-bottom:12px; padding:10px 12px; background:var(--fundo-painel,#f5f5f5); border-radius:6px">
              <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:6px">
                <strong style="font-size:.875rem">Sincronização #{{ sa.id }} — {{ sa.parceiro_nome }}</strong>
                <span class="selo-status" [attr.data-chamado]="sa.estado === 'concluida' ? 'resolvido' : sa.estado === 'falhou' ? 'cancelado' : 'em-andamento'">
                  {{ sa.estado }}
                </span>
              </div>
              <pre style="font-size:.72rem; max-height:220px; overflow-y:auto; background:var(--spi-fundo-codigo,#1e1e1e); color:var(--spi-texto-codigo,#d4d4d4); padding:8px; border-radius:4px; margin:0; white-space:pre-wrap">{{ sa.log }}</pre>
            </div>
          }

          <!-- Histórico -->
          @if (sincronizacoes(); as lista) {
            @if (lista.length) {
              <div class="tabela-gestao-envoltorio" style="margin-top:8px">
                <table class="tabela-gestao">
                  <thead><tr><th>#</th><th>Parceiro</th><th>Estado</th><th>Iniciada em</th></tr></thead>
                  <tbody>
                    @for (sc of lista; track sc.id) {
                      <tr (click)="_iniciarPollingSync(sc.id)" style="cursor:pointer">
                        <td>{{ sc.id }}</td>
                        <td>{{ sc.parceiro_nome }}</td>
                        <td><span class="selo-status" [attr.data-chamado]="sc.estado === 'concluida' ? 'resolvido' : sc.estado === 'falhou' ? 'cancelado' : 'em-andamento'">{{ sc.estado }}</span></td>
                        <td>{{ sc.iniciada_em | date:'dd/MM HH:mm' }}</td>
                      </tr>
                    }
                  </tbody>
                </table>
              </div>
            } @else {
              <p class="dica-formulario" style="margin-top:8px">Nenhuma sincronização realizada ainda.</p>
            }
          }
        </section>
      }
    }

    <!-- ABA: RELEASES -->
    @if (abaAtiva() === 'releases') {
      <div style="display:grid; gap:16px; grid-template-columns: 320px 1fr">

        <!-- Coluna esquerda: lista de releases -->
        <section class="painel-gestao" aria-labelledby="titulo-releases" style="margin-bottom:0">
          <div class="barra-ferramentas">
            <div><h2 id="titulo-releases" style="font-size:1rem">Releases</h2></div>
            <button type="button" class="acao-primaria" (click)="mostrarFormRelease.set(true)">+ Nova</button>
          </div>

          <!-- Formulário nova release -->
          @if (mostrarFormRelease()) {
            <div style="padding:12px; background:var(--fundo-painel,#f5f5f5); border-radius:6px; margin-bottom:10px; display:grid; gap:8px">
              <div><label class="rotulo-formulario">Título *</label>
                <input type="text" class="campo-texto" [(ngModel)]="novaReleaseForm.titulo" placeholder="v2026.12 — Resumo"></div>
              <div><label class="rotulo-formulario">Objetivo</label>
                <textarea class="campo-texto" [(ngModel)]="novaReleaseForm.descricao_objetivo" rows="2" placeholder="O que esta release entrega?"></textarea></div>
              <div style="display:flex; gap:8px">
                <button type="button" class="acao-primaria" (click)="criarRelease()">Criar</button>
                <button type="button" class="acao-secundaria" (click)="mostrarFormRelease.set(false)">Cancelar</button>
              </div>
            </div>
          }

          @if (releases(); as lista) {
            @if (lista.length) {
              <div style="padding: 8px 12px 12px">
                <ul style="list-style:none; margin:0; padding:0; display:grid; gap:4px">
                  @for (r of lista; track r.id) {
                    <li>
                      <button type="button"
                        style="width:100%; text-align:left; padding:8px 10px; border-radius:6px; border:1px solid var(--spi-borda,#e0e0e0); background:var(--spi-fundo-hover,transparent); cursor:pointer"
                        [style.border-color]="releaseAtiva()?.id === r.id ? 'var(--spi-primaria,#2563eb)' : ''"
                        (click)="abrirRelease(r.id)">
                        <div style="font-size:.85rem; font-weight:600; white-space:nowrap; overflow:hidden; text-overflow:ellipsis">{{ r.titulo }}</div>
                        <div style="margin-top:2px">
                          <span class="selo-status" [attr.data-chamado]="estadoBadge(r.estado)" style="font-size:.7rem">{{ r.estado }}</span>
                          @if (r.revisao_atual > 0) {
                            <span style="font-size:.7rem; color:var(--spi-texto-secundario,#666); margin-left:6px">rev.{{ r.revisao_atual }}</span>
                          }
                        </div>
                      </button>
                    </li>
                  }
                </ul>
              </div>
            } @else {
              <p class="dica-formulario" style="padding: 16px 24px 24px; margin: 0">Nenhuma release. Clique em "+ Nova" para começar.</p>
            }
          } @else {
            <app-esqueleto [linhas]="3" />
          }
        </section>

        <!-- Coluna direita: detalhe da release -->
        <div>
          @if (releaseAtiva(); as rel) {
            <section class="painel-gestao" style="margin-bottom:0">
              <div class="barra-ferramentas">
                <div>
                  <h2 style="font-size:1rem; margin-bottom:2px">{{ rel.titulo }}</h2>
                  <span class="selo-status" [attr.data-chamado]="estadoBadge(rel.estado)">{{ rel.estado }}</span>
                  @if (rel.hash_pacote) {
                    <span class="texto-codigo" style="font-size:.72rem; margin-left:8px">SHA: {{ rel.hash_pacote.slice(0,16) }}…</span>
                  }
                </div>
                <div style="display:flex; gap:6px; flex-wrap:wrap">
                  @if (['rascunho','em_preparacao','em_correcao','falha_ci','reprovada'].includes(rel.estado)) {
                    <button type="button" class="acao-secundaria" (click)="submeterRelease(rel.id)">Submeter revisão</button>
                  }
                  @if (rel.estado === 'em_preparacao') {
                    <button type="button" class="acao-primaria" (click)="iniciarPipeline(rel.id)">▶ Iniciar CI</button>
                  }
                  @if (!['cancelada','implantada','obsoleta'].includes(rel.estado)) {
                    <button type="button" class="acao-terciaria acao-perigo" (click)="cancelarRelease(rel.id)">Cancelar</button>
                  }
                </div>
              </div>

              <div style="padding: 0 24px 24px">
              @if (rel.descricao_objetivo) {
                <p style="font-size:.875rem; margin:0 0 12px">{{ rel.descricao_objetivo }}</p>
              }

              <!-- Pipeline em andamento -->
              @if (pipelineAtivo(); as p) {
                <div style="margin-bottom:14px; padding:10px 12px; background:var(--fundo-painel,#f5f5f5); border-radius:6px">
                  <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:6px">
                    <strong style="font-size:.875rem">Pipeline CI</strong>
                    <span class="selo-status" [attr.data-chamado]="p.estado === 'concluido' ? 'resolvido' : p.estado === 'falhou' ? 'cancelado' : 'alerta'">{{ p.estado }}</span>
                  </div>
                  @if (p.estado === 'em_andamento') {
                    <p style="font-size:.8rem; color:var(--spi-texto-secundario,#666); margin:0 0 6px">{{ p.etapa_atual }}</p>
                  }
                  <pre style="font-size:.72rem; max-height:200px; overflow-y:auto; background:var(--spi-fundo-codigo,#1e1e1e); color:var(--spi-texto-codigo,#d4d4d4); padding:8px; border-radius:4px; margin:0; white-space:pre-wrap">{{ p.log }}</pre>
                </div>
              }

              <!-- Revisões -->
              @if (rel.revisoes.length) {
                <div style="margin-bottom:12px">
                  <strong style="font-size:.85rem">Revisões</strong>
                  <div class="tabela-gestao-envoltorio" style="margin-top:4px">
                    <table class="tabela-gestao" style="font-size:.8rem">
                      <thead><tr><th>Rev.</th><th>Commit /projeto</th><th>SHA-256 pacote</th><th>Criada</th></tr></thead>
                      <tbody>
                        @for (rev of rel.revisoes; track rev.id) {
                          <tr>
                            <td>{{ rev.numero }}</td>
                            <td><span class="texto-codigo">{{ rev.commit_hash_projeto.slice(0,8) }}</span></td>
                            <td>
                              @if (rev.hash_pacote_sha256) {
                                <span class="texto-codigo">{{ rev.hash_pacote_sha256.slice(0,12) }}…</span>
                              } @else {
                                <em style="color:var(--spi-texto-secundario)">pendente</em>
                              }
                            </td>
                            <td>{{ rev.criado_em | date:'dd/MM HH:mm' }}</td>
                          </tr>
                        }
                      </tbody>
                    </table>
                  </div>
                </div>
              }

              <!-- Aprovadores e manifestações -->
              @if (rel.estado === 'aguardando_aprovacao' || rel.estado === 'autorizada' || rel.estado === 'reprovada') {
                <div style="margin-bottom:12px">
                  <div style="display:flex; justify-content:space-between; align-items:center">
                    <strong style="font-size:.85rem">Aprovadores</strong>
                    <button type="button" class="acao-terciaria" (click)="mostrarFormManifestacao.set(true)">Manifestar</button>
                  </div>

                  @if (rel.aprovadores.length) {
                    @let revisaoAtual = rel.revisoes[0];
                    <ul style="list-style:none; padding:0; margin:6px 0 0; display:grid; gap:4px">
                      @for (ap of rel.aprovadores; track ap.id) {
                        <li style="display:flex; justify-content:space-between; align-items:center; padding:6px 8px; border-radius:4px; background:var(--fundo-painel,#f5f5f5); font-size:.85rem">
                          <span>{{ ap.usuario_nome || ap.usuario_id }}</span>
                          @if (findManifestacao(revisaoAtual, ap.usuario_id); as m) {
                            <span class="selo-status" [attr.data-chamado]="m.decisao === 'aprovado' ? 'resolvido' : 'cancelado'">{{ m.decisao }}</span>
                          } @else {
                            <span class="selo-status" data-chamado="em-andamento">aguardando</span>
                          }
                        </li>
                      }
                    </ul>
                  } @else {
                    <p class="dica-formulario" style="margin-top:6px">Nenhum aprovador. <button type="button" class="acao-terciaria" (click)="mostrarFormAprovadores.set(true)">Adicionar</button></p>
                  }

                  <!-- Formulário de manifestação -->
                  @if (mostrarFormManifestacao()) {
                    <div style="margin-top:10px; padding:10px 12px; background:var(--fundo-painel,#f5f5f5); border-radius:6px; display:grid; gap:8px">
                      <div><label class="rotulo-formulario">Seu ID de usuário *</label>
                        <input type="text" class="campo-texto" [(ngModel)]="manifestacaoForm.usuario_id" placeholder="login do SGI"></div>
                      <div><label class="rotulo-formulario">Decisão *</label>
                        <select class="campo-texto" [(ngModel)]="manifestacaoForm.decisao">
                          <option value="aprovado">Aprovado</option>
                          <option value="reprovado">Reprovado</option>
                        </select></div>
                      @if (manifestacaoForm.decisao === 'reprovado') {
                        <div><label class="rotulo-formulario">Justificativa (obrigatória) *</label>
                          <textarea class="campo-texto" [(ngModel)]="manifestacaoForm.justificativa" rows="3" placeholder="Detalhe o motivo da reprovação…"></textarea></div>
                      }
                      <div style="display:flex; gap:8px">
                        <button type="button" [class]="manifestacaoForm.decisao === 'reprovado' ? 'acao-perigo' : 'acao-primaria'"
                          (click)="manifestar(rel.revisoes[0].id)">Confirmar</button>
                        <button type="button" class="acao-secundaria" (click)="mostrarFormManifestacao.set(false)">Cancelar</button>
                      </div>
                    </div>
                  }
                </div>
              }

              <!-- Adicionar aprovadores (antes do CI rodar) -->
              @if (['rascunho','em_preparacao','em_correcao','falha_ci','reprovada'].includes(rel.estado)) {
                <div style="margin-bottom:12px">
                  <div style="display:flex; justify-content:space-between; align-items:center">
                    <strong style="font-size:.85rem">Aprovadores</strong>
                    <button type="button" class="acao-terciaria" (click)="mostrarFormAprovadores.set(!mostrarFormAprovadores())">Gerenciar</button>
                  </div>
                  @if (rel.aprovadores.length) {
                    <p style="font-size:.8rem; color:var(--spi-texto-secundario); margin:4px 0 0">{{ rel.aprovadores.length }} aprovador(es) designado(s)</p>
                  } @else {
                    <p class="dica-formulario" style="margin:4px 0 0; font-size:.8rem">Nenhum aprovador designado ainda.</p>
                  }
                  @if (mostrarFormAprovadores()) {
                    <div style="margin-top:8px; display:flex; gap:8px">
                      <input type="text" class="campo-texto" [ngModel]="novoAprovadorId()" (ngModelChange)="novoAprovadorId.set($event)" placeholder="ID do usuário SGI" style="flex:1">
                      <button type="button" class="acao-primaria" (click)="adicionarAprovador()">Adicionar</button>
                    </div>
                    @if (rel.aprovadores.length) {
                      <ul style="list-style:none; padding:0; margin:6px 0 0; font-size:.82rem">
                        @for (ap of rel.aprovadores; track ap.id) {
                          <li>{{ ap.usuario_nome || ap.usuario_id }} <em>({{ ap.papel }})</em></li>
                        }
                      </ul>
                    }
                  }
                </div>
              }

              <!-- Deploy (somente release autorizada) -->
              @if (rel.estado === 'autorizada') {
                <div style="margin-bottom:12px; padding:12px; border:1px solid var(--spi-sucesso,#22c55e); border-radius:8px; background:var(--spi-sucesso-suave,#f0fdf4)">
                  <strong style="font-size:.875rem; color:var(--spi-sucesso,#16a34a)">✅ Release autorizada — pronta para implantar</strong>
                  <div style="margin-top:10px; display:flex; gap:8px; flex-wrap:wrap; align-items:center">
                    <select class="campo-texto" style="width:auto" [ngModel]="modalidadeDeploy()" (ngModelChange)="modalidadeDeploy.set($event)">
                      <option value="local">Local (pacote em staging/)</option>
                      <option value="push_ssh">Push SSH (para parceiro)</option>
                    </select>
                    <button type="button" class="acao-primaria" (click)="implantar(rel.id)">🚀 Implantar</button>
                  </div>
                </div>
              }

              <!-- Log de implantação ativa (polling 2s) -->
              @if (implantacaoAtiva(); as imp) {
                @if (imp.release_id === rel.id) {
                  <div style="margin-bottom:12px; padding:10px 12px; background:var(--fundo-painel,#f5f5f5); border-radius:6px">
                    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:6px">
                      <strong style="font-size:.875rem">Release Engine</strong>
                      <span class="selo-status" [attr.data-chamado]="imp.estado === 'concluida' ? 'resolvido' : imp.estado === 'falhou' ? 'cancelado' : imp.estado === 'revertida' ? 'alerta' : 'em-andamento'">
                        {{ imp.estado }}
                      </span>
                    </div>
                    <pre style="font-size:.72rem; max-height:220px; overflow-y:auto; background:var(--spi-fundo-codigo,#1e1e1e); color:var(--spi-texto-codigo,#d4d4d4); padding:8px; border-radius:4px; margin:0; white-space:pre-wrap">{{ imp.log_texto }}</pre>
                  </div>
                }
              }

              </div><!-- /padding wrapper -->
            </section>
          } @else {
            <div class="painel-gestao" style="display:flex; align-items:center; justify-content:center; min-height:200px; color:var(--spi-texto-secundario)">
              Selecione uma release na lista.
            </div>
          }
        </div>
      </div>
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
    { id: 'ambiente', rotulo: 'Ambiente' },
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
  configSgi = signal<ConfiguracaoSgi | null>(null);
  servidores = signal<ServidorParceiro[] | null>(null);
  statusGitRico = signal<StatusGitRico | null>(null);
  logGit = signal<Record<'projeto' | 'vault', CommitInfo[]>>({ projeto: [], vault: [] });
  comparacaoGit = signal<ComparacaoGit | null>(null);
  parceiroSelecionado = signal<number | null>(null);
  releases = signal<Release[] | null>(null);
  releaseAtiva = signal<ReleaseDetalhe | null>(null);
  pipelineAtivo = signal<Pipeline | null>(null);
  _pipelineTimer: ReturnType<typeof setInterval> | null = null;
  mostrarFormRelease = signal(false);
  novaReleaseForm = { titulo: '', descricao_objetivo: '' };
  mostrarFormAprovadores = signal(false);
  novoAprovadorId = signal('');
  mostrarFormManifestacao = signal(false);
  manifestacaoForm = { usuario_id: '', decisao: 'aprovado', justificativa: '' };
  carregandoReleases = signal(false);
  eHomologacao = signal<boolean>(false);
  sincronizacoes = signal<SincronizacaoBanco[] | null>(null);
  syncAtiva = signal<SincronizacaoDetalhe | null>(null);
  _syncTimer: ReturnType<typeof setInterval> | null = null;
  implantacaoAtiva = signal<ImplantacaoDetalhe | null>(null);
  _deployTimer: ReturnType<typeof setInterval> | null = null;
  modalidadeDeploy = signal<string>('local');
  estadoManutencaoSetup = signal<EstadoManutencao | null>(null);
  mostrarFormServidor = signal(false);
  // Formulário de novo servidor parceiro (objeto mutável, não signal)
  novoServidorForm: Partial<ServidorParceiro> & { modo: string } = { modo: 'homologacao' };

  // Flags de carregamento
  carregandoServicos = signal(false);
  carregandoGit = signal(false);
  carregandoBanco = signal(false);
  carregandoAmbiente = signal(false);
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
    this.carregarEstadoManutencao();
  }

  trocarAba(aba: Aba) {
    this.abaAtiva.set(aba);
    // Carrega dados da aba na primeira visita
    if (aba === 'git' && !this.git()) this.carregarGit();
    if (aba === 'banco') { if (!this.backups()) this.carregarBanco(); this.carregarSyncInfo(); }
    if (aba === 'ambiente' && !this.configSgi()) this.carregarAmbiente();
    if (aba === 'releases' && !this.releases()) this.carregarReleases();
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
    // Carrega status rico (novo endpoint /git/status) e mantém o simples para a aba Infra
    this.http.get<StatusGitRico>(`${API}/git/status`).subscribe({
      next: (d) => {
        this.statusGitRico.set(d);
        // Converte para o formato simples usado na aba Infraestrutura
        this.git.set({
          projeto: { commit: d.projeto.commit_curto, modificacoes: d.projeto.status_texto },
          vault: { commit: d.vault.commit_curto, modificacoes: d.vault.status_texto },
        });
      },
      complete: () => this.carregandoGit.set(false),
    });
    // Carrega log de commits para cada repo
    for (const repo of ['projeto', 'vault'] as const) {
      this.http.get<{ commits: CommitInfo[] }>(`${API}/git/log?repo=${repo}&limite=10`).subscribe({
        next: (d) => this.logGit.update(l => ({ ...l, [repo]: d.commits })),
      });
    }
  }

  compararComParceiro(parceiroId: number) {
    this.parceiroSelecionado.set(parceiroId);
    this.comparacaoGit.set(null);
    this.acaoEmAndamento.set('git:comparar');
    this.http.get<ComparacaoGit>(`${API}/git/comparar/${parceiroId}`).subscribe({
      next: (d) => this.comparacaoGit.set(d),
      error: (err) => this.dialogos.mostrarErro(err, 'Falha na comparação'),
      complete: () => this.acaoEmAndamento.set(null),
    });
  }

  async marcarDeploy(repo: 'projeto' | 'vault') {
    const confirmado = await this.dialogos.confirmar({
      titulo: `Marcar deploy de "${repo}"?`,
      mensagem: `O commit atual de /${repo} será registrado como baseline do último deploy. Use após concluir um deploy manual.`,
      rotuloConfirmar: 'Marcar',
    });
    if (!confirmado) return;
    this.acaoEmAndamento.set(`git:marcar:${repo}`);
    this.http.post<{ mensagem: string }>(`${API}/git/marcar-deploy`, { repo }).subscribe({
      next: (d) => { this.dialogos.avisar('Registrado', d.mensagem); this.carregarGit(); },
      error: (err) => this.dialogos.mostrarErro(err, 'Falha ao marcar deploy'),
      complete: () => this.acaoEmAndamento.set(null),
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

  // ---- Releases ----

  carregarReleases() {
    this.carregandoReleases.set(true);
    this.http.get<{ releases: Release[] }>(`${API}/releases`).subscribe({
      next: (d) => this.releases.set(d.releases),
      complete: () => this.carregandoReleases.set(false),
    });
  }

  abrirRelease(id: number) {
    this.pipelineAtivo.set(null);
    this._pararPollingPipeline();
    this.http.get<ReleaseDetalhe>(`${API}/releases/${id}`).subscribe({
      next: (d) => {
        this.releaseAtiva.set(d);
        // Retoma polling se pipeline estiver em andamento
        if (d.estado === 'em_validacao_ci' && d.revisoes[0]) {
          this._iniciarPollingPipeline(d.revisoes[0].id);
        }
      },
    });
  }

  criarRelease() {
    const f = this.novaReleaseForm;
    if (!f.titulo.trim()) { this.dialogos.avisar('Campo obrigatório', 'Informe o título da release.'); return; }
    this.http.post<Release>(`${API}/releases`, f).subscribe({
      next: (r) => {
        this.mostrarFormRelease.set(false);
        this.novaReleaseForm = { titulo: '', descricao_objetivo: '' };
        this.carregarReleases();
        this.abrirRelease(r.id);
      },
      error: (err) => this.dialogos.mostrarErro(err, 'Falha ao criar release'),
    });
  }

  submeterRelease(id: number) {
    this.http.post(`${API}/releases/${id}/submeter`, {}).subscribe({
      next: () => this.abrirRelease(id),
      error: (err) => this.dialogos.mostrarErro(err, 'Falha ao submeter'),
    });
  }

  iniciarPipeline(releaseId: number) {
    this.http.post<{ pipeline_id: number; revisao_id: number }>(`${API}/releases/${releaseId}/pipeline`, {}).subscribe({
      next: (d) => {
        this.abrirRelease(releaseId);
        this._iniciarPollingPipeline(d.revisao_id);
      },
      error: (err) => this.dialogos.mostrarErro(err, 'Falha ao iniciar pipeline'),
    });
  }

  _iniciarPollingPipeline(revisaoId: number) {
    this._pararPollingPipeline();
    const buscar = () => {
      this.http.get<Pipeline>(`${API}/releases/pipeline/${revisaoId}/log`).subscribe({
        next: (p) => {
          this.pipelineAtivo.set(p);
          if (p.estado !== 'em_andamento') this._pararPollingPipeline();
        },
      });
    };
    buscar();
    this._pipelineTimer = setInterval(buscar, 2000);
  }

  _pararPollingPipeline() {
    if (this._pipelineTimer !== null) {
      clearInterval(this._pipelineTimer);
      this._pipelineTimer = null;
    }
  }

  adicionarAprovador() {
    const uid = this.novoAprovadorId().trim();
    if (!uid || !this.releaseAtiva()) return;
    const atual = this.releaseAtiva()!.aprovadores.map(a => ({ usuario_id: a.usuario_id, usuario_nome: a.usuario_nome, papel: a.papel }));
    if (atual.some(a => a.usuario_id === uid)) { this.dialogos.avisar('Duplicado', 'Aprovador já adicionado.'); return; }
    const novos = [...atual, { usuario_id: uid, usuario_nome: uid, papel: 'aprovador' }];
    this.http.post(`${API}/releases/${this.releaseAtiva()!.id}/aprovadores`, { aprovadores: novos }).subscribe({
      next: () => { this.novoAprovadorId.set(''); this.abrirRelease(this.releaseAtiva()!.id); },
      error: (err) => this.dialogos.mostrarErro(err, 'Falha ao adicionar aprovador'),
    });
  }

  manifestar(revisaoId: number) {
    const f = this.manifestacaoForm;
    if (!f.usuario_id.trim()) { this.dialogos.avisar('Campo obrigatório', 'Informe o ID do aprovador.'); return; }
    if (f.decisao === 'reprovado' && !f.justificativa.trim()) {
      this.dialogos.avisar('Justificativa obrigatória', 'Reprovação exige justificativa.'); return;
    }
    this.http.post(`${API}/releases/revisoes/${revisaoId}/manifestar`, f).subscribe({
      next: (d: any) => {
        this.mostrarFormManifestacao.set(false);
        this.manifestacaoForm = { usuario_id: '', decisao: 'aprovado', justificativa: '' };
        this.releaseAtiva.set(d);
        this.carregarReleases();
      },
      error: (err) => this.dialogos.mostrarErro(err, 'Falha ao manifestar'),
    });
  }

  async cancelarRelease(id: number) {
    const ok = await this.dialogos.confirmar({
      titulo: 'Cancelar release?', mensagem: 'Essa ação não pode ser desfeita.', rotuloConfirmar: 'Cancelar', perigo: true,
    });
    if (!ok) return;
    this.http.delete(`${API}/releases/${id}`).subscribe({
      next: () => { this.releaseAtiva.set(null); this.carregarReleases(); },
      error: (err) => this.dialogos.mostrarErro(err, 'Falha ao cancelar'),
    });
  }

  estadoBadge(estado: string): string {
    const mapa: Record<string, string> = {
      rascunho: 'em-andamento', em_preparacao: 'em-andamento', em_validacao_ci: 'alerta',
      falha_ci: 'cancelado', em_correcao: 'alerta', aguardando_aprovacao: 'info',
      reprovada: 'cancelado', autorizada: 'resolvido', cancelada: 'cancelado',
      obsoleta: 'cancelado', implantada: 'resolvido', agendada: 'info',
    };
    return mapa[estado] ?? 'em-andamento';
  }

  // ---- Banco / Sync ----

  carregarSyncInfo() {
    this.http.get<{ homologacao: boolean }>(`${API}/banco/ambiente`).subscribe({
      next: (d) => this.eHomologacao.set(d.homologacao),
    });
    this.http.get<{ sincronizacoes: SincronizacaoBanco[] }>(`${API}/banco/sincronizacoes`).subscribe({
      next: (d) => this.sincronizacoes.set(d.sincronizacoes),
    });
  }

  async iniciarSync() {
    // Pega o primeiro parceiro de produção (lista de servidores já carregada pela aba Ambiente)
    const parceiros = this.servidores() ?? [];
    const prod = parceiros.find((p) => p.modo === 'producao' && p.ativo);
    if (!prod) {
      this.dialogos.mostrarErro(null, 'Nenhum servidor de produção cadastrado na aba Ambiente.');
      return;
    }
    const ok = await this.dialogos.confirmar({
      titulo: `Sincronizar banco com ${prod.nome}?`,
      mensagem:
        `O banco do HOMOLOG será SOBRESCRITO com os dados de PRODUÇÃO (${prod.ip}).\n` +
        `Todos os usuários serão desconectados. O SGI será reiniciado ao final.\n\n` +
        `O setup.db (releases, aprovações) NÃO é afetado.`,
      rotuloConfirmar: 'Sobrescrever homolog', perigo: true,
    });
    if (!ok) return;
    this.http.post<{ sync_id: number }>(
      `${API}/banco/sincronizar`,
      { parceiro_id: prod.id, confirmado: true }
    ).subscribe({
      next: (d) => { this._iniciarPollingSync(d.sync_id); this.carregarSyncInfo(); },
      error: (err) => this.dialogos.mostrarErro(err, 'Falha ao iniciar sincronização'),
    });
  }

  _iniciarPollingSync(syncId: number) {
    this._pararPollingSync();
    const buscar = () => {
      this.http.get<SincronizacaoDetalhe>(`${API}/banco/sincronizacoes/${syncId}`).subscribe({
        next: (d) => {
          this.syncAtiva.set(d);
          if (d.estado !== 'em_andamento') { this._pararPollingSync(); this.carregarSyncInfo(); }
        },
      });
    };
    buscar();
    this._syncTimer = setInterval(buscar, 2000);
  }

  _pararPollingSync() {
    if (this._syncTimer !== null) { clearInterval(this._syncTimer); this._syncTimer = null; }
  }

  // ---- Deploy ----

  carregarEstadoManutencao() {
    this.http.get<EstadoManutencao>(`${API}/deploy/manutencao`).subscribe({
      next: (d) => this.estadoManutencaoSetup.set(d),
    });
  }

  async ativarManutencao() {
    const ok = await this.dialogos.confirmar({
      titulo: 'Ativar modo de manutenção?',
      mensagem: 'O sistema ficará inacessível para os usuários até ser desativado.',
      rotuloConfirmar: 'Ativar', perigo: true,
    });
    if (!ok) return;
    this.http.post(`${API}/deploy/manutencao/ativar`, {}).subscribe({
      next: () => this.carregarEstadoManutencao(),
      error: (err) => this.dialogos.mostrarErro(err, 'Falha'),
    });
  }

  desativarManutencao() {
    this.http.post(`${API}/deploy/manutencao/desativar`, {}).subscribe({
      next: () => this.carregarEstadoManutencao(),
      error: (err) => this.dialogos.mostrarErro(err, 'Falha'),
    });
  }

  async implantar(releaseId: number) {
    const ok = await this.dialogos.confirmar({
      titulo: 'Implantar release?',
      mensagem: `O sistema entrará em modo de manutenção. Modalidade: ${this.modalidadeDeploy()}.\nO rollback é automático em caso de falha.`,
      rotuloConfirmar: 'Implantar',
    });
    if (!ok) return;
    this.http.post<{ implantacao_id: number }>(
      `${API}/deploy/${releaseId}`,
      { modalidade: this.modalidadeDeploy(), acionado_por: 'admin' }
    ).subscribe({
      next: (d) => { this._iniciarPollingDeploy(d.implantacao_id); this.abrirRelease(releaseId); },
      error: (err) => this.dialogos.mostrarErro(err, 'Falha ao iniciar deploy'),
    });
  }

  _iniciarPollingDeploy(implantacaoId: number) {
    this._pararPollingDeploy();
    const buscar = () => {
      this.http.get<ImplantacaoDetalhe>(`${API}/deploy/implantacoes/${implantacaoId}`).subscribe({
        next: (d) => {
          this.implantacaoAtiva.set(d);
          if (!['em_andamento', 'iniciada'].includes(d.estado)) this._pararPollingDeploy();
        },
      });
    };
    buscar();
    this._deployTimer = setInterval(buscar, 2000);
  }

  _pararPollingDeploy() {
    if (this._deployTimer !== null) { clearInterval(this._deployTimer); this._deployTimer = null; }
  }

  findManifestacao(revisao: RevisaoRelease, usuarioId: string) {
    return revisao?.manifestacoes?.find(m => m.usuario_id === usuarioId) ?? null;
  }

  gitRepos(sg: StatusGitRico) {
    return [
      { nome: '/projeto', repo: 'projeto' as const, ...sg.projeto },
      { nome: '/vault', repo: 'vault' as const, ...sg.vault },
    ];
  }

  camposCfg(cfg: ConfiguracaoSgi) {
    return Object.entries(cfg.campos).map(([chave, valor]) => ({ chave, valor }));
  }

  gitLista(g: StatusGit) {
    return [
      { nome: '/projeto', commit: g.projeto?.commit ?? '?', modificacoes: g.projeto?.modificacoes ?? '' },
      { nome: '/vault', commit: g.vault?.commit ?? '?', modificacoes: g.vault?.modificacoes ?? '' },
    ];
  }

  // ---- Ambiente ----

  carregarAmbiente() {
    this.carregandoAmbiente.set(true);
    this.http.get<ConfiguracaoSgi>(`${API}/ambiente/configuracao`).subscribe({
      next: (d) => this.configSgi.set(d),
      complete: () => this.carregandoAmbiente.set(false),
    });
    this.http.get<{ servidores: ServidorParceiro[] }>(`${API}/ambiente/servidores`).subscribe({
      next: (d) => this.servidores.set(d.servidores),
    });
  }

  async alterarCampoEnv(chave: string, valorAtual: string) {
    const confirmado = await this.dialogos.confirmar({
      titulo: `Alterar ${chave}?`,
      mensagem: `O SGI será reiniciado automaticamente após a alteração.`,
      rotuloConfirmar: 'Alterar e reiniciar',
    });
    if (!confirmado) return;
    const novoValor = prompt(`Novo valor para ${chave}:`, valorAtual);
    if (novoValor === null) return;
    this.acaoEmAndamento.set(`env:${chave}`);
    this.http.patch<{ mensagem: string }>(`${API}/ambiente/configuracao`, { chave, valor: novoValor }).subscribe({
      next: (d) => { this.dialogos.avisar('Configuração salva', d.mensagem); this.carregarAmbiente(); },
      error: (err) => this.dialogos.mostrarErro(err, `Falha ao alterar ${chave}`),
      complete: () => this.acaoEmAndamento.set(null),
    });
  }

  verificarSsh(id: number) {
    this.acaoEmAndamento.set(`ssh:${id}`);
    this.http.post<{ ok: boolean; mensagem: string }>(`${API}/ambiente/servidores/${id}/verificar-ssh`, {}).subscribe({
      next: () => this.carregarAmbiente(),
      error: (err) => this.dialogos.mostrarErro(err, 'Falha ao testar SSH'),
      complete: () => this.acaoEmAndamento.set(null),
    });
  }

  async removerServidor(id: number) {
    const confirmado = await this.dialogos.confirmar({
      titulo: 'Remover servidor?',
      mensagem: 'O servidor parceiro será desativado.',
      rotuloConfirmar: 'Remover',
      perigo: true,
    });
    if (!confirmado) return;
    this.http.delete(`${API}/ambiente/servidores/${id}`).subscribe({
      next: () => this.carregarAmbiente(),
      error: (err) => this.dialogos.mostrarErro(err, 'Falha ao remover'),
    });
  }

  salvarNovoServidor() {
    const s = this.novoServidorForm;
    if (!s.ip || !s.usuario_ssh || !s.nome) {
      this.dialogos.avisar('Campos obrigatórios', 'Preencha nome, IP e usuário SSH.');
      return;
    }
    this.http.post<ServidorParceiro>(`${API}/ambiente/servidores`, {
      nome: s.nome, ip: s.ip, usuario_ssh: s.usuario_ssh,
      path_projeto: s.path_projeto || '/home/administrador/projeto',
      path_vault: s.path_vault || '/home/administrador/vault',
      modo: s.modo || 'homologacao',
    }).subscribe({
      next: () => {
        this.mostrarFormServidor.set(false);
        this.novoServidorForm = { modo: 'homologacao' };
        this.carregarAmbiente();
      },
      error: (err) => this.dialogos.mostrarErro(err, 'Falha ao registrar servidor'),
    });
  }
}
