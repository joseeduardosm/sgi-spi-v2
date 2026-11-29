import { Component, computed, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink, ActivatedRoute, Router } from '@angular/router';

import { EsqueletoComponent } from '../../../shared/componentes/esqueleto/esqueleto.component';
import { CampoEscolhaComponent, OpcaoEscolha } from '../../../shared/componentes/campo-escolha/campo-escolha.component';
import { SeletorCorComponent } from '../../../shared/componentes/seletor-cor/seletor-cor.component';
import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { classeMarcador, PALETA_MARCADORES } from '../../tarefas/marcadores.paleta';
import { ChamadosApiService } from '../chamados-api.service';
import {
  CampoLeitura, CategoriaItil, GravacaoCampo, GravacaoMarcadorChamado, GravacaoServico,
  MarcadorChamadoAdmin, ROTULOS_PRIORIDADE, ROTULOS_TIPO_CAMPO, ROTULOS_UNIDADE,
  Servico, SetorResumo, Sla, TipoCampo,
} from '../chamados.models';

type Aba = 'dados' | 'campos' | 'marcadores';

function servicoVazio(): GravacaoServico {
  return {
    nome: '', pai_id: null, ativa: true, visivel_solicitante: true, permite_incidente: true, permite_requisicao: true,
    setor_id: null, responsavel_id: null, sla_tto_id: null, sla_ttr_id: null, prioridade_padrao: null,
    perguntar_impedindo: true, sigilosa: false, exige_patrimonio: false, ordem: 0, categoria_itil_id: null,
    setores_permitidos: [],
  };
}

function campoVazio(): GravacaoCampo {
  return { rotulo: '', tipo: 'texto', obrigatorio: false, dado_pessoal: false, ajuda: null, opcoes: null, condicao: null, ordem: 0, ativo: true };
}

