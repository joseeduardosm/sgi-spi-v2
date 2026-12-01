"""
===============================================================================
ARQUIVO: servico_painel.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Montar o painel de contratos: pendências do usuário, alertas de risco da
carteira, execução orçamentária do exercício, orçamento executivo somado,
números da carteira e o painel de vigências.

RESUMO TÉCNICO:
O painel responde duas perguntas: "o que eu preciso fazer?"
(pendencias_do_usuario) e "onde está o risco?" (alertas_da_carteira: vigência,
reajuste, empenho, pagamentos e atrasos). execucao_orcamentaria soma previsto x
medido x pago por mês; orcamento_da_carteira soma o orcamento_executivo de cada
contrato; numeros conta ativos, a vencer e encerrados. montar_painel junta tudo
aplicando os filtros de empresa e contrato. Tudo é calculado na hora, sem gravar.

FINALIDADE DE NEGÓCIO:
É a primeira tela de quem trabalha com contratos: mostra o que cada integrante
da equipe precisa fazer e quais contratos correm risco (vencer sem prorrogação,
faltar empenho, pagamento atrasado), para agir antes do problema.

CONTEXTO NO SISTEMA:
Chamado pelas rotas do painel de contratos e reaproveitado pelo Painel
Executivo (painel_executivo.slides). Usa servico_competencias (etapas,
ciências, compromissos), servico_contratos (situação, equipe, vigências),
servico_orcamento, servico_prorrogacao, servico_retencao (quem é Financeiro)
e servico_parametros (prazos dos alertas). Schemas em schemas.contratos.painel.

===============================================================================
"""

import uuid
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select

from app.core.banco import agora_utc
from sqlalchemy.orm import Session, selectinload

from app.models.contratos import (
    AlteracaoQuantidade,
    AvaliacaoCompetencia,
    Competencia,
    Contrato,
    NotaEmpenho,
    ProcessoProrrogacao,
    Reajuste,
    Repactuacao,
)
from app.models.usuario import Usuario
from app.schemas.contratos.orcamento import ContratoOrcamento, OrcamentoCarteira
from app.schemas.contratos.painel import (
    AlertasContrato,
    ExecucaoOrcamentaria,
    MesExecucao,
    NumerosCarteira,
    OpcaoFiltro,
    Painel,
    PainelVigencias,
    Pendencia,
    Risco,
    VigenciaContratoPainel,
    VigenciaSegmento,
)
from app.services.contratos import calculos, servico_parametros
from app.services.contratos.servico_competencias import (
    CIENCIAS_MINIMAS,
    anterior_ao_corte,
    avaliacao_pronta_para_ciencia,
    ciencias_ateste,
    compromissos,
    total_previsto_na_hora,
    etapas_abertas,
    requisitos,
    total_medido,
    vencimento_pagamento,
)
from app.services.contratos.servico_contratos import chave_ordem, designacoes_vigentes, eh_administrador, hoje, inicio_original, opcoes_carga_completa, situacao, totais, vigencias
from app.services.contratos.servico_orcamento import meses_previstos
from app.services.contratos.servico_prorrogacao import meses_disponiveis
from app.services.contratos.servico_retencao import eh_financeiro

# Atalho para Decimal(0), usado como valor inicial das somas
ZERO = Decimal(0)
# Nomes das etapas como aparecem nas pendências
ETAPAS_ROTULO = {
    "medicao": "Medição", "avaliacao": "Avaliação", "nota_fiscal": "Nota fiscal", "retencao": "Retenção de tributos", "cadin": "CADIN", "checklist": "Checklist",
    "consolidado": "Documento consolidado", "ordem_bancaria": "Ordem Bancária",
}


def carregar_contratos(sessao: Session) -> list[Contrato]:
    """Todos os contratos com o necessário para o painel (competências, ciências, avaliações e alterações)."""
    return list(
        sessao.scalars(
            select(Contrato).options(
                *opcoes_carga_completa(),
                selectinload(Contrato.competencias).selectinload(Competencia.ciencias),
                selectinload(Contrato.competencias).selectinload(Competencia.avaliacao),
                selectinload(Contrato.competencias).selectinload(Competencia.notas_fiscais),
                selectinload(Contrato.notas_empenho).selectinload(NotaEmpenho.cancelamentos),
                selectinload(Contrato.alteracoes).selectinload(AlteracaoQuantidade.ciencias),
            )
        )
    )


