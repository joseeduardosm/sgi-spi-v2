/**
 * =============================================================================
 * ARQUIVO: seletor-pessoas-rdm.component.ts
 * AUTOR: José Eduardo Santana Martins
 *
 * FINALIDADE:
 * Componente de seleção de pessoas para campos da RDM (executor, responsável,
 * solicitante). Exibe os nomes como dropdown filtrado ao digitar e mostra as
 * seleções como chips com botão de remoção.
 *
 * RESUMO TÉCNICO:
 * Componente standalone que recebe a lista de nomes possíveis ([fonte]) e um
 * valor texto ([(valor)], CSV de nomes para múltiplo ou nome único para simples).
 * Ao focar o campo de busca, abre um dropdown com os nomes ainda não
 * selecionados que contenham o texto digitado. Clicar num item seleciona;
 * clicar no ✕ do chip remove. O dropdown fecha ao perder o foco (com delay
 * para permitir que o clique nos itens seja processado antes do blur).
 * O [disabled] é passado explicitamente pois o componente fica dentro de um
 * <fieldset disabled>, mas os botões-chip precisam ser desabilitados à parte.
 *
 * FINALIDADE DE NEGÓCIO:
 * A RDM exige informar quem executa, quem é responsável e quem será comunicado.
 * Este componente agiliza a escolha dos colegas da equipe sem obrigar a memorizar
 * os nomes, mantendo o valor como texto simples (compatível com o PDF e o backend).
 *
 * CONTEXTO NO SISTEMA:
 * Usado exclusivamente em rdm-tarefa.component.ts, que passa a lista de nomes
 * vinda da API (campo `membros` ou `lideres` de RdmLeitura). O valor armazenado
 * na RDM (formulário JSON) continua sendo texto livre; nenhum ID de usuário é
 * salvo. O input se chama [fonte] para distinguir de [membros] (legado) e
 * deixar claro que a lista pode ser membros ou líderes, conforme o campo.
 *
 * =============================================================================
 */

import { Component, EventEmitter, Input, OnChanges, Output } from '@angular/core';
import { FormsModule } from '@angular/forms';

@Component({
  selector: 'app-seletor-pessoas-rdm',
  standalone: true,
  imports: [FormsModule],
  styles: [`
    /* Envoltório geral: chips dos selecionados + campo de busca + dropdown */
    .seletor-pessoas-rdm {
      display: flex; flex-direction: column; gap: 4px; position: relative;
    }

    /* Faixa de chips com os nomes já selecionados */
    .chips-selecionados {
      display: flex; flex-wrap: wrap; gap: 4px;
    }

    /* Um chip: pílula vermelha com o nome e o botão de remoção */
    .chip-selecionado {
      display: inline-flex; align-items: center; gap: 4px;
      padding: 2px 8px; border-radius: var(--spi-raio-pilula);
      background: var(--spi-vermelho-suave); border: 1px solid var(--spi-vermelho);
      color: var(--spi-vermelho); font-size: 12px; font-weight: 600;

      /* Botão ✕: sem estilo de botão, só o ícone */
      button {
        display: inline-flex; align-items: center; justify-content: center;
        background: none; border: none; padding: 0; margin: 0;
        cursor: pointer; color: inherit; font-size: 14px; line-height: 1;
        &:hover { opacity: 0.7; }
      }
    }

    /* Dropdown com os nomes filtrados */
    .dropdown-pessoas {
      position: absolute; top: 100%; left: 0; right: 0; z-index: 200;
      list-style: none; margin: 2px 0 0; padding: 4px 0;
      background: var(--spi-fundo-elevado); border: 1px solid var(--spi-borda-campo);
      border-radius: var(--spi-raio-m); box-shadow: var(--spi-sombra-menu);
      max-height: 200px; overflow-y: auto;

      li {
        padding: 6px 12px; cursor: pointer; font-size: 13px; color: var(--spi-texto);
        &:hover, &.focado { background: var(--spi-vermelho-suave); color: var(--spi-vermelho); }
      }
    }
  `],
  template: `
    <div class="seletor-pessoas-rdm">
      <!-- Chips dos nomes já selecionados (com ✕ para remover) -->
      @if (selecionados.length > 0) {
        <div class="chips-selecionados" [attr.aria-hidden]="desabilitado || null">
          @for (nome of selecionados; track nome) {
            <span class="chip-selecionado">
              {{ nome }}
              @if (!desabilitado) {
                <button type="button" [attr.aria-label]="'Remover ' + nome" (mousedown)="remover(nome)">✕</button>
              }
            </span>
          }
        </div>
      }

      <!-- Campo de busca: mostra sempre (modo simples: só quando não há seleção, ou substitui) -->
      @if (!desabilitado && (multiplo || selecionados.length === 0)) {
        <div style="position: relative">
          <input [id]="idCampo" [name]="nomeCampo" [(ngModel)]="textoBusca"
                 [placeholder]="placeholder || 'Buscar membro…'"
                 autocomplete="off"
                 (focus)="abrirDropdown()"
                 (input)="abrirDropdown()"
                 (blur)="agendarFechamento()" />
          @if (dropdownAberto && opcoesFiltradas.length > 0) {
            <ul class="dropdown-pessoas" role="listbox">
              @for (nome of opcoesFiltradas; track nome) {
                <li role="option" (mousedown)="selecionar(nome)">{{ nome }}</li>
              }
            </ul>
          }
        </div>
      }

      <!-- Modo desabilitado sem seleção: mostra o valor bruto como campo somente leitura -->
      @if (desabilitado && selecionados.length === 0 && valor) {
        <input [id]="idCampo" [value]="valor" [disabled]="true" />
      }
    </div>
  `,
})
export class SeletorPessoasRdmComponent implements OnChanges {
  /** Lista de nomes possíveis (membros ou líderes da equipe). */
  @Input() fonte: string[] = [];

