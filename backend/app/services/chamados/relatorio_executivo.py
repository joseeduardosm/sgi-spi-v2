# Criado por José Eduardo Santana Martins
# Este arquivo serve para gerar o relatório executivo de atendimento dos chamados (PDF com gráficos e indicadores).
"""Relatório executivo de chamados: indicadores, gráficos e tabelas em PDF com a identidade do sistema."""

from dataclasses import dataclass
from datetime import date

from reportlab.graphics.charts.barcharts import HorizontalBarChart, VerticalBarChart
from reportlab.graphics.charts.legends import Legend
from reportlab.graphics.shapes import Drawing, Rect, String
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Spacer, Table, TableStyle

from app.models.usuario import Usuario
from app.services.chamados.qualidade import Relatorio
from app.services.documentos.pdf import (
    APAGADO, BORDA, ESTILO_PEQUENO, ESTILO_ROTULO, ESTILO_TEXTO, VERMELHO, VERMELHO_SUAVE,
    DocumentoPdf, texto,
)

NOTAS_SATISFACAO = [("5", "Ótimo"), ("4", "Bom"), ("3", "Regular"), ("2", "Ruim"), ("1", "Péssimo")]


@dataclass
class Arquivo:
    conteudo: bytes
    nome: str
    tipo: str = "application/pdf"


def _nome(u: Usuario | None) -> str:
    return (u.nome_completo or u.login) if u else ""


def _pct(valor: float | None) -> str:
    return "—" if valor is None else f"{valor:,.1f}%".replace(",", "X").replace(".", ",").replace("X", ".")


def _dur(horas: float | None) -> str:
    if horas is None:
        return "—"
    return f"{max(1, round(horas * 60))} min" if horas < 1 else f"{horas:.1f} h".replace(".", ",")


def _br(iso: str) -> str:
    return iso.split("-")[2] + "/" + iso.split("-")[1] + "/" + iso.split("-")[0]


# Paleta para as séries dos gráficos
_COR_ABERTOS = colors.HexColor("#e63946")
_COR_RESOLVIDOS = colors.HexColor("#2a9d8f")
_COR_EQUIPE_RES = colors.HexColor("#2a9d8f")
_COR_EQUIPE_ASS = colors.HexColor("#457b9d")
_CINZA_CLARO = colors.HexColor("#f1f3f5")
_TEXTO_GRAFICO = colors.HexColor("#18222e")


def _indicadores_kpi(resumo: dict, semanas: list[dict]) -> Table:
    """Grade 2 × 3 com os 6 indicadores principais."""
    x = resumo
    kpis = [
        ("Abertos no período",    str(x.get("abertos_no_periodo", 0)),      f'{len(semanas)} semana(s)'),
        ("Resolvidos no período", str(x.get("resolvidos_no_periodo", 0)),   f'No prazo: {_pct(x.get("solucao_no_prazo_pct"))}'),
        ("Em aberto agora",       str(x.get("em_aberto_agora", 0)),         "Fila atual"),
        ("Até resolver",          _dur(x.get("horas_mediana_solucao")),     "Mediana, horas corridas"),
        ("Reabertos",             str(x.get("reabertos", 0)),               '"Não resolveu" após solução'),
        ("Atendidos no prazo",    _pct(x.get("atendimento_no_prazo_pct")), f'{x.get("atendimento_no_prazo", 0)} de {x.get("atendimento_com_prazo", 0)} c/ prazo'),
    ]
    # Duas linhas, três colunas: cada célula é (rótulo, valor, contexto)
    linhas_pdf = []
    for i in range(0, len(kpis), 3):
        linha = []
        for rotulo, valor, ctx in kpis[i:i + 3]:
            # Uma mini-tabela dentro da célula: rótulo (cinza), valor (grande, vermelho), contexto (pequeno)
            celula = Table(
                [[texto(rotulo, ESTILO_ROTULO)], [texto(valor, _estilo_kpi())], [texto(ctx, ESTILO_PEQUENO)]],
                colWidths=["100%"],
            )
            celula.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
            linha.append(celula)
        linhas_pdf.append(linha)
    grade = Table(linhas_pdf, colWidths=["33.3%", "33.3%", "33.4%"])
    grade.setStyle(TableStyle([
        ("BOX",      (0, 0), (-1, -1), 0.5, BORDA),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, BORDA),
        ("BACKGROUND", (0, 0), (-1, -1), _CINZA_CLARO),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
    ]))
    return grade