@Component({
  selector: 'app-servico-detalhe',
  standalone: true,
  imports: [RouterLink, FormsModule, EsqueletoComponent, CampoEscolhaComponent, SeletorCorComponent],
  template: `
    <div class="modulo-chamados">
      <div class="cabecalho-secao-params">
        <a routerLink="/chamados/parametros/servicos" class="link-voltar-params">← Serviços</a>
      </div>
      <section class="painel-gestao protocolo">
        <div class="barra-lista-params">
          <h2>{{ editandoId() ? 'Editar serviço' : 'Novo serviço' }}</h2>
          @if (editandoId()) {
            <button type="button" class="acao-perigo acao-pequena" (click)="excluir()">Excluir</button>
          }
        </div>

        <!-- Abas Dados | Campos | Marcadores (Campos e Marcadores só aparecem se o serviço já existe) -->
        @if (editandoId()) {
          <div class="abas-detalhe-params">
            <button type="button" [class.ativa]="aba() === 'dados'" (click)="aba.set('dados')">Dados</button>
            <button type="button" [class.ativa]="aba() === 'campos'" (click)="aba.set('campos')">Campos adicionais</button>
            <button type="button" [class.ativa]="aba() === 'marcadores'" (click)="aba.set('marcadores')">Marcadores</button>
          </div>
        }

        @if (carregando()) {
          <app-esqueleto tipo="formulario" [linhas]="6" />
        } @else {

          <!-- ABA: DADOS -->
          @if (aba() === 'dados') {
            <form class="grade-formulario form-detalhe-params" (ngSubmit)="salvar()" #fc="ngForm">
              <div>
                <label for="pc-nome">Nome do serviço</label>
                <input id="pc-nome" name="nome" required maxlength="150" [(ngModel)]="categoria.nome" />
              </div>
              <div>
                <label for="pc-pai">Dentro de</label>
                <app-campo-escolha idCampo="pc-pai" name="pai" [opcoes]="opCategorias()" vazio="Nenhum (serviço principal)" [excluir]="editandoId() ?? undefined" [(ngModel)]="categoria.pai_id" />
              </div>
              <div>
                <label for="pc-setor">Setor responsável</label>
                <app-campo-escolha idCampo="pc-setor" name="setor" [opcoes]="opSetores()" [vazio]="categoria.pai_id ? 'Herdar do serviço de cima' : 'Escolha o setor'" [(ngModel)]="categoria.setor_id" />
              </div>
              <div>
                <label for="pc-prioridade">Prioridade padrão</label>
                <app-campo-escolha idCampo="pc-prioridade" name="prioridade" [opcoes]="opPrioridades" [vazio]="categoria.pai_id ? 'Herdar' : 'Normal'" [(ngModel)]="categoria.prioridade_padrao" />
              </div>
              <div>
                <label for="pc-tto">SLA de atendimento</label>
                <app-campo-escolha idCampo="pc-tto" name="tto" [opcoes]="opSlasTto()" [vazio]="categoria.pai_id ? 'Herdar' : 'Sem prazo'" [(ngModel)]="categoria.sla_tto_id" />
              </div>
              <div>
                <label for="pc-ttr">SLA de solução</label>
                <app-campo-escolha idCampo="pc-ttr" name="ttr" [opcoes]="opSlasTtr()" [vazio]="categoria.pai_id ? 'Herdar' : 'Sem prazo'" [(ngModel)]="categoria.sla_ttr_id" />
              </div>
              <div class="ocupa-duas">
                <label for="pc-itil">Categoria ITIL do chamado</label>
                <app-campo-escolha idCampo="pc-itil" name="itil" [opcoes]="opItilAtivas()" [vazio]="categoria.pai_id ? 'Herdar do serviço de cima (ou pendente)' : 'Pendente: o técnico classifica'" [(ngModel)]="categoria.categoria_itil_id" />
                <small class="dica-formulario">O chamado aberto neste serviço já nasce com esta classificação técnica.</small>
              </div>
              <div class="ocupa-duas">
                <label for="pc-quem">Quem pode escolher este serviço</label>
                <app-campo-escolha idCampo="pc-quem" name="quem" [opcoes]="opQuemEscolhe" [ngModel]="quemEscolhe" (ngModelChange)="trocarQuemEscolhe($event)" />
                <small class="dica-formulario">{{ dicaQuemEscolhe() }}</small>
                @if (quemEscolhe === 'setores') {
                  @if (categoria.setores_permitidos.length) {
                    <ul class="fichas-setores" aria-label="Setores que podem escolher">
                      @for (id of categoria.setores_permitidos; track id) {
                        <li>{{ nomeSetor(id) }}<button type="button" [attr.aria-label]="'Tirar ' + nomeSetor(id)" (click)="tirarSetor(id)">×</button></li>
                      }
                    </ul>
                  }
                  <label for="pc-quem-setor">Acrescentar setor</label>
                  <app-campo-escolha idCampo="pc-quem-setor" name="quem-setor" placeholder="Digite o nome do setor (ex.: CGP)"
                    [opcoes]="opSetoresNaoPermitidos()" [ngModel]="null" (ngModelChange)="acrescentarSetor($event)" />
                }
              </div>
              <div class="ocupa-duas">
                <label class="linha-caixa"><input type="checkbox" name="ativa" [(ngModel)]="categoria.ativa" /> Em uso</label>
                <small class="dica-formulario">Desmarcada, ninguém abre chamado novo aqui; os antigos continuam.</small>
                <label class="linha-caixa"><input type="checkbox" name="impedindo" [(ngModel)]="categoria.perguntar_impedindo" /> Perguntar "Isso está te impedindo de trabalhar?"</label>
                <small class="dica-formulario">Se a pessoa responder sim, a prioridade sobe um nível.</small>
                <label class="linha-caixa"><input type="checkbox" name="sigilosa" [(ngModel)]="categoria.sigilosa" /> Serviço sigiloso</label>
                <label class="linha-caixa"><input type="checkbox" name="exige_patrimonio" [(ngModel)]="categoria.exige_patrimonio" /> Exige vínculo com bem patrimonial (bloqueia resolver sem bem vinculado)</label>
                <small class="dica-formulario">Só quem pediu e a equipe que atende leem o título e a descrição; no painel aparece "Chamado sigiloso".</small>
              </div>
              <div class="ocupa-duas acoes-detalhe-params">
                <button type="submit" class="acao-primaria" [class.carregando]="salvando()" [disabled]="fc.invalid || salvando()">
                  {{ editandoId() ? 'Salvar serviço' : 'Criar serviço' }}
                </button>
              </div>
            </form>
          }

          <!-- ABA: CAMPOS ADICIONAIS -->
          @if (aba() === 'campos') {
            <div class="form-detalhe-params">
              <p class="dica-formulario">Perguntas extras na abertura de chamados deste serviço e dos subserviços.</p>
              @if (campos().length) {
                <div class="tabela-gestao-envoltorio">
                  <table class="tabela-gestao">
                    <thead><tr><th>Campo</th><th>Tipo</th><th>Regras</th><th></th></tr></thead>
                    <tbody>
                      @for (f of campos(); track f.id) {
                        <tr>
                          <td><strong>{{ f.rotulo }}</strong>@if (!f.ativo) { <span class="selo-status" data-chamado="neutro">Inativo</span> }</td>
                          <td>{{ rotuloTipo(f.tipo) }}@if (f.opcoes?.length) { <br /><small>{{ f.opcoes!.join(' · ') }}</small> }</td>
                          <td>{{ f.obrigatorio ? 'Obrigatório' : 'Opcional' }}
                            @if (f.dado_pessoal) { · <span class="selo-status" data-chamado="alerta">Dado pessoal</span> }
                            @if (f.condicao) { <br /><small>Só se "{{ rotuloCampo(f.condicao.campo_id) }}" = {{ f.condicao.igual }}</small> }
                          </td>
                          <td><div class="botoes-linha">
                            <button type="button" class="acao-secundaria acao-pequena" (click)="editarCampo(f)">Editar</button>
                            <button type="button" class="acao-perigo acao-pequena" (click)="excluirCampo(f)">Excluir</button>
                          </div></td>
                        </tr>
                      }
                    </tbody>
                  </table>
                </div>
              }
              <form class="grade-formulario" (ngSubmit)="salvarCampo()" #fcampo="ngForm">
                <div>
                  <label for="pcf-rotulo">{{ editandoCampoId() ? 'Alterar campo' : 'Novo campo' }}</label>
                  <input id="pcf-rotulo" name="rotulo" required maxlength="150" placeholder="Ex.: Ramal" [(ngModel)]="campo.rotulo" />
                </div>
                <div>
                  <label for="pcf-tipo">Tipo</label>
                  <app-campo-escolha idCampo="pcf-tipo" name="tipo" [opcoes]="opTiposCampo" [(ngModel)]="campo.tipo" />
                </div>
                @if (campo.tipo === 'lista') {
                  <div class="ocupa-duas">
                    <label for="pcf-opcoes">Opções (uma por linha)</label>
                    <textarea id="pcf-opcoes" name="opcoes" rows="3" [(ngModel)]="opcoesTexto"></textarea>
                  </div>
                }
                <div>
                  <label for="pcf-ajuda">Ajuda <small>(opcional)</small></label>
                  <input id="pcf-ajuda" name="ajuda" maxlength="300" [(ngModel)]="campo.ajuda" />
                </div>
                <div>
                  <label for="pcf-cond">Mostrar só se <small>(opcional)</small></label>
                  <app-campo-escolha idCampo="pcf-cond" name="cond" [opcoes]="opCampos()" vazio="Sempre mostrar"
                    [excluir]="editandoCampoId() ?? undefined" [(ngModel)]="condicaoCampoId" />
                </div>
                @if (condicaoCampoId) {
                  <div>
                    <label for="pcf-igual">for igual a</label>
                    <input id="pcf-igual" name="igual" required maxlength="150" placeholder="Ex.: Sim" [(ngModel)]="condicaoIgual" />
                  </div>
                }
                <div class="ocupa-duas">
                  <label class="linha-caixa"><input type="checkbox" name="obrigatorio" [(ngModel)]="campo.obrigatorio" /> Obrigatório</label>
                  <label class="linha-caixa"><input type="checkbox" name="pessoal" [(ngModel)]="campo.dado_pessoal" /> Dado pessoal (CPF, RG, telefone pessoal: aparece mascarado)</label>
                  <label class="linha-caixa"><input type="checkbox" name="campo-ativo" [(ngModel)]="campo.ativo" /> Ativo</label>
                </div>
                <div class="ocupa-duas acoes-formulario">
                  @if (editandoCampoId()) { <button type="button" class="acao-secundaria" (click)="novoCampo()">Cancelar edição</button> }
                  <button type="submit" class="acao-primaria" [class.carregando]="salvando()" [disabled]="fcampo.invalid || salvando()">
                    {{ editandoCampoId() ? 'Salvar campo' : 'Criar campo' }}
                  </button>
                </div>
              </form>
            </div>
          }

          <!-- ABA: MARCADORES -->
          @if (aba() === 'marcadores') {
            <div class="form-detalhe-params">
              <p class="dica-formulario">Badges coloridos que aparecem no painel ao vivo. O marcador padrão é aplicado automaticamente quando o chamado é aberto.</p>
              @if (marcadores().length) {
                <div class="tabela-gestao-envoltorio">
                  <table class="tabela-gestao">
                    <thead><tr><th>Marcador</th><th>Padrão</th><th></th></tr></thead>
                    <tbody>
                      @for (m of marcadores(); track m.id) {
                        <tr>
                          <td><span [class]="classeMarcador(m.cor_indice)">{{ m.nome }}</span></td>
                          <td>{{ m.padrao ? 'Sim' : '—' }}</td>
                          <td><div class="botoes-linha">
                            <button type="button" class="acao-secundaria acao-pequena" (click)="editarMarcador(m)">Editar</button>
                            <button type="button" class="acao-perigo acao-pequena" (click)="excluirMarcador(m)">Excluir</button>
                          </div></td>
                        </tr>
                      }
                    </tbody>
                  </table>
                </div>
              }
              <form class="grade-formulario" (ngSubmit)="salvarMarcador()" #fmarcador="ngForm">
                <div>
                  <label for="pm-nome">{{ editandoMarcadorId() ? 'Alterar marcador' : 'Novo marcador' }}</label>
                  <input id="pm-nome" name="pm-nome" required maxlength="120" [(ngModel)]="marcador.nome" />
                </div>
                <div class="ocupa-duas">
                  <label>Cor</label>
                  <app-seletor-cor [cores]="coresSeletor" [valor]="marcador.cor_indice" (escolher)="marcador.cor_indice = $event" />
                </div>
                <div class="ocupa-duas">
                  <label class="linha-caixa">
                    <input type="checkbox" name="pm-padrao" [(ngModel)]="marcador.padrao" /> Marcador padrão (aplicado automaticamente ao abrir)
                  </label>
                </div>
                <div class="ocupa-duas acoes-formulario">
                  @if (editandoMarcadorId()) { <button type="button" class="acao-secundaria" (click)="novoMarcador()">Cancelar edição</button> }
                  <button type="submit" class="acao-primaria" [class.carregando]="salvando()" [disabled]="fmarcador.invalid || salvando()">
                    {{ editandoMarcadorId() ? 'Salvar marcador' : 'Criar marcador' }}
                  </button>
                </div>
              </form>
            </div>
          }
        }
      </section>
    </div>
  `,
})
export class ServicoDetalheComponent implements OnInit {
  private readonly api = inject(ChamadosApiService);
  private readonly rota = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly dialogos = inject(DialogosService);

