/**
 * =============================================================================
 * ARQUIVO: exportar-topologia.spec.ts
 * AUTOR: José Eduardo Santana Martins
 *
 * FINALIDADE:
 * Testa as contas da imagem baixada da Topologia v2: o tamanho da folha A4
 * (retrato e paisagem) e o encaixe do diagrama na área livre da folha.
 *
 * RESUMO TÉCNICO:
 * Vitest. Só as funções puras (tamanhoDaFolha, encaixar); o desenho no canvas
 * é conferido abrindo a imagem gerada no navegador.
 *
 * FINALIDADE DE NEGÓCIO:
 * Garante que a imagem sai no tamanho de uma folha A4 e que o diagrama fica
 * inteiro, sem distorcer e centralizado.
 *
 * CONTEXTO NO SISTEMA:
 * Cobre exportar-topologia.ts.
 *
 * =============================================================================
 */

import { describe, expect, it } from 'vitest';

import { areaDoDiagrama, encaixar, espacoEntreNiveis, planejarFolha, tamanhoDaFolha } from './exportar-topologia';

describe('Imagem da topologia: folha e encaixe', () => {
  it('A4 a 300 dpi: retrato em pé e paisagem deitada', () => {
    expect(tamanhoDaFolha('retrato')).toEqual({ largura: 2480, altura: 3508 });
    expect(tamanhoDaFolha('paisagem')).toEqual({ largura: 3508, altura: 2480 });
  });

  it('diagrama largo: a largura manda e ele fica centralizado na altura', () => {
    const r = encaixar({ largura: 2000, altura: 500 }, { x: 100, y: 200, largura: 1000, altura: 1000 });
    expect(r.escala).toBe(0.5);
    expect(r.x).toBe(100);
    expect(r.y).toBe(200 + (1000 - 250) / 2);
  });

  it('diagrama alto: a altura manda e ele fica centralizado na largura', () => {
    const r = encaixar({ largura: 500, altura: 2000 }, { x: 0, y: 0, largura: 1000, altura: 1000 });
    expect(r.escala).toBe(0.5);
    expect(r.x).toBe(375);
  });

  it('diagrama pequeno cresce, mas só até o teto (não vira letra gigante)', () => {
    expect(encaixar({ largura: 10, altura: 10 }, { x: 0, y: 0, largura: 1000, altura: 1000 }).escala).toBe(4);
  });

  it('a área do diagrama é a folha sem as margens, o cabeçalho e a legenda', () => {
    expect(areaDoDiagrama('retrato')).toEqual({ x: 120, y: 340, largura: 2240, altura: 2948 });
    expect(areaDoDiagrama('paisagem')).toEqual({ x: 120, y: 340, largura: 3268, altura: 1920 });
  });

  it('árvore larga numa folha em pé: a altura que sobra vai para os vãos entre os níveis', () => {
    // Largura limita (escala 0,5): na escala da árvore, a área tem 2000 de altura e a árvore 500 → sobram 1500 para 3 vãos (4 níveis)
    expect(espacoEntreNiveis({ largura: 2000, altura: 500 }, { x: 0, y: 0, largura: 1000, altura: 1000 }, 4, 90)).toBe(590);
    // Com teto, para os equipamentos não ficarem longe demais
    expect(espacoEntreNiveis({ largura: 2000, altura: 500 }, { x: 0, y: 0, largura: 1000, altura: 1000 }, 2, 90)).toBe(700);
  });

  it('não mexe quando não sobra altura ou há um nível só', () => {
    expect(espacoEntreNiveis({ largura: 500, altura: 2000 }, { x: 0, y: 0, largura: 1000, altura: 1000 }, 4, 90)).toBe(90);
    expect(espacoEntreNiveis({ largura: 2000, altura: 500 }, { x: 0, y: 0, largura: 1000, altura: 1000 }, 1, 90)).toBe(90);
  });

  it('tamanho real: a folha cresce com a árvore, na escala 2 (porta de 24 px vira 48 px)', () => {
    const f = planejarFolha('real', { largura: 5000, altura: 1000 });
    expect(f.area.largura).toBe(10000);
    expect(f.area.altura).toBe(2000);
    expect(f.largura).toBe(10240);
    expect(f.altura).toBe(2000 + 120 + 220 + 120 + 100);
  });

  it('tamanho real: árvore muito grande respeita o limite do navegador (lado até 32 mil px)', () => {
    const f = planejarFolha('real', { largura: 20000, altura: 1500 });
    expect(f.largura).toBeLessThanOrEqual(32000);
    expect(f.largura * f.altura).toBeLessThanOrEqual(120_000_000);
  });

  it('tamanho real: árvore pequena ainda tem largura para o título e a legenda', () => {
    expect(planejarFolha('real', { largura: 300, altura: 300 }).largura).toBe(2480);
  });

  it('A4: a folha é fixa', () => {
    expect(planejarFolha('paisagem', { largura: 50000, altura: 100 })).toMatchObject({ largura: 3508, altura: 2480 });
  });
});