def _estilo_kpi():
    from reportlab.lib.styles import ParagraphStyle
    return ParagraphStyle("kpi", parent=ESTILO_TEXTO, fontName="Helvetica-Bold", fontSize=22, leading=26, textColor=VERMELHO)


def _grafico_semanas(semanas: list[dict], largura_mm: float) -> Drawing:
    """Gráfico de barras: abertos e resolvidos por semana."""
    n = len(semanas)
    if not n:
        d = Drawing(largura_mm * mm, 30 * mm)
        d.add(String(10, 10, "Sem dados no período.", fontSize=9, fillColor=_TEXTO_GRAFICO))
        return d
    altura = 70 * mm
    d = Drawing(largura_mm * mm, altura + 10 * mm)
    bc = VerticalBarChart()
    bc.x, bc.y = 10 * mm, 15 * mm
    bc.width, bc.height = largura_mm * mm - 20 * mm, altura - 10 * mm
    bc.data = [
        [s.get("abertos", 0) for s in semanas],
        [s.get("resolvidos", 0) for s in semanas],
    ]
    bc.bars[0].fillColor = _COR_ABERTOS
    bc.bars[1].fillColor = _COR_RESOLVIDOS
    bc.groupSpacing = 6
    bc.barSpacing = 2
    bc.valueAxis.valueMin = 0
    bc.valueAxis.labelTextFormat = "%d"
    bc.valueAxis.labels.fontSize = 7
    bc.valueAxis.labels.fillColor = _TEXTO_GRAFICO
    bc.categoryAxis.labels.fontSize = 7
    bc.categoryAxis.labels.fillColor = _TEXTO_GRAFICO
    bc.categoryAxis.labels.angle = 30 if n > 6 else 0
    bc.categoryAxis.labels.boxAnchor = "ne" if n > 6 else "n"
    # Rótulos: "12/01" resumido (inicio pode ser date ou str ISO)
    rotulos = []
    for s in semanas:
        inicio = s["inicio"].isoformat() if hasattr(s["inicio"], "isoformat") else str(s["inicio"])
        partes = inicio.split("-")
        rotulos.append(f"{partes[2]}/{partes[1]}")
    bc.categoryAxis.categoryNames = rotulos
    d.add(bc)
    # Legenda
    leg = Legend()
    leg.x, leg.y = bc.x + bc.width - 80, bc.y + bc.height + 2 * mm
    leg.colorNamePairs = [(_COR_ABERTOS, "Abertos"), (_COR_RESOLVIDOS, "Resolvidos")]
    leg.fontSize = 8
    leg.deltax = 10
    leg.deltay = 0
    leg.boxAnchor = "nw"
    d.add(leg)
    return d