  protected readonly editandoId = signal<string | null>(null);
  protected readonly carregando = signal(true);
  protected readonly salvando = signal(false);
  protected readonly aba = signal<Aba>('dados');

  // --- Dados do serviço ---
  protected categoria: GravacaoServico = servicoVazio();
  protected quemEscolhe: 'todos' | 'equipe' | 'setores' = 'todos';

  // --- Campos adicionais ---
  protected readonly campos = signal<CampoLeitura[]>([]);
  protected readonly editandoCampoId = signal<string | null>(null);
  protected campo: GravacaoCampo = campoVazio();
  protected opcoesTexto = '';
  protected condicaoCampoId: string | null = null;
  protected condicaoIgual = '';

  // --- Marcadores ---
  protected readonly marcadores = signal<MarcadorChamadoAdmin[]>([]);
  protected readonly editandoMarcadorId = signal<string | null>(null);
  protected marcador: GravacaoMarcadorChamado = { nome: '', cor_indice: 0, ordem: 0, padrao: false };
  protected readonly classeMarcador = classeMarcador;
  protected readonly coresSeletor = PALETA_MARCADORES.map((c, i) => ({ cor: c.borda, rotulo: 'Cor ' + (i + 1) }));

  // --- Dados auxiliares ---
  private readonly servicos = signal<Servico[]>([]);
  private readonly setores = signal<SetorResumo[]>([]);
  private readonly slas = signal<Sla[]>([]);
  private readonly categoriasItil = signal<CategoriaItil[]>([]);

