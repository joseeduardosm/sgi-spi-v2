// Criado por José Eduardo Santana Martins
// Este arquivo serve para testar o seletor de pessoas da RDM: lista ao focar, busca sem acentos, teclado e seleção múltipla.

import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { SeletorPessoasRdmComponent } from './seletor-pessoas-rdm.component';

function montar(valor = '', multiplo = true) {
  const fixture = TestBed.createComponent(SeletorPessoasRdmComponent);
  const c = fixture.componentInstance;
  c.fonte = ['José Martins', 'Ana Souza', 'Beto Lima'];
  c.valor = valor;
  c.multiplo = multiplo;
  const emitidos: string[] = [];
  c.valorChange.subscribe((v) => { emitidos.push(v); c.valor = v; });
  fixture.detectChanges();
  return { fixture, raiz: fixture.nativeElement as HTMLElement, emitidos };
}

describe('SeletorPessoasRdmComponent', () => {
  it('abre a lista ao focar e acha nomes sem acento', async () => {
    const { fixture, raiz } = montar();
    const campo = raiz.querySelector('input')!;
    campo.value = 'jose';
    campo.dispatchEvent(new Event('input'));
    campo.dispatchEvent(new Event('focus'));
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    expect([...raiz.querySelectorAll('.dropdown-pessoas li')].map((li) => li.textContent?.trim())).toEqual(['José Martins']);
  });

  it('setas e Enter escolhem pelo teclado; no múltiplo a lista segue aberta sem o já escolhido', () => {
    const { fixture, raiz, emitidos } = montar('Ana Souza');
    const campo = raiz.querySelector('input')!;
    campo.dispatchEvent(new Event('focus'));
    fixture.detectChanges();
    campo.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown' }));
    campo.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }));
    fixture.detectChanges();
    expect(emitidos).toEqual(['Ana Souza, Beto Lima']);
    expect([...raiz.querySelectorAll('.dropdown-pessoas li')].map((li) => li.textContent?.trim())).toEqual(['José Martins']);
  });
});
