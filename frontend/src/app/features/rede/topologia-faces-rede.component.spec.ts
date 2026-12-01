/**
 * =============================================================================
 * ARQUIVO: topologia-faces-rede.component.spec.ts
 * AUTOR: José Eduardo Santana Martins
 *
 * FINALIDADE:
 * Testa a Topologia versão 02: a geometria dos cabos (onde a linha encosta na
 * porta e o desenho da curva), a cor do cabo pelas portas e a tela montada com
 * a resposta da API (faces, portas e cabos desenhados).
 *
 * RESUMO TÉCNICO:
 * Vitest + TestBed. As funções puras são testadas direto; a tela é montada com
 * HttpTestingController respondendo GET /api/rede/topologia/faces.
 *
 * FINALIDADE DE NEGÓCIO:
 * Garante que o cabo sai da porta certa e com a cor certa (ligado, desligado,
 * sem informação), que é o que a pessoa lê na topologia.
 *
 * CONTEXTO NO SISTEMA:
 * Cobre topologia-faces-rede.component.ts (rota /rede/topologia/v2).
 *
 * =============================================================================
 */

import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { beforeEach, describe, expect, it } from 'vitest';

import { focarArvore, NoTopologia, Porta, TopologiaFaces } from './rede.models';
import { afastarEtiquetas, desenhoDoCabo, etiquetaDaPonta, larguraDaEtiqueta, pontaDoCabo, situacaoDoCabo, TopologiaFacesRedeComponent } from './topologia-faces-rede.component';

describe('Topologia v2: geometria dos cabos', () => {
  const porta = { x: 100, y: 50, largura: 24, altura: 24 };

  it('o cabo encosta na borda de baixo quando o outro equipamento está abaixo', () => {
    expect(pontaDoCabo(porta, 300)).toEqual({ x: 112, y: 74 });
  });

  it('o cabo encosta na borda de cima quando o outro equipamento está acima (fundo do patch panel)', () => {
    expect(pontaDoCabo(porta, 0)).toEqual({ x: 112, y: 50 });
  });

  it('a curva sai na vertical de A e chega na vertical em B', () => {
    expect(desenhoDoCabo({ x: 10, y: 0 }, { x: 200, y: 200 })).toBe('M 10 0 C 10 100, 200 100, 200 200');
    // Indo para cima, a curva sobe
    expect(desenhoDoCabo({ x: 10, y: 200 }, { x: 200, y: 0 })).toBe('M 10 200 C 10 100, 200 100, 200 0');
    // Portas quase na mesma altura: a curva ainda desce pelo menos 40px antes de virar
    expect(desenhoDoCabo({ x: 0, y: 0 }, { x: 50, y: 10 })).toBe('M 0 0 C 0 40, 50 -30, 50 10');
  });

  it('etiqueta em forma de porta: metade da porta, fora do equipamento, e o cabo sai dela', () => {
    // Descida: logo abaixo do chassi (borda 120), centrada na coluna da porta; o cabo sai da borda de baixo da etiqueta
    expect(etiquetaDaPonta(100, true, 120, 0)).toEqual({ x: 94, y: 123, largura: 12, altura: 12, cabo: { x: 100, y: 135 } });
    // Subida: logo acima do equipamento (borda 20); o cabo sai da borda de cima da etiqueta
    expect(etiquetaDaPonta(100, false, 20, 0)).toEqual({ x: 94, y: 5, largura: 12, altura: 12, cabo: { x: 100, y: 5 } });
    // Duas fileiras na mesma coluna: cada uma vai para um lado
    expect(etiquetaDaPonta(100, true, 120, 7).cabo.x).toBe(107);
    expect(etiquetaDaPonta(100, true, 120, -7).cabo.x).toBe(93);
  });

  it('etiquetas que não se encostam ficam no lugar delas', () => {
    expect(afastarEtiquetas([{ centro: 10, largura: 12 }, { centro: 40, largura: 12 }])).toEqual([10, 40]);
  });

  it('etiquetas na mesma coluna (duas fileiras) ficam lado a lado com a margem mínima, centradas na coluna', () => {
    // Duas de 40px no centro 100: viram 78,5 e 121,5 (40 + 3 de margem entre elas), com o meio no 100
    expect(afastarEtiquetas([{ centro: 100, largura: 40 }, { centro: 100, largura: 40 }])).toEqual([78.5, 121.5]);
  });

  it('um grupo que se afasta empurra o vizinho e nenhuma etiqueta encosta na outra', () => {
    const itens = [{ centro: 100, largura: 40 }, { centro: 100, largura: 40 }, { centro: 130, largura: 40 }, { centro: 300, largura: 12 }];
    const centros = afastarEtiquetas(itens);
    for (let k = 1; k < 3; k++) expect(centros[k] - itens[k].largura / 2 - (centros[k - 1] + itens[k - 1].largura / 2)).toBeGreaterThanOrEqual(3 - 1e-9);
    expect(centros[3]).toBe(300);
  });

  it('a etiqueta cresce para nomes longos (25GE1/0/1) e nunca fica menor que meia porta', () => {
    expect(larguraDaEtiqueta('3')).toBe(12);
    expect(larguraDaEtiqueta('25GE1/0/1')).toBeGreaterThan(30);
  });

  it('a cor do cabo vem das portas que têm status', () => {
    expect(situacaoDoCabo(['up', 'up'])).toBe('ativo');
    expect(situacaoDoCabo(['up'])).toBe('ativo'); // a outra ponta é de patch panel (sem status)
    expect(situacaoDoCabo(['up', 'down'])).toBe('erro');
    expect(situacaoDoCabo([null, null])).toBe('inativo');
    expect(situacaoDoCabo([])).toBe('inativo');
  });
});

