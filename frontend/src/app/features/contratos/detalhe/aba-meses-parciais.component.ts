// ARQUIVO: aba-meses-parciais.component.ts
// AUTOR: José Eduardo Santana Martins
// FINALIDADE: Aba "Meses parciais" do contrato — permite ao fiscal definir a quantidade de cada item contínuo nos meses parciais
// RESUMO TÉCNICO: Componente Angular que exibe grade editável (item × mês parcial) com override de quantidade e modal de confirmação com timer
// NEGÓCIO: Meses parciais são o primeiro/último mês com fator < 1; o cálculo automático pode não representar a intenção real do fiscal
// CONTEXTO: Componente 2 do plano de versionamento de itens / meses parciais

import { Component, inject, input, OnInit, output, signal } from '@angular/core';
import { DatePipe, DecimalPipe } from '@angular/common';
import { FormsModule } from '@angular/forms';

import { DialogosService } from '../../../shared/servicos/dialogos.service';
import { ContratosApiService } from '../compartilhado/contratos-api.service';
import { GradeMesParcial, LinhaItemMesParcial } from '../compartilhado/contratos.models';

/** Componente da aba "Meses parciais" — grade editável de quantidades para meses com fator < 1. */
@Component({
  selector: 'app-aba-meses-parciais',
  imports: [FormsModule, DatePipe, DecimalPipe],
  template: `
    <section class="cartao-dados" aria-labelledby="titulo-meses-parciais">
      <header>
        <div>
          <h2 id="titulo-meses-parciais">Meses parciais</h2>
          <small>O contrato inicia ou encerra no meio do mês. Informe a quantidade real que será medida nesses meses; deixar em branco usa o cálculo automático (pró-rata ou integral, conforme o item).</small>
        </div>
      </header>
      <div class="corpo">
        @if (grade() === null) {
          <p class="estado-vazio">Carregando…</p>
        } @else if (grade()!.meses.length === 0) {
          <p class="estado-vazio">Este contrato não possui meses parciais (inicia e encerra sempre no dia 1 e no último dia).</p>
        } @else {
          <div class="tabela-gestao-envoltorio">
            <table class="tabela-gestao">
              <thead>
                <tr>
                  <th>Item</th>
                  @for (mes of grade()!.meses; track mes) {
                    <th>{{ mes | date: 'MM/yyyy' }} <small style="display:block;font-weight:400">fator {{ fator(mes) | number: '1.4-4' }}</small></th>
                  }
                </tr>
              </thead>
              <tbody>
                @for (item of itensDistintos(); track item) {
                  <tr>
                    <td><strong>{{ item }}</strong></td>
                    @for (mes of grade()!.meses; track mes) {
                      <td>
                        <!-- Campo editável: vazio = usar cálculo automático -->
                        <input class="campo-tabela"
                               inputmode="decimal"
                               [name]="item + mes"
                               [attr.placeholder]="qtdAutoFormatada(item, mes)"
                               [(ngModel)]="grade_editavel[item + '|' + mes]"
                               (change)="marcarAlterado()" />
                        <small style="display:block;color:var(--cor-texto-secundario);font-size:11px">auto: {{ qtdAutoFormatada(item, mes) }}</small>
                      </td>
                    }
                  </tr>
                }
              </tbody>
            </table>
          </div>
          <p class="dica-formulario">Deixe o campo em branco para usar o cálculo automático (exibido abaixo de cada campo). O valor digitado substitui apenas aquele mês.</p>
        }
      </div>
      @if (grade() && grade()!.meses.length > 0) {
        <footer style="display: flex; justify-content: flex-end; padding: 12px 22px; border-top: 1px solid var(--cor-borda)">
          <button type="button" class="acao-primaria" (click)="salvar()" [disabled]="ocupado()">Salvar</button>
        </footer>
      }
    </section>

    <!-- Modal de confirmação com timer de 5s quando as quantidades não batem com os dias -->
    @if (mostrandoAviso()) {
      <div class="fundo-modal" role="presentation" (click)="cancelarAviso()"></div>
      <section class="modal-portal" role="dialog" aria-modal="true" aria-labelledby="titulo-aviso-parcial">
        <header>
          <h2 id="titulo-aviso-parcial">Atenção — quantidades atípicas</h2>
          <button type="button" aria-label="Fechar" (click)="cancelarAviso()">×</button>
        </header>
        <div style="padding: 16px">
          <p>Algumas quantidades informadas não são proporcionais aos dias do mês:</p>
          <ul style="margin: 8px 0; padding-left: 20px; font-size: 13px">
            @for (av of avisosAtipicos(); track av) { <li>{{ av }}</li> }
          </ul>
          <p><strong>Pense bem antes de prosseguir.</strong> Se a quantidade for intencional (ex.: o serviço parou de vez em vez), clique em Confirmar.</p>
          @if (segundosRestantes() > 0) {
            <p style="color: var(--cor-alerta); font-size: 13px">Aguarde {{ segundosRestantes() }}s para confirmar…</p>
          }
        </div>
        <footer style="display:flex; gap: 8px; justify-content: flex-end; padding: 12px 16px">
          <button type="button" class="acao-secundaria" (click)="cancelarAviso()">Cancelar</button>
          <button type="button" class="acao-primaria" [disabled]="segundosRestantes() > 0" (click)="confirmarSalvar()">
            {{ segundosRestantes() > 0 ? 'Aguarde ' + segundosRestantes() + 's…' : 'Confirmar e salvar' }}
          </button>
        </footer>
      </section>
    }
  `,
})
export class AbaMesParcialComponent implements OnInit {
  readonly contratoId = input.required<string>();
  /** Emitido após o usuário salvar com sucesso (quantidades definidas ou confirmação de automático). */
  readonly salvo = output<void>();

