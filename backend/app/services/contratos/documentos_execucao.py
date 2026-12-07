# Criado por José Eduardo Santana Martins
# Este arquivo serve para gerar os PDFs da execução (memória de cálculo, avaliação e consolidado).
"""PDFs da execução: memória de cálculo da medição, relatório de avaliação e documento consolidado.

Também reúne formatadores usados em outros PDFs do módulo (moeda, quantidade, data/hora e nomes
dos papéis da equipe).
"""

import uuid
from decimal import Decimal
from io import BytesIO

from app.models.anexo import Anexo
from app.services.tarefas.descricao import texto_da_descricao
from app.models.contratos import Competencia, Contrato, NotaEmpenho
from app.core.banco import agora_utc
from app.services import servico_anexos
from app.services.contratos.calculos import arredondar
from app.services.documentos.pdf import (
    FUSO_SAO_PAULO,
    DocumentoPdf,
    EntradaIndice,
    abrir_pdf,
    contar_paginas,
    contracapa,
    indice_consolidado,
    montar_consolidado,
)

# Nomes dos papéis da equipe como aparecem nos documentos
PAPEIS = {
    "gestor": "Gestor",
    "gestor_suplente": "Suplente do gestor",
    "fiscal_administrativo": "Fiscal administrativo",
    "fiscal_administrativo_suplente": "Suplente administrativo",
    "fiscal_tecnico": "Fiscal técnico",
    "fiscal_tecnico_suplente": "Suplente técnico",
    # SuperRoot que registra ciência sem integrar a equipe (efeito de teste)
    "administrador": "Administrador (teste)",
}


def moeda(valor: Decimal | None) -> str:
    """Valor em reais no formato brasileiro (R$ 1.234,56); vazio vira "R$ -"."""
    if valor is None:
        return "R$ -"
    texto = f"{arredondar(Decimal(valor)):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {texto}"


def moeda_unitaria(valor: Decimal | None) -> str:
    """Preço unitário em reais com 2 a 9 casas, sem zeros à direita (R$ 0,075; R$ 0,000075; R$ 171,22); vazio vira "R$ -"."""
    if valor is None:
        return "R$ -"
    texto = f"{Decimal(valor).quantize(Decimal('0.000000001')):,.9f}"
    inteiro, casas = texto.split(".")
    casas = casas.rstrip("0").ljust(2, "0")
    return f"R$ {inteiro.replace(',', '.')},{casas}"


def quantidade(valor: Decimal) -> str:
    """Até 4 casas, sem zeros à direita, no formato brasileiro (ex.: 1.234,5)."""
    texto = f"{Decimal(valor):,.4f}".rstrip("0").rstrip(".")
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def data_hora(valor) -> str:
    """Data e hora no horário de Brasília (dd/mm/aaaa hh:mm), ou "—" se vazio."""
    return valor.astimezone(FUSO_SAO_PAULO).strftime("%d/%m/%Y %H:%M") if valor else "—"


def _cabecalho_contrato(documento: DocumentoPdf, contrato: Contrato, competencia: Competencia) -> None:
    """Seção "Identificação" comum aos documentos da competência."""
    documento.secao("Identificação").campos(
        [
            ("Contrato", contrato.numero),
            ("Competência", f"{competencia.competencia:%m/%Y}"),
            ("Contratada", contrato.empresa.razao_social),
            ("Período", f"{competencia.periodo_inicio:%d/%m/%Y} a {competencia.periodo_fim:%d/%m/%Y}"),
            ("Objeto", contrato.objeto),
            ("Processo SEI (execução)", contrato.sei_execucao_numero),
        ]
    )


def observacoes_diferenca_manual(competencia: Competencia) -> list[str]:
    """Observações das diferenças informadas manualmente que esta competência cita: a complementar gerada por uma e os créditos manuais aplicados."""
    textos = []
    if competencia.diferenca_manual is not None:
        textos.append(competencia.diferenca_manual.texto_observacao)
    for abatimento in competencia.abatimentos_reajuste:
        if abatimento.valor > 0 and abatimento.diferenca_manual is not None:
            textos.append(f"{abatimento.rotulo_origem}: {abatimento.diferenca_manual.texto_observacao}")
    return list(dict.fromkeys(textos))


def _secao_observacoes_manuais(documento: DocumentoPdf, competencia: Competencia) -> None:
    """Seção "Observações" com o texto das diferenças manuais (quando houver)."""
    textos = observacoes_diferenca_manual(competencia)
    if not textos:
        return
    secao = documento.secao("Observações")
    for texto in textos:
        secao.paragrafo(texto)