def _nome(competencia: Competencia) -> str:
    """"Competência 01/2027 · 1ª parte" ou "Diferença de reajuste 01/2026 a 04/2026" (ou de repactuação)."""
    rotulo = competencia.numero_competencia
    return f"Competência {rotulo}" if competencia.tipo == "regular" else rotulo


def _medir_desde(competencia: Competencia) -> date:
    """Data a partir da qual a medição é esperada: o fim do período ou, na diferença de reajuste, a sua criação."""
    return competencia.periodo_fim if competencia.tipo == "regular" else competencia.criado_em.date()


# Apelido local: competência anterior ao corte de pendências (tratada fora do SGI) não gera pendência nem alerta
_anterior_ao_corte = anterior_ao_corte


def _rota_competencia(contrato: Contrato, competencia: Competencia) -> str:
    """Endereço (rota do Angular) da tela de execução da competência."""
    return f"/contratos/{contrato.id}/execucao/{competencia.identificador}"


def _pendencia(contrato: Contrato, tipo: str, descricao: str, rota: str, desde: date | None = None) -> Pendencia:
    """Monta uma pendência com os dados de identificação do contrato."""
    return Pendencia(tipo=tipo, contrato_id=contrato.id, contrato_numero=contrato.numero, contrato_apelido=contrato.apelido,
                     descricao=descricao, rota=rota, desde=desde)