  protected readonly opCategorias = computed<OpcaoEscolha[]>(() => this.servicos().map((c) => ({ valor: c.id, rotulo: c.caminho })));
  protected readonly opSetores = computed<OpcaoEscolha[]>(() => this.setores().map((s) => ({ valor: s.id, rotulo: s.caminho || s.nome })));
  protected readonly opSlasTto = computed<OpcaoEscolha[]>(() =>
    this.slas().filter((s) => s.tipo === 'tto' && s.ativo).map((s) => ({ valor: s.id, rotulo: `${s.nome} (${s.tempo} ${ROTULOS_UNIDADE[s.unidade]})` })));
  protected readonly opSlasTtr = computed<OpcaoEscolha[]>(() =>
    this.slas().filter((s) => s.tipo === 'ttr' && s.ativo).map((s) => ({ valor: s.id, rotulo: `${s.nome} (${s.tempo} ${ROTULOS_UNIDADE[s.unidade]})` })));
  protected readonly opItilAtivas = computed<OpcaoEscolha[]>(() => this.categoriasItil().filter((i) => i.ativa).map((i) => ({ valor: i.id, rotulo: i.caminho })));
  protected readonly opCampos = computed<OpcaoEscolha[]>(() => this.campos().map((f) => ({ valor: f.id, rotulo: f.rotulo })));

