// Criado por José Eduardo Santana Martins
// Este arquivo serve para a tela de Processos SEI do Protocolo: visão em cartões, lista e painel por unidade.

import { Component, computed, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';

import { AcessoService } from '../../core/acesso/acesso.service';
import { DialogosService } from '../../shared/servicos/dialogos.service';
import { CabecalhoProtocoloComponent } from './cabecalho-protocolo.component';
import { ProtocoloApiService } from './protocolo-api.service';
import { MesPainelSEI, PainelSEI, ParametrosProtocolo, ProcessoSEI, UnidadeSEI } from './protocolo.models';

const MESES = ['Jan', 'Fev', 'Mar', 'Abr', 'Mai', 'Jun', 'Jul', 'Ago', 'Set', 'Out', 'Nov', 'Dez'];

type Visao = 'cartoes' | 'lista' | 'painel';
type Coluna = 'numero' | 'data' | 'assunto' | 'sigla' | 'nome_unidade';
type JanelaFormulario = null | 'novo' | 'editar';

/** Processos SEI: listagem (cartões e tabela), modal de cadastro e painel mensal por unidade. */
@Component({
  selector: 'app-processos-sei',
  imports: [FormsModule, CabecalhoProtocoloComponent],
  template: `
    <app-cabecalho-protocolo titulo="Processos SEI" descricao="Registro dos processos do Sistema Eletrônico de Informações." />
    <section class="painel-gestao protocolo sei">

      <!-- Barra de controles -->
      <div class="barra-protocolo">
        <div class="campo curto"><label for="sei-ano">Exercício</label>
          <select id="sei-ano" [ngModel]="anoFiltro()" (ngModelChange)="anoFiltro.set(+$event); carregar()">
            <option [ngValue]="null">Todos</option>
            @for (a of anos; track a) { <option [ngValue]="a">{{ a }}</option> }
          </select></div>
        <div class="campo"><label for="sei-busca">Pesquisar</label>
          <input id="sei-busca" type="search" name="busca" autocomplete="off" placeholder="Número, assunto ou sigla" [(ngModel)]="termoBusca" (ngModelChange)="filtrar()" /></div>
        <span class="espacador"></span>
        <div class="toggle-visao" role="group" aria-label="Visualização">
          <button type="button" [class.ativo]="visao() === 'cartoes'" (click)="visao.set('cartoes')" title="Cartões">⊞</button>
          <button type="button" [class.ativo]="visao() === 'lista'" (click)="visao.set('lista')" title="Lista">☰</button>
          <button type="button" [class.ativo]="visao() === 'painel'" (click)="visao.set('painel')" title="Painel">📊</button>
        </div>
        <button type="button" class="acao-primaria" (click)="abrirNovo()">+ Novo processo</button>
      </div>

      <!-- Visão: cartões (agrupados por ano) -->
      @if (visao() === 'cartoes') {
        @if (processosFiltrados().length) {
          @for (grupo of grupos(); track grupo.ano) {
            <div class="grupo-ano-sei">
              <h3 class="rotulo-ano">{{ grupo.ano }}</h3>
              <div class="grade-cartoes-sei">
                @for (p of grupo.itens; track p.id) {
                  <div class="cartao-sei" tabindex="0" role="button"
                    [title]="tooltipProcesso(p)"
                    (click)="abrirEditar(p)"
                    (keydown.enter)="abrirEditar(p)">
                    <span class="sei-numero">{{ p.numero_formatado }}</span>
                    <span class="sei-assunto">{{ truncar(p.assunto, 50) }}</span>
                    <span class="sei-sigla">{{ p.sigla_unidade }}</span>
                  </div>
                }
              </div>
            </div>
          }
        } @else {
          <p class="estado-vazio">Nenhum processo encontrado.</p>
        }
      }

      <!-- Visão: lista -->
      @if (visao() === 'lista') {
        <div class="tabela-gestao-envoltorio">
          <table class="tabela-gestao tabela-sei">
            <thead>
              <tr>
                <th class="col-ordenavel" (click)="ordenarPor('numero')">
                  Número SEI @if (coluna() === 'numero') { {{ direcao() === 'asc' ? '▲' : '▼' }} }
                </th>
                <th class="col-ordenavel" (click)="ordenarPor('data')">
                  Data @if (coluna() === 'data') { {{ direcao() === 'asc' ? '▲' : '▼' }} }
                </th>
                <th class="col-ordenavel" (click)="ordenarPor('assunto')">
                  Assunto @if (coluna() === 'assunto') { {{ direcao() === 'asc' ? '▲' : '▼' }} }
                </th>
                <th class="col-ordenavel" (click)="ordenarPor('sigla')">
                  Sigla @if (coluna() === 'sigla') { {{ direcao() === 'asc' ? '▲' : '▼' }} }
                </th>
                <th class="col-ordenavel" (click)="ordenarPor('nome_unidade')">
                  Unidade @if (coluna() === 'nome_unidade') { {{ direcao() === 'asc' ? '▲' : '▼' }} }
                </th>
                <th>Link</th>
                @if (podeOperar()) { <th></th> }
              </tr>
            </thead>
            <tbody>
              @for (p of processosFiltradosOrdenados(); track p.id) {
                <tr>
                  <td><strong>{{ p.numero_formatado }}</strong></td>
                  <td>{{ p.data_geracao }}</td>
                  <td>{{ p.assunto }}</td>
                  <td><strong>{{ p.sigla_unidade }}</strong></td>
                  <td>{{ p.nome_unidade }}</td>
                  <td>@if (p.link) { <a [href]="p.link" target="_blank" rel="noopener" class="link-sei">Abrir ↗</a> } @else { — }</td>
                  @if (podeOperar()) {
                    <td class="acoes-linha">
                      <button type="button" class="acao-secundaria acao-pequena" (click)="abrirEditar(p)">Editar</button>
                      @if (podeAdministrar()) {
                        <button type="button" class="acao-recusar acao-pequena" (click)="excluir(p)">Excluir</button>
                      }
                    </td>
                  }
                </tr>
              } @empty {
                <tr><td [attr.colspan]="podeOperar() ? 7 : 6" class="estado-vazio">Nenhum processo encontrado.</td></tr>
              }
            </tbody>
          </table>
        </div>
      }

      <!-- Visão: painel -->
      @if (visao() === 'painel') {
        <div class="barra-protocolo barra-painel-sei" style="margin-top: 0;">
          <div class="campo"><label for="sei-unidade-painel">Filtrar por unidade</label>
            <select id="sei-unidade-painel" [ngModel]="siglaPainel()" (ngModelChange)="siglaPainel.set($event); carregarPainel()">
              <option value="">— Selecione —</option>
              @for (u of unidades(); track u.sigla) { <option [value]="u.sigla">{{ u.sigla }} — {{ u.nome }}</option> }
            </select></div>
          <div class="campo curto"><label for="sei-ano-painel">Exercício</label>
            <select id="sei-ano-painel" [ngModel]="anoPainel()" (ngModelChange)="anoPainel.set(+$event); carregarPainel()">
              @for (a of anos; track a) { <option [ngValue]="a">{{ a }}</option> }
            </select></div>
        </div>

        @if (painel(); as p) {
          <div class="cartao-dados">
            <header><div><h2>{{ p.sigla_unidade }} — {{ p.nome_unidade }} · {{ p.ano }}</h2><small>Processos SEI gerados por mês.</small></div></header>
            <div class="corpo">
              @if (p.meses.length) {
                <div class="grafico-meses" role="img" [attr.aria-label]="'Processos por mês em ' + p.ano">
                  @for (m of todosMeses(p); track m.mes) {
                    <div class="coluna-mes" [title]="m.quantidade + ' processo(s) em ' + meses[m.mes - 1]">
                      <div class="barras"><i class="utilizado" [style.height.%]="alturaMes(p, m.quantidade)"></i></div>
                      <b>{{ meses[m.mes - 1] }}</b><small>{{ m.quantidade }}</small>
                    </div>
                  }
                </div>
              } @else {
                <p class="estado-vazio">Nenhum processo nesta unidade no exercício selecionado.</p>
              }
            </div>
          </div>
        } @else if (siglaPainel()) {
          <p class="estado-vazio">Carregando…</p>
        } @else {
          <p class="estado-vazio">Selecione uma unidade para ver o painel.</p>
        }
      }

    </section>

    <!-- Modal de novo/editar processo -->
    @if (janela()) {
      <div class="fundo-modal" role="presentation" (click)="fecharModal()"></div>
      <section class="modal-portal modal-sei" role="dialog" aria-modal="true" aria-labelledby="titulo-modal-sei">
        <header>
          <div>
            <span class="modal-sobretitulo">Processo SEI</span>
            <h2 id="titulo-modal-sei">{{ janela() === 'novo' ? 'Registrar processo' : 'Editar processo' }}</h2>
          </div>
          <button type="button" aria-label="Fechar" (click)="fecharModal()">×</button>
        </header>
        <form (ngSubmit)="salvar()" class="form-protocolo">

          <!-- Preview do número -->
          <div class="preview-numero-sei">
            <span class="rotulo-preview">Número completo</span>
            <strong class="numero-preview">{{ previewNumero() }}</strong>
          </div>

          <div class="grade-formulario grade-sei">
            <div><label for="fs-seq">Número sequencial *</label>
              <input id="fs-seq" name="numero_sequencial" type="number" min="1" max="99999999" required placeholder="Ex.: 9" [(ngModel)]="formSeq" /></div>
            <div><label for="fs-data">Data de geração * <small>(DD/MM/AAAA)</small></label>
              <input id="fs-data" name="data_geracao" type="text" maxlength="10" required placeholder="DD/MM/AAAA" [(ngModel)]="formData" (input)="mascaraData($event)" /></div>
            <div><label for="fs-ver">Verificador *</label>
              <input id="fs-ver" name="verificador" type="number" min="0" max="99" required placeholder="Ex.: 27" [(ngModel)]="formVer" /></div>
            <div class="campo-largo"><label for="fs-sigla">Sigla da unidade *</label>
              <input id="fs-sigla" name="sigla_unidade" type="text" maxlength="50" required list="lista-siglas" placeholder="Ex.: SPI-SAA" [(ngModel)]="formSigla" (change)="preencherNome()" />
              <datalist id="lista-siglas">
                @for (u of unidadesAtivas(); track u.sigla) { <option [value]="u.sigla">{{ u.nome }}</option> }
              </datalist></div>
            <div class="campo-largo"><label for="fs-nome">Nome da unidade *</label>
              <input id="fs-nome" name="nome_unidade" type="text" maxlength="200" required placeholder="Ex.: Serviço de Apoio Administrativo" [(ngModel)]="formNomeUnidade" /></div>
            <div class="campo-inteiro"><label for="fs-assunto">Assunto *</label>
              <textarea id="fs-assunto" name="assunto" maxlength="200" required rows="3" placeholder="Descreva o assunto do processo" [(ngModel)]="formAssunto"></textarea>
              <small class="ajuda">{{ formAssunto.length }}/200 caracteres</small></div>
            <div class="campo-inteiro"><label for="fs-link">Link do processo no SEI (opcional)</label>
              <input id="fs-link" name="link" type="url" maxlength="2000" placeholder="https://sei.rj.gov.br/…" [(ngModel)]="formLink" /></div>
          </div>

          <footer>
            <button type="button" class="acao-secundaria" (click)="fecharModal()">Cancelar</button>
            <button type="submit" class="acao-primaria"
              [disabled]="!formSeq || !formData || formVer === null || !formSigla.trim() || !formNomeUnidade.trim() || !formAssunto.trim()">
              {{ janela() === 'novo' ? 'Registrar' : 'Salvar' }}
            </button>
          </footer>
        </form>
      </section>
    }
  `,
  styles: `
    .toggle-visao { display: flex; border: 1px solid var(--cor-e2e5e8); border-radius: var(--spi-raio-p); overflow: hidden;
      button { padding: 0 12px; height: 42px; border: none; background: var(--cor-ffffff); cursor: pointer; font-size: 14px; color: var(--cor-5a6673); transition: background .12s;
        &.ativo { background: #bc3843; color: #fff; }
        &:hover:not(.ativo) { background: var(--cor-f1f2f4); }
      }
    }
    .grupo-ano-sei { margin-bottom: 24px; }
    .rotulo-ano { font-size: 13px; font-weight: 700; color: var(--cor-5a6673); letter-spacing: 0.05em; text-transform: uppercase; margin: 0 0 10px; }
    .grade-cartoes-sei { display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 10px; }
    .cartao-sei { display: flex; flex-direction: column; gap: 4px; padding: 12px 14px; border: 1px solid var(--cor-e2e5e8); border-left: 4px solid #bc3843; border-radius: var(--spi-raio-m); background: var(--cor-ffffff); cursor: pointer; transition: transform .1s, box-shadow .15s;
      &:hover { transform: translateY(-2px); box-shadow: 0 4px 12px rgba(0,0,0,.08); }
      .sei-numero { font-size: 13px; font-weight: 700; color: #bc3843; font-family: monospace; }
      .sei-assunto { font-size: 12.5px; color: var(--cor-32383f); line-height: 1.4; }
      .sei-sigla { font-size: 11px; font-weight: 700; color: var(--cor-5a6673); margin-top: 4px; }
    }
    .tabela-sei { width: 100%; }
    .col-ordenavel { cursor: pointer; user-select: none; white-space: nowrap;
      &:hover { background: var(--cor-f7f8fa); }
    }
    .acoes-linha { white-space: nowrap; display: flex; gap: 6px; }
    .link-sei { color: #bc3843; text-decoration: none; font-size: 12.5px; &:hover { text-decoration: underline; } }

    /* Modal SEI */
    .modal-sei { max-width: 680px; }
    .preview-numero-sei { display: flex; align-items: center; gap: 12px; margin: 8px 24px 16px; padding: 10px 14px; background: var(--cor-f7f8fa); border-left: 4px solid #bc3843; border-radius: var(--spi-raio-m);
      .rotulo-preview { font-size: 11px; font-weight: 700; color: var(--cor-5a6673); text-transform: uppercase; letter-spacing: 0.05em; }
      .numero-preview { font-size: 18px; font-weight: 700; color: #bc3843; font-family: monospace; }
    }
    .grade-sei { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 14px 18px;
      .campo-largo { grid-column: span 2; }
      .campo-inteiro { grid-column: 1 / -1; }
      textarea { width: 100%; padding: 8px 10px; border: 1px solid var(--cor-e2e5e8); border-radius: var(--spi-raio-p); background: var(--cor-fcfcfc); font-size: 13px; resize: vertical; &:focus { border-color: #bc3843; outline: none; } }
    }

    /* Painel SEI */
    .barra-painel-sei { margin-bottom: 14px; }
  `,
})
export class ProcessosSeiComponent implements OnInit {
  private readonly api = inject(ProtocoloApiService);
  private readonly dialogos = inject(DialogosService);
  private readonly acesso = inject(AcessoService);

  protected readonly meses = MESES;
  protected readonly anos = Array.from({ length: 8 }, (_, i) => new Date().getFullYear() + 1 - i);

  protected readonly visao = signal<Visao>('cartoes');
  protected readonly anoFiltro = signal<number | null>(new Date().getFullYear());
  protected readonly processos = signal<ProcessoSEI[]>([]);
  protected readonly unidades = signal<UnidadeSEI[]>([]);
  protected readonly params = signal<ParametrosProtocolo | null>(null);

  protected termoBusca = '';
  protected readonly processosFiltrados = signal<ProcessoSEI[]>([]);

  protected readonly coluna = signal<Coluna>('numero');
  protected readonly direcao = signal<'asc' | 'desc'>('asc');

  protected readonly grupos = computed(() => {
    const mapa = new Map<number, ProcessoSEI[]>();
    for (const p of this.processosFiltrados()) {
      const lista = mapa.get(p.ano) ?? [];
      lista.push(p);
      mapa.set(p.ano, lista);
    }
    return [...mapa.entries()]
      .sort(([a], [b]) => b - a)
      .map(([ano, itens]) => ({ ano, itens: itens.sort((a, b) => a.numero_sequencial - b.numero_sequencial) }));
  });

  protected readonly processosFiltradosOrdenados = computed(() => {
    const lista = [...this.processosFiltrados()];
    const col = this.coluna();
    const dir = this.direcao() === 'asc' ? 1 : -1;
    return lista.sort((a, b) => {
      const va = col === 'numero' ? a.numero_sequencial : col === 'data' ? a.data_geracao : col === 'assunto' ? a.assunto : col === 'sigla' ? a.sigla_unidade : a.nome_unidade;
      const vb = col === 'numero' ? b.numero_sequencial : col === 'data' ? b.data_geracao : col === 'assunto' ? b.assunto : col === 'sigla' ? b.sigla_unidade : b.nome_unidade;
      if (typeof va === 'number' && typeof vb === 'number') return (va - vb) * dir;
      return String(va).localeCompare(String(vb)) * dir;
    });
  });

  protected readonly unidadesAtivas = computed(() => this.unidades().filter((u) => u.ativo));

  // Painel
  protected readonly siglaPainel = signal('');
  protected readonly anoPainel = signal(new Date().getFullYear());
  protected readonly painel = signal<PainelSEI | null>(null);

  // Modal
  protected readonly janela = signal<JanelaFormulario>(null);
  protected formSeq: number | null = null;
  protected formData = '';
  protected formVer: number | null = null;
  protected formSigla = '';
  protected formNomeUnidade = '';
  protected formAssunto = '';
  protected formLink = '';
  private editandoId: string | null = null;

  protected readonly podeOperar = () => this.acesso.pode('protocolo', 'MODIFICACAO');
  protected readonly podeAdministrar = () => this.acesso.pode('protocolo', 'CONTROLE_TOTAL');

  protected readonly previewNumero = computed(() => {
    const params = this.params();
    const prefixo = params?.prefixo_sei ?? '???';
    const seq = this.formSeq ?? 0;
    const data = this.formData;
    const ver = this.formVer ?? 0;
    // Extrai o ano da data DD/MM/AAAA
    const partes = data.split('/');
    const ano = partes.length === 3 && partes[2].length === 4 ? partes[2] : 'AAAA';
    return `${prefixo}.${String(seq).padStart(8, '0')}/${ano}-${String(ver).padStart(2, '0')}`;
  });

  ngOnInit(): void {
    this.api.parametros().subscribe({ next: (p) => this.params.set(p), error: () => {} });
    this.api.unidades().subscribe({ next: (u) => this.unidades.set(u), error: () => {} });
    this.carregar();
  }

  protected carregar(): void {
    this.api.processosSEI(this.anoFiltro(), null, null).subscribe({
      next: (r) => { this.processos.set(r.itens); this.filtrar(); },
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível carregar os processos SEI'),
    });
  }

  protected filtrar(): void {
    const termo = this.termoBusca.trim().toLowerCase();
    if (!termo) { this.processosFiltrados.set(this.processos()); return; }
    this.processosFiltrados.set(this.processos().filter((p) =>
      p.numero_formatado.includes(termo) || p.assunto.toLowerCase().includes(termo) || p.sigla_unidade.toLowerCase().includes(termo) || p.nome_unidade.toLowerCase().includes(termo)
    ));
  }

  protected ordenarPor(col: Coluna): void {
    if (this.coluna() === col) {
      this.direcao.update((d) => d === 'asc' ? 'desc' : 'asc');
    } else {
      this.coluna.set(col);
      this.direcao.set('asc');
    }
  }

  protected tooltipProcesso(p: ProcessoSEI): string {
    const partes = [`Nº ${p.numero_formatado}`, `Assunto: ${p.assunto}`, `Unidade: ${p.sigla_unidade} — ${p.nome_unidade}`, `Data: ${p.data_geracao}`];
    if (p.link) partes.push(`Link: ${p.link}`);
    return partes.join('\n');
  }

  protected truncar(texto: string, max: number): string {
    return texto.length > max ? texto.slice(0, max) + '…' : texto;
  }

  protected mascaraData(event: Event): void {
    const input = event.target as HTMLInputElement;
    let v = input.value.replace(/\D/g, '');
    if (v.length > 2) v = v.slice(0, 2) + '/' + v.slice(2);
    if (v.length > 5) v = v.slice(0, 5) + '/' + v.slice(5);
    if (v.length > 10) v = v.slice(0, 10);
    this.formData = v;
    input.value = v;
  }

  protected preencherNome(): void {
    const sigla = this.formSigla.trim().toUpperCase();
    const unidade = this.unidades().find((u) => u.sigla === sigla);
    if (unidade) this.formNomeUnidade = unidade.nome;
  }

  protected carregarPainel(): void {
    if (!this.siglaPainel()) return;
    this.painel.set(null);
    this.api.painelSEI(this.anoPainel(), this.siglaPainel()).subscribe({
      next: (p) => this.painel.set(p),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível carregar o painel'),
    });
  }

  protected todosMeses(p: PainelSEI): Array<{ mes: number; quantidade: number }> {
    const mapa = new Map(p.meses.map((m) => [m.mes, m.quantidade]));
    return Array.from({ length: 12 }, (_, i) => ({ mes: i + 1, quantidade: mapa.get(i + 1) ?? 0 }));
  }

  protected alturaMes(p: PainelSEI, qtd: number): number {
    const max = Math.max(1, ...p.meses.map((m) => m.quantidade));
    return (qtd * 100) / max;
  }

  protected abrirNovo(): void {
    this.editandoId = null;
    this.formSeq = null;
    this.formData = '';
    this.formVer = null;
    this.formSigla = '';
    this.formNomeUnidade = '';
    this.formAssunto = '';
    this.formLink = '';
    this.janela.set('novo');
  }

  protected abrirEditar(p: ProcessoSEI): void {
    this.editandoId = p.id;
    this.formSeq = p.numero_sequencial;
    this.formData = p.data_geracao;
    this.formVer = p.verificador;
    this.formSigla = p.sigla_unidade;
    this.formNomeUnidade = p.nome_unidade;
    this.formAssunto = p.assunto;
    this.formLink = p.link ?? '';
    this.janela.set('editar');
  }

  protected fecharModal(): void {
    this.janela.set(null);
  }

  protected salvar(): void {
    if (this.formSeq === null || this.formVer === null) return;
    const dados = {
      numero_sequencial: this.formSeq,
      verificador: this.formVer,
      data_geracao: this.formData,
      assunto: this.formAssunto.trim(),
      sigla_unidade: this.formSigla.trim(),
      nome_unidade: this.formNomeUnidade.trim(),
      link: this.formLink.trim() || null,
    };
    const op = this.editandoId
      ? this.api.editarProcessoSEI(this.editandoId, dados)
      : this.api.criarProcessoSEI(dados);
    this.dialogos.executar(op, 'Salvando…').subscribe({
      next: (p) => {
        if (this.editandoId) {
          this.processos.update((lista) => lista.map((x) => (x.id === p.id ? p : x)));
        } else {
          this.processos.update((lista) => [p, ...lista]);
        }
        this.filtrar();
        this.fecharModal();
      },
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível salvar o processo'),
    });
  }

  protected excluir(p: ProcessoSEI): void {
    void this.dialogos.confirmar({
      titulo: `Excluir ${p.numero_formatado}?`,
      mensagem: 'Esta ação não pode ser desfeita.',
      rotuloConfirmar: 'Excluir',
      perigo: true,
      segundos: 2,
    }).then((ok) => {
      if (!ok) return;
      this.dialogos.executar(this.api.excluirProcessoSEI(p.id), 'Excluindo…').subscribe({
        next: () => { this.processos.update((lista) => lista.filter((x) => x.id !== p.id)); this.filtrar(); },
        error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível excluir o processo'),
      });
    });
  }
}