def pendencias_do_usuario(sessao: Session, contratos: list[Contrato], usuario: Usuario) -> list[Pendencia]:
    """O que o usuário precisa fazer: só contratos em que ele é criador ou integrante vigente da equipe."""
    # Contratos com prorrogação e com reajuste em elaboração (uma consulta para cada)
    rascunhos_prorrogacao = set(sessao.scalars(select(ProcessoProrrogacao.contrato_id).where(ProcessoProrrogacao.situacao == "rascunho")))
    reajustes = set(sessao.scalars(select(Reajuste.contrato_id).where(Reajuste.situacao == "rascunho")))
    repactuacoes = set(sessao.scalars(select(Repactuacao.contrato_id).where(Repactuacao.situacao == "rascunho")))
    lista: list[Pendencia] = []
    referencia = hoje()
    # O Financeiro confere as retenções de todos os contratos, mesmo sem integrar a equipe
    financeiro = eh_financeiro(sessao, usuario)
    for contrato in contratos:
        membro = any(d.usuario_id == usuario.id for d in designacoes_vigentes(contrato))
        if not (membro or contrato.criador_id == usuario.id):
            if financeiro:
                for competencia in (c for c in contrato.competencias if "retencao" in etapas_abertas(c) and not _anterior_ao_corte(c)):
                    lista.append(_pendencia(
                        contrato, "retencao", f"{_nome(competencia)}: conferir a retenção de tributos da NF {', '.join(n.numero or str(n.ordem) for n in competencia.notas_fiscais)}",
                        f"/contratos/{contrato.id}/execucao/{competencia.identificador}", competencia.nf_recebida_em or competencia.periodo_fim,
                    ))
            continue
        # Contrato ainda sem competências: a tarefa é completar a base e gerar a execução
        if not contrato.competencias and situacao(contrato) != "encerrado":
            faltas = requisitos(contrato).pendencias
            descricao = "Gerar as competências de execução" + (f" — falta: {faltas[0]}" if faltas else "")
            lista.append(_pendencia(contrato, "base_execucao", descricao, f"/contratos/{contrato.id}", contrato.data_inicio))
        # Competências já encerradas e não concluídas: cada uma gera uma pendência
        for competencia in contrato.competencias:
            if competencia.etapa_atual == "concluida" or referencia <= competencia.periodo_fim or _anterior_ao_corte(competencia):
                continue
            rota = _rota_competencia(contrato, competencia)
            mes = _nome(competencia)
            etapa = competencia.etapa_atual
            # Na medição, enquanto falta a ciência mínima, a pendência de cada integrante é dar ciência;
            # depois dela (uma já basta), a pendência volta a ser a etapa (concluir a medição)
            if (etapa == "medicao" and membro and competencia.medicao_iniciada_em and len(competencia.ciencias) < CIENCIAS_MINIMAS
                    and not any(c.usuario_id == usuario.id for c in competencia.ciencias)):
                lista.append(_pendencia(contrato, "ciencia_medicao", f"{mes}: registrar sua ciência na medição", rota, competencia.periodo_fim))
                continue
            # Na avaliação, com as notas fechadas e sem nenhuma ciência no ateste (uma já basta),
            # a pendência de cada integrante da equipe é dar ciência
            avaliacao: AvaliacaoCompetencia | None = competencia.avaliacao
            if (etapa == "avaliacao" and membro and avaliacao and avaliacao_pronta_para_ciencia(avaliacao)
                    and len(ciencias_ateste(avaliacao)) < CIENCIAS_MINIMAS):
                lista.append(_pendencia(contrato, "ciencia_ateste", f"{mes}: registrar sua ciência no ateste da avaliação", rota, competencia.periodo_fim))
                continue
            # Nos demais casos, a pendência é a etapa atual (com o vencimento do pagamento, se já houver NF)
            vencimento = vencimento_pagamento(competencia)
            prazo = f" · pagamento vence {vencimento:%d/%m/%Y}" if vencimento else ""
            # Depois da NF, retenção, CADIN e checklist correm em paralelo: uma pendência por etapa em aberto
            for aberta in etapas_abertas(competencia):
                sufixo = " (aguardando o Financeiro)" if aberta == "retencao" else ""
                lista.append(_pendencia(contrato, aberta, f"{mes}: {ETAPAS_ROTULO.get(aberta, aberta)}{sufixo}{prazo}", rota,
                                        vencimento or competencia.periodo_fim))
        # Atos em elaboração: prorrogação, reajuste e aditamento/supressão
        if contrato.id in rascunhos_prorrogacao:
            lista.append(_pendencia(contrato, "prorrogacao", "Prorrogação em elaboração", f"/contratos/{contrato.id}/prorrogacao", contrato.data_fim))
        if contrato.id in reajustes:
            lista.append(_pendencia(contrato, "reajuste", "Reajuste em elaboração", f"/contratos/{contrato.id}/reajuste"))
        if contrato.id in repactuacoes:
            lista.append(_pendencia(contrato, "repactuacao", "Repactuação em elaboração", f"/contratos/{contrato.id}/repactuacao"))
        for alteracao in contrato.alteracoes:
            if alteracao.situacao not in ("rascunho", "aguardando_ciencias"):
                continue
            nome = "Aditamento" if alteracao.tipo == "aditamento" else "Supressão"
            rota = f"/contratos/{contrato.id}/{alteracao.tipo}"
            # A pendência de ciência só existe enquanto ninguém deu a ciência mínima (uma já basta)
            if alteracao.situacao == "aguardando_ciencias" and membro and len(alteracao.ciencias) < CIENCIAS_MINIMAS:
                lista.append(_pendencia(contrato, "ciencia_alteracao", f"{nome}: registrar sua ciência", rota))
            else:
                lista.append(_pendencia(contrato, "alteracao", f"{nome} em elaboração", rota))
    # As mais urgentes (data mais antiga) primeiro
    return sorted(lista, key=lambda p: (p.desde or date.max, p.contrato_numero))


