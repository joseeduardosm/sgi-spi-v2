/**
 * =============================================================================
 * ARQUIVO: topologia-faces-rede.component.ts
 * AUTOR: José Eduardo Santana Martins
 *
 * FINALIDADE:
 * Tela da Topologia da rede, versão 02: a mesma árvore da versão 01, mas cada
 * equipamento aparece com a frente real (as portas no lugar delas) e cada cabo
 * é uma linha que sai da porta exata de um equipamento e chega à porta exata
 * do outro.
 *
 * RESUMO TÉCNICO:
 * Componente standalone (Angular 22, signals). Busca GET /rede/topologia/faces
 * (árvore + faces + cabos). As faces são HTML (grid pelo modelo de face); os
 * cabos são um <svg> dentro da "lona" (a área que recebe o zoom e o arrasto),
 * então ficam no mesmo sistema de coordenadas das faces e não precisam ser
 * recalculados no zoom. A posição de cada porta é medida no DOM depois de
 * desenhar (ResizeObserver na lona). A geometria (onde o cabo encosta na porta
 * e o formato da curva) fica em funções puras exportadas, testadas no .spec.
 *
 * FINALIDADE DE NEGÓCIO:
 * Ver de relance por quais portas os equipamentos se ligam (ex.: o core pela
 * porta 48 → fundo do patch panel → frente → switch do andar), quais cabos
 * estão ativos e o caminho de uma porta até o core, sem abrir equipamento por
 * equipamento.
 *
 * CONTEXTO NO SISTEMA:
 * Rota /rede/topologia/v2 (rede.routes.ts), aberta pelo menu do botão
 * "Topologia" em cabecalho-rede.component.ts. A versão 01
 * (topologia-rede.component.ts) continua intacta. Reaproveita a dica da porta
 * (dica-porta.component.ts), o caminho até o core (GET /rede/portas/{id}/caminho)
 * e as classes globais do palco do Organograma (organograma-*, em _rh.scss).
 * O brilho verde dos cabos e portas ativos é uma exceção ao DESIGN.md
 * autorizada pelo usuário, só nesta tela.
 *
 * =============================================================================
 */

import { NgTemplateOutlet } from '@angular/common';
import { Component, computed, DestroyRef, ElementRef, inject, OnInit, signal, viewChild } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';

import { EsqueletoComponent } from '../../shared/componentes/esqueleto/esqueleto.component';
import { DialogosService } from '../../shared/servicos/dialogos.service';
import { CabecalhoRedeComponent } from './cabecalho-rede.component';
import { DicaPortaComponent, posicaoDaDica } from './dica-porta.component';
import { areaDoDiagrama, espacoEntreNiveis, Formato, gerarImagemTopologia, medirConteudo } from './exportar-topologia';
import { salvarBlob } from '../../shared/utilitarios/download';
import { RedeApiService } from './rede-api.service';
import {
  CaboTopologia, FaceTopologia, focarArvore, NoTopologia, Porta, ROTULOS_FUNCAO_EQUIPAMENTO, ROTULOS_PING, ROTULOS_TIPO_EQUIPAMENTO,
} from './rede.models';

// -----------------------------------------------------------------------------
// Geometria dos cabos (funções puras: recebem números e devolvem números/texto)
// -----------------------------------------------------------------------------

/** Retângulo de uma porta na lona, sem o zoom (x/y = canto de cima à esquerda). */
export interface CaixaPorta { x: number; y: number; largura: number; altura: number }
/** Um ponto na lona. */
export interface Ponto { x: number; y: number }

/**
 * Onde o cabo encosta na porta: no meio da borda que está virada para o outro equipamento.
 * Se o outro está mais abaixo, o cabo sai pela borda de baixo; se está mais acima, pela de cima.
 * É isso que faz, no patch panel, o cabo do fundo (que vem do switch de cima) chegar por cima e o da frente sair por baixo.
 */
export function pontaDoCabo(porta: CaixaPorta, yDoOutro: number): Ponto {
  const meioY = porta.y + porta.altura / 2;
  return { x: porta.x + porta.largura / 2, y: yDoOutro >= meioY ? porta.y + porta.altura : porta.y };
}

/**
 * O desenho (atributo `d` do <path> SVG) de um cabo de A até B: uma curva suave (Bézier cúbica) que sai na vertical de A e chega na vertical em B.
 * `curva` = o quanto a linha "desce reto" antes de virar: metade da distância vertical, no mínimo 40px (para portas quase na mesma altura).
 */
export function desenhoDoCabo(a: Ponto, b: Ponto): string {
  const sentido = b.y >= a.y ? 1 : -1;
  const curva = Math.max(40, Math.abs(b.y - a.y) / 2);
  const r = (n: number) => Math.round(n * 10) / 10;
  return `M ${r(a.x)} ${r(a.y)} C ${r(a.x)} ${r(a.y + sentido * curva)}, ${r(b.x)} ${r(b.y - sentido * curva)}, ${r(b.x)} ${r(b.y)}`;
}

/** Tamanho da etiqueta em forma de porta: metade da porta do switch (decisão do usuário). */
export const TAMANHO_ETIQUETA = 12;

/** A etiqueta de uma ponta do cabo, pronta para desenhar: o quadradinho e o ponto de onde o cabo sai. */
export interface EtiquetaPorta { x: number; y: number; largura: number; altura: number; cabo: Ponto }

/**
 * Etiqueta em forma de porta na ponta do cabo (decisão do usuário): um quadradinho com metade do tamanho da porta e o número da
 * **própria** porta, fora do equipamento, abaixo dele na descida e acima dele na subida. **O cabo sai da etiqueta**, não da porta.
 * - `centroX`: o meio da porta; `deslocamento` empurra a etiqueta para o lado quando duas fileiras de portas saem na mesma coluna.
 * - `borda`: o y da beirada do equipamento por onde o cabo sai (embaixo do chassi ou em cima do título).
 * - `largura`: a do texto (porta "25GE1/0/1" é mais larga que "3"), nunca menor que o quadradinho.
 */
export function etiquetaDaPonta(centroX: number, paraBaixo: boolean, borda: number, deslocamento: number, largura = TAMANHO_ETIQUETA): EtiquetaPorta {
  const l = Math.max(TAMANHO_ETIQUETA, largura);
  const cx = centroX + deslocamento;
  const y = paraBaixo ? borda + 3 : borda - 3 - TAMANHO_ETIQUETA;
  return { x: cx - l / 2, y, largura: l, altura: TAMANHO_ETIQUETA, cabo: { x: cx, y: paraBaixo ? y + TAMANHO_ETIQUETA : y } };
}

/** Margem mínima entre duas etiquetas vizinhas do mesmo lado de um equipamento, em pixels. */
export const MARGEM_ETIQUETAS = 3;

/**
 * Afasta etiquetas que se encostariam (mesmo lado do mesmo equipamento), garantindo a margem mínima entre elas, e mexendo o mínimo:
 * cada grupo de etiquetas que precisou se afastar fica centralizado onde as etiquetas queriam ficar (perto das suas portas).
 * Recebe o centro desejado e a largura de cada etiqueta; devolve o centro final, na mesma ordem. Empate de centro (duas fileiras na
 * mesma coluna) mantém a ordem recebida.
 *
 * Como funciona: percorre da esquerda para a direita; cada etiqueta começa como um "bloco". Se um bloco encosta no da esquerda, os dois
 * viram um bloco só (as etiquetas lado a lado, com a margem), posicionado na média dos lugares desejados; repete até ninguém encostar.
 */
