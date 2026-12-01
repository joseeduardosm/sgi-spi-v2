/**
 * =============================================================================
 * ARQUIVO: exportar-topologia.ts
 * AUTOR: José Eduardo Santana Martins
 *
 * FINALIDADE:
 * Gera a imagem da Topologia versão 02 (as faces dos equipamentos e os cabos):
 * numa folha A4 em retrato ou paisagem (JPEG), ou em "tamanho real" (PNG do
 * tamanho da árvore, para a rede inteira ficar legível com zoom). Sempre com
 * fundo branco, título, data, foco e legenda, e o diagrama centralizado.
 * Os equipamentos "Sem ligação" ficam fora da imagem (decisão do usuário).
 *
 * RESUMO TÉCNICO:
 * Sem biblioteca externa: lê do DOM da tela a posição e o estilo calculado
 * (getComputedStyle) de cada chassi, porta, selo e texto, e os <path> SVG dos
 * cabos, e redesenha tudo num <canvas> do tamanho da folha (A4 a 300 dpi:
 * 2480 × 3508). Como o desenho é feito na escala final (e não é um "print" da
 * tela ampliado), o texto e as linhas saem nítidos. As coordenadas são as da
 * "lona" da tela sem o zoom (o zoom da tela não muda a imagem).
 * Funções puras exportadas (tamanhoDaFolha, encaixar, planejarFolha...) são
 * testadas no .spec.
 *
 * FINALIDADE DE NEGÓCIO:
 * Levar a topologia para relatório, impressão ou apresentação, do jeito que
 * está na tela (níveis abertos, foco e caminho aceso).
 *
 * CONTEXTO NO SISTEMA:
 * Chamado pelo botão "Baixar" de topologia-faces-rede.component.ts (modal com
 * a escolha retrato/paisagem). Salva com salvarBlob (shared/utilitarios/download.ts).
 *
 * =============================================================================
 */

/** Formato da imagem: folha A4 em pé ou deitada (JPEG), ou o tamanho real da árvore (PNG). */
export type Formato = 'retrato' | 'paisagem' | 'real';
/** Só as folhas A4. */
export type Orientacao = Exclude<Formato, 'real'>;

/** Retângulo simples (x/y = canto de cima à esquerda). */
export interface Retangulo { x: number; y: number; largura: number; altura: number }

/** A4 a 300 dpi (210 × 297 mm): o tamanho da imagem em pixels para cada orientação. */
export function tamanhoDaFolha(orientacao: Orientacao): { largura: number; altura: number } {
  return orientacao === 'retrato' ? { largura: 2480, altura: 3508 } : { largura: 3508, altura: 2480 };
}

/**
 * Encaixa o diagrama (tamanho `conteudo`) dentro da `area` sem distorcer: a maior escala que cabe, centralizado nas duas direções.
 * A escala tem um teto (`maxima`) para um diagrama pequeno (um equipamento só) não virar letras gigantes.
 */
export function encaixar(conteudo: { largura: number; altura: number }, area: Retangulo, maxima = 4): { escala: number; x: number; y: number } {
  const escala = Math.min(area.largura / Math.max(conteudo.largura, 1), area.altura / Math.max(conteudo.altura, 1), maxima);
  return {
    escala,
    x: area.x + (area.largura - conteudo.largura * escala) / 2,
    y: area.y + (area.altura - conteudo.altura * escala) / 2,
  };
}

/** Margem da folha e espaço do cabeçalho e do rodapé (em pixels da imagem). */
const MARGEM = 120;
const ALTURA_CABECALHO = 220;
const ALTURA_RODAPE = 220;

/** Onde o diagrama é desenhado na folha: tudo menos as margens, o cabeçalho e a legenda. */
export function areaDoDiagrama(orientacao: Orientacao): Retangulo {
  const folha = tamanhoDaFolha(orientacao);
  return { x: MARGEM, y: MARGEM + ALTURA_CABECALHO, largura: folha.largura - MARGEM * 2, altura: folha.altura - MARGEM * 2 - ALTURA_CABECALHO - ALTURA_RODAPE + MARGEM };
}