def memoria_medicao(contrato: Contrato, competencia: Competencia, notas: list[NotaEmpenho], versao: int, autor: str) -> bytes:
    """PDF da memória de cálculo: itens medidos, NEs escolhidas e ciências."""
    documento = DocumentoPdf(
        "Memória de cálculo da medição", f"Contrato {contrato.numero} · Competência {competencia.competencia:%m/%Y} · versão {versao}",
        paisagem=True, autor=autor,
    )
    # Importação local: servico_competencias e servico_diario também importam este módulo
    from app.services.contratos.servico_competencias import saldos_da_medicao
    from app.services.contratos.servico_diario import ocorrencias_da_competencia

    _cabecalho_contrato(documento, contrato, competencia)
    saldos = saldos_da_medicao(contrato, competencia)
    # Com despesas variáveis, esta memória traz só os demais itens; os de despesas variáveis vão em outro PDF (depois da nota fiscal)
    variaveis = any(i.despesa_variavel for i in competencia.itens)
    total = _tabela_itens_medicao(documento, competencia, saldos, variavel=False if variaveis else None,
                                  titulo="Medição do serviço", rotulo_total="Subtotal - Medição" if variaveis else "Total medido")
    if variaveis:
        _quadro_subtotais(documento, competencia)
        from app.services.contratos.servico_competencias import total_medido

        total = total_medido(competencia)
    _secao_desconto_reajuste(documento, competencia, arredondar(total))
    _secao_observacoes_manuais(documento, competencia)
    # Glosas do diário de bordo das ocorrências que afetam esta competência (a apontada no registro; a data pode ser de outro mês)
    glosas = [
        [f"{o.data_ocorrencia:%d/%m/%Y}", o.registrada_por_nome, (texto_da_descricao(o.descricao) if len(texto_da_descricao(o.descricao)) <= 300 else texto_da_descricao(o.descricao)[:297] + "…"),
         g.descricao_item, quantidade(g.quantidade)]
        for o in ocorrencias_da_competencia(contrato, competencia)
        for g in o.glosas
    ]
    if glosas:
        documento.secao("Glosas do período (diário de bordo)").tabela(
            ["Data", "Registrada por", "Ocorrência", "Item", "Quantidade"], glosas, larguras=[1, 2, 5, 3, 1.2], alinhar_direita=[4],
        )
    documento.secao("Notas de Empenho (ordem de consumo)").tabela(
        ["Ordem", "Nota de Empenho", "Saldo"], [[str(o), n.numero, moeda(n.saldo)] for o, n in enumerate(notas, start=1)],
        larguras=[1, 4, 2], alinhar_direita=[2],
    )
    documento.secao("Ciências registradas").tabela(
        ["Nome", "Papel", "Ciência em"],
        [[c.nome, PAPEIS.get(c.papel, c.papel), data_hora(c.registrada_em)] for c in competencia.ciencias],
        larguras=[4, 3, 2],
    )
    return documento.gerar()


def documento_executivo(contrato: Contrato, competencia: Competencia, versao: int, prazo_dias: int, limite, autor: str) -> bytes:
    """Documento executivo da medição: o valor que a contratada deve faturar, já com os descontos da avaliação e as glosas, e o prazo para contestar."""
    # Importação local: servico_competencias também importa este módulo
    from app.services.contratos.servico_competencias import (
        desconto_reajuste, nota_final, percentual_liberado, saldos_da_medicao, subtotal_item, total_medido, valor_autorizado,
    )

    documento = DocumentoPdf(
        "Documento executivo da medição", f"Contrato {contrato.numero} · Competência {competencia.numero_competencia} · versão {versao}", autor=autor,
    )
    _cabecalho_contrato(documento, contrato, competencia)
    medido, percentual, reajuste, a_faturar = total_medido(competencia), percentual_liberado(competencia), desconto_reajuste(competencia), valor_autorizado(competencia)
    linhas = [("Total medido", moeda(medido))]
    if competencia.avaliacao is not None:
        nota = nota_final(competencia.avaliacao)
        linhas += [("Nota da avaliação de qualidade", str(nota) if nota is not None else "—"), ("Pagamento liberado pela avaliação", f"{quantidade(percentual)}%")]
    if reajuste:
        # Um por crédito aplicado pelo gestor, com a origem ("Crédito de Reajuste (ref. MM/AAAA)")
        linhas += [(a.rotulo_origem, "-" + moeda(a.valor)) for a in competencia.abatimentos_reajuste if a.valor > 0]
    documento.secao("Valor a faturar").campos(linhas, colunas=1)
    documento.espaco(2).paragrafo(f"<b>Valor líquido a faturar: {moeda(a_faturar)}</b>")
    _secao_observacoes_manuais(documento, competencia)
    saldos = saldos_da_medicao(contrato, competencia)
    documento.secao("Itens medidos (com as glosas do período)").tabela(
        ["Item", "Medido", "Glosa no período", "Subtotal"],
        [[i.descricao_completa, quantidade(i.quantidade_medida), quantidade(saldos[i.id].glosas), moeda(subtotal_item(i))] for i in competencia.itens],
        larguras=[6, 1.5, 1.8, 2], alinhar_direita=[1, 2, 3], rodape=["Total medido", "", "", moeda(medido)],
    )
    documento.secao("Emissão da nota fiscal").paragrafo(
        f"A contratada deve emitir a nota fiscal exatamente no valor líquido indicado acima ({moeda(a_faturar)}). "
        "Nota emitida antes da comunicação ou em valor diferente é devolvida para cancelamento e reemissão."
    )
    documento.secao("Prazo para contestação").paragrafo(
        f"A contratada tem {prazo_dias} dia(s) útil(eis), a contar do e-mail que encaminha este documento, para se manifestar sobre as glosas e os descontos, "
        f"até {data_hora(limite)}. Sem manifestação, deve emitir a nota no valor indicado. A juntada da nota fiscal encerra o prazo. "
        "Havendo contestação aceita, a fiscalização reemite este documento antes da nota."
    )
    return documento.gerar()


def moeda_acerto(acerto: Decimal | None) -> str:
    """Acerto com sinal explícito (+R$ 0,01 / -R$ 0,02); sem acerto, um traço."""
    if not acerto:
        return "—"
    return ("+" if acerto > 0 else "-") + moeda(abs(acerto))