export function afastarEtiquetas(itens: { centro: number; largura: number }[], margem = MARGEM_ETIQUETAS): number[] {
  const ordem = itens.map((_, i) => i).sort((i, j) => itens[i].centro - itens[j].centro || i - j);
  type Bloco = { indices: number[]; inicio: number; largura: number };
  // Posição dos centros dentro do bloco (a partir do início) e o melhor início: a média de (centro desejado − posição no bloco)
  const montar = (indices: number[]): Bloco => {
    let soma = 0;
    let cursor = 0;
    const deslocamentos: number[] = [];
    for (const i of indices) {
      deslocamentos.push(cursor + itens[i].largura / 2);
      cursor += itens[i].largura + margem;
    }
    indices.forEach((i, k) => (soma += itens[i].centro - deslocamentos[k]));
    return { indices, inicio: soma / indices.length, largura: cursor - margem };
  };
  const blocos: Bloco[] = [];
  for (const i of ordem) {
    let bloco = montar([i]);
    // Encosta (ou passa por cima) do bloco da esquerda: junta os dois e recalcula, até não encostar mais
    while (blocos.length && blocos[blocos.length - 1].inicio + blocos[blocos.length - 1].largura + margem > bloco.inicio) {
      bloco = montar([...blocos.pop()!.indices, ...bloco.indices]);
    }
    blocos.push(bloco);
  }
  const centros = new Array<number>(itens.length);
  for (const b of blocos) {
    let cursor = b.inicio;
    for (const i of b.indices) {
      centros[i] = cursor + itens[i].largura / 2;
      cursor += itens[i].largura + margem;
    }
  }
  return centros;
}

/** Largura da etiqueta para um texto (fonte monoespaçada de 6px: cerca de 3,7px por caractere, mais a folga). */
export function larguraDaEtiqueta(texto: string): number {
  return Math.max(TAMANHO_ETIQUETA, Math.ceil(texto.length * 3.7 + 4));
}

/** Situação desenhada do cabo: ativo (verde com brilho), erro (vermelho) ou inativo (tracejado). */
export type SituacaoCabo = 'ativo' | 'erro' | 'inativo';

/**
 * Situação do cabo pelas portas das pontas que têm status (as de switch/roteador; a porta de patch panel é passiva e não tem status).
 * Alguma desligada = erro; todas as que têm status ligadas = ativo; nenhuma com informação = inativo.
 */
export function situacaoDoCabo(status: (string | null | undefined)[]): SituacaoCabo {
  const conhecidos = status.filter((s): s is string => s === 'up' || s === 'down');
  if (conhecidos.includes('down')) return 'erro';
  return conhecidos.length ? 'ativo' : 'inativo';
}

// -----------------------------------------------------------------------------

/** Espaço normal entre os níveis da árvore na tela, em pixels (o mesmo do .scss). Cabe a etiqueta das duas pontas e o cabo entre elas. */
const ESPACO_NIVEL = 120;

/** Id do grupo "Sem ligação" (não é um equipamento: junta os que não têm cabo para outro equipamento). */
const SEM_LIGACAO = 'sem-ligacao';

/** Uma porta na grade da face compacta: a porta e a linha/coluna dela no modelo. */
interface CelulaFace { porta: Porta; linha: number; coluna: number }
/** A face pronta para desenhar: as portas da grade, as extras (uplink/fibra) e o tamanho da grade. */
interface FaceDesenho { linhas: number; colunas: number; alturaU: number; grade: CelulaFace[]; extras: Porta[] }
/** Um cabo pronto para desenhar: a curva, a situação e o texto da dica. */
/** Uma etiqueta pronta para desenhar: o quadradinho, o número da própria porta e a cor dela (ligada, desligada, sem informação). */
interface EtiquetaDesenho extends EtiquetaPorta { texto: string; estado: 'up' | 'down' | 'sem' }
/** Uma ponta de cabo antes do afastamento: o lado do equipamento (grupo), o centro desejado e o final, e o que vai na etiqueta. */
interface PontaPreparada {
  grupo: string; centro: number; centroFinal: number; largura: number; paraBaixo: boolean; borda: number; pertoDaSaida: boolean;
  texto: string; estado: 'up' | 'down' | 'sem';
}
interface CaboDesenho { id: string; d: string; situacao: SituacaoCabo; texto: string; noCaminho: boolean; etiquetas: EtiquetaDesenho[] }

/**
 * Topologia v2. Palco (zoom, arrasto, "Ajustar", "+" por nível e "Focar em") igual ao da versão 01.
 * Clique numa porta acende o caminho dela até o core; passar o mouse mostra a configuração.
 */