def alertas_da_carteira(sessao: Session, contratos: list[Contrato], usuario: Usuario | None = None) -> list[AlertasContrato]:
    """Riscos dos contratos do usuário, agrupados por contrato: vigência, reajuste, empenho, pagamentos e atrasos.

    Só entram os contratos em que ele é criador ou integrante vigente da equipe (todos os riscos). O Financeiro (DOF) que não integra a equipe não vê
    alertas: o que lhe cabe é a tarefa de conferir a retenção de tributos, que chega em "Minhas pendências" e nas notificações quando a competência
    chega a essa etapa. Sem `usuario` (painel executivo) vale a carteira inteira.
    """
    # Uma consulta só para saber quais contratos já têm prorrogação em elaboração
    rascunhos_prorrogacao = set(sessao.scalars(select(ProcessoProrrogacao.contrato_id).where(ProcessoProrrogacao.situacao == "rascunho")))
    referencia = hoje()
    grupos: list[AlertasContrato] = []
    for contrato in contratos:
        # Contratos encerrados ou suspensos não geram alertas
        estado = situacao(contrato)
        if estado in ("encerrado", "suspenso"):
            continue
        integrante = usuario is None or contrato.criador_id == usuario.id or any(d.usuario_id == usuario.id for d in designacoes_vigentes(contrato))
        # Quem não faz parte do contrato não vê os alertas dele (inclusive o Financeiro: a tarefa dele é a retenção, em "Minhas pendências")
        if not integrante:
            continue
        riscos: list[Risco] = []

        def risco(tipo, gravidade, descricao, rota, data=None, valor=None):
            """Acrescenta um risco à lista do contrato em análise."""
            riscos.append(Risco(tipo=tipo, gravidade=gravidade, descricao=descricao, rota=rota, data=data, valor=valor))

        # Vigência: perto do fim, sem prorrogação iniciada ou já sem prorrogação possível
        dias = (contrato.data_fim - referencia).days
        if estado == "a_vencer":
            if meses_disponiveis(contrato) <= 0:
                risco("vigencia_maxima", "alta", f"Vence em {dias} dia(s) e atingiu a vigência máxima: planejar nova contratação",
                      f"/contratos/{contrato.id}", contrato.data_fim)
            elif contrato.id not in rascunhos_prorrogacao:
                risco("a_vencer_sem_prorrogacao", "alta" if dias <= servico_parametros.valor("dias_sem_prorrogacao_alto") else "media",
                      f"Vence em {dias} dia(s) e a prorrogação não foi iniciada", f"/contratos/{contrato.id}/prorrogacao", contrato.data_fim)
        # Reajuste: a partir de 12 meses de contrato, o mês de reajuste deste ano (ou do anterior) precisa ter reajuste aberto
        aniversario = calculos.somar_meses(inicio_original(contrato), 12)
        if referencia >= aniversario:
            mes_reajuste = date(referencia.year, contrato.mes_reajuste, 1)
            if mes_reajuste > referencia:
                mes_reajuste = date(referencia.year - 1, contrato.mes_reajuste, 1)
            if mes_reajuste >= calculos.primeiro_dia(aniversario) and not any(
                r.situacao not in ("cancelado", "sem_efeito") and r.mes_referencia >= mes_reajuste for r in contrato.reajustes
            ):
                risco("reajuste_pendente", "media", f"Mês de reajuste ({mes_reajuste:%m/%Y}) passou sem reajuste aberto",
                      f"/contratos/{contrato.id}/reajuste", mes_reajuste)

        # Empenho: o saldo livre (descontado o comprometido com medições a pagar) cobre a próxima competência a medir?
        reservado = compromissos(contrato)
        livre = sum((n.saldo - reservado.get(n.id, ZERO) for n in contrato.notas_empenho), ZERO)
        a_medir = sorted((c for c in contrato.competencias if c.medicao_concluida_em is None and c.tipo == "regular" and not _anterior_ao_corte(c)), key=lambda c: c.periodo_inicio)
        if a_medir:
            proxima = a_medir[0]
            necessario = total_previsto_na_hora(contrato, proxima)
            if livre < necessario:
                risco("empenho_insuficiente", "alta",
                      f"Saldo livre das NEs ({_moeda(livre)}) não cobre a competência {proxima.numero_competencia} ({_moeda(necessario)})",
                      f"/contratos/{contrato.id}", proxima.periodo_fim, necessario - livre)

        # Pagamentos: NFs com vencimento passado ou próximo
        abertas = [c for c in contrato.competencias if c.etapa_atual != "concluida" and not _anterior_ao_corte(c)]
        for competencia in abertas:
            vencimento = vencimento_pagamento(competencia)
            if vencimento is not None:
                if vencimento < referencia:
                    risco("pagamento_vencido", "alta", f"Pagamento da competência {competencia.numero_competencia} venceu em {vencimento:%d/%m/%Y}",
                          _rota_competencia(contrato, competencia), vencimento)
                elif (vencimento - referencia).days <= servico_parametros.valor("dias_pagamento_vencendo"):
                    risco("pagamento_vencendo", "media", f"Pagamento da competência {competencia.numero_competencia} vence em {vencimento:%d/%m/%Y}",
                          _rota_competencia(contrato, competencia), vencimento)

        # Atrasos: competências encerradas há mais de N dias (parâmetro) sem medição concluída
        dias_atraso = servico_parametros.valor("dias_atraso")
        atrasadas = sorted(
            (c for c in abertas if c.medicao_concluida_em is None and (referencia - _medir_desde(c)).days > dias_atraso),
            key=_medir_desde,
        )
        if atrasadas:
            mais_antiga = atrasadas[0]
            atraso = (referencia - _medir_desde(mais_antiga)).days
            risco("competencias_atrasadas", "alta" if atraso > 2 * dias_atraso else "media",
                  f"{len(atrasadas)} competência(s) sem medição concluída há mais de {dias_atraso} dias "
                  f"(a mais antiga, {mais_antiga.numero_competencia}, há {atraso} dias)",
                  _rota_competencia(contrato, mais_antiga), mais_antiga.periodo_fim)

        # Riscos do contrato em ordem de gravidade e data; o contrato herda a gravidade do pior risco
        if riscos:
            ordem = {"alta": 0, "media": 1}
            riscos.sort(key=lambda r: (ordem[r.gravidade], r.data or date.max))
            grupos.append(
                AlertasContrato(
                    contrato_id=contrato.id, contrato_numero=contrato.numero, contrato_apelido=contrato.apelido,
                    empresa=contrato.empresa.razao_social, gravidade=riscos[0].gravidade, riscos=riscos,
                )
            )
    # Contratos com riscos altos primeiro; depois, os com mais riscos
    return sorted(grupos, key=lambda g: (0 if g.gravidade == "alta" else 1, -len(g.riscos), g.contrato_numero))