/**
 * Espaço vertical entre os níveis para a árvore ocupar a folha toda (decisão de layout, não de negócio).
 * Quando a largura é que limita o tamanho (árvore larga numa folha em pé), sobra altura: ela é dividida entre os vãos dos níveis.
 * Devolve o espaço atual quando não sobra nada (ou há um nível só). O teto evita equipamentos muito distantes.
 */
export function espacoEntreNiveis(conteudo: { largura: number; altura: number }, area: Retangulo, niveis: number, espacoAtual: number, maximo = 700): number {
  if (niveis < 2) return espacoAtual;
  const escala = Math.min(area.largura / Math.max(conteudo.largura, 1), area.altura / Math.max(conteudo.altura, 1), 4);
  const sobra = area.altura / escala - conteudo.altura;
  if (sobra <= 1) return espacoAtual;
  return Math.min(maximo, Math.round(espacoAtual + sobra / (niveis - 1)));
}

/** Tamanho real: cada pixel da tela vira 2 na imagem (porta de 24 px → 48 px, número legível com zoom). */
const ESCALA_REAL = 2;
/** Limites do navegador para uma imagem (Chrome, Edge e Firefox aceitam até ~32 mil px de lado; a área fica num teto seguro de memória). */
const LADO_MAXIMO = 32000;
const AREA_MAXIMA = 120_000_000;
/** Largura mínima da imagem em tamanho real (para o título e a legenda caberem). */
const LARGURA_MINIMA = 2480;

/**
 * Planeja a folha: o tamanho da imagem e a área do diagrama.
 * - A4 (retrato/paisagem): folha fixa; o diagrama se ajusta a ela.
 * - Tamanho real: a folha se ajusta ao diagrama, na escala 2 (ou menor, se passar dos limites do navegador).
 */
export function planejarFolha(formato: Formato, conteudo: { largura: number; altura: number }): { largura: number; altura: number; area: Retangulo } {
  if (formato !== 'real') return { ...tamanhoDaFolha(formato), area: areaDoDiagrama(formato) };
  const extraAltura = MARGEM + ALTURA_CABECALHO + MARGEM + 100;
  const escala = Math.min(
    ESCALA_REAL,
    (LADO_MAXIMO - MARGEM * 2) / Math.max(conteudo.largura, 1),
    (LADO_MAXIMO - extraAltura) / Math.max(conteudo.altura, 1),
    Math.sqrt(AREA_MAXIMA / Math.max((conteudo.largura + MARGEM * 2) * (conteudo.altura + extraAltura), 1)),
  );
  const larguraDiagrama = Math.ceil(conteudo.largura * escala);
  const alturaDiagrama = Math.ceil(conteudo.altura * escala);
  const largura = Math.max(LARGURA_MINIMA, larguraDiagrama + MARGEM * 2);
  return {
    largura,
    altura: alturaDiagrama + extraAltura,
    area: { x: MARGEM, y: MARGEM + ALTURA_CABECALHO, largura: largura - MARGEM * 2, altura: alturaDiagrama },
  };
}

/** O elemento entra na imagem? Os "Sem ligação" (pendência do cadastro) ficam fora. */
function entraNaImagem(el: Element): boolean {
  return !el.closest('.grupo-sem-ligacao');
}

/** Folga em volta do desenho, para nada encostar na borda da área. */
const FOLGA = 16;