@Component({
  selector: 'app-topologia-faces-rede',
  imports: [NgTemplateOutlet, FormsModule, CabecalhoRedeComponent, EsqueletoComponent, DicaPortaComponent],
  styleUrl: './topologia-faces-rede.component.scss',
  host: { '(document:keydown.escape)': 'aoApertarEsc()', '(window:resize)': 'atualizarTela()' },
  template: `
    <div class="modulo-chamados">
      <app-cabecalho-rede titulo="Topologia (versão 02)" descricao="A frente real de cada equipamento e cada cabo de porta a porta. Verde: ligado; vermelho: uma das portas desligada; tracejado: sem informação. Clique numa porta para acender o caminho dela até o core." />

      @if (!telaGrande()) {
        <!-- No celular as faces largas e os cabos não cabem: fica o aviso e o atalho para a versão 01 -->
        <section class="aviso-tela-grande">
          <p>A versão 02 da Topologia é para tela grande (computador). No celular, use a versão 01.</p>
          <button type="button" class="acao-secundaria" (click)="irParaVersao01()">Abrir a versão 01</button>
        </section>
      } @else {
      <div class="topologia-faces">
      <div class="organograma-palco" #palco (wheel)="rolar($event)" (pointerdown)="comecarArrasto($event)" (pointermove)="arrastar($event)" (pointerup)="terminarArrasto()" (pointerleave)="terminarArrasto()">
        @if (carregando()) {
          <app-esqueleto tipo="lista" [linhas]="6" />
        } @else if (!raizes().length) {
          <p class="estado-vazio">Nenhum equipamento cadastrado ainda. Cadastre os racks e equipamentos em Rede › Equipamentos e ligue as portas entre eles.</p>
        } @else {
          <div class="organograma-lona" #lona [class.com-selecao]="selecao()" [style.transform]="'translate(' + x() + 'px,' + y() + 'px) scale(' + zoom() + ')'">
            <!-- Os cabos ficam embaixo das faces, no mesmo sistema de coordenadas (o zoom e o arrasto movem os dois juntos) -->
            <svg class="cabos-rede" [attr.width]="tamanhoLona().largura" [attr.height]="tamanhoLona().altura" aria-hidden="true">
              <defs>
                <!-- Brilho do cabo ativo: a própria linha, borrada, por baixo da linha nítida.
                     A área do brilho é a lona inteira (userSpaceOnUse), e não o tamanho da linha: um cabo reto na vertical (portas na
                     mesma coluna, ex.: core porta 48 → distribuição porta 47) tem largura zero, e uma área em % dele seria zero, sumindo com a linha. -->
                <filter [attr.id]="idBrilho" filterUnits="userSpaceOnUse" x="-100" y="-100"
                  [attr.width]="tamanhoLona().largura + 200" [attr.height]="tamanhoLona().altura + 200">
                  <feGaussianBlur stdDeviation="3" result="borrado" />
                  <feMerge><feMergeNode in="borrado" /><feMergeNode in="SourceGraphic" /></feMerge>
                </filter>
              </defs>
              @for (c of cabos(); track c.id) {
                <path class="cabo-rede" [attr.d]="c.d" [attr.data-situacao]="c.situacao" [class.no-caminho]="c.noCaminho"
                  [attr.filter]="c.situacao === 'ativo' ? 'url(#' + idBrilho + ')' : null"><title>{{ c.texto }}</title></path>
              }
              <!-- Etiqueta em forma de porta em cada ponta do cabo (metade do tamanho da porta): o número da própria porta, e o cabo sai dela -->
              @for (c of cabos(); track c.id) {
                @for (e of c.etiquetas; track $index) {
                  <g class="etiqueta-porta" [class.no-caminho]="c.noCaminho" [attr.data-estado]="e.estado">
                    <rect [attr.x]="e.x" [attr.y]="e.y" [attr.width]="e.largura" [attr.height]="e.altura" rx="2" />
                    <text [attr.x]="e.x + e.largura / 2" [attr.y]="e.y + e.altura / 2">{{ e.texto }}</text>
                  </g>
                }
              }
            </svg>
            <ul class="organograma">
              @for (n of raizes(); track n.id) { <ng-container [ngTemplateOutlet]="no" [ngTemplateOutletContext]="{ $implicit: n }" /> }
            </ul>
          </div>
        }

        <div class="organograma-barra" role="toolbar" aria-label="Topologia">
          <span class="organograma-resumo">{{ total() }} equipamento(s) · {{ totalCabos() }} cabo(s) · {{ semLigacao() }} sem ligação</span>
          @if (portaSelecionada(); as p) {
            <div class="selecao-topologia" role="group" aria-label="Porta selecionada">
              <span>Caminho: porta <strong class="texto-codigo">{{ p.porta.nome || p.porta.numero_logico }}</strong> · {{ p.equipamento }}</span>
              <button type="button" class="acao-secundaria acao-pequena" (click)="abrirPorta(p.porta.id)">Abrir porta</button>
              <button type="button" class="acao-secundaria acao-pequena" (click)="limparSelecao()">Limpar</button>
            </div>
          }
          @if (candidatosFoco().length > 1) {
            <!-- "Focar em": mostra só o ramo do equipamento (a subida até o core e o que fica abaixo dele), sem inverter a árvore -->
            <label class="nucleo-topologia">Focar em
              <select aria-label="Mostrar só o ramo deste equipamento" [ngModel]="foco()" (ngModelChange)="trocarFoco($event)">
                <option [ngValue]="null">Rede inteira</option>
                @for (c of candidatosFoco(); track c.id) { <option [ngValue]="c.id">{{ c.nome }}</option> }
              </select></label>
          }
          <div class="chips-filtro" role="group" aria-label="Exibição">
            <button type="button" (click)="abertos.set(raizesIds()); reajustar()">Recolher</button>
            <button type="button" (click)="abertos.set(todosIds()); reajustar()">Expandir tudo</button>
          </div>
          <div class="organograma-zoom" role="group" aria-label="Zoom e imagem">
            <button type="button" class="acao-secundaria acao-pequena" aria-label="Diminuir" (click)="ampliar(1 / 1.25)">−</button>
            <button type="button" class="acao-secundaria acao-pequena" title="Voltar a 100%" (click)="definirZoom(1)">{{ (zoom() * 100).toFixed(0) }}%</button>
            <button type="button" class="acao-secundaria acao-pequena" aria-label="Aumentar" (click)="ampliar(1.25)">+</button>
            <button type="button" class="acao-secundaria acao-pequena" title="Mostrar a árvore toda" (click)="ajustar()">Ajustar</button>
            <!-- Baixar a topologia como imagem (JPEG A4, retrato ou paisagem) -->
            <button type="button" class="acao-secundaria acao-pequena" title="Baixar como imagem (JPEG)" (click)="janelaBaixar.set(true)">Baixar</button>
          </div>
        </div>
      </div>
      <!-- Legenda das cores das portas e dos cabos -->
      <p class="legenda-topologia">
        <span><span class="amostra-cabo" data-situacao="ativo"></span>Ativo (as portas ligadas)</span>
        <span><span class="amostra-cabo" data-situacao="erro"></span>Uma das portas desligada</span>
        <span><span class="amostra-cabo" data-situacao="inativo"></span>Sem informação</span>
        <span><span class="amostra-chamado"></span>Porta com chamado aberto</span>
        <span class="dica-legenda">Passe o mouse numa porta para ver a configuração; clique para acender o caminho até o core.</span>
      </p>
      </div>
      }
    </div>

    <!-- Um equipamento da árvore: o nome em cima, a face (chassi) e o "+" que abre o nível de baixo -->
    <ng-template #no let-n>
      <li class="no-org" [class.grupo-sem-ligacao]="n.id === semLigacaoId">
        <div class="caixa-org caixa-face" [class.pendencia]="n.id === semLigacaoId" [class.em-foco]="n.id === foco()" [attr.data-equipamento-id]="n.id">
          @if (n.id === semLigacaoId) {
            <button type="button" class="titulo-org" (click)="alternar(n)">
              <span class="tipo-org">Pendência do cadastro</span>
              <strong>Sem ligação</strong>
              <small>Equipamentos sem cabo para outro equipamento.</small>
            </button>
          } @else {
            <div class="cabecalho-face">
              <button type="button" class="nome-face" [attr.aria-label]="'Abrir a face de ' + n.nome" (click)="abrirEquipamento(n)">{{ n.nome }}</button>
              @if (face(n.id); as f) { <span class="altura-face">{{ f.alturaU }}U</span> }
              <span class="tipo-face">{{ rotulo(n) }}{{ n.rack_nome ? ' · ' + n.rack_nome : '' }}</span>
              @if (n.funcao) { <span class="selo-status" data-chamado="info">{{ textoFuncao(n) }}</span> }
              @if (n.ping_situacao) { <span class="selo-status" [attr.data-chamado]="n.ping_situacao === 'no_ar' ? 'sucesso' : 'perigo'">{{ textoPing(n) }}</span> }
              @if (n.assumiu) { <span class="selo-status" data-chamado="alerta">Assumiu: primário fora do ar</span> }
            </div>
            @if (face(n.id); as f) {
              <div class="chassi-rede" [attr.data-tipo]="n.tipo">
                <span class="orelha-rede" aria-hidden="true"><i class="furo-rede"></i><i class="furo-rede"></i></span>
                <div class="grade-chassi" [style.grid-template-columns]="'repeat(' + f.colunas + ', var(--porta-topologia))'"
                  [style.grid-template-rows]="'repeat(' + f.linhas + ', var(--porta-topologia))'">
                  @for (c of f.grade; track c.porta.id) {
                    <ng-container [ngTemplateOutlet]="porta" [ngTemplateOutletContext]="{ $implicit: c.porta, n: n, linha: c.linha, coluna: c.coluna }" />
                  }
                </div>
                @if (f.extras.length) {
                  <div class="extras-chassi" role="group" aria-label="Portas extras (uplink e fibra)">
                    @for (p of f.extras; track p.id) { <ng-container [ngTemplateOutlet]="porta" [ngTemplateOutletContext]="{ $implicit: p, n: n, extra: true }" /> }
                  </div>
                }
                <span class="orelha-rede" aria-hidden="true"><i class="furo-rede"></i><i class="furo-rede"></i></span>
              </div>
            } @else {
              <p class="sem-modelo-face">Sem modelo de face: cadastre o modelo para ver as portas.</p>
            }
          }
          @if (n.filhos.length) {
            <button type="button" class="recolher-org" [attr.aria-expanded]="aberto(n)" [attr.aria-label]="(aberto(n) ? 'Recolher ' : 'Abrir o que se liga a ') + n.nome" (click)="alternar(n)">
              {{ aberto(n) ? '−' : '+' + n.filhos.length }}
            </button>
          }
        </div>
        @if (n.filhos.length && aberto(n)) {
          <ul class="organograma org-filhos">
            @for (f of n.filhos; track f.id) { <ng-container [ngTemplateOutlet]="no" [ngTemplateOutletContext]="{ $implicit: f }" /> }
          </ul>
        }
      </li>
    </ng-template>

    <!-- Uma porta da face: a cor pelo estado, o ponto do chamado; clique seleciona e acende o caminho -->
    <ng-template #porta let-p let-n="n" let-linha="linha" let-coluna="coluna" let-extra="extra">
      <button type="button" class="porta-chassi" [class.extra]="extra" [attr.data-porta-id]="p.id" [attr.data-estado]="estadoPorta(p, n)"
        [class.no-caminho]="portasDoCaminho().has(p.id)" [class.selecionada]="portaSelecionada()?.porta?.id === p.id"
        [style.grid-row]="linha" [style.grid-column]="coluna" [attr.aria-label]="rotuloPorta(p, n)" [attr.aria-describedby]="dica()?.porta === p ? idDica : null"
        (click)="selecionarPorta(p, n)" (mouseenter)="mostrarDica($event, p, n)" (mouseleave)="dica.set(null)" (focus)="mostrarDica($event, p, n)" (blur)="dica.set(null)">
        {{ extra ? (p.nome || p.numero_logico) : p.numero_logico }}
        @if (p.chamados_abertos) { <span class="chamado-porta" aria-hidden="true"></span> }
      </button>
    </ng-template>

    <!-- Modal "Baixar": a escolha da orientação da folha e o botão que gera o JPEG -->
    @if (janelaBaixar()) {
      <div animate.leave="mov-fundo-sai" class="fundo-modal" role="presentation" (click)="fecharBaixar()"></div>
      <section animate.leave="mov-modal-sai" class="modal-portal" role="dialog" aria-modal="true" aria-labelledby="titulo-baixar-topologia">
        <header>
          <div><span class="modal-sobretitulo">Topologia (versão 02)</span><h2 id="titulo-baixar-topologia">Baixar imagem</h2></div>
          <button type="button" aria-label="Fechar" (click)="fecharBaixar()">×</button>
        </header>
        <form (ngSubmit)="baixar()">
          <p class="texto-baixar">A imagem sai do jeito que está na tela (os níveis abertos, o foco e o caminho aceso), com fundo branco, o título, a data e a legenda. Os equipamentos "Sem ligação" ficam fora.</p>
          <p class="secao-formulario">Formato</p>
          <div class="chips-filtro" role="group" aria-label="Formato da imagem">
            <button type="button" [class.ativo]="orientacao() === 'paisagem'" [attr.aria-pressed]="orientacao() === 'paisagem'" (click)="orientacao.set('paisagem')">
              <span class="miniatura-folha" data-orientacao="paisagem" aria-hidden="true"></span>Paisagem</button>
            <button type="button" [class.ativo]="orientacao() === 'retrato'" [attr.aria-pressed]="orientacao() === 'retrato'" (click)="orientacao.set('retrato')">
              <span class="miniatura-folha" data-orientacao="retrato" aria-hidden="true"></span>Retrato</button>
            <button type="button" [class.ativo]="orientacao() === 'real'" [attr.aria-pressed]="orientacao() === 'real'" (click)="orientacao.set('real')">
              <span class="miniatura-folha" data-orientacao="real" aria-hidden="true"></span>Tamanho real</button>
          </div>
          <p class="dica-baixar">
            @if (orientacao() === 'real') {
              PNG do tamanho da árvore: a rede inteira legível com zoom, porta por porta. Bom para ver no computador ou imprimir em tamanho grande.
            } @else {
              Folha A4 em alta resolução (JPEG, 300 dpi). Bom para um ramo (use "Focar em"); a rede inteira numa folha A4 fica pequena demais para ler as portas.
            }
          </p>
          <footer>
            <button type="button" class="acao-secundaria" (click)="fecharBaixar()">Cancelar</button>
            <button type="submit" class="acao-primaria" [class.carregando]="gerando()" [disabled]="gerando()">{{ orientacao() === 'real' ? 'Baixar PNG' : 'Baixar JPEG' }}</button>
          </footer>
        </form>
      </section>
    }

    <!-- Dica da porta: a configuração toda, a mesma da face do equipamento -->
    @if (dica(); as d) { <app-dica-porta [porta]="d.porta" [x]="d.x" [y]="d.y" [idDica]="idDica" [passiva]="d.passiva" /> }
  `,
})
export class TopologiaFacesRedeComponent implements OnInit {
  private readonly api = inject(RedeApiService);
  private readonly dialogos = inject(DialogosService);
  private readonly roteador = inject(Router);
  private readonly destruir = inject(DestroyRef);

