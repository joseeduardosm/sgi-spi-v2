// Criado por José Eduardo Santana Martins
// Este arquivo serve para os parâmetros do Patrimônio: UFESP, prefixos de chapa, grupos de material e categorias TI.
import { Component, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';

import { DialogosService } from '../../shared/servicos/dialogos.service';
import { CabecalhoPatrimonioComponent } from './cabecalho-patrimonio.component';
import { PatrimonioApiService } from './patrimonio-api.service';
import { PatrimonioEstadoService } from './patrimonio-estado.service';
import { CategoriaTI, Grupo, PrefixoChapa } from './patrimonio.models';

// Abas da tela de parâmetros
type Aba = 'geral' | 'grupos' | 'categorias';

@Component({
  selector: 'app-parametros-patrimonio',
  imports: [FormsModule, CabecalhoPatrimonioComponent],
  template: `
    <app-cabecalho-patrimonio titulo="Parâmetros" descricao="UFESP, prefixos de chapa, grupos de material e categorias de equipamentos TI." />
    <section class="painel-gestao patrimonio">

      <!-- Navegação por abas -->
      <nav class="pat-abas" aria-label="Seções dos parâmetros">
        <button type="button" [class.ativa]="aba() === 'geral'"     (click)="aba.set('geral')">Geral</button>
        <button type="button" [class.ativa]="aba() === 'grupos'"    (click)="aba.set('grupos')">Grupos de material</button>
        <button type="button" [class.ativa]="aba() === 'categorias'"(click)="aba.set('categorias')">Categorias TI</button>
      </nav>

      <!-- Aba: Geral (UFESP + prefixos de chapa) -->
      @if (aba() === 'geral') {
        <h3 class="pat-subtitulo">UFESP</h3>
        <div class="pat-linha-campo">
          <input name="ufesp" inputmode="decimal" aria-label="Valor da UFESP em reais" [(ngModel)]="ufesp" />
          <button type="button" class="acao-primaria" (click)="salvarUfesp()">Salvar</button>
        </div>
        <small class="dica">Um bem de valor abaixo de 45 UFESP e vida útil menor que dois anos não é patrimoniável (aviso no cadastro).</small>

        <h3 class="pat-subtitulo">Prefixos das chapas</h3>
        <p class="pat-dica">O prefixo vem antes do número da chapa (ex.: SPI000231). O padrão já vem selecionado no cadastro; no cadastro em lote, o que a pessoa escolher permanece até ela trocar. Números com menos de 6 dígitos são completados com zeros.</p>
        <ul class="pat-prefixos">
          @for (p of prefixos(); track p.id) {
            <li [class.inativo]="!p.ativo">
              <strong>{{ p.codigo }}</strong>
              @if (p.padrao) { <span class="pat-selo-prefixo">padrão</span> }
              @if (!p.ativo) { <span class="pat-selo-prefixo inativo">inativo</span> }
              <span class="pat-acoes-prefixo">
                @if (!p.padrao && p.ativo) { <button type="button" class="acao-secundaria acao-pequena" (click)="tornarPadrao(p)">Tornar padrão</button> }
                @if (!p.padrao) { <button type="button" class="acao-secundaria acao-pequena" (click)="alternarAtivo(p)">{{ p.ativo ? 'Inativar' : 'Ativar' }}</button> }
                @if (!p.padrao) { <button type="button" class="acao-recusar acao-pequena" (click)="excluirPrefixo(p)">Excluir</button> }
              </span>
            </li>
          } @empty { <li class="estado-vazio">Nenhum prefixo cadastrado.</li> }
        </ul>
        <div class="pat-linha-campo">
          <input name="novo-prefixo" maxlength="20" aria-label="Novo prefixo" placeholder="Novo prefixo (ex.: DERSA)" [(ngModel)]="novoPrefixo" (keydown.enter)="criarPrefixo()" />
          <button type="button" class="acao-primaria" [disabled]="!novoPrefixo.trim()" (click)="criarPrefixo()">Adicionar prefixo</button>
        </div>
      }

      <!-- Aba: Grupos de material -->
      @if (aba() === 'grupos') {
        <p class="pat-dica">A tabela oficial de vida útil por grupo ainda será obtida: até lá, ela é editável aqui. Bens de terceiros e culturais não depreciam.</p>
        <ul class="pat-lista-itens">
          @for (g of grupos(); track g.id) {
            <li class="pat-grupo">
              <div><strong>{{ g.codigo }}</strong> <span>{{ g.nome }}</span></div>
              <div class="pat-linha-campo">
                <label>Vida útil (meses)<input type="number" min="1" [name]="'v' + g.id" [(ngModel)]="g.vida_util_meses" /></label>
                <label>Residual (%)<input inputmode="decimal" [name]="'r' + g.id" [(ngModel)]="g.residual_percentual" /></label>
                <label class="pat-marca"><input type="checkbox" [name]="'d' + g.id" [(ngModel)]="g.deprecia" /> Deprecia</label>
                <button type="button" class="acao-secundaria acao-pequena" (click)="salvar(g)">Salvar</button>
                <button type="button" class="acao-recusar acao-pequena" (click)="excluir(g)">Excluir</button>
              </div>
            </li>
          } @empty { <li class="estado-vazio">Nenhum grupo cadastrado.</li> }
        </ul>

        <h3 class="pat-subtitulo">Novo grupo</h3>
        <div class="grade-formulario">
          <div><label for="g-codigo">Código</label><input id="g-codigo" name="codigo" maxlength="40" [(ngModel)]="novo.codigo" /></div>
          <div><label for="g-nome">Nome</label><input id="g-nome" name="nome" maxlength="200" [(ngModel)]="novo.nome" /></div>
          <div><label for="g-vida">Vida útil (meses)</label><input id="g-vida" name="vida" type="number" min="1" [(ngModel)]="novo.vida" /></div>
          <div><label for="g-residual">Residual (%)</label><input id="g-residual" name="residual" inputmode="decimal" [(ngModel)]="novo.residual" /></div>
        </div>
        <div class="pat-barra-inferior"><button type="button" class="acao-primaria" [disabled]="!novo.codigo.trim() || !novo.nome.trim()" (click)="criar()">Criar grupo</button></div>
      }

      <!-- Aba: Categorias TI -->
      @if (aba() === 'categorias') {
        <p class="pat-dica">Classificação dos equipamentos de tecnologia da informação. As flags controlam quais campos são obrigatórios e se o equipamento pode ser conectado a outro como periférico.</p>

        <!-- Formulário de criação no topo para facilitar o acesso -->
        <h3 class="pat-subtitulo">Nova categoria TI</h3>
        <div class="grade-formulario">
          <div class="ocupa-duas"><label for="cti-nome">Nome</label><input id="cti-nome" name="cti-nome" maxlength="80" [(ngModel)]="novaCategoriaTI.nome" /></div>
          <div class="ocupa-duas linha-caixas">
            <label><input type="checkbox" name="cti-novo-modelo" [(ngModel)]="novaCategoriaTI.exige_modelo" /> Exige Modelo</label>
            <label><input type="checkbox" name="cti-novo-marca" [(ngModel)]="novaCategoriaTI.exige_marca" /> Exige Marca</label>
            <label><input type="checkbox" name="cti-novo-ip" [(ngModel)]="novaCategoriaTI.exige_ip" /> Exige IP</label>
            <label><input type="checkbox" name="cti-novo-mac" [(ngModel)]="novaCategoriaTI.exige_mac" /> Exige MAC</label>
            <label><input type="checkbox" name="cti-novo-ram" [(ngModel)]="novaCategoriaTI.exige_ram" /> Exige RAM</label>
            <label><input type="checkbox" name="cti-novo-cpu" [(ngModel)]="novaCategoriaTI.exige_processador" /> Exige Processador</label>
            <label><input type="checkbox" name="cti-novo-disk" [(ngModel)]="novaCategoriaTI.exige_armazenamento" /> Exige Armazenamento</label>
            <label><input type="checkbox" name="cti-novo-peri" [(ngModel)]="novaCategoriaTI.permite_ser_periferico" /> Pode ser periférico</label>
            <label><input type="checkbox" name="cti-novo-tem" [(ngModel)]="novaCategoriaTI.permite_ter_perifericos" /> Pode ter periféricos</label>
            <label><input type="checkbox" name="cti-novo-specs" [(ngModel)]="novaCategoriaTI.exige_specs_txt" /> Importar specs (.txt)</label>
          </div>
        </div>
        <div class="pat-barra-inferior"><button type="button" class="acao-primaria" [disabled]="!novaCategoriaTI.nome.trim()" (click)="criarCategoriaTI()">Criar categoria TI</button></div>

        <h3 class="pat-subtitulo">Categorias cadastradas</h3>
        <ul class="pat-lista-itens">
          @for (c of categoriasTI(); track c.id) {
            <li [class.inativo]="!c.ativo">
              <div>
                <strong>{{ c.nome }}</strong>
                @if (!c.ativo) { <span class="pat-selo-prefixo inativo">inativa</span> }
              </div>
              <div class="linha-caixas">
                <label><input type="checkbox" [name]="'cti-modelo-' + c.id" [(ngModel)]="c.exige_modelo" /> Exige Modelo</label>
                <label><input type="checkbox" [name]="'cti-marca-' + c.id" [(ngModel)]="c.exige_marca" /> Exige Marca</label>
                <label><input type="checkbox" [name]="'cti-ip-' + c.id" [(ngModel)]="c.exige_ip" /> Exige IP</label>
                <label><input type="checkbox" [name]="'cti-mac-' + c.id" [(ngModel)]="c.exige_mac" /> Exige MAC</label>
                <label><input type="checkbox" [name]="'cti-ram-' + c.id" [(ngModel)]="c.exige_ram" /> Exige RAM</label>
                <label><input type="checkbox" [name]="'cti-cpu-' + c.id" [(ngModel)]="c.exige_processador" /> Exige Processador</label>
                <label><input type="checkbox" [name]="'cti-disk-' + c.id" [(ngModel)]="c.exige_armazenamento" /> Exige Armazenamento</label>
                <label><input type="checkbox" [name]="'cti-peri-' + c.id" [(ngModel)]="c.permite_ser_periferico" /> Pode ser periférico</label>
                <label><input type="checkbox" [name]="'cti-tem-' + c.id" [(ngModel)]="c.permite_ter_perifericos" /> Pode ter periféricos</label>
                <label><input type="checkbox" [name]="'cti-specs-' + c.id" [(ngModel)]="c.exige_specs_txt" /> Importar specs (.txt)</label>
              </div>
              <div class="pat-acoes-item">
                <button type="button" class="acao-secundaria acao-pequena" (click)="salvarCategoriaTI(c)">Salvar</button>
                <button type="button" class="acao-secundaria acao-pequena" (click)="toggleAtivaCategoriaTI(c)">{{ c.ativo ? 'Inativar' : 'Ativar' }}</button>
                <button type="button" class="acao-perigo acao-pequena" (click)="iniciarExclusaoCategoriaTI(c)">Excluir</button>
              </div>

              <!-- Painel inline de confirmação de exclusão — aparece só para a categoria sendo excluída -->
              @if (exclusaoCategoriaTI()?.id === c.id) {
                <div class="pat-painel-acao">
                  @if (exclusaoCategoriaTI()!.qtdBens > 0) {
                    <p><strong>{{ exclusaoCategoriaTI()!.qtdBens }} bem{{ exclusaoCategoriaTI()!.qtdBens !== 1 ? 'ns usam' : ' usa' }} esta categoria.</strong> Escolha o que fazer:</p>
                    <div class="pat-linha-campo">
                      <label for="cti-migrar">Migrar bens para</label>
                      <select id="cti-migrar" name="cti-migrar" [(ngModel)]="exclusaoCategoriaTI()!.migrarParaId">
                        <option value="">— Remover categoria dos bens —</option>
                        @for (outra of categoriasTI(); track outra.id) {
                          @if (outra.id !== c.id && outra.ativo) {
                            <option [value]="outra.id">{{ outra.nome }}</option>
                          }
                        }
                      </select>
                    </div>
                  } @else {
                    <p>Confirma a exclusão da categoria <strong>{{ c.nome }}</strong>?</p>
                  }
                  <div class="pat-acoes-item">
                    <button type="button" class="acao-perigo acao-pequena" (click)="confirmarExclusaoCategoriaTI()">Excluir</button>
                    <button type="button" class="acao-secundaria acao-pequena" (click)="exclusaoCategoriaTI.set(null)">Cancelar</button>
                  </div>
                </div>
              }
            </li>
          } @empty { <li class="estado-vazio">Nenhuma categoria TI cadastrada.</li> }
        </ul>
      }

    </section>
  `,
})
export class ParametrosPatrimonioComponent implements OnInit {
  private readonly api = inject(PatrimonioApiService);
  private readonly dialogos = inject(DialogosService);
  private readonly estado = inject(PatrimonioEstadoService);
  protected readonly aba = signal<Aba>('geral');
  protected readonly grupos = signal<Grupo[]>([]);
  protected readonly prefixos = signal<PrefixoChapa[]>([]);
  protected readonly categoriasTI = signal<CategoriaTI[]>([]);
  // Controla qual categoria está aguardando confirmação de exclusão e quantos bens ela tem
  protected readonly exclusaoCategoriaTI = signal<{ id: string; qtdBens: number; migrarParaId: string } | null>(null);
  protected novoPrefixo = '';
  protected ufesp = '';
  protected novo = { codigo: '', nome: '', vida: null as number | null, residual: '10' };
  protected novaCategoriaTI = { nome: '', exige_modelo: false, exige_marca: false, exige_ip: false, exige_mac: false, exige_ram: false, exige_processador: false, exige_armazenamento: false, permite_ser_periferico: true, permite_ter_perifericos: false, exige_specs_txt: false };

  ngOnInit(): void {
    this.api.parametros().subscribe((p) => (this.ufesp = p.ufesp));
    this.carregar();
  }

  private carregar(): void {
    this.api.grupos(true).subscribe((g) => { this.grupos.set(g); void this.estado.carregar(true); });
    this.api.prefixos(true).subscribe((p) => this.prefixos.set(p));
    // Carrega todas as categorias TI, inclusive as inativas, para o administrador poder reativá-las
    this.api.categoriasTI(false).subscribe((c) => this.categoriasTI.set(c));
  }

  protected salvarUfesp(): void {
    this.api.salvarParametros(this.ufesp.trim().replace(',', '.')).subscribe({ next: (p) => (this.ufesp = p.ufesp), error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível salvar a UFESP') });
  }

  protected salvar(g: Grupo): void {
    this.api.atualizarGrupo(g.id, { vida_util_meses: g.vida_util_meses, residual_percentual: String(g.residual_percentual).replace(',', '.'), deprecia: g.deprecia }).subscribe({
      next: () => this.carregar(), error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível salvar o grupo'),
    });
  }

  protected criar(): void {
    this.api.criarGrupo({ codigo: this.novo.codigo.trim(), nome: this.novo.nome.trim(), vida_util_meses: this.novo.vida, residual_percentual: this.novo.residual.replace(',', '.') }).subscribe({
      next: () => { this.novo = { codigo: '', nome: '', vida: null, residual: '10' }; this.carregar(); }, error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível criar o grupo'),
    });
  }

  protected async excluir(g: Grupo): Promise<void> {
    if (await this.dialogos.confirmar({ titulo: `Excluir o grupo ${g.codigo}?`, mensagem: 'Grupo com bens só pode ser inativado.', rotuloConfirmar: 'Excluir', segundos: 2 })) {
      this.api.excluirGrupo(g.id).subscribe({ next: () => this.carregar(), error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível excluir') });
    }
  }

  protected criarPrefixo(): void {
    if (!this.novoPrefixo.trim()) return;
    this.api.criarPrefixo(this.novoPrefixo.trim()).subscribe({
      next: () => { this.novoPrefixo = ''; this.carregar(); }, error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível criar o prefixo'),
    });
  }

  protected tornarPadrao(p: PrefixoChapa): void {
    this.api.atualizarPrefixo(p.id, { padrao: true }).subscribe({ next: () => this.carregar(), error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível trocar o padrão') });
  }

  protected alternarAtivo(p: PrefixoChapa): void {
    this.api.atualizarPrefixo(p.id, { ativo: !p.ativo }).subscribe({ next: () => this.carregar(), error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível alterar o prefixo') });
  }

  protected async excluirPrefixo(p: PrefixoChapa): Promise<void> {
    if (await this.dialogos.confirmar({ titulo: `Excluir o prefixo ${p.codigo}?`, mensagem: 'Prefixo com bens só pode ser inativado.', rotuloConfirmar: 'Excluir', segundos: 2 })) {
      this.api.excluirPrefixo(p.id).subscribe({ next: () => this.carregar(), error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível excluir') });
    }
  }

  protected salvarCategoriaTI(c: CategoriaTI): void {
    this.api.atualizarCategoriaTI(c.id, { exige_modelo: c.exige_modelo, exige_marca: c.exige_marca, exige_ip: c.exige_ip, exige_mac: c.exige_mac, exige_ram: c.exige_ram, exige_processador: c.exige_processador, exige_armazenamento: c.exige_armazenamento, permite_ser_periferico: c.permite_ser_periferico, permite_ter_perifericos: c.permite_ter_perifericos, exige_specs_txt: c.exige_specs_txt }).subscribe({
      next: () => this.carregar(), error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível salvar a categoria TI'),
    });
  }

  protected toggleAtivaCategoriaTI(c: CategoriaTI): void {
    this.api.atualizarCategoriaTI(c.id, { ativo: !c.ativo }).subscribe({
      next: () => this.carregar(), error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível alterar a categoria TI'),
    });
  }

  protected iniciarExclusaoCategoriaTI(c: CategoriaTI): void {
    // Fecha outro painel aberto e tenta excluir diretamente; se houver bens (409), abre o painel
    this.exclusaoCategoriaTI.set(null);
    this.api.excluirCategoriaTI(c.id).subscribe({
      next: () => this.carregar(),
      error: (e) => {
        // 409 em_uso → abre painel de escolha com a contagem extraída da mensagem
        if (e?.error?.codigo === 'em_uso') {
          const msg: string = e.error?.detalhe ?? '';
          const match = msg.match(/(\d+)/);
          this.exclusaoCategoriaTI.set({ id: c.id, qtdBens: match ? Number(match[1]) : 1, migrarParaId: '' });
        } else {
          this.dialogos.mostrarErro(e, 'Não foi possível excluir a categoria TI');
        }
      },
    });
  }

  protected confirmarExclusaoCategoriaTI(): void {
    const estado = this.exclusaoCategoriaTI();
    if (!estado) return;
    const opcoes = estado.migrarParaId
      ? { migrar_para_id: estado.migrarParaId }
      : { forcar: true };
    this.api.excluirCategoriaTI(estado.id, opcoes).subscribe({
      next: () => { this.exclusaoCategoriaTI.set(null); this.carregar(); },
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível excluir a categoria TI'),
    });
  }

  protected criarCategoriaTI(): void {
    if (!this.novaCategoriaTI.nome.trim()) return;
    this.api.criarCategoriaTI({ ...this.novaCategoriaTI, nome: this.novaCategoriaTI.nome.trim() }).subscribe({
      next: () => { this.novaCategoriaTI = { nome: '', exige_modelo: false, exige_marca: false, exige_ip: false, exige_mac: false, exige_ram: false, exige_processador: false, exige_armazenamento: false, permite_ser_periferico: true, permite_ter_perifericos: false, exige_specs_txt: false }; this.carregar(); },
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível criar a categoria TI'),
    });
  }
}