/** Mede o desenho (caixas dos equipamentos e cabos) na lona, sem o zoom: o canto de cima à esquerda e o tamanho com a folga. */
export function medirConteudo(lona: HTMLElement, zoom: number): { x: number; y: number; largura: number; altura: number } | null {
  const base = lona.getBoundingClientRect();
  const escalaTela = zoom || 1;
  const limites = { x1: Infinity, y1: Infinity, x2: -Infinity, y2: -Infinity };
  const incluir = (x: number, y: number, largura: number, altura: number) => {
    if (!largura && !altura) return;
    limites.x1 = Math.min(limites.x1, x);
    limites.y1 = Math.min(limites.y1, y);
    limites.x2 = Math.max(limites.x2, x + largura);
    limites.y2 = Math.max(limites.y2, y + altura);
  };
  lona.querySelectorAll('.caixa-org').forEach((el) => {
    if (!entraNaImagem(el)) return;
    const r = el.getBoundingClientRect();
    incluir((r.left - base.left) / escalaTela, (r.top - base.top) / escalaTela, r.width / escalaTela, r.height / escalaTela);
  });
  lona.querySelectorAll<SVGPathElement>('path.cabo-rede').forEach((c) => {
    const b = c.getBBox();
    incluir(b.x, b.y, b.width, b.height);
  });
  if (!Number.isFinite(limites.x1)) return null;
  return { x: limites.x1 - FOLGA, y: limites.y1 - FOLGA, largura: limites.x2 - limites.x1 + FOLGA * 2, altura: limites.y2 - limites.y1 + FOLGA * 2 };
}

/** Dados do cabeçalho da folha. */
export interface CabecalhoFolha { titulo: string; subtitulo: string }

/** Itens da legenda (cor da linha e texto), desenhados no rodapé. */
export interface ItemLegenda { cor: string; texto: string; tracejado?: boolean; ponto?: boolean }

// Elementos da tela que viram caixas (fundo + borda) e os que têm texto, na ordem em que são desenhados (de trás para a frente)
const CAIXAS = '.caixa-org.pendencia, .chassi-rede, .furo-rede, .extras-chassi, .porta-chassi, .chamado-porta, .selo-status, .sem-modelo-face';
const TEXTOS = '.porta-chassi, .nome-face, .altura-face, .tipo-face, .selo-status, .sem-modelo-face, .titulo-org .tipo-org, .titulo-org strong, .titulo-org small';

/**
 * Gera a imagem da topologia que está na `lona` (o elemento com as faces e o <svg> dos cabos): JPEG na folha A4, PNG no tamanho real.
 * `zoom` é o zoom atual da tela, para voltar as medidas ao tamanho real. Quem chama deixa a tela no tema claro (fundo branco).
 */