  private readonly api = inject(ContratosApiService);
  private readonly dialogos = inject(DialogosService);

  protected readonly grade = signal<GradeMesParcial | null>(null);
  protected readonly ocupado = signal(false);
  protected readonly mostrandoAviso = signal(false);
  protected readonly avisosAtipicos = signal<string[]>([]);
  protected readonly segundosRestantes = signal(0);

  /** Mapa chave "descricao|YYYY-MM-DD" → valor digitado pelo usuário. */
  protected grade_editavel: Record<string, string> = {};
  private alterado = false;
  private timerAviso: ReturnType<typeof setInterval> | null = null;

  ngOnInit(): void {
    this.carregar();
  }

  private carregar(): void {
    this.api.obterMesParciais(this.contratoId()).subscribe({
      next: (g) => { this.grade.set(g); this.inicializarGrade(g); },
      error: (e) => this.dialogos.mostrarErro(e, 'Não foi possível carregar os meses parciais'),
    });
  }

  private inicializarGrade(g: GradeMesParcial): void {
    this.grade_editavel = {};
    for (const linha of g.linhas) {
      if (linha.quantidade_manual !== null) {
        this.grade_editavel[linha.descricao + '|' + linha.competencia] = String(linha.quantidade_manual).replace('.', ',');
      }
    }
  }

  protected itensDistintos(): string[] {
    if (!this.grade()) return [];
    return [...new Set(this.grade()!.linhas.map((l) => l.descricao))];
  }

  protected fator(mes: string): number {
    const linha = this.grade()?.linhas.find((l) => l.competencia === mes);
    return linha ? Number(linha.fator) : 1;
  }

  protected qtdAutoFormatada(item: string, mes: string): string {
    const linha = this.grade()?.linhas.find((l) => l.descricao === item && l.competencia === mes);
    if (!linha) return '—';
    return Number(linha.quantidade_automatica).toLocaleString('pt-BR', { maximumFractionDigits: 4 });
  }

  protected marcarAlterado(): void {
    this.alterado = true;
  }