def _moeda(valor: Decimal) -> str:
    """Formata o valor em reais no padrão brasileiro (R$ 1.234,56)."""
    return "R$ " + f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def execucao_orcamentaria(contratos: list[Contrato], exercicio: int) -> ExecucaoOrcamentaria:
    """Previsto × medido × pago por mês do exercício, e a situação dos empenhos."""
    # Acumuladores por mês (dia 1); `defaultdict(Decimal)` começa cada mês em zero
    previsto: dict[date, Decimal] = defaultdict(Decimal)
    medido: dict[date, Decimal] = defaultdict(Decimal)
    pago: dict[date, Decimal] = defaultdict(Decimal)
    for contrato in contratos:
        # Previsto: pela previsão orçamentária
        for mes in meses_previstos(contrato):
            if mes.competencia.year == exercicio:
                previsto[mes.competencia] += mes.valor
        # Medido: competências com medição concluída
        for competencia in contrato.competencias:
            if competencia.medicao_concluida_em and competencia.competencia.year == exercicio:
                medido[competencia.competencia] += total_medido(competencia)
        # Pago: débitos lançados nas NEs, no mês da COMPETÊNCIA paga (e não na data do pagamento):
        # a OB de agosto paga em setembro entra na barra de agosto. Estornos entram como negativos.
        mes_da_competencia = {c.id: c.competencia for c in contrato.competencias}
        for nota in contrato.notas_empenho:
            for movimento in nota.movimentos:
                mes = mes_da_competencia.get(movimento.competencia_id)
                if mes is not None and mes.year == exercicio:
                    pago[mes] += movimento.debito
    meses = [date(exercicio, m, 1) for m in range(1, 13)]
    empenhado = sum((n.valor_original for c in contratos for n in c.notas_empenho), ZERO)
    consumido = sum((n.consumido for c in contratos for n in c.notas_empenho), ZERO)
    return ExecucaoOrcamentaria(
        exercicio=exercicio,
        meses=[MesExecucao(competencia=m, previsto=previsto[m], medido=medido[m], pago=pago[m]) for m in meses],
        total_previsto=sum(previsto.values(), ZERO), total_medido=sum(medido.values(), ZERO), total_pago=sum(pago.values(), ZERO),
        empenhado=empenhado, consumido=consumido, saldo_empenho=empenhado - consumido,
    )


