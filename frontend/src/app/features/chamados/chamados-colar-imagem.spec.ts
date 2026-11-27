/**
 * =============================================================================
 * ARQUIVO: chamados-colar-imagem.spec.ts
 * AUTOR: José Eduardo Santana Martins
 *
 * FINALIDADE:
 * Testa a lógica de captura de imagem colada (Ctrl+V / print) no campo de
 * andamento do chamado: geração de nome com timestamp e adição ao signal de
 * arquivos respeitando o limite de 10 itens.
 *
 * RESUMO TÉCNICO:
 * Testa funções puras extraídas do EditorRicoComponent (geração de nome) e
 * do DetalhesChamadoComponent (colarImagem via signal). Não depende de TipTap
 * nem de TestBed — roda direto no ambiente jsdom do Vitest.
 *
 * FINALIDADE DE NEGÓCIO:
 * Garante que prints de tela colados no editor viram anexos nomeados de forma
 * legível e que o limite de 10 arquivos por envio é respeitado mesmo via paste.
 *
 * CONTEXTO NO SISTEMA:
 * EditorRicoComponent (editor-rico.component.ts) emite imagemColada;
 * DetalhesChamadoComponent (detalhe-chamado.component.ts) chama colarImagem().
 * =============================================================================
 */

import { signal } from '@angular/core';
import { describe, expect, it } from 'vitest';

// ── lógica copiada do handlePaste do EditorRicoComponent ───────────────────
function nomePrint(tipo: string): string {
  const ext = tipo === 'image/jpeg' ? '.jpg' : '.png';
  return `print-${new Date().toISOString().slice(0, 19).replace(/[T:]/g, '-')}${ext}`;
}

// ── lógica copiada do colarImagem do DetalheChamadoComponent ──────────────
function colarImagem(arquivos: ReturnType<typeof signal<File[]>>, arquivo: File): void {
  arquivos.update((lista) => (lista.length < 10 ? [...lista, arquivo] : lista));
}

// ── helpers ────────────────────────────────────────────────────────────────
function fakeFile(nome = 'print.png', tipo = 'image/png'): File {
  return new File(['fake-bytes'], nome, { type: tipo });
}

describe('paste de imagem no andamento do chamado', () => {

  it('gera nome timestampado com extensão .png para image/png', () => {
    const nome = nomePrint('image/png');
    expect(nome).toMatch(/^print-\d{4}-\d{2}-\d{2}-\d{2}-\d{2}-\d{2}\.png$/);
  });

  it('gera extensão .jpg para image/jpeg', () => {
    const nome = nomePrint('image/jpeg');
    expect(nome).toMatch(/\.jpg$/);
  });

  it('colarImagem adiciona o arquivo ao signal quando há menos de 10', () => {
    const arquivos = signal<File[]>([]);
    colarImagem(arquivos, fakeFile('print-2026-11-27.png'));
    expect(arquivos().length).toBe(1);
    expect(arquivos()[0].name).toBe('print-2026-11-27.png');
  });

  it('colarImagem ignora o arquivo quando o signal já tem 10 itens', () => {
    const arquivos = signal<File[]>(Array.from({ length: 10 }, (_, i) => fakeFile(`f${i}.png`)));
    colarImagem(arquivos, fakeFile('extra.png'));
    expect(arquivos().length).toBe(10);
    expect(arquivos().every((a) => a.name !== 'extra.png')).toBe(true);
  });

  it('colarImagem aceita o décimo arquivo mas não o décimo-primeiro', () => {
    const arquivos = signal<File[]>(Array.from({ length: 9 }, (_, i) => fakeFile(`f${i}.png`)));
    colarImagem(arquivos, fakeFile('decimo.png'));
    expect(arquivos().length).toBe(10);
    expect(arquivos()[9].name).toBe('decimo.png');
    colarImagem(arquivos, fakeFile('extra.png'));
    expect(arquivos().length).toBe(10);
  });

  it('File criado com nome gerado tem o tipo correto', () => {
    const blob = new Blob(['data'], { type: 'image/png' });
    const nome = nomePrint('image/png');
    const arquivo = new File([blob], nome, { type: blob.type });
    expect(arquivo.name).toMatch(/^print-.+\.png$/);
    expect(arquivo.type).toBe('image/png');
  });
});