  protected readonly semLigacaoId = SEM_LIGACAO;
  protected readonly idDica = 'dica-porta-topologia-v2';
  protected readonly idBrilho = 'brilho-cabo-topologia';

  // --- Dados da API ---
  protected readonly raizes = signal<NoTopologia[]>([]);
  protected readonly carregando = signal(true);
  /** Faces prontas para desenhar, por id do equipamento. */
  private readonly faces = signal<Map<string, FaceDesenho>>(new Map());
  /** Todos os cabos vindos da API (os desenhados são só os com as duas portas na tela). */
  private readonly todosCabos = signal<CaboTopologia[]>([]);
  /** Porta por id, com o equipamento dono (para a cor do cabo e a dica). */
  private readonly portas = new Map<string, { porta: Porta; equipamento: NoTopologia }>();
  protected readonly total = signal(0);
  protected readonly semLigacao = signal(0);
  protected readonly candidatosFoco = signal<{ id: string; nome: string }[]>([]);
  /** Equipamento em foco ("Focar em"): só o ramo dele aparece. Nulo = rede inteira. */
  protected readonly foco = signal<string | null>(this.lerLocal('topologia-foco'));
  /** A árvore inteira, como veio da API (o foco recorta a partir dela, sem buscar de novo). */
  private arvore: NoTopologia[] = [];
  /** O grupo "Sem ligação" (só aparece na rede inteira). */
  private grupoSolto: NoTopologia[] = [];
  /** Equipamentos abertos (mostram os filhos). Começa só com as raízes. */
  protected readonly abertos = signal<string[]>([]);