def orcamento_da_carteira(contratos: list[Contrato], exercicio: int) -> OrcamentoCarteira:
    """Orçamento executivo somado dos contratos ativos (e a vencer): remanescente, saldo livre, reforços e sobras, com os contratos que pedem ação."""
    from app.services.contratos.servico_orcamento import orcamento_executivo

    # Soma os campos do orçamento executivo de cada contrato ativo e separa os que precisam de reforço dos que têm sobra
    soma = dict.fromkeys(("previsto_concluido", "pago_concluido", "remanescente", "livre", "necessidade", "reforco", "disponivel_cancelar"), ZERO)
    reforcos, sobras = [], []
    for contrato in contratos:
        if situacao(contrato) not in ("ativo", "a_vencer"):
            continue
        o = orcamento_executivo(contrato, exercicio)
        for campo in ("previsto_concluido", "pago_concluido", "remanescente", "livre", "necessidade", "reforco", "disponivel_cancelar"):
            soma[campo] += getattr(o, campo)
        linha = ContratoOrcamento(contrato_id=contrato.id, rotulo=f"{contrato.numero} · {contrato.apelido or contrato.empresa.razao_social}", reforco=o.reforco,
                                  pedir_reforco_ate=o.pedir_reforco_ate, disponivel_cancelar=o.disponivel_cancelar, remanescente=o.remanescente)
        if o.reforco > 0:
            reforcos.append(linha)
        elif o.disponivel_cancelar > 0:
            sobras.append(linha)
    # Reforços: o prazo mais próximo primeiro; sobras: a maior primeiro
    reforcos.sort(key=lambda l: (l.pedir_reforco_ate or date.max, -l.reforco))
    sobras.sort(key=lambda l: -l.disponivel_cancelar)
    return OrcamentoCarteira(exercicio=exercicio, precisam_reforco=reforcos, com_sobra=sobras, **soma)


def numeros(contratos: list[Contrato]) -> NumerosCarteira:
    """Contagens e somas da carteira (ativos inclui os "a vencer")."""
    estados = {c.id: situacao(c) for c in contratos}
    ativos = [c for c in contratos if estados[c.id] in ("ativo", "a_vencer")]
    valores_totais = [totais(c) for c in ativos]
    return NumerosCarteira(
        contratos_ativos=len(ativos), contratos_a_vencer=sum(1 for c in contratos if estados[c.id] == "a_vencer"),
        contratos_encerrados=sum(1 for c in contratos if estados[c.id] == "encerrado"),
        valor_global_ativos=sum((v for _, v in valores_totais), ZERO), base_mensal_ativos=sum((b for b, _ in valores_totais), ZERO),
    )


def _contratos_visiveis(sessao: Session, usuario: Usuario, empresa_id: uuid.UUID | None, contrato_id: uuid.UUID | None) -> tuple[list, list, list]:
    """(todos, meus, filtrados): "meus" é a carteira inteira para o administrador e, para os demais, os contratos em que é criador ou da equipe;
    "filtrados" aplica os filtros de empresa e contrato do topo do painel."""
    todos = carregar_contratos(sessao)
    meus = todos if eh_administrador(sessao, usuario) else [
        c for c in todos if c.criador_id == usuario.id or any(d.usuario_id == usuario.id for d in designacoes_vigentes(c))]
    filtrados = [c for c in meus if (empresa_id is None or c.empresa_id == empresa_id) and (contrato_id is None or c.id == contrato_id)]
    return todos, meus, filtrados


def lista_do_painel(sessao: Session, usuario: Usuario, recorte: str, etapa: str | None, exercicio: int | None, empresa_id: uuid.UUID | None,
                    contrato_id: uuid.UUID | None):
    """Tabela por trás de um elemento do painel, com o mesmo escopo e os mesmos filtros (ver painel_fluxo.lista)."""
    from app.services.contratos import painel_fluxo

    _, _, filtrados = _contratos_visiveis(sessao, usuario, empresa_id, contrato_id)
    return painel_fluxo.lista(filtrados, recorte, etapa, exercicio or hoje().year, hoje())