describe('Topologia: "Focar em" respeita a subida para o core', () => {
  // core → dist → (sw-a → pp, sw-b)
  const arvore = () => [no('core', 'CORE', 'switch', [no('dist', 'DIST', 'switch', [no('swa', 'SW-A', 'switch', [no('pp', 'PP', 'patch_panel')]), no('swb', 'SW-B', 'switch')])])];

  it('o core continua no topo: fica a subida até o equipamento (só o filho do caminho) e tudo abaixo dele', () => {
    const r = focarArvore(arvore(), 'swa')!;
    expect(r.caminho).toEqual(['core', 'dist', 'swa']);
    expect(r.raizes.map((n) => n.id)).toEqual(['core']);
    expect(r.raizes[0].filhos.map((n) => n.id)).toEqual(['dist']);
    // O SW-B (outro ramo) some; o SW-A fica com o que tem embaixo
    expect(r.raizes[0].filhos[0].filhos.map((n) => n.id)).toEqual(['swa']);
    expect(r.raizes[0].filhos[0].filhos[0].filhos.map((n) => n.id)).toEqual(['pp']);
  });

  it('focar no próprio core mostra a rede dele inteira; equipamento fora da árvore devolve nulo', () => {
    expect(focarArvore(arvore(), 'core')!.raizes[0].filhos[0].filhos.length).toBe(2);
    expect(focarArvore(arvore(), 'nao-existe')).toBeNull();
  });

  it('não altera a árvore original', () => {
    const original = arvore();
    focarArvore(original, 'swa');
    expect(original[0].filhos[0].filhos.length).toBe(2);
  });
});

/** Porta mínima para a tela. */
function porta(id: string, numero: number, status: string | null, extra: Partial<Porta> = {}): Porta {
  return {
    id, numero_logico: numero, nome: '', descricao: '', mac: '', velocidade_mbps: null, duplex: null, status: status as Porta['status'], modo: 'access',
    vlan_nativa_id: null, vlan_nativa: null, vlans_tag: [], vlans_tag_ids: [], vlans_sem_tag: [], vlans_sem_tag_ids: [], vlan_voz_id: null, vlan_voz: null,
    ip_interface: '', ultima_mudanca: null, erros_entrada: 0, erros_saida: 0, conexao: null, ponto: '', chamados_abertos: 0, ...extra,
  } as Porta;
}

