"""
===============================================================================
ARQUIVO: painel_fluxo.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Calcular os blocos de fluxo do Painel de contratos: indicadores do topo,
onde estão as competências (por etapa), gargalos (tempo médio de cada etapa)
e a tabela de competências que exigem atenção.

RESUMO TÉCNICO:
Funções puras sobre os contratos já carregados pelo painel (sem consulta ao
banco). Cada etapa da execução é medida do fim da etapa anterior até a sua
conclusão, em dias corridos no fuso de São Paulo:
- medição: do fim do período (`_medir_desde`) até `medicao_concluida_em`;
- avaliação: da medição até `avaliacao.concluida_em`;
- nota fiscal: da avaliação (ou da medição, sem avaliação) até `nf_concluida_em`;
- retenção e checklist (em paralelo): da nota fiscal até a conclusão de cada um;
- CADIN: da última entre retenção e checklist até `cadin_concluido_em`;
- consolidado: do CADIN até `consolidado_em`;
- Ordem Bancária: do consolidado (ou da etapa anterior que houver) até `ob_enviada_em`.
O prazo de referência vem dos Parâmetros de Contratos (`prazo_etapa_*_dias`;
a medição usa `dias_atraso`; a OB usa o vencimento do pagamento, quando há).

FINALIDADE DE NEGÓCIO:
Mostrar à gestão, num relance, em que etapa as competências estão paradas,
quais etapas costumam demorar mais que o esperado e quais pagamentos pedem
ação agora (inspiração: painel executivo de aquisições).

CONTEXTO NO SISTEMA:
Chamado por servico_painel.montar_painel. Usa servico_competencias
(etapas_abertas, situacao_competencia, valor_a_pagar, anterior_ao_corte,
vencimento_pagamento), servico_parametros e o critério de "OB para conferir"
de servico_contratos. Competências de carga histórica e anteriores ao corte
de alertas ficam de fora (não são cobradas e distorceriam as médias).

===============================================================================
"""
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

from app.core.banco import em_sao_paulo
from app.models.contratos import Competencia, Contrato
from app.schemas.contratos.painel import (
    CompetenciaAtencao,
    ContratoPainelLinha,
    EtapaPainel,
    ExecucaoOrcamentaria,
    GargaloEtapa,
    IndicadoresPainel,
    ListaPainel,
    NumerosCarteira,
)
from app.services.contratos import servico_parametros

# Etapas do fluxo, na ordem em que aparecem no painel, com o rótulo para a tela
ETAPAS_PAINEL = (
    ("medicao", "Medição"), ("avaliacao", "Avaliação"), ("nota_fiscal", "Nota fiscal"), ("retencao", "Retenção"),
    ("checklist", "Checklist"), ("cadin", "CADIN"), ("consolidado", "Consolidado"), ("ordem_bancaria", "Ordem Bancária"),
)
ROTULOS = dict(ETAPAS_PAINEL)
# O que falta, em linguagem de usuário, quando a competência está parada em cada etapa
PENDENCIAS = {
    "medicao": "Medição não concluída", "avaliacao": "Avaliação não concluída", "nota_fiscal": "Aguardando a nota fiscal",
    "retencao": "Retenção a conferir (Financeiro)", "checklist": "Checklist mensal pendente", "cadin": "Consulta ao CADIN pendente",
    "consolidado": "Documento consolidado pendente", "ordem_bancaria": "Aguardando a OB",
}
# Máximo de linhas na tabela de atenção (o resto aparece em "Alertas de risco" e na carteira)
MAXIMO_ATENCAO = 30
ZERO = Decimal(0)


def _dia(momento: datetime | None) -> date | None:
    """Data civil em São Paulo de um instante gravado no banco (UTC); None continua None."""
    return em_sao_paulo(momento).date() if momento else None


def conclusao(competencia: Competencia, etapa: str) -> date | None:
    """Dia em que a etapa foi concluída (None se ainda não foi)."""
    if etapa == "avaliacao":
        return _dia(competencia.avaliacao.concluida_em) if competencia.avaliacao else None
    campo = {"medicao": "medicao_concluida_em", "nota_fiscal": "nf_concluida_em", "retencao": "retencao_concluida_em",
             "checklist": "checklist_concluido_em", "cadin": "cadin_concluido_em", "consolidado": "consolidado_em", "ordem_bancaria": "ob_enviada_em"}[etapa]
    return _dia(getattr(competencia, campo))