def _grafico_equipe(equipe: list[dict], largura_mm: float) -> Drawing:
    """Gráfico horizontal: resolvidos e assumidos por pessoa (janela: total do período)."""
    # Usa resolvidos_semana como proxy do período completo (todos os resolvidos)
    pessoas = sorted(equipe, key=lambda p: -(p.get("resolvidos_7d", 0) + p.get("resolvidos_30d", 0)))[:15]
    if not pessoas:
        d = Drawing(largura_mm * mm, 30 * mm)
        d.add(String(10, 10, "Sem dados de equipe.", fontSize=9, fillColor=_TEXTO_GRAFICO))
        return d
    por_pessoa = max(10, 7) * mm
    altura = len(pessoas) * por_pessoa + 20 * mm
    d = Drawing(largura_mm * mm, altura)
    bc = HorizontalBarChart()
    bc.x, bc.y = 30 * mm, 8 * mm
    bc.width, bc.height = largura_mm * mm - 40 * mm, altura - 16 * mm
    bc.data = [
        [p.get("resolvidos_30d", 0) for p in pessoas],
        [p.get("assumidos_30d", 0) for p in pessoas],
    ]
    bc.bars[0].fillColor = _COR_EQUIPE_RES
    bc.bars[1].fillColor = _COR_EQUIPE_ASS
    bc.groupSpacing = 4
    bc.barSpacing = 1
    bc.valueAxis.valueMin = 0
    bc.valueAxis.labelTextFormat = "%d"
    bc.valueAxis.labels.fontSize = 7
    bc.valueAxis.labels.fillColor = _TEXTO_GRAFICO
    bc.categoryAxis.labels.fontSize = 7
    bc.categoryAxis.labels.fillColor = _TEXTO_GRAFICO
    bc.categoryAxis.categoryNames = [p["nome"].split()[0] for p in pessoas]
    d.add(bc)
    leg = Legend()
    leg.x = bc.x + bc.width - 80
    leg.y = bc.y + bc.height + 4
    leg.colorNamePairs = [(_COR_EQUIPE_RES, "Resolvidos (30d)"), (_COR_EQUIPE_ASS, "Assumidos (30d)")]
    leg.fontSize = 8
    leg.deltax = 10
    leg.deltay = 0
    leg.boxAnchor = "nw"
    d.add(leg)
    return d


def _tabela_categorias(por_categoria: list[dict], largura: float) -> Table:
    cab = ["Serviço", "Abertos", "Resolvidos", "Resolvidos no prazo"]
    linhas = [[x["nome"], str(x["abertos"]), str(x.get("resolvidos", 0)), _pct(x.get("no_prazo_pct"))] for x in por_categoria]
    if not linhas:
        linhas = [["Nenhum chamado no período.", "", "", ""]]
    dados = [[texto(c, ESTILO_ROTULO) for c in cab]] + [[texto(str(v), ESTILO_PEQUENO) for v in l] for l in linhas]
    t = Table(dados, colWidths=[largura * 0.52, largura * 0.16, largura * 0.16, largura * 0.16])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), VERMELHO_SUAVE),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, VERMELHO),
        ("LINEBELOW", (0, 1), (-1, -1), 0.3, BORDA),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
    ]))
    return t


def _tabela_setores(por_setor: list[dict], largura: float) -> Table:
    cab = ["Setor", "Abertos", "Resolvidos", "Resolvidos no prazo"]
    linhas = [[x["nome"], str(x["abertos"]), str(x.get("resolvidos", 0)), _pct(x.get("no_prazo_pct"))] for x in por_setor]
    if not linhas:
        return None  # type: ignore
    dados = [[texto(c, ESTILO_ROTULO) for c in cab]] + [[texto(str(v), ESTILO_PEQUENO) for v in l] for l in linhas]
    t = Table(dados, colWidths=[largura * 0.52, largura * 0.16, largura * 0.16, largura * 0.16])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), VERMELHO_SUAVE),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, VERMELHO),
        ("LINEBELOW", (0, 1), (-1, -1), 0.3, BORDA),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
    ]))
    return t