  protected readonly opPrioridades: OpcaoEscolha[] = (Object.entries(ROTULOS_PRIORIDADE) as [string, string][]).map(([valor, rotulo]) => ({ valor, rotulo }));
  protected readonly opTiposCampo: OpcaoEscolha[] = (Object.entries(ROTULOS_TIPO_CAMPO) as [string, string][]).map(([valor, rotulo]) => ({ valor, rotulo }));
  protected readonly opQuemEscolhe: OpcaoEscolha[] = [
    { valor: 'todos', rotulo: 'Qualquer pessoa' },
    { valor: 'equipe', rotulo: 'Só quem atende (trabalho interno)' },
    { valor: 'setores', rotulo: 'Só estes setores…' },
  ];

  protected opSetoresNaoPermitidos(): OpcaoEscolha[] {
    return this.opSetores().filter((o) => !this.categoria.setores_permitidos.includes(o.valor as number));
  }

  protected dicaQuemEscolhe(): string {
    return { todos: 'Aparece para todo mundo na abertura de chamado.', equipe: 'Só quem atende chamados vê e usa (ex.: trabalho interno da equipe).',
      setores: 'Só os membros dos setores escolhidos (e dos setores abaixo deles) veem e abrem. Ex.: "CGP > Nomeação" só para a CGP.' }[this.quemEscolhe];
  }

  protected trocarQuemEscolhe(valor: 'todos' | 'equipe' | 'setores'): void {
    this.quemEscolhe = valor;
    this.categoria.visivel_solicitante = valor !== 'equipe';
    if (valor !== 'setores') this.categoria.setores_permitidos = [];
  }