def inicio(competencia: Competencia, etapa: str) -> date | None:
    """Dia em que a etapa começou a correr: o fim da etapa anterior (ver o cabeçalho). None se a anterior ainda não terminou."""
    from app.services.contratos.servico_painel import _medir_desde

    if etapa == "medicao":
        return _medir_desde(competencia)
    if etapa == "avaliacao":
        return conclusao(competencia, "medicao")
    if etapa == "nota_fiscal":
        # Com avaliação, a NF corre depois dela; sem avaliação, depois da medição
        return conclusao(competencia, "avaliacao") or conclusao(competencia, "medicao")
    if etapa in ("retencao", "checklist"):
        return conclusao(competencia, "nota_fiscal")
    if etapa == "cadin":
        retencao, checklist = conclusao(competencia, "retencao"), conclusao(competencia, "checklist")
        return max(retencao, checklist) if retencao and checklist else None
    if etapa == "consolidado":
        return conclusao(competencia, "cadin")
    # Ordem Bancária: depois do consolidado; no caminho curto das retroativas, depois da nota fiscal
    return conclusao(competencia, "consolidado") or conclusao(competencia, "cadin") or conclusao(competencia, "nota_fiscal")


def referencia_parametro(etapa: str) -> int:
    """Prazo de referência da etapa nos Parâmetros de Contratos (dias corridos)."""
    nome = {"medicao": "dias_atraso", "avaliacao": "prazo_etapa_avaliacao_dias", "nota_fiscal": "prazo_etapa_nota_fiscal_dias",
            "retencao": "prazo_etapa_retencao_dias", "checklist": "prazo_etapa_checklist_cadin_dias", "cadin": "prazo_etapa_checklist_cadin_dias",
            "consolidado": "prazo_etapa_consolidado_dias", "ordem_bancaria": "prazo_etapa_ob_dias"}[etapa]
    return int(servico_parametros.valor(nome))


def referencia(competencia: Competencia, etapa: str) -> int:
    """Prazo de referência desta competência na etapa. Na OB, vale o vencimento do pagamento (NF + prazo), quando há."""
    from app.services.contratos.servico_competencias import vencimento_pagamento

    if etapa == "ordem_bancaria":
        vencimento, comeco = vencimento_pagamento(competencia), inicio(competencia, etapa)
        if vencimento and comeco:
            return max(0, (vencimento - comeco).days)
    return referencia_parametro(etapa)


def _conta(competencia: Competencia) -> bool:
    """Entra nos blocos de fluxo: nem carga histórica, nem anterior ao corte de alertas (pendências tratadas fora do SGI)."""
    from app.services.contratos.servico_competencias import anterior_ao_corte

    return competencia.carga_historica_em is None and not anterior_ao_corte(competencia)


def _situacao_atual(competencia: Competencia, hoje: date) -> tuple[str, int, int] | None:
    """(etapa, dias na etapa, referência) da etapa aberta mais atrasada; None se a competência não está correndo agora."""
    from app.services.contratos.servico_competencias import etapas_abertas, situacao_competencia

    if situacao_competencia(competencia) not in ("em_andamento", "disponivel"):
        return None
    pior = None
    for etapa in etapas_abertas(competencia):
        comeco = inicio(competencia, etapa)
        if comeco is None:
            continue
        dias, prazo = max(0, (hoje - comeco).days), referencia(competencia, etapa)
        # Entre etapas paralelas abertas (retenção e checklist), vale a que está mais além do prazo
        if pior is None or dias - prazo > pior[1] - pior[2]:
            pior = (etapa, dias, prazo)
    return pior