def _satisfacao(resumo: dict, notas: list[int], largura: float) -> Table:
    """Bloco de satisfação: taxa de resposta, nota média e distribuição."""
    pedidas = resumo.get("satisfacao_pedidas", 0) or 0
    respostas = resumo.get("satisfacao_respostas", 0) or 0
    media = resumo.get("satisfacao_media")
    taxa = f"{round(respostas * 100 / pedidas)}%" if pedidas else "—"
    media_txt = f"{media:.1f}".replace(".", ",") if media is not None else "—"
    estrelas = "★" * round(media) + "☆" * (5 - round(media)) if media is not None else "☆☆☆☆☆"
    linhas_dist = []
    total_notas = sum(notas) or 1
    for i, (cod, rot) in enumerate(NOTAS_SATISFACAO):
        qtd = notas[i] if i < len(notas) else 0
        pct = round(qtd * 100 / total_notas)
        linhas_dist.append([texto(rot, ESTILO_PEQUENO), texto(str(qtd), ESTILO_PEQUENO), texto(f"{pct}%", ESTILO_PEQUENO)])
    sumario = Table([
        [texto("Responderam", ESTILO_ROTULO), texto("Nota média", ESTILO_ROTULO)],
        [texto(f"{respostas}/{pedidas} ({taxa})", ESTILO_TEXTO), texto(f"{media_txt} {estrelas}", ESTILO_TEXTO)],
    ], colWidths=[largura * 0.5, largura * 0.5])
    sumario.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    dist = Table(
        [[texto(c, ESTILO_ROTULO) for c in ["Nota", "Qtd", ""]]] + linhas_dist,
        colWidths=[largura * 0.5, largura * 0.2, largura * 0.3],
    )
    dist.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (-1, 0), 0.5, BORDA),
        ("LINEBELOW", (0, 1), (-1, -1), 0.3, BORDA),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ("ALIGN", (1, 1), (1, -1), "RIGHT"),
    ]))
    envoltorio = Table([[sumario], [Spacer(1, 4)], [dist]], colWidths=[largura])
    envoltorio.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    return envoltorio


def gerar(r: Relatorio, autor: Usuario) -> Arquivo:
    periodo = f"{_br(r.inicio.isoformat())} a {_br(r.fim.isoformat())}"
    titulo = f"Relatório Executivo de Atendimento — {r.area}"
    subtitulo = f"Período: {periodo}"
    doc = DocumentoPdf(titulo, subtitulo, paisagem=True, autor=_nome(autor))
    util = doc._largura_util()

    # 1. Indicadores
    doc.secao("Indicadores do período")
    doc.bloco(_indicadores_kpi(r.resumo, r.semanas))
    doc.bloco(Spacer(1, 6 * mm))

    # 2. Gráficos lado a lado
    if r.semanas or r.equipe:
        meia = (util - 8 * mm) / 2
        g_sem = _grafico_semanas(r.semanas, meia / mm)
        g_eq = _grafico_equipe(r.equipe, meia / mm)
        # Título de cada bloco acima do gráfico (rótulo + gráfico juntos com KeepTogether)
        from app.services.documentos.pdf import ESTILO_SECAO
        from reportlab.platypus import Paragraph
        from xml.sax.saxutils import escape
        t_sem = Paragraph(escape("Abertos e resolvidos por semana"), ESTILO_SECAO)
        t_eq = Paragraph(escape("Desempenho da equipe — últimos 30 dias"), ESTILO_SECAO)
        par = Table([[t_sem, t_eq], [g_sem, g_eq]], colWidths=[meia, meia])
        par.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (0, -1), 4 * mm),
        ]))
        doc.bloco(par)
        doc.bloco(Spacer(1, 6 * mm))

    # 3. Satisfação + por serviço
    meia = (util - 8 * mm) / 2
    satisfacao_bloco = _satisfacao(r.resumo, r.notas, meia)
    categorias_bloco = _tabela_categorias(r.por_categoria, meia)
    from app.services.documentos.pdf import ESTILO_SECAO
    from reportlab.platypus import Paragraph
    from xml.sax.saxutils import escape
    t_sat = Paragraph(escape("Satisfação dos solicitantes"), ESTILO_SECAO)
    t_cat = Paragraph(escape("Por serviço"), ESTILO_SECAO)
    par_sat = Table([[t_sat, t_cat], [satisfacao_bloco, categorias_bloco]], colWidths=[meia, meia])
    par_sat.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (0, -1), 4 * mm),
    ]))
    doc.bloco(par_sat)

    # 4. Por setor (se houver)
    if r.por_setor:
        doc.bloco(Spacer(1, 6 * mm))
        doc.secao("Por setor responsável")
        t = _tabela_setores(r.por_setor, util)
        if t:
            doc.bloco(t)

    nome_arquivo = f"relatorio-executivo-chamados-{r.inicio.isoformat()}-a-{r.fim.isoformat()}.pdf"
    return Arquivo(doc.gerar(), nome_arquivo)