  /** Valor atual do campo (nome único ou nomes separados por vírgula e espaço). */
  @Input() valor = '';
  @Output() valorChange = new EventEmitter<string>();

  /** True → campos e chips ficam desabilitados. */
  @Input() desabilitado = false;

  /** Quando false, clicar num item substitui o valor inteiro (campo de pessoa única). */
  @Input() multiplo = true;

  /** Atributo id do `<input>` interno (para o `<label for>` do pai funcionar). */
  @Input() idCampo = '';

  /** Atributo name do `<input>` interno. */
  @Input() nomeCampo = '';

  /** Texto de placeholder exibido no campo de busca. */
  @Input() placeholder = '';

  /** Texto digitado no campo de busca. */
  protected textoBusca = '';

  /** Controla se o dropdown está visível. */
  protected dropdownAberto = false;

  /** Nomes já selecionados (parseia o CSV de `valor`). */
  get selecionados(): string[] {
    return this.valor ? this.valor.split(',').map((s) => s.trim()).filter(Boolean) : [];
  }

  /** Nomes da fonte que ainda não estão selecionados e batem com a busca. */
  get opcoesFiltradas(): string[] {
    const busca = this.textoBusca.trim().toLowerCase();
    const jaEsta = new Set(this.selecionados.map((s) => s.toLowerCase()));
    return this.fonte.filter((n) => !jaEsta.has(n.toLowerCase()) && (!busca || n.toLowerCase().includes(busca)));
  }

  ngOnChanges(): void {
    // Limpa a busca ao receber uma nova lista (evita lixo de digitação anterior)
    this.textoBusca = '';
  }

  protected abrirDropdown(): void {
    this.dropdownAberto = true;
  }

  /**
   * Fecha o dropdown com um pequeno delay para que o `mousedown` nos itens
   * seja processado antes que o `blur` do input feche tudo.
   */
  protected agendarFechamento(): void {
    setTimeout(() => { this.dropdownAberto = false; }, 150);
  }

  /** Seleciona um nome do dropdown: acrescenta ao CSV (múltiplo) ou substitui (único). */
  protected selecionar(nome: string): void {
    if (this.multiplo) {
      const atual = this.selecionados;
      this.valorChange.emit([...atual, nome].join(', '));
    } else {
      this.valorChange.emit(nome);
    }
    this.textoBusca = '';
    this.dropdownAberto = false;
  }

  /** Remove um nome do CSV. */
  protected remover(nome: string): void {
    const nomeLower = nome.toLowerCase();
    const atuais = this.selecionados.filter((s) => s.toLowerCase() !== nomeLower);
    this.valorChange.emit(atuais.join(', '));
  }
}