  protected salvar(): void {
    if (!this.grade()) return;
    // Monta as linhas a salvar
    const linhas = this.montarLinhas();
    // Verifica quantidades atípicas (não proporcionais aos dias) antes de salvar
    const avisos = this.verificarAtipicos(linhas);
    if (avisos.length > 0) {
      this.avisosAtipicos.set(avisos);
      this.mostrandoAviso.set(true);
      this.iniciarTimerAviso();
    } else {
      this.enviarSalvar(linhas);
    }
  }

  /**
   * Monta as linhas a enviar para a API: itens com override definido (ou null para remover).
   * Inclui todos os itens × meses da grade para possibilitar remoção de overrides.
   */
  private montarLinhas(): LinhaItemMesParcial[] {
    const g = this.grade()!;
    return g.linhas.map((orig) => {
      const chave = orig.descricao + '|' + orig.competencia;
      const digitado = this.grade_editavel[chave];
      let quantidade_manual: number | null = null;
      if (digitado && digitado.trim() !== '') {
        quantidade_manual = parseFloat(digitado.replace(',', '.'));
      }
      return { ...orig, quantidade_manual } as unknown as LinhaItemMesParcial;
    });
  }

  /**
   * Verifica se alguma quantidade digitada é "atípica": mais de 20% acima ou abaixo do esperado
   * pelo fator do mês. Devolve lista de avisos descritivos.
   */
  private verificarAtipicos(linhas: LinhaItemMesParcial[]): string[] {
    const avisos: string[] = [];
    for (const l of linhas) {
      if (l.quantidade_manual === null) continue;
      const esperada = Number(l.quantidade_automatica);
      if (esperada === 0) continue;
      const ratio = Number(l.quantidade_manual) / esperada;
      // Avisa se a diferença for maior que 20% (proporção fora de [0.8, 1.2])
      if (ratio < 0.8 || ratio > 1.2) {
        const pct = Math.round((ratio - 1) * 100);
        const sinal = pct > 0 ? '+' : '';
        avisos.push(`${l.descricao} em ${new Date(l.competencia + 'T00:00:00').toLocaleDateString('pt-BR', { month: '2-digit', year: 'numeric' })}: informado ${Number(l.quantidade_manual).toLocaleString('pt-BR', { maximumFractionDigits: 4 })} vs esperado ${esperada.toLocaleString('pt-BR', { maximumFractionDigits: 4 })} (${sinal}${pct}%)`);
      }
    }
    return avisos;
  }

  private iniciarTimerAviso(): void {
    this.segundosRestantes.set(5);
    this.timerAviso = setInterval(() => {
      const atual = this.segundosRestantes();
      if (atual <= 1) {
        this.segundosRestantes.set(0);
        if (this.timerAviso) { clearInterval(this.timerAviso); this.timerAviso = null; }
      } else {
        this.segundosRestantes.set(atual - 1);
      }
    }, 1000);
  }

  protected cancelarAviso(): void {
    this.mostrandoAviso.set(false);
    if (this.timerAviso) { clearInterval(this.timerAviso); this.timerAviso = null; }
  }

  protected confirmarSalvar(): void {
    this.mostrandoAviso.set(false);
    if (this.timerAviso) { clearInterval(this.timerAviso); this.timerAviso = null; }
    this.enviarSalvar(this.montarLinhas());
  }

  private enviarSalvar(linhas: LinhaItemMesParcial[]): void {
    this.ocupado.set(true);
    this.api.salvarMesParciais(this.contratoId(), linhas).subscribe({
      next: (g) => {
        this.ocupado.set(false);
        this.grade.set(g);
        this.inicializarGrade(g);
        this.alterado = false;
        this.dialogos.avisar('Meses parciais salvos', 'As quantidades foram registradas. As competências abertas serão atualizadas no próximo acesso.');
        this.salvo.emit();
      },
      error: (e) => { this.ocupado.set(false); this.dialogos.mostrarErro(e, 'Não foi possível salvar'); },
    });
  }
}