def fluxo(contratos: list[Contrato], exercicio: int, hoje: date) -> tuple[list[EtapaPainel], list[GargaloEtapa], list[CompetenciaAtencao], dict]:
    """Etapas (onde estão), gargalos (tempo médio no exercício) e atenção (atrasadas), mais os totais para os indicadores."""
    from app.services.contratos.servico_competencias import valor_a_pagar

    por_etapa = {e: {"no_prazo": 0, "atrasadas": 0, "valor": ZERO} for e, _ in ETAPAS_PAINEL}
    duracoes: dict[str, list[int]] = {e: [] for e, _ in ETAPAS_PAINEL}
    atencao: list[CompetenciaAtencao] = []
    totais = {"andamento": 0, "valor": ZERO, "atrasadas": 0, "criticas": 0}
    for contrato in contratos:
        previstos = None
        for competencia in contrato.competencias:
            if not _conta(competencia):
                continue
            # Gargalos: cada etapa concluída no exercício entra na média com os seus dias
            for etapa, _ in ETAPAS_PAINEL:
                fim, comeco = conclusao(competencia, etapa), inicio(competencia, etapa)
                if fim and comeco and fim.year == exercicio:
                    duracoes[etapa].append(max(0, (fim - comeco).days))
            # Onde está agora (só as que estão correndo)
            atual = _situacao_atual(competencia, hoje)
            if atual is None:
                continue
            etapa, dias, prazo = atual
            # Antes de medir, o valor a pagar ainda é zero: usa o previsto do mês (previsão orçamentária) como valor estimado
            if competencia.medicao_concluida_em is None:
                if previstos is None:
                    previstos = _previstos_por_mes(contrato)
                valor = previstos.get(competencia.competencia.replace(day=1), ZERO) if competencia.tipo == "regular" else valor_a_pagar(competencia)
            else:
                valor = valor_a_pagar(competencia)
            excesso = dias - prazo
            linha = por_etapa[etapa]
            linha["valor"] += valor
            totais["andamento"] += 1
            totais["valor"] += valor
            if excesso <= 0:
                linha["no_prazo"] += 1
                continue
            linha["atrasadas"] += 1
            totais["atrasadas"] += 1
            # Crítica: passou do prazo por mais que o próprio prazo (o dobro do esperado), como o "alto" do atraso de medição
            critica = excesso > prazo
            totais["criticas"] += int(critica)
            atencao.append(CompetenciaAtencao(
                contrato_id=contrato.id, contrato_numero=contrato.numero, contrato_apelido=contrato.apelido or "", empresa=contrato.empresa.razao_social,
                competencia=competencia.numero_competencia, etapa=etapa, etapa_rotulo=ROTULOS[etapa], valor=valor, dias_na_etapa=dias, referencia=prazo,
                excesso=excesso, gravidade="alta" if critica else "media",
                pendencia="OB do SIGEO para conferir" if etapa == "ordem_bancaria" and competencia.ob_sigeo_pendencia else PENDENCIAS[etapa],
                rota=f"/contratos/{contrato.id}/execucao/{competencia.identificador}"))
    etapas = [EtapaPainel(etapa=e, rotulo=r, **por_etapa[e]) for e, r in ETAPAS_PAINEL]
    gargalos = [GargaloEtapa(etapa=e, rotulo=r, referencia=referencia_parametro(e), quantidade=len(duracoes[e]),
                             dias_medios=(Decimal(sum(duracoes[e])) / len(duracoes[e])).quantize(Decimal("0.1"), ROUND_HALF_UP) if duracoes[e] else None)
                for e, r in ETAPAS_PAINEL]
    # Mais além do prazo primeiro; empate: maior valor primeiro
    atencao.sort(key=lambda a: (-a.excesso, -a.valor))
    return etapas, gargalos, atencao[:MAXIMO_ATENCAO], totais


def _previstos_por_mes(contrato: Contrato) -> dict[date, Decimal]:
    """Valor previsto de cada mês na previsão orçamentária do contrato (mês = dia 1)."""
    from app.services.contratos.servico_painel import meses_previstos

    previstos: dict[date, Decimal] = {}
    for mes in meses_previstos(contrato):
        previstos[mes.competencia] = previstos.get(mes.competencia, ZERO) + mes.valor
    return previstos