  // --- Desenho dos cabos ---
  /** Caixa de cada porta na lona (sem o zoom), medida depois de desenhar. */
  private readonly caixas = signal<Map<string, CaixaPorta>>(new Map());
  /** Caixa de cada equipamento (título + chassi) e do chassi, por id do equipamento (para pôr as etiquetas fora dele). */
  private readonly caixasEquipamento = signal<Map<string, { todo: CaixaPorta; chassi: CaixaPorta | null }>>(new Map());
  protected readonly tamanhoLona = signal({ largura: 0, altura: 0 });

  // --- Seleção (caminho de uma porta até o core) ---
  protected readonly portaSelecionada = signal<{ porta: Porta; equipamento: string } | null>(null);
  protected readonly portasDoCaminho = signal<Set<string>>(new Set());
  protected readonly selecao = computed(() => this.portaSelecionada() !== null);
  protected readonly dica = signal<{ porta: Porta; x: number; y: number; passiva: boolean } | null>(null);

  // --- Palco (igual ao da versão 01) ---
  private readonly palco = viewChild<ElementRef<HTMLElement>>('palco');
  private readonly lona = viewChild<ElementRef<HTMLElement>>('lona');
  protected readonly zoom = signal(1);
  protected readonly x = signal(0);
  protected readonly y = signal(0);
  protected readonly telaGrande = signal(this.ehTelaGrande());
  private arrastando: { x: number; y: number; moveu: boolean } | null = null;
  private observador: ResizeObserver | null = null;

  /**
   * Os cabos a desenhar: só os que têm as duas portas na tela (os níveis fechados escondem os de baixo).
   * Para cada um: as pontas (a borda da porta virada para o outro equipamento), a curva, a situação pela cor das portas e o texto da dica.
   */
  protected readonly cabos = computed<CaboDesenho[]>(() => {
    const caixas = this.caixas();
    const caminho = this.portasDoCaminho();
    // 1ª passada: cada ponta de cabo visível, com a etiqueta no lugar desejado (embaixo/em cima da coluna da sua porta)
    type Ponta = PontaPreparada;
    const visiveis: { c: CaboTopologia; a: Ponta; b: Ponta; texto: string }[] = [];
    for (const c of this.todosCabos()) {
      const a = caixas.get(c.porta_a_id);
      const b = caixas.get(c.porta_b_id);
      const pa = this.portas.get(c.porta_a_id);
      const pb = this.portas.get(c.porta_b_id);
      if (!a || !b || !pa || !pb) continue;
      // A direção de cada ponta (desce ou sobe) vem da posição do outro equipamento
      visiveis.push({
        c,
        a: this.prepararPonta(a, b.y + b.altura / 2, pa.equipamento, pa.porta),
        b: this.prepararPonta(b, a.y + a.altura / 2, pb.equipamento, pb.porta),
        texto: `${pa.equipamento.nome} porta ${this.nomePorta(pa.porta)}${this.textoLado(c.lado_a)} ↔ ${pb.equipamento.nome} porta ${this.nomePorta(pb.porta)}${this.textoLado(c.lado_b)}`,
      });
    }
    // 2ª passada: as etiquetas do mesmo lado do mesmo equipamento se afastam até ter a margem mínima (decisão do usuário)
    const grupos = new Map<string, Ponta[]>();
    for (const v of visiveis) for (const p of [v.a, v.b]) grupos.set(p.grupo, [...(grupos.get(p.grupo) ?? []), p]);
    for (const pontas of grupos.values()) {
      // Empate na mesma coluna: a fileira mais longe da saída fica à esquerda (ordem estável)
      pontas.sort((x, y) => x.centro - y.centro || Number(x.pertoDaSaida) - Number(y.pertoDaSaida));
      afastarEtiquetas(pontas).forEach((centro, k) => (pontas[k].centroFinal = centro));
    }
    // 3ª passada: o desenho, com o cabo saindo da etiqueta já no lugar final
    const lista: CaboDesenho[] = visiveis.map(({ c, a, b, texto }) => {
      const etiquetaA = this.etiquetaFinal(a);
      const etiquetaB = this.etiquetaFinal(b);
      return {
        id: c.id,
        d: desenhoDoCabo(etiquetaA.cabo, etiquetaB.cabo),
        situacao: this.situacao(c),
        texto,
        noCaminho: caminho.has(c.porta_a_id) && caminho.has(c.porta_b_id),
        etiquetas: [etiquetaA, etiquetaB],
      };
    });
    return lista;
  });
  protected readonly totalCabos = computed(() => this.todosCabos().length);

  /**
   * Prepara a etiqueta de uma ponta: abaixo do equipamento (descida) ou acima dele (subida), centrada na coluna da porta.
   * O lugar final sai depois, quando as etiquetas do mesmo lado do equipamento se afastam umas das outras (afastarEtiquetas).
   */
  private prepararPonta(porta: CaixaPorta, yDoOutro: number, equipamento: NoTopologia, p: Porta): PontaPreparada {
    const paraBaixo = pontaDoCabo(porta, yDoOutro).y >= porta.y + porta.altura;
    const eq = this.caixasEquipamento().get(equipamento.id);
    const borda = eq ? (paraBaixo ? (eq.chassi ?? eq.todo).y + (eq.chassi ?? eq.todo).altura : eq.todo.y) : paraBaixo ? porta.y + porta.altura : porta.y;
    const chassi = eq?.chassi;
    const meioPorta = porta.y + porta.altura / 2;
    const meioChassi = chassi ? chassi.y + chassi.altura / 2 : meioPorta;
    const texto = this.nomePorta(p);
    const centro = porta.x + porta.largura / 2;
    return {
      grupo: `${equipamento.id}:${paraBaixo ? 'desce' : 'sobe'}`,
      centro,
      centroFinal: centro,
      largura: larguraDaEtiqueta(texto),
      paraBaixo,
      borda,
      pertoDaSaida: paraBaixo ? meioPorta >= meioChassi : meioPorta <= meioChassi,
      texto,
      estado: this.estadoPorta(p, equipamento),
    };
  }

  /** A etiqueta no lugar final (depois do afastamento), com o ponto de onde o cabo sai. */
  private etiquetaFinal(p: PontaPreparada): EtiquetaDesenho {
    return { ...etiquetaDaPonta(p.centroFinal, p.paraBaixo, p.borda, 0, p.largura), texto: p.texto, estado: p.estado };
  }

  ngOnInit(): void {
    this.carregar();
    this.destruir.onDestroy(() => this.observador?.disconnect());
  }