def montar_painel(sessao: Session, usuario: Usuario, exercicio: int | None, empresa_id: uuid.UUID | None, contrato_id: uuid.UUID | None) -> Painel:
    """Monta o painel inteiro. Os filtros valem para alertas, execução e números, não para as pendências.

    Execução orçamentária, números e opções dos filtros só trazem os contratos do usuário (criador ou integrante vigente da equipe); o administrador de
    Contratos (controle total na ACL) e o SuperRoot veem a carteira inteira.
    """
    todos, meus, filtrados = _contratos_visiveis(sessao, usuario, empresa_id, contrato_id)
    # Opções de empresa do filtro, sem repetição
    empresas = {c.empresa.id: c.empresa.razao_social for c in meus}
    # Blocos de fluxo (indicadores, etapas, gargalos e atenção): ver painel_fluxo.py
    from app.services.contratos import painel_fluxo

    ano, dia = exercicio or hoje().year, hoje()
    execucao, contagens = execucao_orcamentaria(filtrados, ano), numeros(filtrados)
    etapas, gargalos, atencao, totais = painel_fluxo.fluxo(filtrados, ano, dia)
    return Painel(
        hoje=dia,
        atualizado_em=agora_utc(),
        indicadores=painel_fluxo.indicadores(filtrados, execucao, contagens, totais, dia),
        etapas=etapas, gargalos=gargalos, atencao=atencao,
        minhas_pendencias=pendencias_do_usuario(sessao, todos, usuario),
        alertas=alertas_da_carteira(sessao, filtrados, usuario),
        execucao=execucao,
        numeros=contagens,
        orcamento=orcamento_da_carteira(filtrados, ano),
        empresas=[OpcaoFiltro(id=i, rotulo=n) for i, n in sorted(empresas.items(), key=lambda e: e[1].lower())],
        contratos=[OpcaoFiltro(id=c.id, rotulo=f"{c.numero} · {c.apelido or c.empresa.razao_social}")
                   for c in sorted(meus, key=chave_ordem)],
    )



def vigencias_da_carteira(sessao: Session, empresa_id: uuid.UUID | None) -> PainelVigencias:
    """Painel de vigências: uma linha do tempo por contrato vigente, do que vence primeiro ao último.

    Encerrados e suspensos ficam de fora. O filtro de empresa não muda as opções do filtro.
    """
    contratos = list(sessao.scalars(select(Contrato).options(
        selectinload(Contrato.empresa), selectinload(Contrato.prorrogacoes), selectinload(Contrato.vigencias_retroativas), selectinload(Contrato.reajustes),
    )))
    # As opções do filtro de empresa saem de todos os vigentes, antes de aplicar o filtro
    vigentes = [c for c in contratos if situacao(c) in ("ativo", "a_vencer")]
    empresas = {c.empresa.id: c.empresa.razao_social for c in vigentes}
    dia = hoje()
    linhas = [
        VigenciaContratoPainel(
            contrato_id=c.id, numero=c.numero, rotulo=c.apelido or c.empresa.razao_social, empresa=c.empresa.razao_social,
            situacao=situacao(c), data_inicio=c.data_inicio, data_fim=c.data_fim, dias_restantes=(c.data_fim - dia).days,
            data_limite_maxima=calculos.data_limite_maxima(inicio_original(c), c.vigencia_maxima_meses),
            meses_prorrogaveis=max(0, meses_disponiveis(c)),
            vigencias=[VigenciaSegmento(sequencia=v.sequencia, inicio=v.inicio, fim=v.fim) for v in vigencias(c)],
            reajustes=sorted(r.mes_referencia for r in c.reajustes if r.situacao == "concluido"),
        )
        for c in vigentes if empresa_id is None or c.empresa_id == empresa_id
    ]
    return PainelVigencias(
        hoje=dia,
        contratos=sorted(linhas, key=lambda linha: (linha.data_fim, linha.numero)),
        empresas=[OpcaoFiltro(id=i, rotulo=n) for i, n in sorted(empresas.items(), key=lambda e: e[1].lower())],
    )