  protected acrescentarSetor(id: number | null): void {
    if (id !== null && !this.categoria.setores_permitidos.includes(id)) this.categoria.setores_permitidos = [...this.categoria.setores_permitidos, id];
  }

  protected tirarSetor(id: number): void {
    this.categoria.setores_permitidos = this.categoria.setores_permitidos.filter((x) => x !== id);
  }

  protected nomeSetor(id: number): string {
    return this.opSetores().find((o) => o.valor === id)?.rotulo ?? `Setor ${id}`;
  }

  protected rotuloTipo(tipo: TipoCampo): string {
    return ROTULOS_TIPO_CAMPO[tipo];
  }

  protected rotuloCampo(id: string): string {
    return this.campos().find((f) => f.id === id)?.rotulo ?? 'outro campo';
  }

  ngOnInit(): void {
    // Carrega dados auxiliares em paralelo
    this.api.servicos().subscribe({ next: (s) => this.servicos.set(s) });
    this.api.setores().subscribe({ next: (s) => this.setores.set(s) });
    this.api.slas().subscribe({ next: (s) => this.slas.set(s) });
    this.api.categoriasItil().subscribe({ next: (i) => this.categoriasItil.set(i) });

    const id = this.rota.snapshot.paramMap.get('id');
    if (id) {
      this.api.servicos().subscribe({
        next: (lista) => {
          const item = lista.find((c) => c.id === id);
          if (item) {
            this.editandoId.set(id);
            this.categoria = {
              nome: item.nome, pai_id: item.pai_id, ativa: item.ativa, visivel_solicitante: item.visivel_solicitante,
              permite_incidente: item.permite_incidente, permite_requisicao: item.permite_requisicao,
              setor_id: item.setor_id, responsavel_id: item.responsavel_id, sla_tto_id: item.sla_tto_id, sla_ttr_id: item.sla_ttr_id,
              prioridade_padrao: item.prioridade_padrao, perguntar_impedindo: item.perguntar_impedindo,
              sigilosa: item.sigilosa, exige_patrimonio: item.exige_patrimonio ?? false, ordem: item.ordem,
              categoria_itil_id: item.categoria_itil_id, setores_permitidos: [...(item.setores_permitidos ?? [])],
            };
            this.quemEscolhe = item.setores_permitidos?.length ? 'setores' : item.visivel_solicitante ? 'todos' : 'equipe';
            // Carrega campos e marcadores do serviço
            this.api.camposDoServico(id).subscribe({ next: (c) => this.campos.set(c) });
            this.api.marcadoresDoServico(id).subscribe({ next: (m) => this.marcadores.set(m) });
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
    if (this.quemEscolhe === 'setores' && !this.categoria.setores_permitidos.length) {
      this.dialogos.avisar('Falta o setor', 'Em "Só estes setores", acrescente ao menos um setor (ou escolha "Qualquer pessoa").');
      return;
    }
    this.salvando.set(true);
    this.api.salvarServico(this.editandoId(), this.categoria).subscribe({
      next: () => {
        this.salvando.set(false);
        this.router.navigate(['/chamados/parametros/servicos']);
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
      titulo: `Excluir o serviço "${this.categoria.nome}"?`,
      mensagem: 'Só é possível excluir um serviço sem subserviços e que nunca teve chamado. Não há como desfazer.',
      rotuloConfirmar: 'Excluir serviço', segundos: 3,
    });
    if (!ok) return;
    this.api.excluirServico(id).subscribe({
      next: () => this.router.navigate(['/chamados/parametros/servicos']),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível excluir o serviço'),
    });
  }

  // --- Campos adicionais ---

  protected novoCampo(): void {
    this.campo = campoVazio();
    this.opcoesTexto = '';
    this.condicaoCampoId = null;
    this.condicaoIgual = '';
    this.editandoCampoId.set(null);
  }

  protected editarCampo(f: CampoLeitura): void {
    this.campo = { rotulo: f.rotulo, tipo: f.tipo, obrigatorio: f.obrigatorio, dado_pessoal: f.dado_pessoal, ajuda: f.ajuda, opcoes: f.opcoes, condicao: f.condicao, ordem: f.ordem, ativo: f.ativo };
    this.opcoesTexto = (f.opcoes ?? []).join('\n');
    this.condicaoCampoId = f.condicao?.campo_id ?? null;
    this.condicaoIgual = f.condicao?.igual ?? '';
    this.editandoCampoId.set(f.id);
  }

  protected salvarCampo(): void {
    const servicoId = this.editandoId();
    if (!servicoId) return;
    const dados: GravacaoCampo = {
      ...this.campo,
      opcoes: this.campo.tipo === 'lista' ? this.opcoesTexto.split('\n').map((o) => o.trim()).filter(Boolean) : null,
      condicao: this.condicaoCampoId ? { campo_id: this.condicaoCampoId, igual: this.condicaoIgual.trim() } : null,
      ordem: this.editandoCampoId() ? this.campo.ordem : this.campos().length,
    };
    this.salvando.set(true);
    this.api.salvarCampo(servicoId, this.editandoCampoId(), dados).subscribe({
      next: () => {
        this.salvando.set(false);
        this.novoCampo();
        this.api.camposDoServico(servicoId).subscribe({ next: (c) => this.campos.set(c) });
      },
      error: (e) => {
        this.salvando.set(false);
        this.dialogos.mostrarErro(e, 'Não foi possível salvar');
      },
    });
  }

  protected async excluirCampo(f: CampoLeitura): Promise<void> {
    const servicoId = this.editandoId();
    if (!servicoId) return;
    const ok = await this.dialogos.confirmar({
      titulo: `Excluir o campo "${f.rotulo}"?`,
      mensagem: 'Só é possível excluir um campo que nenhum chamado respondeu. Não há como desfazer.',
      rotuloConfirmar: 'Excluir campo', segundos: 3,
    });
    if (!ok) return;
    this.api.excluirCampo(servicoId, f.id).subscribe({
      next: () => {
        if (this.editandoCampoId() === f.id) this.novoCampo();
        this.api.camposDoServico(servicoId).subscribe({ next: (c) => this.campos.set(c) });
      },
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível excluir o campo'),
    });
  }

  // --- Marcadores ---

  protected novoMarcador(): void {
    this.marcador = { nome: '', cor_indice: 0, ordem: this.marcadores().length, padrao: false };
    this.editandoMarcadorId.set(null);
  }

  protected editarMarcador(m: MarcadorChamadoAdmin): void {
    this.marcador = { nome: m.nome, cor_indice: m.cor_indice, ordem: m.ordem, padrao: m.padrao };
    this.editandoMarcadorId.set(m.id);
  }

  protected salvarMarcador(): void {
    const servicoId = this.editandoId();
    if (!servicoId) return;
    this.salvando.set(true);
    this.api.salvarMarcador(servicoId, this.editandoMarcadorId(), this.marcador).subscribe({
      next: () => {
        this.salvando.set(false);
        this.novoMarcador();
        this.api.marcadoresDoServico(servicoId).subscribe({ next: (m) => this.marcadores.set(m) });
      },
      error: (e) => {
        this.salvando.set(false);
        this.dialogos.mostrarErro(e, 'Não foi possível salvar');
      },
    });
  }

  protected async excluirMarcador(m: MarcadorChamadoAdmin): Promise<void> {
    const servicoId = this.editandoId();
    if (!servicoId) return;
    const ok = await this.dialogos.confirmar({
      titulo: `Excluir o marcador "${m.nome}"?`,
      mensagem: 'Os chamados que têm este marcador perdem o vínculo.',
      rotuloConfirmar: 'Excluir', segundos: 2,
    });
    if (!ok) return;
    this.api.excluirMarcador(servicoId, m.id).subscribe({
      next: () => {
        if (this.editandoMarcadorId() === m.id) this.novoMarcador();
        this.api.marcadoresDoServico(servicoId).subscribe({ next: (m2) => this.marcadores.set(m2) });
      },
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível excluir o marcador'),
    });
  }
}