  private carregar(): void {
    this.carregando.set(true);
    this.limparSelecao();
    this.api.topologiaFaces().subscribe({
      next: (t) => {
        // Índices por id: face de cada equipamento e porta → equipamento dono
        const porEquipamento = new Map(t.faces.map((f) => [f.equipamento_id, f]));
        const desenhos = new Map<string, FaceDesenho>();
        this.portas.clear();
        let total = t.sem_ligacao.length;
        const candidatos: { id: string; nome: string }[] = [];
        const visitar = (n: NoTopologia, contar: boolean) => {
          if (contar) total++;
          if (contar && n.tipo !== 'patch_panel') candidatos.push({ id: n.id, nome: n.nome });
          const f = porEquipamento.get(n.id);
          if (f) {
            f.portas.forEach((p) => this.portas.set(p.id, { porta: p, equipamento: n }));
            const desenho = this.montarFace(f);
            if (desenho) desenhos.set(n.id, desenho);
          }
          n.filhos.forEach((filho) => visitar(filho, contar));
        };
        t.raizes.forEach((r) => visitar(r, true));
        t.sem_ligacao.forEach((n) => visitar(n, false));
        this.faces.set(desenhos);
        this.todosCabos.set(t.cabos);
        this.total.set(total);
        this.semLigacao.set(t.sem_ligacao.length);
        this.candidatosFoco.set(candidatos.sort((a, b) => a.nome.localeCompare(b.nome)));
        this.grupoSolto = t.sem_ligacao.length ? [{
          id: SEM_LIGACAO, nome: 'Sem ligação', tipo: 'outro', funcao: null, ping_situacao: null, assumiu: false, rack_nome: '', rack_cor: null, sala: '', ip_gerencia: '', portas_total: 0, portas_up: 0, portas_down: 0,
          pontos: 0, bens: 0, porta_acima: '', porta_no_pai: '', cabos_com_pai: 0, tambem_ligado: [], filhos: t.sem_ligacao,
        }] : [];
        this.arvore = t.raizes;
        this.carregando.set(false);
        this.aplicarFoco();
        this.observarLona();
      },
      error: (e) => { this.carregando.set(false); this.dialogos.mostrarErro(e, 'Não foi possível montar a topologia'); },
    });
  }

  /** Separa as portas da face em grade (pela posição do modelo) e extras (uplink/fibra, à direita). */
  private montarFace(f: FaceTopologia): FaceDesenho | null {
    if (!f.modelo) return null;
    const grade: CelulaFace[] = [];
    const extras: Porta[] = [];
    for (const p of f.portas) {
      const pos = f.posicoes[p.numero_logico];
      if (pos) grade.push({ porta: p, linha: pos[0], coluna: pos[1] });
      else extras.push(p);
    }
    return { linhas: f.modelo.linhas, colunas: f.modelo.colunas, alturaU: f.modelo.altura_u || 1, grade, extras };
  }

  protected face(id: string): FaceDesenho | undefined {
    return this.faces().get(id);
  }

  // --- Medição das portas (para os cabos) ---

  /** Observa o tamanho da lona: abrir/fechar um nível muda o tamanho e as portas mudam de lugar, então mede de novo. */
  private observarLona(): void {
    setTimeout(() => {
      const lona = this.lona()?.nativeElement;
      if (!lona) return;
      this.observador?.disconnect();
      // ResizeObserver existe em todo navegador atual; a checagem só evita erro em ambiente sem ele (ex.: testes)
      if (typeof ResizeObserver !== 'undefined') {
        this.observador = new ResizeObserver(() => this.medir());
        this.observador.observe(lona);
      }
      this.medir();
    }, 0);
  }

  /**
   * Mede onde está cada porta dentro da lona. A lona está com zoom (scale), então a medida da tela é dividida pelo zoom
   * para voltar ao tamanho "sem zoom", que é o mesmo sistema de coordenadas do <svg> dos cabos.
   */
  private medir(): void {
    const lona = this.lona()?.nativeElement;
    if (!lona) return;
    const base = lona.getBoundingClientRect();
    const escala = this.zoom() || 1;
    const caixas = new Map<string, CaixaPorta>();
    lona.querySelectorAll<HTMLElement>('[data-porta-id]').forEach((el) => {
      const r = el.getBoundingClientRect();
      caixas.set(el.dataset['portaId']!, { x: (r.left - base.left) / escala, y: (r.top - base.top) / escala, largura: r.width / escala, altura: r.height / escala });
    });
    this.caixas.set(caixas);
    const relativo = (r: DOMRect): CaixaPorta => ({ x: (r.left - base.left) / escala, y: (r.top - base.top) / escala, largura: r.width / escala, altura: r.height / escala });
    const equipamentos = new Map<string, { todo: CaixaPorta; chassi: CaixaPorta | null }>();
    lona.querySelectorAll<HTMLElement>('[data-equipamento-id]').forEach((el) => {
      const chassi = el.querySelector(':scope > .chassi-rede');
      equipamentos.set(el.dataset['equipamentoId']!, { todo: relativo(el.getBoundingClientRect()), chassi: chassi ? relativo(chassi.getBoundingClientRect()) : null });
    });
    this.caixasEquipamento.set(equipamentos);
    const arvore = this.tamanhoArvore(lona);
    this.tamanhoLona.set({ largura: arvore.largura, altura: arvore.altura });
  }

  // --- Cores ---

  /** Situação do cabo pelas portas das pontas que não são de patch panel (a do patch panel é passiva, sem status). */
  private situacao(c: CaboTopologia): SituacaoCabo {
    const status = [c.porta_a_id, c.porta_b_id]
      .map((id) => this.portas.get(id))
      .filter((p) => p && p.equipamento.tipo !== 'patch_panel')
      .map((p) => p!.porta.status);
    return situacaoDoCabo(status);
  }

  /**
   * Cor da porta na face: no switch, o status dela (como na face do equipamento).
   * No patch panel (passivo, sem status), a cor dos cabos ligados nela, para o caminho aparecer aceso de ponta a ponta.
   */
  protected estadoPorta(p: Porta, n: NoTopologia): 'up' | 'down' | 'sem' {
    if (n.tipo !== 'patch_panel') return p.status === 'up' ? 'up' : p.status === 'down' ? 'down' : 'sem';
    return this.estadosPatch().get(p.id) ?? 'sem';
  }

  /** Cor de cada porta de patch panel pelos cabos dela (calculada uma vez por carga, não a cada desenho da tela). */
  private readonly estadosPatch = computed(() => {
    const estados = new Map<string, 'up' | 'down' | 'sem'>();
    const ordem = { sem: 0, up: 1, down: 2 };
    for (const c of this.todosCabos()) {
      const s = this.situacao(c);
      const estado = s === 'erro' ? 'down' : s === 'ativo' ? 'up' : 'sem';
      for (const id of [c.porta_a_id, c.porta_b_id]) {
        // Se a porta tem dois cabos (fundo e frente), vale o pior: desligado > ligado > sem informação
        const atual = estados.get(id) ?? 'sem';
        if (ordem[estado] > ordem[atual]) estados.set(id, estado);
      }
    }
    return estados;
  });

  // --- Seleção e dica ---

  /** Clique na porta: acende o caminho dela até o core (o mesmo da tela da porta) e apaga o resto. Clicar de novo desmarca. */
  protected selecionarPorta(p: Porta, n: NoTopologia): void {
    if (this.arrastando?.moveu) return;
    if (this.portaSelecionada()?.porta.id === p.id) {
      this.limparSelecao();
      return;
    }
    this.portaSelecionada.set({ porta: p, equipamento: n.nome });
    // Enquanto o caminho não chega, acende ao menos os cabos da própria porta
    this.portasDoCaminho.set(this.vizinhasDiretas(p.id));
    this.api.caminho(p.id).subscribe({
      next: (c) => {
        if (this.portaSelecionada()?.porta.id !== p.id) return;
        const ids = new Set<string>([p.id]);
        for (const e of c.etapas) {
          if (e.porta_entrada) ids.add(e.porta_entrada.id);
          if (e.porta_saida) ids.add(e.porta_saida.id);
        }
        // Mais os cabos que saem da própria porta (ex.: o switch de baixo ligado nela)
        this.vizinhasDiretas(p.id).forEach((id) => ids.add(id));
        this.portasDoCaminho.set(ids);
      },
      error: () => undefined,
    });
  }

