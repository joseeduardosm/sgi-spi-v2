// Criado por José Eduardo Santana Martins
// Este arquivo serve para a tela de Parâmetros do Protocolo: prefixo SEI, prazo de alerta e lista de unidades SEI.

import { Component, computed, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';

import { DialogosService } from '../../shared/servicos/dialogos.service';
import { CabecalhoProtocoloComponent } from './cabecalho-protocolo.component';
import { ProtocoloApiService } from './protocolo-api.service';
import { ParametrosProtocolo, UnidadeSEI } from './protocolo.models';

type JanelaUnidade = null | 'nova' | 'editar';

/** Parâmetros do Protocolo (só CONTROLE_TOTAL grava) e gestão da lista de unidades SEI. */
@Component({
  selector: 'app-parametros-protocolo',
  imports: [FormsModule, CabecalhoProtocoloComponent],
  template: `
    <app-cabecalho-protocolo titulo="Parâmetros do Protocolo" descricao="Prefixo SEI, prazo de alerta e lista de unidades cadastradas." />
    <section class="painel-gestao protocolo">

      <!-- Parâmetros gerais -->
      @if (params(); as p) {
        <form class="cartao-dados" (ngSubmit)="salvarParams()" aria-labelledby="titulo-params">
          <header><div><h2 id="titulo-params">Configurações gerais</h2><small>Valores usados no cadastro e nos avisos automáticos.</small></div></header>
          <div class="corpo">
            <div class="grade-parametros">
              <div class="campo">
                <label for="pp-prefixo">Prefixo SEI</label>
                <input id="pp-prefixo" name="prefixo_sei" type="text" maxlength="10" required [(ngModel)]="prefixoSei" />
                <small class="ajuda">Código de 3 dígitos que antecede o número SEI (ex.: 021). Gravado em cada processo no momento do cadastro.</small>
              </div>
              <div class="campo">
                <label for="pp-dias">Prazo de alerta (dias)</label>
                <input id="pp-dias" name="dias_aviso" type="number" min="1" max="365" required [(ngModel)]="diasAviso" />
                <small class="ajuda">Dias sem documento antes de o sistema avisar quem reservou o número.</small>
              </div>
            </div>
          </div>
          <footer class="rodape-parametros">
            <span class="atualizacao">@if (p.atualizado_por_nome) { Atualizado por <b>{{ p.atualizado_por_nome }}</b> } @else { Parâmetros ainda não alterados }</span>
            <button type="submit" class="acao-primaria">Salvar parâmetros</button>
          </footer>
        </form>
      }

      <!-- Unidades SEI -->
      <div class="cartao-dados" aria-labelledby="titulo-unidades">
        <header>
          <div><h2 id="titulo-unidades">Unidades SEI</h2><small>Lista de unidades usadas no autocomplete do cadastro de processos.</small></div>
          <button type="button" class="acao-primaria acao-pequena" (click)="abrirNova()">+ Nova unidade</button>
        </header>
        <div class="corpo">
          @if (unidades().length) {
            <div class="tabela-gestao-envoltorio">
              <table class="tabela-gestao">
                <thead><tr><th>Sigla</th><th>Nome</th><th>Ativo</th><th></th></tr></thead>
                <tbody>
                  @for (u of unidades(); track u.id) {
                    <tr [class.inativo]="!u.ativo">
                      <td><strong>{{ u.sigla }}</strong></td>
                      <td>{{ u.nome }}</td>
                      <td>{{ u.ativo ? 'Sim' : 'Não' }}</td>
                      <td class="acoes-linha">
                        <button type="button" class="acao-secundaria acao-pequena" (click)="abrirEditar(u)">Editar</button>
                        <button type="button" class="acao-recusar acao-pequena" (click)="excluirUnidade(u)">Excluir</button>
                      </td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
          } @else {
            <p class="estado-vazio">Nenhuma unidade cadastrada. Adicione a primeira acima.</p>
          }
        </div>
      </div>

    </section>

    <!-- Modal de nova/editar unidade -->
    @if (janela()) {
      <div class="fundo-modal" role="presentation" (click)="fecharModal()"></div>
      <section class="modal-portal" role="dialog" aria-modal="true" aria-labelledby="titulo-modal-unidade">
        <header>
          <div><h2 id="titulo-modal-unidade">{{ janela() === 'nova' ? 'Nova unidade SEI' : 'Editar unidade' }}</h2></div>
          <button type="button" aria-label="Fechar" (click)="fecharModal()">×</button>
        </header>
        <form (ngSubmit)="salvarUnidade()" class="form-protocolo">
          <div class="grade-formulario uma-coluna">
            <div><label for="u-sigla">Sigla *</label>
              <input id="u-sigla" name="sigla" type="text" maxlength="50" required placeholder="Ex.: SPI-SAA" [(ngModel)]="formSigla" /></div>
            <div><label for="u-nome">Nome completo *</label>
              <input id="u-nome" name="nome" type="text" maxlength="200" required placeholder="Ex.: Serviço de Apoio Administrativo" [(ngModel)]="formNome" /></div>
            <div class="campo-inline"><label><input type="checkbox" name="ativo" [(ngModel)]="formAtivo" /> Unidade ativa (aparece no autocomplete)</label></div>
          </div>
          <footer>
            <button type="button" class="acao-secundaria" (click)="fecharModal()">Cancelar</button>
            <button type="submit" class="acao-primaria" [disabled]="!formSigla.trim() || !formNome.trim()">{{ janela() === 'nova' ? 'Adicionar' : 'Salvar' }}</button>
          </footer>
        </form>
      </section>
    }
  `,
  styles: `
    .grade-parametros { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 18px; }
    .rodape-parametros { display: flex; align-items: center; justify-content: space-between; gap: 14px; flex-wrap: wrap; padding: 12px 0 0; border-top: 1px solid var(--cor-eff0f2); }
    .atualizacao { color: var(--cor-5a6673); font-size: 12.5px; }
    .campo-inline { display: flex; align-items: center; gap: 8px; label { display: flex; align-items: center; gap: 8px; cursor: pointer; font-size: 13px; } input[type=checkbox] { accent-color: #af3741; } }
    .acoes-linha { white-space: nowrap; display: flex; gap: 6px; }
    tr.inativo td { color: var(--cor-9aa4af); }
  `,
})
export class ParametrosProtocoloComponent implements OnInit {
  private readonly api = inject(ProtocoloApiService);
  private readonly dialogos = inject(DialogosService);

  protected readonly params = signal<ParametrosProtocolo | null>(null);
  protected readonly unidades = signal<UnidadeSEI[]>([]);
  protected readonly janela = signal<JanelaUnidade>(null);

  protected prefixoSei = '';
  protected diasAviso = 5;

  protected formSigla = '';
  protected formNome = '';
  protected formAtivo = true;
  private editandoId: string | null = null;

  ngOnInit(): void {
    this.carregarParams();
    this.carregarUnidades();
  }

  private carregarParams(): void {
    this.api.parametros().subscribe({
      next: (p) => { this.params.set(p); this.prefixoSei = p.prefixo_sei; this.diasAviso = p.dias_aviso; },
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível carregar os parâmetros'),
    });
  }

  private carregarUnidades(): void {
    this.api.unidades().subscribe({
      next: (lista) => this.unidades.set(lista),
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível carregar as unidades'),
    });
  }

  protected salvarParams(): void {
    this.dialogos.executar(this.api.salvarParametros({ prefixo_sei: this.prefixoSei.trim(), dias_aviso: this.diasAviso }), 'Salvando…').subscribe({
      next: (p) => { this.params.set(p); this.dialogos.avisar('Parâmetros salvos', 'Os valores já valem para novos processos SEI.'); },
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível salvar (só quem tem controle total em Protocolo altera os parâmetros)'),
    });
  }

  protected abrirNova(): void {
    this.editandoId = null;
    this.formSigla = '';
    this.formNome = '';
    this.formAtivo = true;
    this.janela.set('nova');
  }

  protected abrirEditar(u: UnidadeSEI): void {
    this.editandoId = u.id;
    this.formSigla = u.sigla;
    this.formNome = u.nome;
    this.formAtivo = u.ativo;
    this.janela.set('editar');
  }

  protected fecharModal(): void {
    this.janela.set(null);
  }

  protected salvarUnidade(): void {
    const dados = { sigla: this.formSigla.trim(), nome: this.formNome.trim(), ativo: this.formAtivo };
    const op = this.editandoId
      ? this.api.editarUnidade(this.editandoId, dados)
      : this.api.criarUnidade(dados);
    this.dialogos.executar(op, 'Salvando…').subscribe({
      next: (u) => {
        if (this.editandoId) {
          this.unidades.update((lista) => lista.map((x) => (x.id === u.id ? u : x)));
        } else {
          this.unidades.update((lista) => [...lista, u].sort((a, b) => a.sigla.localeCompare(b.sigla)));
        }
        this.fecharModal();
      },
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível salvar a unidade'),
    });
  }

  protected excluirUnidade(u: UnidadeSEI): void {
    void this.dialogos.confirmar({
      titulo: `Excluir a unidade ${u.sigla}?`,
      mensagem: 'Não é possível excluir unidades já usadas em processos. Nesse caso, inative-a.',
      rotuloConfirmar: 'Excluir',
      perigo: true,
      segundos: 2,
    }).then((ok) => {
      if (!ok) return;
      this.dialogos.executar(this.api.excluirUnidade(u.id), 'Excluindo…').subscribe({
        next: () => this.unidades.update((lista) => lista.filter((x) => x.id !== u.id)),
        error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível excluir (use "inativar" se a unidade já foi usada em processos)'),
      });
    });
  }
}