def _percentual(parte: Decimal, todo: Decimal) -> Decimal:
    """Parte ÷ todo em %, com uma casa; zero quando não há base."""
    return (parte * 100 / todo).quantize(Decimal("0.1"), ROUND_HALF_UP) if todo else Decimal(0)


def indicadores(contratos: list[Contrato], execucao: ExecucaoOrcamentaria, numeros: NumerosCarteira, totais: dict, hoje: date) -> IndicadoresPainel:
    """Os seis cartões do topo, a partir do que o painel já calculou (execução, números e totais do fluxo)."""
    from app.services.contratos.servico_contratos import obs_para_conferir

    # Marca da barra de execução: quanto do previsto do exercício já devia ter acontecido até o mês atual
    if execucao.exercicio < hoje.year:
        previsto_ate = execucao.total_previsto
    elif execucao.exercicio > hoje.year:
        previsto_ate = ZERO
    else:
        previsto_ate = sum((m.previsto for m in execucao.meses if m.competencia.month <= hoje.month), ZERO)
    return IndicadoresPainel(
        contratos_ativos=numeros.contratos_ativos, valor_global_ativos=numeros.valor_global_ativos,
        percentual_pago=_percentual(execucao.total_pago, execucao.total_previsto),
        percentual_previsto_ate_hoje=_percentual(previsto_ate, execucao.total_previsto),
        competencias_em_andamento=totais["andamento"], valor_em_andamento=totais["valor"],
        competencias_atrasadas=totais["atrasadas"], atrasadas_criticas=totais["criticas"],
        contratos_a_vencer=numeros.contratos_a_vencer, obs_para_conferir=sum(len(obs_para_conferir(c)) for c in contratos),
    )


# ---------------------------------------------------------------------------------------------
# Listas por trás de cada elemento do painel (tela /contratos/painel/lista)
# ---------------------------------------------------------------------------------------------

def _linha_competencia(contrato: Contrato, competencia: Competencia, etapa: str, dias: int, prazo: int, valor: Decimal, pendencia: str) -> CompetenciaAtencao:
    """Linha de competência da tabela (mesmo formato da tabela de atenção)."""
    excesso = dias - prazo
    gravidade = "no_prazo" if excesso <= 0 else ("alta" if excesso > prazo else "media")
    return CompetenciaAtencao(
        contrato_id=contrato.id, contrato_numero=contrato.numero, contrato_apelido=contrato.apelido or "", empresa=contrato.empresa.razao_social,
        competencia=competencia.numero_competencia, etapa=etapa, etapa_rotulo=ROTULOS[etapa], valor=valor, dias_na_etapa=dias, referencia=prazo,
        excesso=excesso, gravidade=gravidade, pendencia=pendencia, rota=f"/contratos/{contrato.id}/execucao/{competencia.identificador}")


def _em_andamento(contratos: list[Contrato], hoje: date) -> list[CompetenciaAtencao]:
    """Todas as competências correndo agora, na etapa aberta mais atrasada (mesma regra do bloco "Onde estão")."""
    from app.services.contratos.servico_competencias import valor_a_pagar

    linhas = []
    for contrato in contratos:
        previstos = None
        for competencia in contrato.competencias:
            if not _conta(competencia):
                continue
            atual = _situacao_atual(competencia, hoje)
            if atual is None:
                continue
            etapa, dias, prazo = atual
            if competencia.medicao_concluida_em is None and competencia.tipo == "regular":
                previstos = previstos if previstos is not None else _previstos_por_mes(contrato)
                valor = previstos.get(competencia.competencia.replace(day=1), ZERO)
            else:
                valor = valor_a_pagar(competencia)
            pendencia = "OB do SIGEO para conferir" if etapa == "ordem_bancaria" and competencia.ob_sigeo_pendencia else PENDENCIAS[etapa]
            linhas.append(_linha_competencia(contrato, competencia, etapa, dias, prazo, valor, pendencia))
    return linhas


