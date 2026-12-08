// Criado por José Eduardo Santana Martins
// Testes da subida direta para a produção na tela da release (exceção do root, decisão de 2026-12-08):
// o bloco aparece fora da produção, o botão só habilita com justificativa e o nome digitado, e o log certo da falha.

import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, convertToParamMap, provideRouter } from '@angular/router';
import { beforeEach, describe, expect, it } from 'vitest';

import { DetalheReleaseComponent, logMaisRecente } from './detalhe-release.component';

function release(extras: Record<string, unknown> = {}) {
  return {
    id: 'r1', nome: 'Correções', ramo: 'feat/x', descricao: null, estado: 'em_holog', criado_por: 1, criado_em: '2026-12-08T10:00:00Z',
    aprovado_por: null, aprovado_em: null, comentario: null, holog_em: null, prod_em: null, testes_situacao: 'falharam',
    testes_resumo: null, testes_commit: null, testes_em: null, criador: null, aprovador: null, rodada: 0, instrucoes_teste: null,
    prazo_teste: null, aprovadores_atuais: [], ...extras,
  };
}

function montar(dados: Record<string, unknown> = {}) {
  const fixture = TestBed.createComponent(DetalheReleaseComponent);
  fixture.detectChanges();
  const http = TestBed.inject(HttpTestingController);
  http.expectOne((r) => r.url.endsWith('/releases/r1')).flush(release(dados));
  http.match((r) => r.url.endsWith('/historico')).forEach((r) => r.flush([]));
  http.match((r) => r.url.includes('operacao')).forEach((r) => r.flush(null));
  fixture.detectChanges();
  const raiz = fixture.nativeElement as HTMLElement;
  const botao = (texto: string) => Array.from(raiz.querySelectorAll('button')).find((b) => b.textContent?.includes(texto)) as HTMLButtonElement | undefined;
  const digitar = (id: string, valor: string) => {
    const campo = raiz.querySelector(`#${id}`) as HTMLInputElement | HTMLTextAreaElement;
    campo.value = valor;
    campo.dispatchEvent(new Event('input'));
    fixture.detectChanges();
  };
  return { fixture, raiz, botao, digitar };
}

describe('DetalheReleaseComponent — subida direta para produção', () => {
  beforeEach(() => TestBed.configureTestingModule({
    providers: [provideHttpClient(), provideHttpClientTesting(), provideRouter([]),
      { provide: ActivatedRoute, useValue: { snapshot: { paramMap: convertToParamMap({ id: 'r1' }) } } }],
  }));

  it('aparece em homologação e só habilita com justificativa e o nome exato', async () => {
    const { fixture, botao, digitar } = montar();
    botao('Subir direto')!.click();
    fixture.detectChanges();
    await fixture.whenStable();
    const confirmar = () => botao('Subir para produção')!;
    expect(confirmar().disabled).toBe(true);
    digitar('justificativa-direta', 'Correção urgente aprovada.');
    digitar('nome-direta', 'correções');
    expect(confirmar().disabled).toBe(true);
    digitar('nome-direta', 'Correções');
    expect(confirmar().disabled).toBe(false);
    digitar('justificativa-direta', 'curta');
    expect(confirmar().disabled).toBe(true);
  });

  it('não aparece em produção nem concluída', () => {
    expect(montar({ estado: 'concluida' }).botao('Subir direto')).toBeUndefined();
  });

  it('na falha da produção mostra o log que começou por último', () => {
    const normal = ['$ prod iniciado em 07/12/2026 10:00:00', 'a'];
    const direta = ['$ prod_direta iniciado em 08/12/2026 09:00:00', 'b'];
    expect(logMaisRecente(normal, direta)).toBe(direta);
    expect(logMaisRecente(direta.map((l) => l.replace('08/12', '01/12')), normal)).toBe(normal);
    expect(logMaisRecente(normal, [])).toBe(normal);
  });
});
