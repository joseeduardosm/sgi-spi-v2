/**
 * =============================================================================
 * ARQUIVO: mascara-data-hora.directive.ts
 * AUTOR: José Eduardo Santana Martins
 *
 * FINALIDADE:
 * Diretivas de máscara para campos de data/hora e só hora na RDM.
 * Insere os separadores automaticamente enquanto o usuário digita.
 *
 * RESUMO TÉCNICO:
 * MascaraDataHoraDirective aplica ao seletor [appMascaraDataHora] e formata
 * a entrada como dd/mm/aaaa hh:mm (12 dígitos + 4 separadores = 16 chars).
 * MascaraHoraDirective aplica ao seletor [appMascaraHora] e formata como
 * hh:mm (4 dígitos + 1 separador = 5 chars). Ambas bloqueiam caracteres não
 * numéricos e usam um flag `aplicando` para evitar loop infinito ao redigir o
 * evento nativo de input que sincroniza o ngModel.
 *
 * FINALIDADE DE NEGÓCIO:
 * Na RDM, datas e horas precisam seguir o formato padronizado da Prodesp para
 * aparecer corretamente no PDF aprovado. A máscara evita erros de digitação e
 * dispensa instruções adicionais ao usuário.
 *
 * CONTEXTO NO SISTEMA:
 * Usadas exclusivamente em rdm-tarefa.component.ts, nos campos de início/término
 * do cronograma e da janela de implantação (data/hora) e nos campos de duração
 * (hora). Importadas diretamente na lista `imports` do componente standalone.
 *
 * =============================================================================
 */

import { Directive, HostListener } from '@angular/core';

/** Formata `nDigitos` dígitos no padrão dd/mm/aaaa hh:mm. */
function formatarDataHora(raw: string): string {
  // Extrai só os dígitos e limita a 12 (dois por campo: dd mm aaaa(4) hh mm)
  const d = raw.replace(/\D/g, '').slice(0, 12);
  let r = '';
  if (d.length > 0) r += d.slice(0, 2);                         // dd
  if (d.length >= 3) r += '/' + d.slice(2, 4);                  // /mm
  if (d.length >= 5) r += '/' + d.slice(4, 8);                  // /aaaa
  if (d.length >= 9) r += ' ' + d.slice(8, 10);                 // hh (com espaço)
  if (d.length >= 11) r += ':' + d.slice(10, 12);               // :mm
  return r;
}

/** Formata `nDigitos` dígitos no padrão hh:mm. */
function formatarHora(raw: string): string {
  const d = raw.replace(/\D/g, '').slice(0, 4);
  let r = '';
  if (d.length > 0) r += d.slice(0, 2);                         // hh
  if (d.length >= 3) r += ':' + d.slice(2, 4);                  // :mm
  return r;
}

/**
 * Aplica a máscara dd/mm/aaaa hh:mm ao campo de texto marcado com
 * [appMascaraDataHora]. Insere separadores automaticamente enquanto o usuário
 * digita e bloqueia qualquer caractere que não seja dígito.
 */
@Directive({ selector: '[appMascaraDataHora]', standalone: true })
export class MascaraDataHoraDirective {
  // Flag que evita loop: ao redispachar o evento após ajustar o valor,
  // a diretiva vê o flag ligado e retorna imediatamente.
  private aplicando = false;

  @HostListener('input', ['$event'])
  onInput(evento: Event): void {
    if (this.aplicando) return;
    const input = evento.target as HTMLInputElement;
    const formatado = formatarDataHora(input.value);
    if (input.value === formatado) return;
    this.aplicando = true;
    input.value = formatado;
    // Redispacha o evento para que o ngModel leia o valor formatado
    input.dispatchEvent(new Event('input', { bubbles: true }));
    this.aplicando = false;
  }

  @HostListener('keydown', ['$event'])
  onKeydown(evento: KeyboardEvent): void {
    // Teclas de controle sempre passam; só bloqueia o que não é dígito
    if (evento.ctrlKey || evento.metaKey) return;
    if (['Backspace', 'Delete', 'ArrowLeft', 'ArrowRight', 'Tab', 'Enter', 'Escape'].includes(evento.key)) return;
    if (!/^\d$/.test(evento.key)) evento.preventDefault();
  }
}

/**
 * Aplica a máscara hh:mm ao campo de texto marcado com [appMascaraHora].
 * Insere o ":" automaticamente após os dois dígitos da hora.
 */
@Directive({ selector: '[appMascaraHora]', standalone: true })
export class MascaraHoraDirective {
  private aplicando = false;

  @HostListener('input', ['$event'])
  onInput(evento: Event): void {
    if (this.aplicando) return;
    const input = evento.target as HTMLInputElement;
    const formatado = formatarHora(input.value);
    if (input.value === formatado) return;
    this.aplicando = true;
    input.value = formatado;
    input.dispatchEvent(new Event('input', { bubbles: true }));
    this.aplicando = false;
  }

  @HostListener('keydown', ['$event'])
  onKeydown(evento: KeyboardEvent): void {
    if (evento.ctrlKey || evento.metaKey) return;
    if (['Backspace', 'Delete', 'ArrowLeft', 'ArrowRight', 'Tab', 'Enter', 'Escape'].includes(evento.key)) return;
    if (!/^\d$/.test(evento.key)) evento.preventDefault();
  }
}