def _tabela_itens_medicao(documento: DocumentoPdf, competencia: Competencia, saldos: dict, variavel: bool | None, titulo: str, rotulo_total: str) -> Decimal:
    """Tabela dos itens medidos (`variavel`: só despesas variáveis, só os demais ou todos); devolve o subtotal das linhas."""
    total = Decimal(0)
    linhas = []
    for item in competencia.itens:
        if variavel is not None and item.despesa_variavel != variavel:
            continue
        subtotal = arredondar(item.quantidade_medida * item.valor_unitario) + (item.acerto or Decimal(0))
        total += subtotal
        saldo = saldos[item.id]
        linhas.append(
            [str(item.ordem), item.descricao_completa, "Contínuo" if item.tipo == "continuo" else "Sob demanda", moeda_unitaria(item.valor_unitario),
             quantidade(saldo.saldo), quantidade(saldo.glosas), quantidade(saldo.saldo_liquido), quantidade(item.quantidade_medida), moeda_acerto(item.acerto), moeda(subtotal)]
        )
    documento.secao(titulo).tabela(
        ["Item", "Descrição", "Tipo", "Valor unitário", "Saldo", "Glosas", "Saldo líquido", "Medição", "Acerto", "Subtotal"], linhas,
        larguras=[0.5, 4.0, 1.2, 1.4, 1.1, 1.1, 1.2, 1.1, 1.0, 1.5], alinhar_direita=[3, 4, 5, 6, 7, 8, 9],
        rodape=["", rotulo_total, "", "", "", "", "", "", "", moeda(arredondar(total))],
    )
    return arredondar(total)


def _quadro_subtotais(documento: DocumentoPdf, competencia: Competencia) -> None:
    """Subtotal - Medição, Subtotal - Despesas Variáveis e o Total da medição."""
    from app.services.contratos.servico_competencias import subtotal_despesas_variaveis, subtotal_medicao

    medicao, despesas = subtotal_medicao(competencia), subtotal_despesas_variaveis(competencia)
    documento.secao("Total da medição").campos([
        ("Subtotal - Medição", moeda(medicao)), ("Subtotal - Despesas Variáveis", moeda(despesas)), ("Total", moeda(medicao + despesas)),
    ])


def memoria_despesas_variaveis(contrato: Contrato, competencia: Competencia, versao: int, autor: str) -> bytes:
    """PDF da medição dos itens de despesas variáveis (no consolidado, vem depois da nota fiscal), com os subtotais e o total."""
    documento = DocumentoPdf(
        "Medição das despesas variáveis", f"Contrato {contrato.numero} · Competência {competencia.competencia:%m/%Y} · versão {versao}",
        paisagem=True, autor=autor,
    )
    from app.services.contratos.servico_competencias import saldos_da_medicao

    _cabecalho_contrato(documento, contrato, competencia)
    _tabela_itens_medicao(documento, competencia, saldos_da_medicao(contrato, competencia), variavel=True,
                          titulo="Medição dos itens de despesas variáveis", rotulo_total="Subtotal - Despesas Variáveis")
    _quadro_subtotais(documento, competencia)
    return documento.gerar()


def _cnpj(valor: str | None) -> str:
    d = "".join(c for c in (valor or "") if c.isdigit())
    return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}" if len(d) == 14 else (d or "não informado")


def _data_iso(valor: str | None, formato: str = "%d/%m/%Y") -> str:
    from datetime import date

    return date.fromisoformat(valor).strftime(formato) if valor else "não informada"


def _secao_nota(documento: DocumentoPdf, titulo: str, dados: dict, conferencias: list, retencoes: dict[str, Decimal], bruto: Decimal) -> None:
    """Nota renderizada a partir do XML, conferências e retenções confirmadas."""
    emitente, tomador = dados.get("emitente") or {}, dados.get("tomador") or {}
    documento.secao(titulo).campos(
        [
            ("Modelo", dados.get("modelo_rotulo") or "—"),
            ("Número / série", f"{dados.get('numero') or '—'}" + (f" / {dados['serie']}" if dados.get("serie") else "")),
            ("Emissão", _data_iso(dados.get("emissao"))),
            ("Competência", _data_iso(dados.get("competencia"), "%m/%Y")),
            ("Emitente", f"{emitente.get('razao_social') or '—'} · CNPJ {_cnpj(emitente.get('cnpj'))}"
             + (f" · IM {emitente['inscricao_municipal']}" if emitente.get("inscricao_municipal") else "")),
            ("Tomador", f"{tomador.get('razao_social') or '—'} · CNPJ {_cnpj(tomador.get('cnpj'))}"),
            ("Código do serviço", dados.get("codigo_servico") or "não informado na nota"),
            ("Situação", dados.get("situacao") or "—"),
            ("Chave", dados.get("chave") or "—"),
            ("Valor da nota (bruto)", moeda(bruto)),
        ]
    )
    itens = dados.get("itens") or []
    if itens:
        documento.tabela(
            ["Discriminação (itens)", "Qtd.", "Valor unitário", "Valor"],
            [[i.get("descricao") or "", quantidade(Decimal(i["quantidade"])) if i.get("quantidade") else "",
              f"R$ {quantidade(Decimal(i['valor_unitario']))}" if i.get("valor_unitario") else "",
              moeda(Decimal(i["valor_total"])) if i.get("valor_total") else ""]
             for i in itens],
            larguras=[6, 1, 1.6, 1.6], alinhar_direita=[1, 2, 3],
        )
    elif dados.get("discriminacao"):
        documento.paragrafo(f"Discriminação dos serviços: {dados['discriminacao']}")
    if conferencias:
        simbolo = {"ok": "Conforme", "alerta": "CONFERIR", "info": "Informativo"}
        documento.tabela(["Conferência", "Resultado", "Detalhe"], [[c.descricao, simbolo.get(c.situacao, c.situacao), c.detalhe] for c in conferencias],
                         larguras=[3, 1.4, 6])
    xml = dados.get("retencoes") or {}
    rotulos = {"ir": "IR", "inss": "INSS", "iss": "ISS", "pis": "PIS", "cofins": "COFINS", "csll": "CSLL"}
    total = sum(retencoes.values(), Decimal(0))
    documento.tabela(
        ["Tributo", "Valor no XML", "Retenção conferida"],
        [[rotulos[t], moeda(Decimal(xml.get(t) or "0")), moeda(retencoes[t])] for t in rotulos],
        larguras=[3, 2, 2], alinhar_direita=[1, 2],
        rodape=["Líquido a pagar (bruto − retenções)", f"Retenções: {moeda(total)}", moeda(bruto - total)],
    )