export async function gerarImagemTopologia(lona: HTMLElement, zoom: number, formato: Formato, cabecalho: CabecalhoFolha,
  legenda: ItemLegenda[]): Promise<Blob> {
  // As fontes (Inter e Geist Mono) precisam estar carregadas para o texto sair igual ao da tela
  await document.fonts?.ready;
  const conteudo = medirConteudo(lona, zoom);
  if (!conteudo) throw new Error('Não há nada na tela para baixar.');
  const folha = planejarFolha(formato, conteudo);
  const canvas = document.createElement('canvas');
  canvas.width = folha.largura;
  canvas.height = folha.altura;
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('O navegador não conseguiu criar a imagem.');

  const raiz = getComputedStyle(document.documentElement);
  const cor = (variavel: string, padrao: string) => raiz.getPropertyValue(variavel).trim() || padrao;
  // Fundo sempre branco (a tela está no tema claro durante a geração)
  const fundo = cor('--cor-ffffff', '#ffffff');
  const texto = cor('--spi-texto', '#18222e');
  const apagado = cor('--spi-apagado', '#586372');
  const borda = cor('--spi-borda', '#e2e5e8');
  const fonte = getComputedStyle(document.body).fontFamily || 'Inter, sans-serif';

  // Fundo da folha
  ctx.fillStyle = fundo;
  ctx.fillRect(0, 0, folha.largura, folha.altura);

  // --- Cabeçalho: título, subtítulo (data, foco) e um filete ---
  const margem = MARGEM;
  ctx.textBaseline = 'alphabetic';
  ctx.textAlign = 'left';
  ctx.fillStyle = texto;
  ctx.font = `800 72px ${fonte}`;
  ctx.fillText(cabecalho.titulo, margem, margem + 60);
  ctx.fillStyle = apagado;
  ctx.font = `400 36px ${fonte}`;
  ctx.fillText(cabecalho.subtitulo, margem, margem + 120);
  ctx.fillStyle = borda;
  ctx.fillRect(margem, margem + 160, folha.largura - margem * 2, 3);

  // --- Rodapé: a legenda ---
  const yLegenda = folha.altura - margem + 10;
  ctx.fillStyle = borda;
  ctx.fillRect(margem, yLegenda - 70, folha.largura - margem * 2, 3);
  ctx.font = `400 34px ${fonte}`;
  let xLegenda = margem;
  for (const item of legenda) {
    ctx.save();
    if (item.ponto) {
      ctx.fillStyle = item.cor;
      ctx.beginPath();
      ctx.arc(xLegenda + 12, yLegenda - 12, 12, 0, Math.PI * 2);
      ctx.fill();
      xLegenda += 40;
    } else {
      ctx.strokeStyle = item.cor;
      ctx.lineWidth = 8;
      ctx.lineCap = 'round';
      if (item.tracejado) ctx.setLineDash([14, 12]);
      ctx.beginPath();
      ctx.moveTo(xLegenda, yLegenda - 12);
      ctx.lineTo(xLegenda + 70, yLegenda - 12);
      ctx.stroke();
      xLegenda += 90;
    }
    ctx.restore();
    ctx.fillStyle = apagado;
    ctx.fillText(item.texto, xLegenda, yLegenda);
    xLegenda += ctx.measureText(item.texto).width + 60;
  }

  // --- Diagrama: mede tudo em coordenadas da lona (sem o zoom) e encaixa na área livre ---
  const base = lona.getBoundingClientRect();
  const escalaTela = zoom || 1;
  const medir = (el: Element): Retangulo => {
    const r = el.getBoundingClientRect();
    return { x: (r.left - base.left) / escalaTela, y: (r.top - base.top) / escalaTela, largura: r.width / escalaTela, altura: r.height / escalaTela };
  };
  const cabos = [...lona.querySelectorAll<SVGPathElement>('path.cabo-rede')];
  const encaixe = encaixar(conteudo, folha.area);

  ctx.save();
  ctx.translate(encaixe.x, encaixe.y);
  ctx.scale(encaixe.escala, encaixe.escala);
  ctx.translate(-conteudo.x, -conteudo.y);

  // 1) Cabos (embaixo das faces, como na tela): o mesmo desenho do <path>, com a cor, espessura, tracejado e brilho calculados
  for (const c of cabos) {
    const estilo = getComputedStyle(c);
    ctx.save();
    ctx.globalAlpha = Number(estilo.opacity) || 1;
    ctx.strokeStyle = estilo.stroke;
    ctx.lineWidth = parseFloat(estilo.strokeWidth) || 2;
    ctx.lineCap = 'round';
    const tracos = estilo.strokeDasharray && estilo.strokeDasharray !== 'none' ? estilo.strokeDasharray.split(/[ ,]+/).map(parseFloat).filter((n) => !isNaN(n)) : [];
    ctx.setLineDash(tracos);
    if (c.getAttribute('data-situacao') === 'ativo') {
      // Brilho do cabo ativo (a sombra borrada da própria linha)
      ctx.shadowColor = estilo.stroke;
      ctx.shadowBlur = 6 * encaixe.escala;
    }
    ctx.stroke(new Path2D(c.getAttribute('d') ?? ''));
    ctx.restore();
  }

  // 1b) Etiquetas em forma de porta nas pontas dos cabos: o quadradinho (fundo, borda) e o número, com as cores calculadas da tela
  lona.querySelectorAll<SVGGElement>('g.etiqueta-porta').forEach((g) => {
    const rect = g.querySelector('rect');
    const texto = g.querySelector('text');
    if (!rect || !texto) return;
    const er = getComputedStyle(rect);
    const et = getComputedStyle(texto);
    const x = Number(rect.getAttribute('x'));
    const y = Number(rect.getAttribute('y'));
    const largura = Number(rect.getAttribute('width'));
    const altura = Number(rect.getAttribute('height'));
    ctx.save();
    ctx.globalAlpha = Number(getComputedStyle(g).opacity) || 1;
    const forma = new Path2D();
    forma.roundRect(x, y, largura, altura, 2);
    ctx.fillStyle = er.fill;
    ctx.fill(forma);
    ctx.strokeStyle = er.stroke;
    ctx.lineWidth = parseFloat(er.strokeWidth) || 1;
    ctx.setLineDash(er.strokeDasharray && er.strokeDasharray !== 'none' ? er.strokeDasharray.split(/[ ,]+/).map(parseFloat).filter((n) => !isNaN(n)) : []);
    ctx.stroke(forma);
    ctx.setLineDash([]);
    ctx.fillStyle = et.fill;
    ctx.font = `${et.fontWeight} ${parseFloat(et.fontSize) || 6}px ${et.fontFamily}`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(texto.textContent ?? '', x + largura / 2, y + altura / 2 + 0.3);
    ctx.restore();
  });

  // 2) Caixas: chassi, furos, portas, selos... com o fundo, a borda, o raio e a opacidade de cada um
  lona.querySelectorAll<HTMLElement>(CAIXAS).forEach((el) => entraNaImagem(el) && desenharCaixa(ctx, el, medir(el), encaixe.escala));

  // 3) Textos: nomes, números das portas, selos
  lona.querySelectorAll<HTMLElement>(TEXTOS).forEach((el) => entraNaImagem(el) && desenharTexto(ctx, el, medir(el)));
  ctx.restore();

  return new Promise((resolver, rejeitar) =>
    // PNG no tamanho real (sem perda: letras e linhas sem "chuviscos"); JPEG de alta qualidade na folha A4
    canvas.toBlob((blob) => (blob ? resolver(blob) : rejeitar(new Error('O navegador não conseguiu gerar a imagem (grande demais?).'))),
      formato === 'real' ? 'image/png' : 'image/jpeg', 0.95));
}