/** Equipamento mínimo da árvore. */
function no(id: string, nome: string, tipo: NoTopologia['tipo'], filhos: NoTopologia[] = []): NoTopologia {
  return {
    id, nome, tipo, funcao: null, ping_situacao: null, assumiu: false, rack_nome: '', rack_cor: null, sala: '', ip_gerencia: '', portas_total: 2, portas_up: 1,
    portas_down: 0, pontos: 0, bens: 0, porta_acima: '', porta_no_pai: '', cabos_com_pai: 0, tambem_ligado: [], filhos,
  };
}

const MODELO = { id: 'm', nome: 'Switch 4', fabricante: '', linhas: 2, colunas: 2, numeracao: 'coluna' as const, portas_extras: [{ numero: 5, rotulo: 'SFP1', tipo: 'fibra' }], altura_u: 1, equipamentos: 2 };

describe('Topologia v2: tela', () => {
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting(), provideRouter([])] });
    http = TestBed.inject(HttpTestingController);
  });

  it('desenha a face de cada equipamento com as portas e as extras, e o cabo entre as portas ligadas', async () => {
    const fixture = TestBed.createComponent(TopologiaFacesRedeComponent);
    fixture.detectChanges();
    const resposta: TopologiaFaces = {
      raizes: [no('core', 'SW-CORE', 'switch', [no('pp', 'PP-CPD', 'patch_panel')])],
      sem_ligacao: [],
      faces: [
        { equipamento_id: 'core', modelo: MODELO as never, posicoes: { '1': [1, 1], '2': [2, 1], '3': [1, 2], '4': [2, 2] },
          portas: [porta('c1', 1, 'up', { chamados_abertos: 1 }), porta('c2', 2, 'down'), porta('c3', 3, null), porta('c4', 4, null), porta('c5', 5, 'up', { nome: 'SFP1' })] },
        { equipamento_id: 'pp', modelo: { ...MODELO, portas_extras: [] } as never, posicoes: { '1': [1, 1], '2': [2, 1], '3': [1, 2], '4': [2, 2] },
          portas: [porta('p1', 1, null), porta('p2', 2, null), porta('p3', 3, null), porta('p4', 4, null)] },
      ],
      cabos: [
        { id: 'k1', porta_a_id: 'p1', lado_a: 'fundo', equipamento_a_id: 'pp', porta_b_id: 'c1', lado_b: null, equipamento_b_id: 'core' },
        { id: 'k2', porta_a_id: 'p2', lado_a: 'fundo', equipamento_a_id: 'pp', porta_b_id: 'c2', lado_b: null, equipamento_b_id: 'core' },
      ],
    };
    http.expectOne((r) => r.url.endsWith('/rede/topologia/faces')).flush(resposta);
    fixture.detectChanges();
    await new Promise((r) => setTimeout(r, 10));
    fixture.detectChanges();

    const raiz = fixture.nativeElement as HTMLElement;
    // Duas faces (o core e o patch panel aberto embaixo dele), com 4 portas na grade e 1 extra no core
    expect(raiz.querySelectorAll('.chassi-rede').length).toBe(2);
    expect(raiz.querySelectorAll('.porta-chassi').length).toBe(9);
    expect(raiz.querySelector('.extras-chassi')?.textContent).toContain('SFP1');
    // Cor das portas: switch pelo status; patch panel pela cor do cabo ligado nele
    const estado = (id: string) => raiz.querySelector(`[data-porta-id="${id}"]`)?.getAttribute('data-estado');
    expect([estado('c1'), estado('c2'), estado('c3')]).toEqual(['up', 'down', 'sem']);
    expect([estado('p1'), estado('p2'), estado('p3')]).toEqual(['up', 'down', 'sem']);
    // Chamado aberto marcado na porta 1 do core
    expect(raiz.querySelector('[data-porta-id="c1"] .chamado-porta')).not.toBeNull();
    // Um cabo por ligação, com a cor certa e as duas pontas na dica
    const cabos = Array.from(raiz.querySelectorAll('path.cabo-rede'));
    expect(cabos.map((c) => c.getAttribute('data-situacao'))).toEqual(['ativo', 'erro']);
    expect(cabos[0].getAttribute('filter')).toContain('url(#');
    expect(cabos[0].textContent).toBe('PP-CPD porta 1 (fundo) ↔ SW-CORE porta 1');
    // Etiqueta em forma de porta nas duas pontas: em cada uma, o número da própria porta, com a cor dela
    const etiquetas = Array.from(raiz.querySelectorAll('g.etiqueta-porta')).map((g) => [g.textContent?.trim(), g.getAttribute('data-estado')]);
    expect(etiquetas.slice(0, 2)).toEqual([['1', 'up'], ['1', 'up']]);
    // O brilho cobre a lona inteira: um cabo reto na vertical (largura zero) não pode sumir por causa do filtro
    expect(raiz.querySelector('svg.cabos-rede filter')?.getAttribute('filterUnits')).toBe('userSpaceOnUse');
  });

  it('"Focar em" já seleciona a porta de subida do equipamento e acende o caminho até o core', async () => {
    const fixture = TestBed.createComponent(TopologiaFacesRedeComponent);
    fixture.detectChanges();
    const filho = { ...no('pp', 'PP-CPD', 'patch_panel'), porta_acima: '2', porta_no_pai: '1' };
    const resposta: TopologiaFaces = {
      raizes: [no('core', 'SW-CORE', 'switch', [filho, no('outro', 'SW-OUTRO', 'switch')])],
      sem_ligacao: [],
      faces: [
        { equipamento_id: 'core', modelo: { ...MODELO, portas_extras: [] } as never, posicoes: { '1': [1, 1], '2': [2, 1], '3': [1, 2], '4': [2, 2] },
          portas: [porta('c1', 1, 'up'), porta('c2', 2, null), porta('c3', 3, null), porta('c4', 4, null)] },
        { equipamento_id: 'pp', modelo: { ...MODELO, portas_extras: [] } as never, posicoes: { '1': [1, 1], '2': [2, 1], '3': [1, 2], '4': [2, 2] },
          portas: [porta('p1', 1, null), porta('p2', 2, null), porta('p3', 3, null), porta('p4', 4, null)] },
      ],
      cabos: [{ id: 'k1', porta_a_id: 'p2', lado_a: 'fundo', equipamento_a_id: 'pp', porta_b_id: 'c1', lado_b: null, equipamento_b_id: 'core' }],
    };
    http.expectOne((r) => r.url.endsWith('/rede/topologia/faces')).flush(resposta);
    fixture.detectChanges();
    (fixture.componentInstance as unknown as { trocarFoco(id: string): void }).trocarFoco('pp');
    fixture.detectChanges();
    // O caminho da porta de subida (porta 2 do patch panel) é buscado e a seleção aparece na barra
    http.expectOne((r) => r.url.endsWith('/rede/portas/p2/caminho')).flush({ etapas: [], dispositivos: [], cabo_dispositivos: '', aviso: '' });
    fixture.detectChanges();
    await new Promise((r) => setTimeout(r, 10));
    fixture.detectChanges();
    const raiz = fixture.nativeElement as HTMLElement;
    expect(raiz.querySelector('.selecao-topologia')?.textContent).toContain('PP-CPD');
    expect(raiz.querySelector('[data-porta-id="p2"]')?.classList.contains('selecionada')).toBe(true);
    // O outro ramo some; o cabo da subida fica aceso
    expect([...raiz.querySelectorAll('.nome-face')].map((e) => e.textContent?.trim())).toEqual(['SW-CORE', 'PP-CPD']);
    expect(raiz.querySelector('path.cabo-rede.no-caminho')).not.toBeNull();
    localStorage.removeItem('topologia-foco');
  });
});