TRIBUTOS_QUADRO = ("ir", "inss", "iss", "pis", "cofins", "csll")


def _quadro_total_notas(documento: DocumentoPdf, competencia: Competencia, paginas: dict | None = None) -> None:
    """Quadro "Total das notas": uma linha por nota (bruto, retenções por tributo e líquido) e a soma. Só com mais de uma nota.

    `paginas` (id da nota → "4 a 5") acrescenta a coluna "Páginas no consolidado", usada no resumo executivo.
    """
    notas = list(competencia.notas_fiscais)
    if len(notas) < 2:
        return
    zero = Decimal(0)
    linhas, somas = [], {t: zero for t in TRIBUTOS_QUADRO}
    total_bruto = total_retido = zero
    for nota in notas:
        valores = {t: getattr(nota, f"retencao_{t}") or zero for t in TRIBUTOS_QUADRO}
        bruto, retido = nota.valor_bruto or zero, sum(valores.values(), zero)
        linhas.append([nota.rotulo, moeda(bruto), *[moeda(valores[t]) for t in TRIBUTOS_QUADRO], moeda(retido), moeda(bruto - retido),
                       *([(paginas or {}).get(nota.id, "—")] if paginas is not None else [])])
        total_bruto, total_retido = total_bruto + bruto, total_retido + retido
        for t in TRIBUTOS_QUADRO:
            somas[t] += valores[t]
    cabecalho = ["Nota", "Bruto", *[t.upper() for t in TRIBUTOS_QUADRO], "Retenções", "Líquido"] + (["Páginas"] if paginas is not None else [])
    rodape = ["Total", moeda(total_bruto), *[moeda(somas[t]) for t in TRIBUTOS_QUADRO], moeda(total_retido), moeda(total_bruto - total_retido)] + (
        [""] if paginas is not None else [])
    colunas = len(cabecalho)
    documento.secao("Total das notas").tabela(
        cabecalho, linhas, larguras=[1.5, 1.6, *[1.2] * 6, 1.6, 1.6, *([1.2] if paginas is not None else [])],
        alinhar_direita=list(range(1, colunas - (1 if paginas is not None else 0))), rodape=rodape,
    )


def _secao_desconto_reajuste(documento: DocumentoPdf, competencia: Competencia, total: Decimal) -> None:
    """Créditos de reajuste/repactuação que o gestor aplicou nesta competência (se houver)."""
    abatimentos = [a for a in competencia.abatimentos_reajuste if a.valor > 0]
    if not abatimentos:
        return
    desconto = sum((a.valor for a in abatimentos), Decimal(0))
    documento.secao("Créditos de reajuste/repactuação aplicados").tabela(
        ["Crédito", "Valor abatido"],
        [[a.rotulo_origem, moeda(a.valor)] for a in abatimentos],
        larguras=[6, 2], alinhar_direita=[1],
        rodape=[f"Total medido {moeda(total)} − créditos", moeda(max(Decimal(0), total - desconto))],
    )


def relatorio_retencao(contrato: Contrato, competencia: Competencia, conferencias_por_nota: list[list], autor: str) -> bytes:
    """PDF da etapa de retenção: a(s) nota(s) renderizada(s) do XML, conferências, retenções e quem conferiu."""
    documento = DocumentoPdf(
        "Retenção de tributos", f"Contrato {contrato.numero} · Competência {competencia.numero_competencia}", autor=autor,
    )
    _cabecalho_contrato(documento, contrato, competencia)
    tributos = ("ir", "inss", "iss", "pis", "cofins", "csll")
    varias = len(competencia.notas_fiscais) > 1
    for nota, conferencias in zip(competencia.notas_fiscais, conferencias_por_nota):
        _secao_nota(documento, f"Nota fiscal{f' {nota.ordem}' if varias else ''} (dados do XML)", nota.dados_xml or {}, conferencias,
                    {t: getattr(nota, f"retencao_{t}") or Decimal(0) for t in tributos}, nota.valor_bruto or Decimal(0))
    _quadro_total_notas(documento, competencia)
    documento.secao("Conferência").campos(
        [
            ("Conferido por", competencia.retencao_por_nome or "—"),
            ("Em", data_hora(competencia.retencao_concluida_em)),
            ("Discriminação compatível com o objeto", "Sim (confirmado)" if competencia.retencao_discriminacao_conferida else "Não confirmado"),
            *[(a.rotulo_origem, "-" + moeda(a.valor)) for a in competencia.abatimentos_reajuste if a.valor > 0],
            ("Recebimento da NF / vencimento",
             f"{competencia.nf_recebida_em:%d/%m/%Y}" + (f" · prazo {competencia.prazo_pagamento_dias} dia(s)" if competencia.prazo_pagamento_dias else "")
             if competencia.nf_recebida_em else "—"),
        ]
    )
    return documento.gerar()