/** Uma cor CSS é transparente? ("transparent" ou rgba com alfa 0) */
function transparente(cor: string): boolean {
  return !cor || cor === 'transparent' || /rgba\([^)]*,\s*0\)$/.test(cor);
}

/** Opacidade do elemento somada à dos pais até a lona (o "apagado" da seleção fica na própria porta ou no cabo). */
function opacidade(el: HTMLElement): number {
  let valor = 1;
  for (let atual: HTMLElement | null = el; atual && !atual.classList.contains('organograma-lona'); atual = atual.parentElement) {
    valor *= Number(getComputedStyle(atual).opacity) || 1;
  }
  return valor;
}

/** Desenha o fundo, a borda (contínua ou tracejada), o brilho e o contorno (seleção/foco) de um elemento. */
function desenharCaixa(ctx: CanvasRenderingContext2D, el: HTMLElement, r: Retangulo, escala: number): void {
  if (!r.largura || !r.altura) return;
  const e = getComputedStyle(el);
  const raio = Math.min(parseFloat(e.borderTopLeftRadius) || 0, r.altura / 2, r.largura / 2);
  const larguraBorda = parseFloat(e.borderTopWidth) || 0;
  ctx.save();
  ctx.globalAlpha = opacidade(el);
  const forma = new Path2D();
  forma.roundRect(r.x, r.y, r.largura, r.altura, raio);
  if (!transparente(e.backgroundColor)) {
    // Brilho da porta ligada (box-shadow): uma sombra borrada da cor do brilho
    if (e.boxShadow && e.boxShadow !== 'none' && el.getAttribute('data-estado') === 'up') {
      const cor = /rgba?\([^)]*\)|#[0-9a-f]+/i.exec(e.boxShadow);
      if (cor) {
        ctx.shadowColor = cor[0];
        ctx.shadowBlur = 6 * escala;
      }
    }
    ctx.fillStyle = e.backgroundColor;
    ctx.fill(forma);
    ctx.shadowBlur = 0;
  }
  if (larguraBorda && e.borderTopStyle !== 'none' && !transparente(e.borderTopColor)) {
    ctx.strokeStyle = e.borderTopColor;
    ctx.lineWidth = larguraBorda;
    ctx.setLineDash(e.borderTopStyle === 'dashed' ? [3, 2] : []);
    // A borda fica por dentro da caixa, como no CSS
    const dentro = new Path2D();
    dentro.roundRect(r.x + larguraBorda / 2, r.y + larguraBorda / 2, r.largura - larguraBorda, r.altura - larguraBorda, Math.max(raio - larguraBorda / 2, 0));
    ctx.stroke(dentro);
  }
  // Divisória só do lado esquerdo (bloco de portas extras do chassi)
  const larguraEsquerda = parseFloat(e.borderLeftWidth) || 0;
  if (!larguraBorda && larguraEsquerda && e.borderLeftStyle !== 'none' && !transparente(e.borderLeftColor)) {
    ctx.fillStyle = e.borderLeftColor;
    ctx.fillRect(r.x, r.y, larguraEsquerda, r.altura);
  }
  // Contorno (porta selecionada, equipamento em foco)
  if (e.outlineStyle !== 'none' && (parseFloat(e.outlineWidth) || 0) > 0 && !transparente(e.outlineColor)) {
    const largura = parseFloat(e.outlineWidth);
    const afastamento = (parseFloat(e.outlineOffset) || 0) + largura / 2;
    ctx.setLineDash([]);
    ctx.strokeStyle = e.outlineColor;
    ctx.lineWidth = largura;
    const contorno = new Path2D();
    contorno.roundRect(r.x - afastamento, r.y - afastamento, r.largura + afastamento * 2, r.altura + afastamento * 2, raio + afastamento);
    ctx.stroke(contorno);
  }
  ctx.restore();
}