def _concluidas_na_etapa(contratos: list[Contrato], etapa: str, exercicio: int) -> list[CompetenciaAtencao]:
    """Competências que concluíram a etapa no exercício, com os dias que levaram (as que formam a média do gargalo)."""
    from app.services.contratos.servico_competencias import valor_a_pagar

    linhas = []
    for contrato in contratos:
        for competencia in contrato.competencias:
            if not _conta(competencia):
                continue
            fim, comeco = conclusao(competencia, etapa), inicio(competencia, etapa)
            if fim and comeco and fim.year == exercicio:
                linhas.append(_linha_competencia(contrato, competencia, etapa, max(0, (fim - comeco).days), referencia(competencia, etapa),
                                                 valor_a_pagar(competencia), f"Concluída em {fim:%d/%m/%Y}"))
    return linhas


def _linha_contrato(contrato: Contrato, exercicio: int, hoje: date) -> ContratoPainelLinha:
    """Linha de contrato com a execução do exercício (previsto, medido e pago) e a vigência."""
    from app.services.contratos.servico_contratos import situacao, totais
    from app.services.contratos.servico_painel import execucao_orcamentaria

    execucao = execucao_orcamentaria([contrato], exercicio)
    return ContratoPainelLinha(
        contrato_id=contrato.id, numero=contrato.numero, apelido=contrato.apelido or "", empresa=contrato.empresa.razao_social,
        situacao=situacao(contrato), data_fim=contrato.data_fim, dias_restantes=(contrato.data_fim - hoje).days, valor_global=totais(contrato)[1],
        previsto=execucao.total_previsto, medido=execucao.total_medido, pago=execucao.total_pago,
        percentual_pago=_percentual(execucao.total_pago, execucao.total_previsto), rota=f"/contratos/{contrato.id}")


def lista(contratos: list[Contrato], recorte: str, etapa: str | None, exercicio: int, hoje: date) -> ListaPainel:
    """Os dados por trás de um elemento do painel. `etapa` vale para os recortes `etapa` e `gargalo`."""
    from app.services.contratos.servico_contratos import situacao

    rotulo = ROTULOS.get(etapa or "", "")
    if recorte in ("etapa", "gargalo") and not rotulo:
        raise ValueError("Etapa inválida.")
    if recorte == "execucao":
        linhas = [_linha_contrato(c, exercicio, hoje) for c in contratos]
        linhas = sorted((l for l in linhas if l.previsto or l.medido or l.pago), key=lambda l: -l.previsto)
        return ListaPainel(recorte=recorte, tipo="contratos", contratos=linhas, titulo=f"Execução do exercício {exercicio} por contrato",
                           descricao="Previsto (previsão mensal), medido (medições concluídas) e pago (OBs, no mês da competência) de cada contrato.")
    if recorte == "a_vencer":
        linhas = sorted((_linha_contrato(c, exercicio, hoje) for c in contratos if situacao(c) == "a_vencer"), key=lambda l: l.data_fim)
        return ListaPainel(recorte=recorte, tipo="contratos", contratos=linhas, titulo="Contratos vencendo em 90 dias",
                           descricao="Contratos ativos cuja vigência termina nos próximos dias, do que vence primeiro ao último.")
    if recorte == "gargalo":
        linhas = sorted(_concluidas_na_etapa(contratos, etapa, exercicio), key=lambda l: -l.dias_na_etapa)
        return ListaPainel(recorte=recorte, tipo="competencias", competencias=linhas, titulo=f"Gargalo: {rotulo} em {exercicio}",
                           descricao="Competências que concluíram a etapa no exercício e quantos dias ela levou, contra o prazo de referência.")
    linhas = _em_andamento(contratos, hoje)
    if recorte == "atrasadas":
        linhas, titulo, descricao = [l for l in linhas if l.excesso > 0], "Competências atrasadas", "Em andamento com a etapa atual além do prazo de referência."
    elif recorte == "etapa":
        linhas, titulo, descricao = [l for l in linhas if l.etapa == etapa], f"Competências na etapa {rotulo}", "Em andamento nesta etapa, no prazo e atrasadas."
    else:
        titulo, descricao = "Competências em andamento", "Período encerrado e ainda não concluídas, na etapa em que estão."
    linhas.sort(key=lambda l: (-l.excesso, -l.valor))
    return ListaPainel(recorte=recorte, tipo="competencias", competencias=linhas, titulo=titulo, descricao=descricao)