def relatorio_recusa(contrato: Contrato, competencia: Competencia, recusa, autor: str) -> bytes:
    """PDF da recusa da nota fiscal pelo Financeiro: quem recusou, quando, a justificativa e as notas recusadas (para juntar a um processo)."""
    documento = DocumentoPdf(
        f"Recusa nº {recusa.ordem} da nota fiscal", f"Contrato {contrato.numero} · Competência {competencia.numero_competencia}", autor=autor,
    )
    _cabecalho_contrato(documento, contrato, competencia)
    documento.secao("Recusa").campos([
        ("Recusa nº", str(recusa.ordem)), ("Recusada por", recusa.recusada_por_nome or "—"),
        ("Em", data_hora(recusa.recusada_em)), ("Etapa", "Retenção de tributos (Financeiro)"),
    ])
    documento.secao("Justificativa").paragrafo(recusa.justificativa)
    documento.secao("Nota(s) fiscal(is) recusada(s)").tabela(
        ["Nota", "Valor bruto", "Chave de acesso"],
        [[n.get("rotulo") or n.get("numero") or "—", moeda(Decimal(n["valor_bruto"])) if n.get("valor_bruto") else "—", n.get("chave") or "—"] for n in recusa.notas],
        larguras=[1.6, 1.6, 6],
    )
    documento.paragrafo("A competência voltou para a etapa da nota fiscal: a equipe do contrato deve juntar outra nota, que será conferida novamente pelo Financeiro.")
    return documento.gerar()


def relatorio_avaliacao(contrato: Contrato, competencia: Competencia, nota: Decimal | None, percentual: Decimal, autor: str) -> bytes:
    """PDF do relatório de avaliação: notas por grupo, resultado, ateste e linhas de assinatura."""
    avaliacao = competencia.avaliacao
    definicao = avaliacao.definicao
    iniciais = {r["item_id"]: r for r in avaliacao.respostas_iniciais or []}
    gestor = {r["item_id"]: r for r in avaliacao.respostas_gestor or []}
    # Legenda de cada nota da escala (ex.: "10" → "Ótimo")
    legendas = {str(Decimal(str(n["valor"]))): n["legenda"] for n in definicao["escala"]}
    documento = DocumentoPdf("Relatório de avaliação dos serviços", f"Contrato {contrato.numero} · Competência {competencia.competencia:%m/%Y}", autor=autor)
    _cabecalho_contrato(documento, contrato, competencia)
    # Uma tabela por grupo do formulário, com a nota inicial e a do gestor lado a lado
    for grupo in definicao["grupos"]:
        linhas = []
        for item in grupo["itens"]:
            inicial, final = iniciais.get(item["id"], {}), gestor.get(item["id"], {})
            nota_inicial = inicial.get("nota", "")
            nota_gestor = final.get("nota", "")
            linhas.append([
                item["nome"], f"{item['peso']}%",
                f"{nota_inicial} {legendas.get(str(Decimal(nota_inicial)) if nota_inicial else '', '')}".strip(),
                inicial.get("justificativa", ""),
                f"{nota_gestor} {legendas.get(str(Decimal(nota_gestor)) if nota_gestor else '', '')}".strip(),
                final.get("justificativa", ""),
            ])
        documento.secao(grupo["nome"]).tabela(
            ["Item", "Peso", "Nota inicial", "Justificativa", "Nota do gestor", "Complemento"], linhas, larguras=[3, 0.8, 1.4, 3, 1.4, 3]
        )
    # Ocorrências do diário de bordo no período que impactam itens desta avaliação
    from app.services.contratos.servico_diario import itens_impactados
    nomes = {item["id"]: item["nome"] for grupo in definicao["grupos"] for item in grupo["itens"]}
    impacto: dict = {}
    for item_id, ocorrencias in itens_impactados(contrato, competencia, definicao).items():
        for o in ocorrencias:
            impacto.setdefault(o.id, (o, []))[1].append(nomes.get(item_id, item_id))
    if impacto:
        linhas = [[f"{o.data_ocorrencia:%d/%m/%Y}", o.registrada_por_nome, texto_da_descricao(o.descricao), "; ".join(itens)]
                  for o, itens in sorted(impacto.values(), key=lambda par: (par[0].data_ocorrencia, par[0].criado_em))]
        documento.secao("Ocorrências do diário de bordo consideradas").tabela(
            ["Data", "Registrada por", "Ocorrência", "Itens impactados"], linhas, larguras=[1.1, 2.2, 6, 3])
    documento.secao("Resultado").campos(
        [("Nota final", f"{nota}" if nota is not None else "—"), ("Pagamento liberado", f"{percentual}%"),
         ("Complemento geral do gestor", avaliacao.complemento_gestor or "—")],
        colunas=1,
    )
    # Ateste: as ciências registradas pela equipe (pessoas indicadas sem ciência, de registros antigos, ficam de fora)
    ciencias = [a for a in avaliacao.assinaturas or [] if a.get("ciencia_em")]
    documento.secao("Ateste").tabela(
        ["Papel", "Nome", "Ciência em"],
        [[PAPEIS.get(a["papel"], a["papel"]), a["nome"], str(a["ciencia_em"])[:16].replace("T", " ")] for a in ciencias],
        larguras=[2, 4, 2],
    )
    documento.assinaturas([(a["nome"], PAPEIS.get(a["papel"], a["papel"])) for a in ciencias] + [("", "Preposto da contratada")])
    return documento.gerar()