  /** A porta e as portas na outra ponta dos cabos dela. */
  private vizinhasDiretas(portaId: string): Set<string> {
    const ids = new Set<string>([portaId]);
    for (const c of this.todosCabos()) {
      if (c.porta_a_id === portaId) ids.add(c.porta_b_id);
      if (c.porta_b_id === portaId) ids.add(c.porta_a_id);
    }
    return ids;
  }

  // --- Baixar como imagem ---

  /** Modal "Baixar" aberto, a orientação escolhida e se o JPEG está sendo gerado. */
  protected readonly janelaBaixar = signal(false);
  protected readonly orientacao = signal<Formato>('paisagem');
  protected readonly gerando = signal(false);

  protected fecharBaixar(): void {
    if (!this.gerando()) this.janelaBaixar.set(false);
  }

  /** Esc fecha o modal, se estiver aberto; senão, limpa a porta selecionada. */
  protected aoApertarEsc(): void {
    if (this.janelaBaixar()) this.fecharBaixar();
    else this.limparSelecao();
  }

  /** Gera o JPEG do que está na tela (A4 na orientação escolhida) e salva no computador. */
  protected async baixar(): Promise<void> {
    const lona = this.lona()?.nativeElement;
    if (!lona || this.gerando()) return;
    this.gerando.set(true);
    this.dica.set(null);
    const temaAntes = document.documentElement.getAttribute('data-tema');
    try {
      // A imagem sai sempre no tema claro (fundo branco): se a tela está no escuro, troca só durante a geração
      if (temaAntes === 'escuro') {
        document.documentElement.setAttribute('data-tema', 'claro');
        await this.esperarDesenho();
      }
      // Folha A4 com sobra de altura (árvore larga numa folha em pé): aumenta o espaço entre os níveis só durante a geração
      const formato = this.orientacao();
      const conteudo = formato === 'real' ? null : medirConteudo(lona, this.zoom());
      const espaco = conteudo && formato !== 'real' ? espacoEntreNiveis(conteudo, areaDoDiagrama(formato), this.niveisVisiveis(), ESPACO_NIVEL) : ESPACO_NIVEL;
      if (espaco > ESPACO_NIVEL) {
        lona.style.setProperty('--espaco-nivel', `${espaco}px`);
        await this.esperarDesenho();
      }
      const agora = new Date();
      const data = agora.toLocaleDateString('pt-BR');
      const hora = agora.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
      const focado = this.foco() ? this.candidatosFoco().find((c) => c.id === this.foco())?.nome : null;
      const selecao = this.portaSelecionada();
      const partes = [`SGI SPI · Rede · gerado em ${data} às ${hora}`, focado ? `Foco: ${focado}` : 'Rede inteira'];
      if (selecao) partes.push(`Caminho da porta ${this.nomePorta(selecao.porta)} de ${selecao.equipamento}`);
      const raiz = getComputedStyle(document.documentElement);
      const cor = (v: string) => raiz.getPropertyValue(v).trim();
      const imagem = await gerarImagemTopologia(lona, this.zoom(), formato, { titulo: 'Topologia da rede', subtitulo: partes.join(' · ') }, [
        { cor: cor('--spi-sucesso'), texto: 'Ativo (as portas ligadas)' },
        { cor: cor('--spi-perigo'), texto: 'Uma das portas desligada' },
        { cor: cor('--spi-apagado'), texto: 'Sem informação', tracejado: true },
        { cor: cor('--spi-alerta'), texto: 'Porta com chamado aberto', ponto: true },
      ]);
      const dia = agora.toISOString().slice(0, 10);
      salvarBlob(imagem, `topologia-rede-${dia}-${formato === 'real' ? 'tamanho-real.png' : formato + '.jpg'}`);
      this.janelaBaixar.set(false);
    } catch (e) {
      this.dialogos.mostrarErro(e, 'Não foi possível gerar a imagem');
    } finally {
      // A tela volta ao espaço normal entre os níveis e ao tema de antes
      const mudouTema = temaAntes === 'escuro';
      if (mudouTema) document.documentElement.setAttribute('data-tema', 'escuro');
      if (lona.style.getPropertyValue('--espaco-nivel') || mudouTema) {
        lona.style.removeProperty('--espaco-nivel');
        await this.esperarDesenho();
      }
      this.gerando.set(false);
    }
  }

  /** Quantos níveis estão na tela (o topo conta como 1; cada nível aberto embaixo, mais 1). */
  private niveisVisiveis(): number {
    const profundidade = (n: NoTopologia): number => 1 + (this.aberto(n) && n.filhos.length ? Math.max(...n.filhos.map(profundidade)) : 0);
    return Math.max(1, ...this.raizes().map(profundidade));
  }

  /** Mede as portas de novo e espera a tela redesenhar os cabos (depois de mudar o espaço entre os níveis). */
  private async esperarDesenho(): Promise<void> {
    await new Promise((r) => requestAnimationFrame(() => r(null)));
    this.medir();
    await new Promise((r) => setTimeout(r, 80));
    await new Promise((r) => requestAnimationFrame(() => r(null)));
  }

  protected limparSelecao(): void {
    this.portaSelecionada.set(null);
    this.portasDoCaminho.set(new Set());
  }

  protected abrirPorta(id: string): void {
    this.roteador.navigate(['/rede/portas', id]);
  }

  protected mostrarDica(evento: Event, p: Porta, n: NoTopologia): void {
    if (this.arrastando?.moveu) return;
    this.dica.set({ porta: p, ...posicaoDaDica(evento.target as HTMLElement), passiva: n.tipo === 'patch_panel' });
  }

  // --- Textos ---

  protected rotulo(n: NoTopologia): string {
    return ROTULOS_TIPO_EQUIPAMENTO[n.tipo];
  }

  protected textoFuncao(n: NoTopologia): string {
    return n.funcao ? ROTULOS_FUNCAO_EQUIPAMENTO[n.funcao] : '';
  }

  protected textoPing(n: NoTopologia): string {
    return n.ping_situacao ? ROTULOS_PING[n.ping_situacao] : '';
  }

  private nomePorta(p: Porta): string {
    return p.nome || String(p.numero_logico);
  }

  /** No patch panel: o lado da porta (o fundo é o Terminal Punch Down; a frente, o Conector RJ45). */
  private textoLado(lado: string | null): string {
    return lado === 'fundo' ? ' (fundo)' : lado === 'frente' ? ' (frente)' : '';
  }

  protected rotuloPorta(p: Porta, n: NoTopologia): string {
    const estado = { up: 'ligada', down: 'desligada', sem: 'sem informação' }[this.estadoPorta(p, n)];
    return `Porta ${this.nomePorta(p)} de ${n.nome}, ${estado}${p.chamados_abertos ? ', com chamado aberto' : ''}. Clique para acender o caminho até o core.`;
  }