/**
 * Desenha o texto próprio do elemento (sem o dos filhos) com a fonte, a cor e o alinhamento da tela.
 * Porta e selo: centralizado. Os demais: à esquerda, quebrando a linha na largura do elemento (como na tela).
 */
function desenharTexto(ctx: CanvasRenderingContext2D, el: HTMLElement, r: Retangulo): void {
  const conteudo = [...el.childNodes].filter((n) => n.nodeType === Node.TEXT_NODE).map((n) => n.textContent ?? '').join(' ').replace(/\s+/g, ' ').trim();
  if (!conteudo || !r.largura) return;
  const e = getComputedStyle(el);
  const tamanho = parseFloat(e.fontSize) || 12;
  ctx.save();
  ctx.globalAlpha = opacidade(el);
  ctx.fillStyle = e.color;
  ctx.font = `${e.fontWeight} ${tamanho}px ${e.fontFamily}`;
  ctx.textBaseline = 'middle';
  const centralizado = el.classList.contains('porta-chassi') || el.classList.contains('selo-status');
  if (centralizado) {
    ctx.textAlign = 'center';
    ctx.fillText(conteudo, r.x + r.largura / 2, r.y + r.altura / 2 + tamanho * 0.05);
  } else {
    ctx.textAlign = 'left';
    const esquerda = r.x + (parseFloat(e.paddingLeft) || 0);
    const largura = r.largura - (parseFloat(e.paddingLeft) || 0) - (parseFloat(e.paddingRight) || 0);
    const linhas = quebrarLinhas(ctx, conteudo, largura);
    const alturaLinha = parseFloat(e.lineHeight) || tamanho * 1.3;
    const topo = r.y + (parseFloat(e.paddingTop) || 0);
    linhas.forEach((linha, i) => ctx.fillText(linha, esquerda, topo + alturaLinha * (i + 0.5)));
  }
  ctx.restore();
}

/** Quebra o texto em linhas que caibam na largura (palavra por palavra). */
function quebrarLinhas(ctx: CanvasRenderingContext2D, texto: string, largura: number): string[] {
  const linhas: string[] = [];
  let atual = '';
  for (const palavra of texto.split(' ')) {
    const tentativa = atual ? `${atual} ${palavra}` : palavra;
    if (atual && ctx.measureText(tentativa).width > largura + 1) {
      linhas.push(atual);
      atual = palavra;
    } else {
      atual = tentativa;
    }
  }
  if (atual) linhas.push(atual);
  return linhas;
}