def memorial_cadin(contrato: Contrato, competencia: Competencia, autor: str) -> bytes:
    """Memorial do CADIN: uma tabela com **todas** as consultas, da primeira até a última (sem pendência), com data e hora e quem inseriu cada uma.

    Só os fatos, sem texto de conclusão: a sequência por si só mostra quanto a regularização levou. Entra no consolidado, depois da última
    certidão, e só quando houve alguma pendência.
    """
    memorial = DocumentoPdf("Memorial do CADIN", f"Contrato {contrato.numero} · Competência {competencia.competencia:%m/%Y}", autor=autor)
    memorial.secao("Consultas ao CADIN").tabela(
        ["Nº", "Data e hora", "Resultado", "Inserido por"],
        [[str(n), data_hora(c.criado_em), "Com pendência" if c.possui_pendencia else "Sem pendência", c.criado_por_nome]
         for n, c in enumerate(competencia.consultas_cadin, start=1)],
        larguras=[0.6, 2, 2, 4],
    )
    return memorial.gerar()


def consolidado(contrato: Contrato, competencia: Competencia, detalhe, anexos: dict, autor: str, enviados_por: dict | None = None,
                ciencias: list[dict] | None = None, memorial_cadin_anexo_id=None, diario_anexo_id=None) -> tuple[bytes, str]:
    """Documento consolidado da competência, na ordem de execução, com páginas numeradas em sequência.

    A **primeira página é o índice**: cada documento aparece com o título e as páginas clicáveis (hiperlink
    que leva direto ao documento dentro do PDF; os documentos enviados são alcançados pela contracapa).
    Os mesmos documentos entram nos marcadores do leitor de PDF.

    Ordem: 1 medição (memória de cálculo) → 2 avaliação (quando houver) → diário de bordo (quando houver ocorrência que afeta a competência) → 3 nota(s) fiscal(is) →
    [com despesas variáveis: medição dos itens de despesas variáveis → nota(s) de débito/recibo/outros] →
    4 retenção de tributos → 5 CADIN → 6 checklist → 7 folha de autenticação → 8 resumo executivo (por último).
    Antes do resumo executivo vem a **Folha de autenticação** (código, SHA-256 da composição e de cada documento incluído, e quem deu ciência). Devolve `(PDF, SHA-256 da composição)`.
    Só o consolidado leva Folha de autenticação; as memórias e avaliações já guardadas com folha própria (versões antigas) chegam sem ela. Cada documento enviado pela equipe é precedido de uma contracapa na identidade do sistema; os
    documentos gerados pelo sistema já trazem título próprio. Os arquivos enviados entram como
    foram enviados (orientação e layout preservados), só com o selo do número da página.
    `enviados_por` traz {id do usuário: nome completo}, para a contracapa dizer quem enviou o arquivo.
    """
    enviados_por = enviados_por or {}

    def envio(anexo: Anexo | None) -> str:
        """Data e hora do envio, seguidas de "por <nome completo>" quando se sabe quem enviou."""
        if anexo is None:
            return "—"
        nome = enviados_por.get(anexo.enviado_por_id)
        return data_hora(anexo.criado_em) + (f" por {nome}" if nome else "")

    contexto = f"Contrato {contrato.numero} · Competência {competencia.competencia:%m/%Y}"

    # 1) Lista dos documentos na ordem de execução: (etapa, título, anexo_id, gerado, dados extras)
    documentos: list[tuple[str, str, object, bool, list[tuple[str, str]]]] = []
    if competencia.memorias:
        memoria = competencia.memorias[-1]
        documentos.append(("Medição", f"Memória de cálculo da medição (versão {memoria.versao})", memoria.anexo_id, True, []))
    if competencia.avaliacao:
        avaliacao = competencia.avaliacao
        # Vale a via assinada pela contratada; sem ela, o relatório gerado pelo sistema
        if avaliacao.pdf_assinado_anexo_id:
            documentos.append(("Avaliação dos serviços", "Relatório de avaliação assinado pela contratada", avaliacao.pdf_assinado_anexo_id, False, []))
        elif avaliacao.pdf_gerado_anexo_id:
            documentos.append(("Avaliação dos serviços", "Relatório de avaliação dos serviços", avaliacao.pdf_gerado_anexo_id, True, []))
    # Diário de bordo das ocorrências que afetam a competência (gerado na hora do consolidado, com os anexos das ocorrências)
    if diario_anexo_id is not None:
        documentos.append(("Diário de bordo", "Diário de bordo da competência", diario_anexo_id, True, []))
    # Trilha da nota fiscal: cada nota recusada seguida do PDF da recusa, depois a nota aprovada e a retenção (aprovação)
    for recusa in competencia.recusas:
        for retrato in recusa.notas:
            if retrato.get("anexo_id"):
                documentos.append(("Nota fiscal", f"Nota fiscal {retrato.get('numero') or retrato.get('rotulo') or ''} (recusada)".replace("  ", " ").strip(),
                                   uuid.UUID(retrato["anexo_id"]), False, [("Situação", f"Recusada na recusa nº {recusa.ordem}")]))
        if recusa.pdf_anexo_id:
            documentos.append(("Recusa da nota fiscal", f"Recusa nº {recusa.ordem} da nota fiscal", recusa.pdf_anexo_id, True, []))
    for nota in competencia.notas_fiscais:
        if nota.anexo_id:
            sufixo = " (aprovada)" if competencia.recusas else ""
            documentos.append(("Nota fiscal", f"Nota fiscal {nota.numero or nota.ordem}{sufixo}".strip(), nota.anexo_id, False, []))
    # Despesas variáveis: a medição dos itens delas e, em seguida, os documentos (juntados sem passar pela validação do Financeiro)
    if competencia.memorias and competencia.memorias[-1].anexo_despesas_id:
        documentos.append(("Medição das despesas variáveis", "Medição dos itens de despesas variáveis", competencia.memorias[-1].anexo_despesas_id, True, []))
    for despesa in competencia.despesas_variaveis:
        if despesa.anexo_id:
            documentos.append(("Despesas variáveis", despesa.rotulo, despesa.anexo_id, False, [("Valor", moeda(despesa.valor))]))
    if competencia.retencao_pdf_anexo_id:
        titulo = "Retenção de tributos (aprovação da nota fiscal)" if competencia.recusas else "Retenção de tributos"
        documentos.append(("Avaliação de retenção", titulo, competencia.retencao_pdf_anexo_id, True, []))
    for consulta in competencia.consultas_cadin:
        resultado = [("Resultado", "Pendência encontrada" if consulta.possui_pendencia else "Sem pendência"),
                     ("Consulta registrada em", data_hora(consulta.criado_em)), ("Registrada por", consulta.criado_por_nome)]
        documentos.append(("CADIN", "Certidão do CADIN", consulta.certidao_anexo_id, False, resultado))
        if consulta.email_anexo_id:
            documentos.append(("CADIN", "E-mail de notificação da pendência no CADIN", consulta.email_anexo_id, False, resultado[:1]))
    # Houve pendência: o memorial vem logo depois da última certidão (a sem pendência) e mostra a sequência de consultas
    if memorial_cadin_anexo_id is not None:
        documentos.append(("CADIN", "Memorial do CADIN", memorial_cadin_anexo_id, True, []))
    for documento in sorted(competencia.documentos, key=lambda x: (not x.obrigatorio, x.ordem)):
        if documento.anexo_id:
            tipo = "Obrigatório" if documento.obrigatorio else "Opcional"
            extras = [("Item do checklist", f"{documento.ordem} · {tipo}")] + ([("Observação", documento.observacao)] if documento.observacao else [])
            documentos.append(("Checklist", documento.nome, documento.anexo_id, False, extras))

    # 2) Monta as partes: contracapa (para os enviados) + o arquivo; anota as páginas de cada um,
    #    contadas a partir de 1 (o índice, que vem antes, desloca tudo depois)
    partes: list[tuple[bytes | object, bool]] = []
    relativas: list[tuple[str, str, str, int, int]] = []  # (nº, etapa, título, 1ª página, última página)
    pagina = 1
    # Folha de autenticação: o SHA-256 de cada arquivo incluído (os gerados na hora, como o resumo, não têm hash antes de montar)
    from app.services.contratos import servico_autenticacao

    componentes = [(titulo, anexos[anexo_id].sha256 if anexo_id in anexos else "") for _, titulo, anexo_id, _, _ in documentos]
    sha_composicao = servico_autenticacao.hash_composicao(componentes)
    folha = servico_autenticacao.folha_consolidado(
        contrato, competencia, autor, agora_utc(), sha_composicao, componentes, servico_autenticacao.retrato_ciencias(ciencias or []))
    paginas_folha = contar_paginas(folha)
    total_documentos = len(documentos) + 2  # + o resumo executivo e a folha de autenticação, ao final
    for posicao, (etapa, titulo, anexo_id, gerado, extras) in enumerate(documentos, start=1):
        anexo: Anexo | None = anexos.get(anexo_id) if anexo_id else None
        caminho = servico_anexos.caminho(anexo) if anexo else None
        legivel = bool(caminho and caminho.is_file() and _pdf_legivel(caminho.read_bytes()))
        inicio = pagina
        if not gerado or not legivel:
            dados = [("Etapa", etapa), ("Arquivo", anexo.nome_original if anexo else "—"),
                     ("Enviado em" if not gerado else "Gerado em", envio(anexo)), *extras]
            if not legivel:
                dados.append(("Situação", "Arquivo ausente ou ilegível: não foi incluído neste consolidado."))
            capa = contracapa(f"Documento {posicao} de {total_documentos} · {etapa}", titulo, dados, contexto, autor)
            partes.append((capa, True))
            pagina += contar_paginas(capa)
        if legivel:
            # Documento gerado pelo sistema já termina com a sua Folha de autenticação: no consolidado fica só a folha única dele
            parte = servico_autenticacao.sem_folha_de_autenticacao(caminho.read_bytes()) if gerado else caminho
            partes.append((parte, gerado))
            pagina += contar_paginas(parte)
        relativas.append((str(posicao), etapa, titulo, inicio, pagina - 1))
    # A Folha de autenticação vem antes do resumo executivo, que continua sendo o último documento
    relativas.append((str(total_documentos - 1), "Autenticação", "Folha de autenticação", pagina, pagina + paginas_folha - 1))
    relativas.append((str(total_documentos), "Resumo executivo", "Resumo executivo da competência", pagina + paginas_folha, pagina + paginas_folha))

    # 2b) Índice (primeira página): cada documento com o hiperlink para a sua página. O índice ocupa `k`
    #     páginas e desloca as demais; se a quantidade mudar ao refazê-lo com o deslocamento, repete.
    deslocamento = 1
    while True:
        entradas = [EntradaIndice(n, et, ti, ini + deslocamento, fim + deslocamento) for n, et, ti, ini, fim in relativas]
        indice, links = indice_consolidado("Índice do documento consolidado", contexto, entradas, autor)
        paginas_indice = contar_paginas(indice)
        if paginas_indice == deslocamento:
            break
        deslocamento = paginas_indice
    # 3) Resumo executivo, por último: só os dados da competência (a composição já está no índice da primeira página)
    resumo = DocumentoPdf("Resumo executivo da competência", contexto, autor=autor)
    _cabecalho_contrato(resumo, contrato, competencia)
    resumo.secao("Resumo executivo").campos(
        [
            ("Total previsto", moeda(detalhe.total_previsto)),
            *([("Subtotal - Medição", moeda(detalhe.subtotal_medicao)), ("Subtotal - Despesas Variáveis", moeda(detalhe.subtotal_despesas_variaveis))] if detalhe.tem_despesas_variaveis else []),
            ("Total medido", moeda(detalhe.total_medido)),
            ("% autorizado pela avaliação", f"{detalhe.percentual_autorizado}%"),
            # Um por crédito aplicado pelo gestor, com a origem ("Crédito de Reajuste (ref. MM/AAAA)")
            *[(d.rotulo, "-" + moeda(d.valor)) for d in detalhe.descontos_reajuste],
            ("Valor autorizado", moeda(detalhe.valor_autorizado)),
            ("Nota(s) fiscal(is)", ", ".join(n.numero or str(n.ordem) for n in detalhe.notas_fiscais) or "—"),
            ("Valor líquido das NFs", moeda(sum((n.valor_liquido for n in detalhe.notas_fiscais), Decimal(0))) if detalhe.notas_fiscais else "—"),
            ("Vencimento do pagamento", f"{detalhe.vencimento_pagamento:%d/%m/%Y}" if detalhe.vencimento_pagamento else "—"),
            ("Notas de Empenho", ", ".join(n.numero for n in detalhe.notas_selecionadas) or "—"),
            ("Avaliação (nota final)", f"{detalhe.avaliacao.nota_final}" if detalhe.avaliacao and detalhe.avaliacao.nota_final is not None else "Sem avaliação"),
        ]
    )
    # Valor informado manualmente (complementar manual ou crédito manual aplicado): a observação de quem, quando e por quê
    _secao_observacoes_manuais(resumo, competencia)
    if competencia.recusas:
        # Trilha: nota → recusa → outra nota → recusa → … → aprovação
        trilha = []
        for recusa in competencia.recusas:
            trilha.append(["Nota fiscal recusada", ", ".join(str(n.get("numero") or n.get("rotulo") or "—") for n in recusa.notas), "—", "—"])
            trilha.append([f"Recusa nº {recusa.ordem}", recusa.justificativa, data_hora(recusa.recusada_em), recusa.recusada_por_nome or "—"])
        trilha.append(["Nota fiscal aprovada", ", ".join(str(n.numero or n.rotulo) for n in competencia.notas_fiscais) or "—",
                       data_hora(competencia.retencao_concluida_em) if competencia.retencao_concluida_em else "—", competencia.retencao_por_nome or "—"])
        resumo.secao("Trilha da nota fiscal").tabela(["Etapa", "Detalhe", "Em", "Por"], trilha, larguras=[2, 5, 1.8, 2.2])
    # Total das notas (com mais de uma): a última coluna diz em que páginas do consolidado está cada nota
    indice_por_anexo = {d[2]: n for n, d in enumerate(documentos)}
    paginas_das_notas = {}
    for nota in competencia.notas_fiscais:
        posicao_nota = indice_por_anexo.get(nota.anexo_id)
        if posicao_nota is not None:
            e = entradas[posicao_nota]
            paginas_das_notas[nota.id] = f"{e.pagina_inicial}" if e.pagina_final <= e.pagina_inicial else f"{e.pagina_inicial} a {e.pagina_final}"
    _quadro_total_notas(resumo, competencia, paginas_das_notas)
    resumo.secao("Histórico do CADIN").tabela(
        ["Data", "Resultado", "Pendência", "Registrado por"],
        [[data_hora(c.criado_em), "Pendência encontrada" if c.possui_pendencia else "Sem pendência", c.pendencia or "—", c.criado_por_nome]
         for c in detalhe.consultas_cadin],
        larguras=[1.6, 2, 4, 2.4],
    )
    partes.append((folha, True))
    partes.append((resumo.gerar(), True))
    marcadores = [("Índice", 1)] + [(f"{e.numero}. {e.titulo}", e.pagina_inicial) for e in entradas]
    return montar_consolidado([(indice, True), *partes], links=links, marcadores=marcadores), sha_composicao


def _pdf_legivel(conteudo: bytes) -> bool:
    """Um PDF corrompido não pode impedir o consolidado: ele fica de fora e o resumo lista o anexo."""
    try:
        len(abrir_pdf(conteudo).pages)  # lê a lista de páginas: PDF com senha ou truncado falha aqui, não no meio da montagem
        return True
    except Exception:  # noqa: BLE001 — qualquer falha de leitura do PDF enviado
        return False