  // --- Árvore (abrir e fechar níveis) ---

  protected aberto(n: NoTopologia): boolean {
    return this.abertos().includes(n.id);
  }

  protected alternar(n: NoTopologia): void {
    // Um arrasto que termina sobre o botão não conta como clique
    if (this.arrastando?.moveu) return;
    this.abertos.update((l) => (l.includes(n.id) ? l.filter((i) => i !== n.id) : [...l, n.id]));
  }

  protected raizesIds(): string[] {
    return this.raizes().map((r) => r.id);
  }

  protected todosIds(): string[] {
    const ids: string[] = [];
    const visitar = (n: NoTopologia) => { if (n.filhos.length) ids.push(n.id); n.filhos.forEach(visitar); };
    this.raizes().forEach(visitar);
    return ids;
  }

  protected abrirEquipamento(n: NoTopologia): void {
    if (!this.arrastando?.moveu) this.roteador.navigate(['/rede/equipamentos', n.id]);
  }

  /**
   * Mostra a árvore inteira ou só o ramo do equipamento em foco (a subida até o core e o que fica abaixo dele).
   * O topo é sempre o core: o foco só recorta, nunca inverte (decisão do usuário).
   */
  private aplicarFoco(): void {
    const recorte = this.foco() ? focarArvore(this.arvore, this.foco()!) : null;
    if (this.foco() && !recorte) this.trocarFoco(null); // o equipamento guardado saiu da árvore: volta para a rede inteira
    if (recorte) {
      this.raizes.set(recorte.raizes);
      this.abertos.set(recorte.caminho);
      this.selecionarSubida(recorte.raizes, recorte.caminho);
    } else {
      this.raizes.set([...this.arvore, ...this.grupoSolto]);
      this.abertos.set(this.arvore.map((r) => r.id));
      this.limparSelecao();
    }
    this.reajustar();
  }

  /**
   * Ao focar num equipamento, já seleciona a porta de subida dele (a que liga ao equipamento de cima), para o caminho até o core vir aceso,
   * como se a pessoa tivesse clicado nela. O core (topo, sem subida) não tem porta selecionada.
   */
  private selecionarSubida(raizes: NoTopologia[], caminho: string[]): void {
    // Desce pelo recorte até o equipamento em foco (o último do caminho)
    let no: NoTopologia | undefined = raizes[0];
    for (const id of caminho.slice(1)) no = no?.filhos.find((f) => f.id === id);
    if (!no || !no.porta_acima) {
      this.limparSelecao();
      return;
    }
    // A porta de subida vem pelo nome (ex.: "25GE1/0/1") ou pelo número, como a árvore mostra
    const subida = [...this.portas.values()].find((p) => p.equipamento.id === no!.id && this.nomePorta(p.porta) === no!.porta_acima);
    if (!subida) {
      this.limparSelecao();
      return;
    }
    // Se já estava selecionada, selecionarPorta desmarcaria: limpa antes para sempre acender
    this.limparSelecao();
    this.selecionarPorta(subida.porta, no);
  }

  protected trocarFoco(id: string | null): void {
    this.foco.set(id);
    this.gravarLocal('topologia-foco', id ?? '');
    if (this.arvore.length) this.aplicarFoco();
  }

  protected irParaVersao01(): void {
    this.roteador.navigateByUrl('/rede/topologia');
  }

  // --- Palco: zoom, arrasto e "Ajustar" (iguais aos da versão 01) ---

  protected ajustar(): void {
    const palco = this.palco()?.nativeElement;
    const lona = this.lona()?.nativeElement;
    if (!palco || !lona) return;
    const margem = 24;
    const arvore = this.tamanhoArvore(lona);
    const escala = Math.min((palco.clientWidth - margem * 2) / arvore.largura, (palco.clientHeight - margem * 2 - 56) / arvore.altura, 1);
    this.zoom.set(escala);
    this.x.set((palco.clientWidth - arvore.largura * escala) / 2);
    this.y.set(margem + 56);
  }

  /**
   * Tamanho da árvore (as faces), sem o zoom. É medido na lista da árvore, e não na lona: a lona também contém o <svg> dos cabos, e medir
   * nela faria o svg nunca encolher (ele ficaria do tamanho que já teve, ex.: depois de recolher os níveis), e o "Ajustar" erraria o zoom.
   */
  private tamanhoArvore(lona: HTMLElement): { largura: number; altura: number } {
    const lista = lona.querySelector<HTMLElement>(':scope > .organograma');
    return { largura: lista?.offsetWidth || lona.scrollWidth, altura: lista?.offsetHeight || lona.scrollHeight };
  }

  protected reajustar(): void {
    setTimeout(() => this.ajustar(), 50);
  }

  protected definirZoom(novo: number, cx?: number, cy?: number): void {
    const palco = this.palco()?.nativeElement;
    if (!palco) return;
    const alvo = Math.min(2.5, Math.max(0.1, novo));
    const px = cx ?? palco.clientWidth / 2;
    const py = cy ?? palco.clientHeight / 2;
    const razao = alvo / this.zoom();
    this.x.set(px - (px - this.x()) * razao);
    this.y.set(py - (py - this.y()) * razao);
    this.zoom.set(alvo);
  }

  protected ampliar(fator: number): void {
    this.definirZoom(this.zoom() * fator);
  }

  protected rolar(e: WheelEvent): void {
    e.preventDefault();
    this.dica.set(null);
    const caixa = this.palco()!.nativeElement.getBoundingClientRect();
    this.definirZoom(this.zoom() * (e.deltaY < 0 ? 1.1 : 1 / 1.1), e.clientX - caixa.left, e.clientY - caixa.top);
  }

  protected comecarArrasto(e: PointerEvent): void {
    if ((e.target as HTMLElement).closest('select, .organograma-barra')) return;
    this.arrastando = { x: e.clientX, y: e.clientY, moveu: false };
  }

  protected arrastar(e: PointerEvent): void {
    const a = this.arrastando;
    if (!a || !(e.buttons & 1)) return;
    const dx = e.clientX - a.x;
    const dy = e.clientY - a.y;
    if (!a.moveu && Math.hypot(dx, dy) < 4) return;
    a.moveu = true;
    this.dica.set(null);
    this.x.update((v) => v + dx);
    this.y.update((v) => v + dy);
    a.x = e.clientX;
    a.y = e.clientY;
  }

  protected terminarArrasto(): void {
    setTimeout(() => (this.arrastando = null), 0);
  }

  /** Ao redimensionar a janela: troca entre o aviso do celular e o palco, e mede as portas de novo quando o palco volta. */
  protected atualizarTela(): void {
    const antes = this.telaGrande();
    this.telaGrande.set(this.ehTelaGrande());
    if (!antes && this.telaGrande()) this.observarLona();
  }

  protected ehTelaGrande(): boolean {
    return typeof window === 'undefined' || window.innerWidth > 900;
  }

  private lerLocal(chave: string): string | null {
    try {
      return localStorage.getItem(chave) || null;
    } catch {
      return null;
    }
  }

  private gravarLocal(chave: string, valor: string): void {
    try {
      localStorage.setItem(chave, valor);
    } catch {
      // sem armazenamento local a escolha só vale nesta visita
    }
  }
}
