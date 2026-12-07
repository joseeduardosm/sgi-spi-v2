# Criado por José Eduardo Santana Martins
# Este arquivo serve para aplicar as regras de geração e das etapas 1 a 7 das competências.
"""Competências de execução: geração, etapas 1 a 7, avaliação dos serviços e reabertura.

Etapas: 1 medição → 2 avaliação (se houver formulário) → 3 nota fiscal → 4 CADIN → 5 checklist →
6 consolidado → 7 ordem bancária → concluída. Etapas futuras ficam bloqueadas; as passadas, só
para consulta. A situação exibida (pendente/disponível/em andamento/concluída) não é gravada.

Padrão das funções de escrita: carregar o contrato → conferir permissão (`exigir_edicao`) →
carregar a competência → conferir a etapa aberta → validar → gravar → auditar → commit.
Qualquer regra violada levanta `ErroRegraContrato`, e a transação é desfeita pela rota.
"""

import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import BinaryIO

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.services.acl_acoes import ACAO_LANCAR_OB
from app.services.contratos import servico_parametros
from app.services.tarefas.descricao import texto_da_descricao
from app.core.banco import agora_utc
from app.models.anexo import Anexo
from app.models.contratos import (
    ModeloGlobal,
    DespesaVariavel,
    NotaFiscalCompetencia,
    ETAPAS,
    AbatimentoReajuste,
    AvaliacaoCompetencia,
    CienciaMedicao,
    Competencia,
    ConsultaCadin,
    Contrato,
    ItemMedicao,
    MemoriaMedicao,
    MovimentoNotaEmpenho,
    NotaEmpenho,
    SelecaoNotaEmpenho,
)
from app.models.contratos.execucao import ETAPAS_PARALELAS, TIPOS_DIFERENCA, DocumentoMensal, QuantidadeMesParcialItem
from app.models.usuario import Usuario
from app.schemas.contratos.execucao import (
    ObSigeoSugerida,
    Contestacao,
    ConferenciaNota,
    DescontoReajuste,
    DetalheCompetencia,
    EmailMedicao,
    GlosaDoPeriodo,
    GravacaoAvaliacaoGestor,
    GravacaoAvaliacaoInicial,
    GravacaoMedicao,
    GrupoCompetencias,
    LeituraArquivo,
    LeituraAvaliacao,
    LeituraCiencia,
    OcorrenciaAvaliacao,
    LeituraConsultaCadin,
    LeituraDocumentoMensal,
    LeituraCargaHistorica,
    LeituraRecusa,
    NotaRecusada,
    SugestaoOutroContrato,
    LeituraImpactoItem,
    LeituraItemMedicao,
    LeituraMemoria,
    LeituraDespesaVariavel,
    LeituraNotaFiscal,
    LeituraRetencao,
    NotaSelecionada,
    PainelExecucao,
    Reabertura,
    Requisitos,
    RespostaAvaliacao,
    ResumoCompetencia,
)
from app.services import calendario_util, servico_acl, servico_anexos
from app.services.contratos import avisos, calculos, despacho_documento, documentos_execucao, leitor_nota_xml, servico_autenticacao, servico_diario, servico_retencao, valores
from app.services.contratos.erros import ErroRegraContrato, FaltaSaldoNotaEmpenho, MedicaoAcimaDoObjeto, RegistroNaoEncontrado, SemPermissaoContrato
from app.services.contratos.servico_configuracao_execucao import (
    _nome_chave,
    checklist_ativo,
    formulario_ativo,
    puxar_checklist,
    reaproveitar_validos,
)
from app.services.contratos.servico_contratos import (
    designacoes_vigentes,
    eh_administrador,
    exigir_edicao,
    hoje,
    pode_dar_ciencia,
    papel_para_ciencia,
    obter_contrato,
    pode_editar,
    vigencias,
)
from app.services.contratos.servico_orcamento import apontamentos_da_vigencia, movimentos_em_ordem, previsao_salva_em_todas
from app.services.servico_auditoria import auditar

ZERO = Decimal(0)
# Mínimo de ciências da equipe para avançar a etapa (medição e alteração): uma ciência já basta
CIENCIAS_MINIMAS = 1
# Constantes de apoio: 100 (para percentuais) e a precisão de 4 casas das quantidades
CEM = Decimal(100)
QUATRO_CASAS = Decimal("0.0001")


# ---------------------------------------------------------------------------------------------
# Consultas auxiliares
# ---------------------------------------------------------------------------------------------

def _carregar_competencia(sessao: Session, contrato: Contrato, competencia_id: uuid.UUID) -> Competencia:
    """Competência do contrato com todos os registros filhos carregados, ou 404."""
    # A condição com o contrato impede abrir a competência de outro contrato pela URL
    competencia = sessao.scalar(
        select(Competencia)
        .where(Competencia.id == competencia_id, Competencia.contrato_id == contrato.id)
        .options(
            selectinload(Competencia.itens),
            selectinload(Competencia.notas),
            selectinload(Competencia.recusas),
            selectinload(Competencia.ciencias),
            selectinload(Competencia.memorias).selectinload(MemoriaMedicao.anexo),
            selectinload(Competencia.consultas_cadin),
            selectinload(Competencia.documentos),
            selectinload(Competencia.avaliacao),
            selectinload(Competencia.abatimentos_reajuste).selectinload(AbatimentoReajuste.reajuste),
            selectinload(Competencia.abatimentos_reajuste).selectinload(AbatimentoReajuste.repactuacao),
        )
    )
    if competencia is None:
        raise RegistroNaoEncontrado("Competência")
    return competencia


def tem_avaliacao(competencia: Competencia) -> bool:
    """A competência tem (ou terá) a etapa de avaliação.

    A avaliação é copiada do formulário ativo ao concluir a medição (`puxar_avaliacao`). Até lá, a etapa existe se a competência
    regular ainda está na medição e há formulário ativo; depois, se a avaliação foi criada.
    """
    if competencia.avaliacao is not None:
        return True
    return competencia.tipo in ("regular", "adicional") and competencia.etapa_atual == "medicao" and formulario_ativo(competencia.contrato) is not None


def puxar_avaliacao(sessao: Session, contrato: Contrato, competencia: Competencia) -> None:
    """Início da avaliação: a competência copia o formulário ATIVO agora (sem formulário ativo, uma cópia antiga é mantida)."""
    formulario = formulario_ativo(contrato)
    if formulario is None:
        return
    competencia.avaliacao = None
    # A exclusão precisa ir ao banco antes da nova linha (há uma avaliação por competência)
    sessao.flush()
    competencia.avaliacao = AvaliacaoCompetencia(formulario_id=formulario.id, definicao=formulario.definicao)


def corte_global_de_alertas() -> date:
    """Pendências e alertas de execução (competências) anteriores a esta data foram "limpos": não aparecem em "Minhas pendências",
    nos alertas da carteira nem geram mais avisos de atraso. Parâmetro de Contratos (`corte_alertas_a_partir_de`)."""
    return servico_parametros.valor("corte_alertas_a_partir_de")


def corte_do_contrato(contrato: Contrato | None) -> date:
    """Corte de alertas de um contrato: o maior entre o global e a data "Desconsiderar alertas a partir de" do contrato, se houver."""
    global_ = corte_global_de_alertas()
    return max(global_, contrato.alertas_a_partir_de) if contrato is not None and contrato.alertas_a_partir_de else global_


def anterior_ao_corte(competencia: Competencia) -> bool:
    """Competência anterior ao corte de alertas: a pendência dela não é cobrada (ver `corte_do_contrato`)."""
    desde = competencia.periodo_fim if competencia.tipo == "regular" else competencia.criado_em.date()
    return desde < corte_do_contrato(competencia.contrato)


# Em competência anterior ao corte de alertas (execução retroativa) só valem medição, avaliação (quando houver), nota fiscal e OB
ETAPAS_DISPENSADAS_NA_RETROATIVA = ("retencao", "checklist", "cadin", "consolidado")

# Competências de diferença de reajuste/repactuação só têm medição + nota fiscal + OB (sem retenção, checklist, CADIN nem consolidado)
ETAPAS_DISPENSADAS_NA_DIFERENCA = ("retencao", "checklist", "cadin", "consolidado")


def e_retroativa(competencia: Competencia) -> bool:
    """Competência anterior ao corte de alertas que ainda não passou por retenção, checklist, CADIN ou consolidado.

    Elas seguem um caminho curto (medição → avaliação, se houver → nota fiscal → OB) e não geram e-mails nem avisos.
    Quem já passou por alguma etapa dispensada (ou está nela) mantém o fluxo completo, para não esconder dados já gravados."""
    return (anterior_ao_corte(competencia) and competencia.etapa_atual not in ETAPAS_DISPENSADAS_NA_RETROATIVA
            and competencia.retencao_concluida_em is None and competencia.checklist_concluido_em is None
            and competencia.cadin_concluido_em is None and competencia.consolidado_em is None)


def etapas_da_competencia(competencia: Competencia) -> list[str]:
    """Etapas desta competência em ordem (sem "avaliacao" quando não há formulário; sem as dispensadas nas retroativas ou de diferença)."""
    retroativa = e_retroativa(competencia)
    diferenca = competencia.tipo in TIPOS_DIFERENCA
    return [e for e in ETAPAS
            if (e != "avaliacao" or tem_avaliacao(competencia))
            and not (retroativa and e in ETAPAS_DISPENSADAS_NA_RETROATIVA)
            and not (diferenca and e in ETAPAS_DISPENSADAS_NA_DIFERENCA)]


def proxima_etapa(competencia: Competencia, etapa: str) -> str:
    """Etapa seguinte a `etapa` nesta competência."""
    etapas = etapas_da_competencia(competencia)
    return etapas[etapas.index(etapa) + 1]


def subtotal_item(item: ItemMedicao) -> Decimal:
    """Valor do item na medição: quantidade medida × preço, arredondado, mais o acerto de centavos lançado."""
    return calculos.arredondar(item.quantidade_medida * item.valor_unitario) + (item.acerto or ZERO)


def total_medido(competencia: Competencia) -> Decimal:
    """Total medido: a **soma dos subtotais dos itens**, cada um arredondado em centavos mais o acerto lançado.

    É o que a tela da medição e o PDF mostram linha a linha; arredondar só a soma faria o total divergir das linhas em centavos.
    """
    return sum((subtotal_item(i) for i in competencia.itens), ZERO)


def subtotal_medicao(competencia: Competencia) -> Decimal:
    """Subtotal dos itens que não são despesas variáveis (soma dos subtotais de cada item)."""
    return sum((subtotal_item(i) for i in competencia.itens if not i.despesa_variavel), ZERO)


def subtotal_despesas_variaveis(competencia: Competencia) -> Decimal:
    """Subtotal dos itens marcados como despesas variáveis (soma dos subtotais de cada item)."""
    return sum((subtotal_item(i) for i in competencia.itens if i.despesa_variavel), ZERO)


def tem_despesas_variaveis(competencia: Competencia) -> bool:
    return any(i.despesa_variavel for i in competencia.itens)


def total_despesas_juntadas(competencia: Competencia) -> Decimal:
    """Soma dos valores das notas de débito, recibos e outros documentos de despesas variáveis juntados."""
    return calculos.arredondar(sum((d.valor for d in competencia.despesas_variaveis), ZERO))


def desconto_reajuste(competencia: Competencia) -> Decimal:
    """Crédito de desconto de reajuste abatido nesta competência (soma dos abatimentos)."""
    return calculos.arredondar(sum((a.valor for a in competencia.abatimentos_reajuste), ZERO))


def valor_autorizado_bruto(competencia: Competencia) -> Decimal:
    """Total medido × % liberado pela avaliação, antes do desconto de reajuste."""
    return calculos.arredondar(total_medido(competencia) * percentual_liberado(competencia) / CEM)


def valor_autorizado(competencia: Competencia) -> Decimal:
    """Valor autorizado para a NF: medido × % liberado − desconto de reajuste (nunca negativo)."""
    return max(ZERO, valor_autorizado_bruto(competencia) - desconto_reajuste(competencia))


def valor_a_pagar(competencia: Competencia) -> Decimal:
    """Valor que a Ordem Bancária debita nas NEs apontadas.

    Com a nota fiscal concluída: a soma dos valores brutos de todas as notas mais os documentos de despesas variáveis. Antes disso, a estimativa é
    o valor autorizado da medição (medido × % liberado pela avaliação − desconto de reajuste).
    """
    if competencia.nf_concluida_em is not None and competencia.notas_fiscais:
        return calculos.arredondar(total_bruto_notas(competencia) + total_despesas_juntadas(competencia))
    return valor_autorizado(competencia)


def vencimento_pagamento(competencia: Competencia) -> date | None:
    """Vencimento do pagamento: data de recebimento da NF + prazo em dias corridos (vazio até a NF ser juntada)."""
    if competencia.nf_recebida_em and competencia.prazo_pagamento_dias:
        return competencia.nf_recebida_em + timedelta(days=competencia.prazo_pagamento_dias)
    return None


def prazo_nota_fiscal(competencia: Competencia) -> datetime | None:
    """Limite para a NF, só enquanto ela não foi juntada (juntar a nota encerra o prazo).

    Com o prazo de contestação definido (comunicação única), é o fim do último dia útil dele. Competências enviadas antes dessa regra
    seguem com conclusão da medição + o prazo da NF (parâmetro, 48 h de início)."""
    if competencia.medicao_concluida_em is None or competencia.nf_concluida_em is not None:
        return None
    if competencia.contestacao_limite_em is not None:
        return _com_fuso(competencia.contestacao_limite_em)
    return competencia.medicao_concluida_em + timedelta(hours=servico_parametros.valor("prazo_nota_fiscal_horas"))


def pacote_da_medicao_pronto(competencia: Competencia) -> bool:
    """Medição concluída e, quando há avaliação de qualidade, avaliação finalizada pela equipe (relatório gerado com a ciência do ateste).

    Só então o valor a faturar está definido e o e-mail único pode sair. A via assinada pela contratada volta depois e só conclui a etapa."""
    if competencia.medicao_concluida_em is None:
        return False
    return not tem_avaliacao(competencia) or (competencia.avaliacao is not None and competencia.avaliacao.pdf_gerado_anexo_id is not None)


def fim_do_dia(dia: date) -> datetime:
    """Último instante do dia no horário de Brasília (o prazo de contestação vale até o fim do último dia útil)."""
    return datetime.combine(dia, time(23, 59, 59), tzinfo=documentos_execucao.FUSO_SAO_PAULO)


def calcular_limite_contestacao(sessao: Session, inicio: datetime, dias_uteis: int) -> datetime:
    """Fim do N-ésimo dia útil depois do dia do e-mail (fins de semana e feriados do RH não contam)."""
    base = inicio.astimezone(documentos_execucao.FUSO_SAO_PAULO).date()
    return fim_do_dia(calendario_util.somar_uteis(base, dias_uteis, calendario_util.feriados_cadastrados(sessao)))


def total_bruto_notas(competencia: Competencia) -> Decimal:
    """Soma dos valores brutos das notas fiscais juntadas."""
    return calculos.arredondar(sum((n.valor_bruto or ZERO for n in competencia.notas_fiscais), ZERO))


# ---------------------------------------------------------------------------------------------
# Crédito de desconto de reajuste/repactuação: fica no fundo do contrato até o gestor aplicá-lo numa medição
# ---------------------------------------------------------------------------------------------

def registrar_credito_reajuste(sessao: Session, contrato: Contrato, reajuste, valor: Decimal, repactuacao=None, diferenca_manual=None) -> AbatimentoReajuste:
    """Crédito de um desconto retroativo (de um reajuste ou de uma repactuação, calculado ou informado à mão).

    Nasce no **fundo** do contrato (sem competência): nunca é abatido sozinho; o gestor o aplica numa medição (`aplicar_credito`)."""
    abatimento = AbatimentoReajuste(contrato_id=contrato.id, reajuste_id=reajuste.id if reajuste else None,
                                    repactuacao_id=repactuacao.id if repactuacao else None, valor=valor, competencia=None,
                                    diferenca_manual_id=diferenca_manual.id if diferenca_manual is not None else None, criado_em=agora_utc())
    sessao.add(abatimento)
    return abatimento


def leitura_credito(abatimento: AbatimentoReajuste) -> DescontoReajuste:
    """Crédito no formato da tela: origem, valor e, se veio de diferença manual, a observação."""
    manual = abatimento.diferenca_manual
    return DescontoReajuste(id=abatimento.id, reajuste_id=abatimento.reajuste_id, repactuacao_id=abatimento.repactuacao_id,
                            mes_referencia=abatimento.mes_referencia_origem, rotulo=abatimento.rotulo_origem, manual=abatimento.diferenca_manual_id is not None,
                            observacao=manual.texto_observacao if manual is not None else "", valor=abatimento.valor)


def creditos_no_fundo(sessao: Session, contrato: Contrato) -> list[AbatimentoReajuste]:
    """Créditos ainda não aplicados em nenhuma medição (o fundo do contrato), do mais antigo para o mais recente."""
    return list(sessao.scalars(
        select(AbatimentoReajuste)
        .where(AbatimentoReajuste.contrato_id == contrato.id, AbatimentoReajuste.competencia_id.is_(None), AbatimentoReajuste.valor > 0)
        .order_by(AbatimentoReajuste.criado_em)
    ))


def _exigir_medicao_para_credito(competencia: Competencia) -> None:
    """Crédito só entra ou sai de medição regular ou adicional ainda aberta (depois de concluída, o valor autorizado fica fixo)."""
    if competencia.tipo not in ("regular", "adicional"):
        raise ErroRegraContrato("O crédito só pode ser aplicado numa medição regular ou adicional.")
    _exigir_etapa(competencia, "medicao", "A medição")


def aplicar_credito(sessao: Session, contrato_id: uuid.UUID, competencia_id: uuid.UUID, abatimento_id: uuid.UUID, autor: Usuario) -> None:
    """O gestor aplica um crédito do fundo, **inteiro**, nesta medição (cada crédito é independente dos outros).

    Se o crédito passar do valor da medição, a sobra volta ao fundo na conclusão da medição (`ajustar_abatimentos`).
    Muda o valor autorizado: as ciências já registradas deixam de valer."""
    contrato = obter_contrato(sessao, contrato_id)
    exigir_edicao(sessao, contrato, autor)
    competencia = _carregar_competencia(sessao, contrato, competencia_id)
    _exigir_medicao_para_credito(competencia)
    abatimento = sessao.get(AbatimentoReajuste, abatimento_id)
    if abatimento is None or abatimento.contrato_id != contrato.id:
        raise RegistroNaoEncontrado("Crédito")
    if abatimento.competencia_id is not None:
        raise ErroRegraContrato("Este crédito já está aplicado numa medição.")
    if abatimento.valor <= 0:
        raise ErroRegraContrato("Este crédito não tem saldo.")
    abatimento.competencia = competencia
    if competencia.ciencias:
        competencia.ciencias.clear()
    _auditar(sessao, autor, "contrato.execucao.credito.aplicar", contrato, competencia, credito=abatimento.rotulo_origem, valor=abatimento.valor)
    sessao.commit()


def retirar_credito(sessao: Session, contrato_id: uuid.UUID, competencia_id: uuid.UUID, abatimento_id: uuid.UUID, autor: Usuario) -> None:
    """Devolve ao fundo um crédito aplicado nesta medição ainda aberta."""
    contrato = obter_contrato(sessao, contrato_id)
    exigir_edicao(sessao, contrato, autor)
    competencia = _carregar_competencia(sessao, contrato, competencia_id)
    _exigir_medicao_para_credito(competencia)
    abatimento = next((a for a in competencia.abatimentos_reajuste if a.id == abatimento_id), None)
    if abatimento is None:
        raise RegistroNaoEncontrado("Crédito")
    competencia.abatimentos_reajuste.remove(abatimento)
    abatimento.competencia = None
    if competencia.ciencias:
        competencia.ciencias.clear()
    _auditar(sessao, autor, "contrato.execucao.credito.retirar", contrato, competencia, credito=abatimento.rotulo_origem, valor=abatimento.valor)
    sessao.commit()


def ajustar_abatimentos(sessao: Session, contrato: Contrato, competencia: Competencia) -> None:
    """Se o crédito aplicado passar do valor autorizado bruto, a sobra volta ao fundo do contrato.

    Chamado ao concluir a medição e a avaliação (quando o % liberado fica definitivo). O abatimento
    reduzido continua na competência (mesmo zerado) e a sobra (no fundo, sem competência) aponta para
    ele em `origem_id`, para que uma reabertura da medição possa devolvê-la (`recolher_sobras`).
    """
    excesso = desconto_reajuste(competencia) - valor_autorizado_bruto(competencia)
    if excesso <= 0:
        return
    destino = None  # a sobra volta ao fundo: o gestor decide se e onde aplicá-la
    # Reduz os abatimentos mais recentes primeiro
    for abatimento in reversed(list(competencia.abatimentos_reajuste)):
        parte = min(excesso, abatimento.valor)
        if parte <= 0:
            continue
        abatimento.valor -= parte
        sessao.add(AbatimentoReajuste(contrato_id=contrato.id, reajuste_id=abatimento.reajuste_id, repactuacao_id=abatimento.repactuacao_id, origem_id=abatimento.id,
                                      diferenca_manual_id=abatimento.diferenca_manual_id, valor=parte, competencia=destino, criado_em=agora_utc()))
        excesso -= parte
        if excesso <= 0:
            break


def recolher_sobras(sessao: Session, competencia: Competencia) -> None:
    """Reabertura da medição: as sobras ainda não usadas voltam ao abatimento de origem."""
    ids = [a.id for a in competencia.abatimentos_reajuste]
    if not ids:
        return
    origens = {a.id: a for a in competencia.abatimentos_reajuste}
    for sobra in list(sessao.scalars(select(AbatimentoReajuste).where(AbatimentoReajuste.origem_id.in_(ids)))):
        # Sobra já abatida numa medição concluída fica onde está
        if sobra.competencia is not None and sobra.competencia.medicao_concluida_em is not None:
            continue
        origens[sobra.origem_id].valor += sobra.valor
        if sobra.competencia is not None:
            sobra.competencia.abatimentos_reajuste.remove(sobra)
        sessao.delete(sobra)


def compromissos(contrato: Contrato, exceto: uuid.UUID | None = None) -> dict[uuid.UUID, Decimal]:
    """Saldo reservado em cada NE pelas competências com medição concluída e ainda não pagas.

    As competências são percorridas em ordem de período e cada uma consome as suas NEs na ordem
    apontada, como fará a Ordem Bancária. `exceto` ignora a competência em edição.
    """
    # Saldo ainda livre e valor reservado em cada NE do contrato
    livre = {n.id: n.saldo for n in contrato.notas_empenho}
    reservado: dict[uuid.UUID, Decimal] = {n.id: ZERO for n in contrato.notas_empenho}
    # Competências medidas e ainda não pagas, em ordem cronológica
    pendentes = sorted(
        (c for c in contrato.competencias if c.medicao_concluida_em is not None and c.etapa_atual != "concluida" and c.id != exceto),
        key=lambda c: (c.periodo_inicio, c.tipo),
    )
    for competencia in pendentes:
        restante = valor_a_pagar(competencia)
        for selecao in competencia.notas:
            if restante <= 0:
                break
            # Cada NE contribui com o que ainda tiver de livre, até cobrir o valor da competência
            parcela = min(max(livre.get(selecao.nota_id, ZERO), ZERO), restante)
            if parcela > 0:
                livre[selecao.nota_id] -= parcela
                reservado[selecao.nota_id] += parcela
                restante -= parcela
    return reservado


def situacao_competencia(competencia: Competencia) -> str:
    """Situação exibida na lista: concluída, pendente (período não acabou), em andamento ou disponível."""
    if competencia.etapa_atual == "concluida":
        return "concluida"
    if not _liberada(competencia):
        return "pendente"
    if competencia.medicao_iniciada_em is not None or competencia.etapa_atual != "medicao":
        return "em_andamento"
    return "disponivel"


# Coluna que marca a conclusão de cada etapa paralela
CONCLUSAO_PARALELA = {"retencao": "retencao_concluida_em", "cadin": "cadin_concluido_em", "checklist": "checklist_concluido_em"}


def etapas_abertas(competencia: Competencia) -> list[str]:
    """Etapas que aceitam gravação agora. Depois da NF, retenção e checklist ficam abertos juntos; o CADIN só abre com todas as anteriores prontas."""
    if competencia.etapa_atual in ETAPAS_PARALELAS:
        return [e for e in ETAPAS_PARALELAS if getattr(competencia, CONCLUSAO_PARALELA[e]) is None]
    return [] if competencia.etapa_atual == "concluida" else [competencia.etapa_atual]


def etapas_concluidas(competencia: Competencia) -> list[str]:
    """Etapas já concluídas (retenção e checklist pela data de conclusão enquanto estão abertos; as demais pela posição)."""
    etapas = etapas_da_competencia(competencia)
    atual = etapas.index(competencia.etapa_atual)
    concluidas = []
    for indice, etapa in enumerate(etapas):
        if etapa == "concluida":
            continue
        if etapa in ETAPAS_PARALELAS and competencia.etapa_atual in ETAPAS_PARALELAS:
            feita = getattr(competencia, CONCLUSAO_PARALELA[etapa]) is not None
        else:
            feita = indice < atual
        if feita:
            concluidas.append(etapa)
    return concluidas


def concluir_etapa_paralela(competencia: Competencia, etapa: str) -> None:
    """Marca retenção ou checklist como concluído; com os dois prontos libera o CADIN (a última etapa antes do documento consolidado)."""
    setattr(competencia, CONCLUSAO_PARALELA[etapa], agora_utc())
    pendentes = [e for e in ETAPAS_PARALELAS if getattr(competencia, CONCLUSAO_PARALELA[e]) is None]
    if pendentes:
        competencia.etapa_atual = pendentes[0]
    else:
        competencia.etapa_atual = "cadin" if competencia.cadin_concluido_em is None else "consolidado"


def _exigir_etapa(competencia: Competencia, etapa: str, descricao: str) -> None:
    """Levanta erro se `etapa` não estiver aberta na competência."""
    if etapa not in etapas_abertas(competencia):
        situacao = "já foi concluída" if etapa in etapas_concluidas(competencia) else "não está aberta"
        raise ErroRegraContrato(f"{descricao} {situacao} nesta competência (etapa atual: {competencia.etapa_atual}).")


def _liberada(competencia: Competencia) -> bool:
    """A medição só é liberada depois do fim do período, exceto nos contratos com "Liberar todas as competências"."""
    return competencia.tipo == "adicional" or competencia.contrato.liberar_todas_competencias or hoje() > competencia.periodo_fim


def _exigir_liberada(competencia: Competencia) -> None:
    """Só libera a medição depois do fim do período (não se mede um mês que ainda não acabou), salvo "Liberar todas as competências"."""
    if not _liberada(competencia):
        raise ErroRegraContrato(f"A medição será liberada após o encerramento do período ({competencia.periodo_fim:%d/%m/%Y}).")


def _papel_do_usuario(contrato: Contrato, usuario: Usuario) -> str | None:
    """Papel do usuário na equipe vigente (ex.: "gestor"), ou None se não fizer parte."""
    designacao = next((d for d in designacoes_vigentes(contrato) if d.usuario_id == usuario.id), None)
    return designacao.papel if designacao else None


def _nome(usuario: Usuario) -> str:
    """Nome de exibição do usuário."""
    return usuario.nome_completo or usuario.login


def pode_reemitir_medicao(competencia: Competencia) -> bool:
    """Reemissão (contestação aceita) ou repetição de um envio que falhou: só com o pacote pronto, o e-mail já tentado e a nota fiscal ainda não juntada."""
    return (
        pacote_da_medicao_pronto(competencia) and competencia.email_medicao_enviado_em is not None
        and competencia.nf_concluida_em is None and competencia.etapa_atual != "concluida"
    )


def _com_fuso(momento: datetime) -> datetime:
    """O SQLite (testes) devolve datas sem fuso, que são UTC; o PostgreSQL já devolve com fuso."""
    return momento if momento.tzinfo else momento.replace(tzinfo=timezone.utc)


def _contestacao(sessao: Session, competencia: Competencia) -> Contestacao | None:
    """Prazo de contestação em andamento, vencido ou encerrado pela nota fiscal (nulo antes do e-mail único ou quando o envio falhou)."""
    if competencia.contestacao_limite_em is None or competencia.contestacao_inicio_em is None or not competencia.prazo_contestacao_dias:
        return None
    fuso = documentos_execucao.FUSO_SAO_PAULO
    feriados = calendario_util.feriados_cadastrados(sessao)
    inicio = _com_fuso(competencia.contestacao_inicio_em).astimezone(fuso).date()
    total = competencia.prazo_contestacao_dias
    encerrada = _com_fuso(competencia.nf_concluida_em) if competencia.nf_concluida_em else None
    referencia = (encerrada or agora_utc()).astimezone(fuso).date()
    decorridos = min(total, calendario_util.uteis_entre(inicio, referencia, feriados))
    vencido = encerrada is None and agora_utc() > _com_fuso(competencia.contestacao_limite_em)
    situacao = "encerrado" if encerrada else "vencido" if vencido else "aberto"
    if situacao == "vencido":
        decorridos = total
    return Contestacao(
        prazo_dias=total, inicio_em=_com_fuso(competencia.contestacao_inicio_em), limite_em=_com_fuso(competencia.contestacao_limite_em), situacao=situacao,
        encerrada_em=encerrada, dias_uteis_decorridos=decorridos, dias_uteis_restantes=0 if situacao != "aberto" else max(0, total - decorridos),
        percentual=round(100 * decorridos / total), documento_executivo=_arquivo(competencia.documento_executivo_anexo),
        documento_executivo_versao=competencia.documento_executivo_versao,
    )


def _arquivo(anexo: Anexo | None) -> LeituraArquivo | None:
    """Converte um anexo no formato de leitura da API (ou None)."""
    if anexo is None:
        return None
    return LeituraArquivo(anexo_id=anexo.id, nome=anexo.nome_original, tamanho=anexo.tamanho, enviado_em=anexo.criado_em)


def _recusa(recusa, anexos: dict) -> LeituraRecusa:
    """Recusa no formato da API, com os arquivos das notas recusadas e o PDF da recusa."""
    def arq(valor):
        return _arquivo(anexos.get(uuid.UUID(valor))) if valor else None

    return LeituraRecusa(
        id=recusa.id, ordem=recusa.ordem, justificativa=recusa.justificativa, recusada_por_nome=recusa.recusada_por_nome, recusada_em=recusa.recusada_em,
        notas=[NotaRecusada(rotulo=n.get("rotulo") or n.get("numero") or "Nota fiscal", numero=n.get("numero"), valor_bruto=n.get("valor_bruto"),
                            chave=n.get("chave"), arquivo=arq(n.get("anexo_id")), xml=arq(n.get("xml_anexo_id"))) for n in recusa.notas],
        pdf=_arquivo(anexos.get(recusa.pdf_anexo_id)),
        email=EmailMedicao(enviado_em=recusa.email_enviado_em, ok=recusa.email_ok, destinatarios=recusa.email_destinatarios or [], erro=recusa.email_erro),
    )


def _auditar(sessao: Session, autor: Usuario, acao: str, contrato: Contrato, competencia: Competencia, **dados) -> None:
    """Registra a operação na auditoria, identificando contrato e competência."""
    auditar(sessao, autor.login, acao, f"Contrato {contrato.numero} · {competencia.numero_competencia}", autor_id=autor.id,
            alvo_tipo="contrato", alvo_id=contrato.id, dados={"competencia": competencia.competencia, **dados})
    sincronizar_tarefas(sessao, competencia, autor)


def sincronizar_tarefas(sessao: Session, competencia: Competencia, autor: Usuario) -> None:
    """Depois de uma ação na competência, leva as tarefas dela no Módulo Tarefas ao estado novo (nunca derruba a ação: falha vira log)."""
    from app.services.contratos import servico_tarefas_contratos

    servico_tarefas_contratos.sincronizar_seguro(sessao, competencia, autor)


# ---------------------------------------------------------------------------------------------
# Geração
# ---------------------------------------------------------------------------------------------

def requisitos(contrato: Contrato) -> Requisitos:
    """Confere o que falta para gerar as competências; cada pendência vira uma frase para a tela."""
    pendencias = []
    if not contrato.itens:
        pendencias.append("Cadastre ao menos um item financeiro.")
    if not designacoes_vigentes(contrato):
        pendencias.append("Designe ao menos um integrante da equipe de gestão e fiscalização.")
    if not previsao_salva_em_todas(contrato):
        pendencias.append("Salve a previsão orçamentária de cada vigência (há itens sob demanda).")
    if checklist_ativo(contrato) is None:
        pendencias.append("Ative um checklist de documentos mensais.")
    if not any(n.saldo > 0 for n in contrato.notas_empenho):
        pendencias.append("Cadastre ao menos uma Nota de Empenho com saldo.")
    return Requisitos(prontos=not pendencias, pendencias=pendencias)


def _rotulo_do_trecho(trecho: valores.TrechoCompetencia, precos: list[Decimal], n: int) -> str:
    """Texto do trecho de um item ("01/09 a 19/09/2026 · preço anterior"): o sufixo só aparece quando o preço muda entre trechos."""
    base = f"{trecho.inicio:%d/%m} a {trecho.fim:%d/%m/%Y}"
    if n > 0 and precos[n] != precos[n - 1]:
        return f"{base} · preço reajustado"
    if n + 1 < len(precos) and precos[n] != precos[n + 1]:
        return f"{base} · preço anterior"
    return base


def itens_previstos(contrato: Contrato, periodo: calculos.PeriodoExecucao, itens_do_contrato=None,
                    overrides_parciais: dict[tuple, "Decimal"] | None = None) -> list[ItemMedicao]:
    """Fotografia dos itens na competência: preço vigente e quantidade prevista (pró-rata por item).

    A competência é cortada em trechos nas viradas (mudança de vigência ou data de efeito de reajuste). Sem virada, uma linha por item.
    Com virada, o item entra uma vez por trecho, com o preço do trecho; o mês cortado é pago pelos dias de cada parte (todos os itens,
    inclusive os "sempre integral"). Fora dele, vale a regra de sempre: pró-rata nos meses parciais para quem usa; mês cheio para os demais.

    `itens_do_contrato` permite calcular com itens alternativos (a prévia de uma correção usa cópias com os valores propostos, sem tocar no cadastro).
    `overrides_parciais` é um dict {(item_id, competencia): quantidade_manual} para meses parciais definidos pelo fiscal.
    """
    trechos = valores.trechos_da_competencia(contrato, periodo)
    dividido = len(trechos) > 1
    partes_por_mes: dict = {}
    for trecho in trechos:
        for parte in trecho.partes:
            partes_por_mes.setdefault(parte.competencia, []).append(parte)
    apontados_por_vigencia: dict = {}

    def apontados(sequencia: int) -> dict:
        if sequencia not in apontados_por_vigencia:
            apontados_por_vigencia[sequencia] = apontamentos_da_vigencia(contrato, sequencia)
        return apontados_por_vigencia[sequencia]

    itens = []
    for item in (contrato.itens if itens_do_contrato is None else itens_do_contrato):
        precos = [valores.preco_em(contrato, item, t.inicio) for t in trechos]
        for n, trecho in enumerate(trechos):
            quantidade, fator = ZERO, ZERO
            for parte in trecho.partes:
                irmas = partes_por_mes[parte.competencia]
                if item.tipo == "continuo":
                    # Override de mês parcial: o fiscal definiu a quantidade exata; ignora o cálculo automático
                    override = (overrides_parciais or {}).get((item.id, parte.competencia))
                    if override is not None:
                        quantidade += override
                        f = Decimal(1)  # fator simbólico — o override já é a quantidade final
                    else:
                        # Mês cortado: pelos dias da parte; senão, pró-rata (se o item usar) ou mês cheio
                        f = parte.fator if (len(irmas) > 1 or item.calcula_pro_rata) else Decimal(1)
                        quantidade += valores.quantidade_mensal_em(contrato, item, parte.competencia) * f
                else:
                    # Sob demanda: o apontamento do mês na vigência da parte, repartido pelos dias se o mês tem mais de um preço nela
                    mesma_vigencia = [i for i in irmas if i.sequencia_vigencia == parte.sequencia_vigencia]
                    soma = sum((i.fator for i in mesma_vigencia), ZERO) or Decimal(1)
                    f = parte.fator / soma if len(mesma_vigencia) > 1 else Decimal(1)
                    quantidade += apontados(parte.sequencia_vigencia).get((item.id, parte.competencia), ZERO) * f
                fator += f
            linha = ItemMedicao(
                item_id=item.id, ordem=item.ordem, descricao=item.descricao, tipo=item.tipo, calcula_pro_rata=item.calcula_pro_rata,
                valor_unitario=precos[n], fator_meses=fator, quantidade_prevista=quantidade.quantize(QUATRO_CASAS), quantidade_medida=ZERO,
                segmento=n + 1, periodo_rotulo="",
            )
            if dividido:
                linha.periodo_inicio, linha.periodo_fim, linha.sequencia_vigencia = trecho.inicio, trecho.fim, trecho.sequencia_vigencia
                linha.periodo_rotulo = _rotulo_do_trecho(trecho, precos, n)
            itens.append(linha)
    return itens


def competencias_abertas(contrato: Contrato) -> list[Competencia]:
    """Competências regulares com itens copiados e sem medição concluída: seguem o cadastro dos itens (as concluídas são histórico congelado).

    Competência que ainda não iniciou a medição não tem itens: ela os copia do cadastro quando a medição começa (`garantir_itens`).
    """
    return [c for c in contrato.competencias if c.tipo == "regular" and c.medicao_concluida_em is None and c.itens]


def _periodos_por_inicio(contrato: Contrato) -> dict:
    return {p.inicio: p for p in calculos.periodos_de_execucao(vigencias(contrato), contrato.periodicidade_meses)}


def sincronizar_competencia(contrato: Contrato, competencia: Competencia, periodos: dict | None = None, itens_do_contrato=None, aplicar: bool = True,
                            overrides_parciais: dict | None = None) -> dict | None:
    """Alinha as linhas de item de uma competência aberta ao cadastro, preservando a `quantidade_medida`.

    Atualiza preço, quantidade prevista, fator, ordem e descrição; cria a linha de item novo; remove a de item que saiu do contrato (se nada foi
    medido nele). Competência fora do calendário atual (migrada do SGI) não é tocada (`None`). Com `aplicar=False` só calcula (prévia).
    Devolve `{"alteradas": [...], "incluidas": [...], "removidas": [...], "valor_antes", "valor_depois"}`.
    """
    # Mês pago fora do sistema e coberto por diferença retroativa manual: travado no preço de antes, não acompanha o cadastro
    if competencia.diferencas_manuais:
        return None
    periodos = periodos if periodos is not None else _periodos_por_inicio(contrato)
    periodo = periodos.get(competencia.periodo_inicio)
    if periodo is None:
        return None
    atuais = {(i.item_id, i.segmento): i for i in competencia.itens if i.item_id is not None}
    novos = {(i.item_id, i.segmento): i for i in itens_previstos(contrato, periodo, itens_do_contrato, overrides_parciais=overrides_parciais)}
    resultado: dict = {"alteradas": [], "incluidas": [], "removidas": [], "valor_antes": ZERO, "valor_depois": ZERO}
    # Mudou a divisão do mês em trechos (reajuste ou prorrogação no meio do mês) e já há quantidade medida: as linhas não são refeitas
    if {c[1] for c in atuais} != {c[1] for c in novos} and any(i.quantidade_medida > 0 for i in competencia.itens):
        resultado["estrutura_mantida"] = True
        return resultado
    for linha in competencia.itens:
        resultado["valor_antes"] += linha.valor_unitario * linha.quantidade_prevista
    for chave, novo in novos.items():
        linha = atuais.get(chave)
        resultado["valor_depois"] += novo.valor_unitario * novo.quantidade_prevista
        if linha is None:
            resultado["incluidas"].append(novo.descricao)
            if aplicar:
                competencia.itens.append(novo)
            continue
        mudou = (linha.valor_unitario, linha.quantidade_prevista, linha.fator_meses) != (novo.valor_unitario, novo.quantidade_prevista, novo.fator_meses)
        if mudou:
            resultado["alteradas"].append(linha.descricao)
        if aplicar:
            linha.ordem, linha.descricao, linha.tipo, linha.calcula_pro_rata = novo.ordem, novo.descricao, novo.tipo, novo.calcula_pro_rata
            linha.valor_unitario, linha.fator_meses, linha.quantidade_prevista = novo.valor_unitario, novo.fator_meses, novo.quantidade_prevista
            linha.periodo_inicio, linha.periodo_fim, linha.periodo_rotulo, linha.sequencia_vigencia = novo.periodo_inicio, novo.periodo_fim, novo.periodo_rotulo, novo.sequencia_vigencia
    for chave, linha in atuais.items():
        if chave not in novos and linha.quantidade_medida == 0:
            resultado["removidas"].append(linha.descricao)
            if aplicar:
                competencia.itens.remove(linha)
    # O que foi medido nunca sai: linha de item removido com quantidade medida fica (a correção impede essa remoção antes)
    if aplicar:
        competencia.versao_cadastro_sincronizada = contrato.versao_cadastro
        if (resultado["alteradas"] or resultado["incluidas"] or resultado["removidas"]) and competencia.ciencias:
            competencia.ciencias.clear()  # as ciências atestavam os valores anteriores
            resultado["ciencias_invalidadas"] = True
    return resultado


def sincronizar_abertas(contrato: Contrato, sessao: Session | None = None) -> list[tuple[Competencia, dict]]:
    """Sincroniza todas as competências abertas do contrato; devolve só as que mudaram."""
    periodos = _periodos_por_inicio(contrato)
    overrides = _overrides_parciais(sessao, contrato)
    mudadas = []
    for competencia in competencias_abertas(contrato):
        r = sincronizar_competencia(contrato, competencia, periodos, overrides_parciais=overrides)
        if r and (r["alteradas"] or r["incluidas"] or r["removidas"]):
            mudadas.append((competencia, r))
    return mudadas


def _overrides_parciais(sessao: Session | None, contrato: Contrato) -> dict[tuple, Decimal]:
    """Carrega os overrides de quantidade para meses parciais do contrato (dict {(item_id, competencia): qty})."""
    if sessao is None:
        return {}
    ids_itens = [item.id for item in contrato.itens]
    if not ids_itens:
        return {}
    rows = sessao.scalars(select(QuantidadeMesParcialItem).where(QuantidadeMesParcialItem.item_id.in_(ids_itens))).all()
    return {(r.item_id, r.competencia): r.quantidade_manual for r in rows}


def garantir_itens(contrato: Contrato, competencia: Competencia, sessao: Session | None = None) -> bool:
    """Início da medição: a competência liberada copia os itens do cadastro agora (uma única vez; depois ficam congelados).

    Antes disso (período em andamento) ela não guarda itens. Competências complementares e migradas do SGI já nascem completas
    ou fora do calendário e não são tocadas. Devolve se copiou.
    Passa `sessao` para aplicar overrides de quantidade de meses parciais definidos pelo fiscal.
    """
    if competencia.tipo != "regular" or competencia.itens or competencia.medicao_concluida_em is not None or not _liberada(competencia):
        return False
    periodo = _periodos_por_inicio(contrato).get(competencia.periodo_inicio)
    if periodo is None:
        return False
    overrides = _overrides_parciais(sessao, contrato)
    competencia.itens = itens_previstos(contrato, periodo, overrides_parciais=overrides)
    competencia.versao_cadastro_sincronizada = contrato.versao_cadastro
    return True


def total_previsto_na_hora(contrato: Contrato, competencia: Competencia) -> Decimal:
    """Total previsto da competência: o das linhas copiadas ou, se ainda não começou a medição, o calculado agora pelo cadastro."""
    if competencia.itens:
        linhas = competencia.itens
    else:
        periodo = _periodos_por_inicio(contrato).get(competencia.periodo_inicio)
        linhas = itens_previstos(contrato, periodo) if periodo else []
    return calculos.arredondar(sum((i.quantidade_prevista * i.valor_unitario for i in linhas), ZERO))


def sincronizar_se_defasada(contrato: Contrato, competencia: Competencia) -> bool:
    """Rede de segurança: antes de escrever numa competência aberta, alinha-a ao cadastro se a versão ficou para trás. Devolve se algum valor mudou."""
    if competencia.itens and competencia.tipo == "regular" and competencia.medicao_concluida_em is None and competencia.versao_cadastro_sincronizada != contrato.versao_cadastro:
        r = sincronizar_competencia(contrato, competencia)
        return bool(r and (r["alteradas"] or r["incluidas"] or r["removidas"]))
    return False


def realinhar_ao_calendario(contrato: Contrato) -> list[Competencia]:
    """Ajusta ao calendário atual as competências regulares **ainda sem medição** cujo período ficou desatualizado.

    Chamado quando as vigências mudam (vigência retroativa ou prorrogação cadastrada ou desfeita). Ex.: o contrato começava em
    06/08/2026 e a competência 08/2026 nasceu "06/08 a 31/08"; com a vigência retroativa antes dele, agosto passa a ser o mês
    cheio "01/08 a 31/08". Sem o ajuste, a medição procura o período pelo início antigo, não o acha e nunca copia os itens.

    Só mexe em competência sem medição (nada iniciado, concluído ou medido, e fora da carga histórica): as medidas ficam como
    estão. Os itens já copiados saem e são copiados de novo, pelo período certo, quando a medição começar (`garantir_itens`).
    Competência cujo mês não está mais no calendário fica intocada. Devolve as competências ajustadas.
    """
    # Período do calendário atual indexado pelo mês da competência
    por_mes = {p.competencia: p for p in calculos.periodos_de_execucao(vigencias(contrato), contrato.periodicidade_meses)}
    ajustadas = []
    for competencia in contrato.competencias:
        sem_medicao = (
            competencia.tipo == "regular" and competencia.etapa_atual == "medicao" and competencia.medicao_iniciada_em is None
            and competencia.medicao_concluida_em is None and competencia.carga_historica_em is None
            and all(i.quantidade_medida == ZERO for i in competencia.itens)
            # Mês travado por diferença retroativa manual: os itens (no preço de antes) não podem ser recopiados
            and not competencia.diferencas_manuais
        )
        periodo = por_mes.get(competencia.competencia)
        if not sem_medicao or periodo is None:
            continue
        if (competencia.periodo_inicio, competencia.periodo_fim, competencia.sequencia_vigencia) == (periodo.inicio, periodo.fim, periodo.sequencia_vigencia):
            continue
        competencia.periodo_inicio, competencia.periodo_fim, competencia.sequencia_vigencia = periodo.inicio, periodo.fim, periodo.sequencia_vigencia
        # Itens copiados pelo período antigo saem; a medição os copia de novo, já pelo período certo
        competencia.itens.clear()
        competencia.versao_cadastro_sincronizada = contrato.versao_cadastro
        ajustadas.append(competencia)
    return ajustadas


def gerar_competencias(sessao: Session, contrato_id: uuid.UUID, autor: Usuario) -> int:
    """Cria as competências que faltam (idempotente). Depois disso, itens e ordem ficam bloqueados."""
    contrato = obter_contrato(sessao, contrato_id)
    exigir_edicao(sessao, contrato, autor)
    situacao = requisitos(contrato)
    if not situacao.prontos:
        raise ErroRegraContrato("Complete a base do contrato: " + " ".join(situacao.pendencias))
    # Períodos já cobertos. Competências migradas do SGI seguem o aniversário do contrato (ex.: 15/01 a
    # 14/02): um período civil que se sobrepõe a qualquer uma delas não é gerado de novo.
    existentes = [(c.periodo_inicio, c.periodo_fim) for c in contrato.competencias if c.tipo == "regular"]
    geradas = 0
    for periodo in calculos.periodos_de_execucao(vigencias(contrato), contrato.periodicidade_meses):
        if any(inicio <= periodo.fim and periodo.inicio <= fim for inicio, fim in existentes):
            continue
        # A competência nasce vazia: itens, formulário e checklist são copiados quando a etapa correspondente começa
        competencia = Competencia(
            competencia=periodo.competencia, periodo_inicio=periodo.inicio, periodo_fim=periodo.fim,
            sequencia_vigencia=periodo.sequencia_vigencia, etapa_atual="medicao", versao_cadastro_sincronizada=contrato.versao_cadastro,
        )
        contrato.competencias.append(competencia)
        geradas += 1
    auditar(sessao, autor.login, "contrato.execucao.gerar", f"Contrato {contrato.numero}", autor_id=autor.id,
            alvo_tipo="contrato", alvo_id=contrato.id, dados={"geradas": geradas})
    sessao.commit()
    return geradas


def painel(sessao: Session, contrato_id: uuid.UUID) -> PainelExecucao:
    """Aba Execução: pré-requisitos e competências agrupadas por vigência."""
    contrato = obter_contrato(sessao, contrato_id)
    grupos = []
    for vigencia in vigencias(contrato):
        competencias = [c for c in contrato.competencias if c.sequencia_vigencia == vigencia.sequencia]
        grupos.append(
            GrupoCompetencias(
                sequencia_vigencia=vigencia.sequencia, inicio=vigencia.inicio, fim=vigencia.fim,
                competencias=[resumo(c) for c in sorted(competencias, key=lambda c: (c.periodo_inicio, c.tipo == "adicional", c.numero_adicional))],
            )
        )
    return PainelExecucao(requisitos=requisitos(contrato), geradas=bool(contrato.competencias), grupos=grupos)


def resumo(competencia: Competencia) -> ResumoCompetencia:
    """Converte a competência na linha da lista da aba Execução."""
    return ResumoCompetencia(
        id=competencia.id, competencia=competencia.competencia, tipo=competencia.tipo, parte=competencia.parte,
        identificador=competencia.identificador, rotulo=competencia.numero_competencia, sequencia_vigencia=competencia.sequencia_vigencia,
        periodo_inicio=competencia.periodo_inicio, periodo_fim=competencia.periodo_fim, situacao=situacao_competencia(competencia),
        etapa_atual=competencia.etapa_atual,
        valor_medicao=total_medido(competencia) if competencia.medicao_iniciada_em else None,
        possui_avaliacao=tem_avaliacao(competencia), numero_adicional=competencia.numero_adicional,
        diferenca_coberta_por_reajuste_id=competencia.diferenca_coberta_por_reajuste_id,
    )


def localizar_competencia(sessao: Session, contrato_id: uuid.UUID, identificador: str) -> uuid.UUID:
    """Id da competência pelo identificador da rota `/contratos/:id/execucao/:identificador`.

    `AAAA-MM` (mês com uma competência só; num mês dividido, abre a 1ª parte), `AAAA-MM-1`/`AAAA-MM-2`
    (partes de um mês dividido entre vigências) ou `AAAA-MM-dif` (diferença de reajuste).
    """
    contrato = obter_contrato(sessao, contrato_id)
    # Busca exata; sem resultado para "AAAA-MM", tenta a 1ª parte de um mês dividido
    exatas = [c for c in contrato.competencias if c.identificador == identificador]
    if not exatas and re.fullmatch(r"\d{4}-\d{2}", identificador):
        exatas = [c for c in contrato.competencias if c.identificador == f"{identificador}-1"]
    if not exatas:
        raise RegistroNaoEncontrado("Competência")
    return exatas[0].id


# ---------------------------------------------------------------------------------------------
# Detalhe
# ---------------------------------------------------------------------------------------------

def _notas_fiscais(contrato: Contrato, competencia: Competencia) -> list[LeituraNotaFiscal]:
    """Notas fiscais juntadas (em ordem), com as conferências automáticas e o valor líquido de cada uma."""
    total = total_bruto_notas(competencia)
    esperado = servico_retencao.valor_autorizado(competencia)
    leituras = []
    for nota in competencia.notas_fiscais:
        # Valor líquido = bruto − retenções (nunca negativo)
        retencoes = {r: getattr(nota, f"retencao_{r}") or ZERO for r in ("ir", "inss", "iss", "pis", "cofins", "csll")}
        # A conferência "valor × autorizado" compara o total das notas e aparece só na primeira
        conferencias = servico_retencao.conferencias(contrato, competencia, nota.dados_xml, esperado if nota.ordem == competencia.notas_fiscais[0].ordem else None, total)
        leituras.append(LeituraNotaFiscal(
            id=nota.id, ordem=nota.ordem, numero=nota.numero, arquivo=_arquivo(nota.anexo), xml=_arquivo(nota.xml_anexo), dados_xml=nota.dados_xml,
            conferencias=[ConferenciaNota(**c.__dict__) for c in conferencias], valor_bruto=nota.valor_bruto,
            **{f"retencao_{r}": v for r, v in retencoes.items()},
            valor_liquido=max(ZERO, (nota.valor_bruto or ZERO) - sum(retencoes.values(), ZERO)),
        ))
    return leituras


def detalhar(sessao: Session, contrato_id: uuid.UUID, competencia_id: uuid.UUID, usuario: Usuario) -> DetalheCompetencia:
    """Detalhe completo da competência (resposta de quase todas as rotas da execução)."""
    contrato = obter_contrato(sessao, contrato_id)
    competencia = _carregar_competencia(sessao, contrato, competencia_id)
    # Primeiro acesso com o período encerrado: a medição começa e os itens são copiados (uma vez só)
    if garantir_itens(contrato, competencia, sessao=sessao):
        sessao.commit()
    # Todos os anexos da competência em uma consulta: {id: anexo}
    anexos = {a.id: a for a in sessao.scalars(select(Anexo).where(Anexo.id.in_(_ids_anexos(competencia))))}
    selecionadas = [n.nota_id for n in competencia.notas]
    notas = {n.id: n for n in contrato.notas_empenho}
    # Documentos iguais, ainda válidos, de outros contratos da mesma empresa (só com o checklist aberto)
    sugestoes = _candidatos_outros_contratos(sessao, contrato, competencia) if "checklist" in etapas_abertas(competencia) else {}
    # Nomes de quem incluiu documentos durante o processo (uma consulta só)
    ids_inclusao = {d.incluido_por_id for d in competencia.documentos if d.incluido_por_id}
    quem_incluiu = {u.id: u.nome_completo or u.login for u in sessao.scalars(select(Usuario).where(Usuario.id.in_(ids_inclusao)))} if ids_inclusao else {}

    reservado = compromissos(contrato, exceto=competencia.id)

    def opcao_nota(nota: NotaEmpenho) -> NotaSelecionada:
        """NE no formato da tela, com o saldo livre já descontado do reservado."""
        return NotaSelecionada(id=nota.id, numero=nota.numero, saldo=nota.saldo, saldo_livre=nota.saldo - reservado.get(nota.id, ZERO))

    percentual = percentual_liberado(competencia)
    medido = total_medido(competencia)
    saldos = saldos_da_medicao(contrato, competencia)
    impactos = impactos_da_medicao(contrato, competencia)
    glosas_periodo = (
        [
            GlosaDoPeriodo(ocorrencia_id=o.id, data_ocorrencia=o.data_ocorrencia, descricao_ocorrencia=texto_da_descricao(o.descricao),
                           registrada_por_nome=o.registrada_por_nome, item_id=g.item_id, descricao_item=g.descricao_item, quantidade=g.quantidade)
            for o in servico_diario.ocorrencias_da_competencia(contrato, competencia)
            for g in o.glosas
        ]
        if competencia.tipo == "regular" else []
    )
    # Vencimento do pagamento = data de recebimento da NF + prazo em dias corridos
    vencimento = vencimento_pagamento(competencia)
    return DetalheCompetencia(
        **resumo(competencia).model_dump(),
        contrato_id=contrato.id, contrato_numero=contrato.numero, empresa_cnpj="".join(c for c in contrato.empresa.cnpj if c.isdigit()),
        etapas=etapas_da_competencia(competencia),
        pode_editar=pode_editar(sessao, contrato, usuario), integra_equipe=pode_dar_ciencia(sessao, contrato, usuario),
        pode_lancar_ob=pode_editar(sessao, contrato, usuario) or servico_acl.tem_acao_no_perfil(sessao, usuario, "contratos", ACAO_LANCAR_OB),
        pode_gerar_consolidado_novamente=pode_gerar_consolidado_novamente(contrato, usuario) and pode_editar(sessao, contrato, usuario),
        liberada=_liberada(competencia),
        itens=[
            LeituraItemMedicao(
                id=i.id, ordem=i.ordem, descricao=i.descricao, segmento=i.segmento, periodo_rotulo=i.periodo_rotulo or "", tipo=i.tipo, calcula_pro_rata=i.calcula_pro_rata,
                valor_unitario=i.valor_unitario, fator_meses=i.fator_meses, quantidade_prevista=i.quantidade_prevista,
                quantidade_medida=i.quantidade_medida, acerto=i.acerto or ZERO, subtotal=subtotal_item(i),
                saldo=saldos[i.id].saldo, glosas=saldos[i.id].glosas, saldo_liquido=saldos[i.id].saldo_liquido,
                saldo_acumulado_anterior=saldos[i.id].saldo_acumulado_anterior, despesa_variavel=i.despesa_variavel,
                impacto=LeituraImpactoItem(**vars(impactos[i.id])) if i.id in impactos else None,
            )
            for i in competencia.itens
        ],
        total_previsto=calculos.arredondar(sum((i.quantidade_prevista * i.valor_unitario for i in competencia.itens), ZERO)),
        total_medido=medido,
        subtotal_medicao=subtotal_medicao(competencia), subtotal_despesas_variaveis=subtotal_despesas_variaveis(competencia),
        tem_despesas_variaveis=tem_despesas_variaveis(competencia),
        despesas_variaveis=[
            LeituraDespesaVariavel(id=d.id, ordem=d.ordem, tipo=d.tipo, numero=d.numero, rotulo=d.rotulo, valor=d.valor, arquivo=_arquivo(d.anexo))
            for d in competencia.despesas_variaveis
        ],
        notas_selecionadas=[opcao_nota(notas[n]) for n in selecionadas if n in notas],
        # Todas as NEs: a falta de saldo é alerta, então a NE sem saldo livre também pode ser escolhida (decisão de 2026-12-07)
        notas_disponiveis=[opcao_nota(n) for n in contrato.notas_empenho],
        ciencias=[LeituraCiencia(usuario_id=c.usuario_id, nome=c.nome, papel=c.papel, registrada_em=c.registrada_em) for c in competencia.ciencias],
        ciencias_minimas=CIENCIAS_MINIMAS,
        memorias=[LeituraMemoria(versao=m.versao, criada_em=m.criado_em, arquivo=_arquivo(m.anexo), arquivo_despesas=_arquivo(m.anexo_despesas)) for m in competencia.memorias],
        medicao_concluida_em=competencia.medicao_concluida_em,
        avaliacao=_leitura_avaliacao(competencia.avaliacao, anexos, contrato) if competencia.avaliacao else None,
        percentual_autorizado=percentual,
        valor_autorizado=valor_autorizado(competencia),
        desconto_reajuste=desconto_reajuste(competencia),
        descontos_reajuste=[leitura_credito(a) for a in competencia.abatimentos_reajuste if a.valor > 0],
        diferenca_manual=competencia.diferenca_manual_id is not None,
        observacoes_manuais=documentos_execucao.observacoes_diferenca_manual(competencia),
        # O fundo só interessa enquanto a medição (regular ou adicional) está aberta: é quando o gestor pode aplicar
        creditos_disponiveis=[leitura_credito(a) for a in creditos_no_fundo(sessao, contrato)]
        if competencia.tipo in ("regular", "adicional") and competencia.medicao_concluida_em is None else [],
        valor_a_pagar=valor_a_pagar(competencia),
        avisos=(excedentes_da_medicao(contrato, competencia) if competencia.medicao_concluida_em is None else [])
        + avisos_de_impacto_tardio(contrato, competencia) + avisos_da_medicao_adicional(contrato, competencia),
        pode_incluir_adicional=contrato.permite_medicao_adicional and pode_editar(sessao, contrato, usuario),
        pode_excluir_adicional=competencia.tipo == "adicional" and competencia.etapa_atual != "concluida" and pode_editar(sessao, contrato, usuario),
        adicional_justificativa=competencia.adicional_justificativa, adicional_por_nome=competencia.adicional_por_nome,
        adicional_anexo=_arquivo(competencia.adicional_anexo),
        excedente_justificativa=competencia.excedente_justificativa, excedente_impacto=competencia.excedente_impacto or "", excedente_por_nome=competencia.excedente_por_nome,
        reaberturas_permitidas=pode_reabrir(sessao, contrato, usuario),
        glosas_periodo=glosas_periodo,
        email_nf=EmailMedicao(enviado_em=competencia.email_nf_enviado_em, ok=competencia.email_nf_ok,
                              destinatarios=competencia.email_nf_destinatarios or [], erro=competencia.email_nf_erro),
        email_ob=EmailMedicao(enviado_em=competencia.email_ob_enviado_em, ok=competencia.email_ob_ok,
                              destinatarios=competencia.email_ob_destinatarios or [], erro=competencia.email_ob_erro),
        email_retencao=EmailMedicao(enviado_em=competencia.email_retencao_enviado_em, ok=competencia.email_retencao_ok,
                                    destinatarios=competencia.email_retencao_destinatarios or [], erro=competencia.email_retencao_erro),
        retencao=LeituraRetencao(
            concluida_em=competencia.retencao_concluida_em, por_nome=competencia.retencao_por_nome,
            discriminacao_conferida=competencia.retencao_discriminacao_conferida, pdf=_arquivo(competencia.retencao_pdf_anexo),
        ) if competencia.retencao_concluida_em else None,
        pode_conferir_retencao=servico_retencao.pode_conferir(sessao, contrato, usuario),
        recusas=[_recusa(r, anexos) for r in competencia.recusas],
        pode_recusar="retencao" in etapas_abertas(competencia) and servico_retencao.pode_conferir(sessao, contrato, usuario),
        etapas_abertas=etapas_abertas(competencia),
        etapas_concluidas=etapas_concluidas(competencia),
        retroativa=e_retroativa(competencia),
        pode_buscar_ob_sigeo=competencia.etapa_atual == "ordem_bancaria" and bool((contrato.processo_financeiro or "").strip()) and competencia.ob_anexo_id is None,
        email_medicao=EmailMedicao(
            enviado_em=competencia.email_medicao_enviado_em, ok=competencia.email_medicao_ok,
            destinatarios=competencia.email_medicao_destinatarios or [], erro=competencia.email_medicao_erro,
        ),
        contestacao=_contestacao(sessao, competencia),
        prazo_contestacao_dias=competencia.prazo_contestacao_dias,
        email_medicao_pendente=(competencia.medicao_concluida_em is not None and competencia.email_medicao_enviado_em is None
                                 and (competencia.medicao_envio_solicitado or competencia.avaliacao is not None)),
        pode_reemitir_medicao=pode_reemitir_medicao(competencia),
        notas_fiscais=_notas_fiscais(contrato, competencia),
        nf_recebida_em=competencia.nf_recebida_em, prazo_pagamento_dias=competencia.prazo_pagamento_dias,
        vencimento_pagamento=vencimento, origem_valor_nf=competencia.origem_valor_nf, nf_concluida_em=competencia.nf_concluida_em,
        consultas_cadin=[
            LeituraConsultaCadin(
                id=c.id, possui_pendencia=c.possui_pendencia, pendencia=c.pendencia, texto_notificacao=c.texto_notificacao,
                certidao=_arquivo(anexos.get(c.certidao_anexo_id)), email=_arquivo(anexos.get(c.email_anexo_id)),
                criado_por_nome=c.criado_por_nome, criado_em=c.criado_em,
                email_enviado_em=c.email_enviado_em, email_ok=c.email_ok, email_destinatarios=c.email_destinatarios or [], email_erro=c.email_erro,
            )
            for c in competencia.consultas_cadin
        ],
        documentos=[
            LeituraDocumentoMensal(id=d.id, ordem=d.ordem, nome=d.nome, observacao=d.observacao, obrigatorio=d.obrigatorio, com_validade=d.com_validade,
                                   validade_ate=d.validade_ate, reaproveitado_de=d.reaproveitado_de, vale_outros_contratos=d.vale_outros_contratos,
                                   reaproveitado_contrato=d.reaproveitado_contrato, sugestao_outro_contrato=_sugestao(d, sugestoes),
                                   arquivo=_arquivo(anexos.get(d.anexo_id)), incluido_no_processo=d.incluido_no_processo,
                                   incluido_por_nome=quem_incluiu.get(d.incluido_por_id), incluido_em=d.incluido_em)
            for d in sorted(competencia.documentos, key=_ordem_documento)
        ],
        consolidado=_arquivo(competencia.consolidado_anexo),
        ordem_bancaria=_arquivo(competencia.ob_anexo),
        ob_origem=competencia.ob_origem, ob_numero=competencia.ob_numero, ob_data=competencia.ob_data, ob_valor=competencia.ob_valor,
        ob_sigeo_pendencia=competencia.ob_sigeo_pendencia, ob_sigeo_verificado_em=competencia.ob_sigeo_verificado_em,
        # OBs sugeridas só fazem sentido enquanto a competência espera a OB
        ob_sigeo_sugestoes=[ObSigeoSugerida(**d) for d in competencia.ob_sigeo_sugestoes or []]
        if competencia.etapa_atual == "ordem_bancaria" and competencia.ob_anexo_id is None else [],
        carga_historica=LeituraCargaHistorica(em=competencia.carga_historica_em, observacao=competencia.carga_historica_obs or "", excedentes=excedentes_da_medicao(contrato, competencia))
        if competencia.carga_historica_em else None,
        concluida_em=competencia.concluida_em,
    )


def _ids_anexos(competencia: Competencia) -> set[uuid.UUID]:
    """Todos os anexos da competência (usados no detalhe e para autorizar downloads)."""
    ids = {competencia.consolidado_anexo_id, competencia.ob_anexo_id, competencia.retencao_pdf_anexo_id, competencia.adicional_anexo_id, competencia.documento_executivo_anexo_id}
    ids |= {n.anexo_id for n in competencia.notas_fiscais} | {n.xml_anexo_id for n in competencia.notas_fiscais}
    ids |= {d.anexo_id for d in competencia.despesas_variaveis} | {m.anexo_despesas_id for m in competencia.memorias}
    # Recusas da nota fiscal: o PDF da recusa e os arquivos das notas recusadas
    for recusa in competencia.recusas:
        ids.add(recusa.pdf_anexo_id)
        for nota in recusa.notas:
            ids |= {uuid.UUID(nota[k]) for k in ("anexo_id", "xml_anexo_id") if nota.get(k)}
    ids |= {m.anexo_id for m in competencia.memorias}
    ids |= {c.certidao_anexo_id for c in competencia.consultas_cadin} | {c.email_anexo_id for c in competencia.consultas_cadin}
    ids |= {d.anexo_id for d in competencia.documentos}
    if competencia.avaliacao:
        a = competencia.avaliacao
        ids |= {a.pdf_gerado_anexo_id, a.pdf_assinado_anexo_id, a.reconsideracao_anexo_id}
    return {i for i in ids if i}


def arquivo_da_competencia(sessao: Session, contrato_id: uuid.UUID, competencia_id: uuid.UUID, anexo_id: uuid.UUID):
    """Baixa um arquivo da competência; recusa ids de anexos que não pertencem a ela."""
    contrato = obter_contrato(sessao, contrato_id)
    competencia = _carregar_competencia(sessao, contrato, competencia_id)
    if anexo_id not in _ids_anexos(competencia):
        raise RegistroNaoEncontrado("Arquivo")
    anexo = sessao.get(Anexo, anexo_id)
    return servico_anexos.resposta_download(anexo)


# ---------------------------------------------------------------------------------------------
# Etapa 1 — medição
# ---------------------------------------------------------------------------------------------

def _resolver_notas(contrato: Contrato, ids: list[uuid.UUID]) -> list[NotaEmpenho]:
    """Converte os ids escolhidos em NEs do contrato, na mesma ordem, recusando repetidos e estranhos."""
    if len(set(ids)) != len(ids):
        raise ErroRegraContrato("A mesma Nota de Empenho foi selecionada mais de uma vez.")
    notas = {n.id: n for n in contrato.notas_empenho}
    if any(i not in notas for i in ids):
        raise ErroRegraContrato("Uma das Notas de Empenho não pertence a este contrato.")
    return [notas[i] for i in ids]


def falta_de_saldo(contrato: Contrato, competencia: Competencia) -> tuple[list[NotaEmpenho], Decimal, Decimal] | None:
    """(NEs, necessário, disponível) quando o saldo livre das NEs da medição não cobre o valor a pagar; senão None.

    Saldo livre = saldo − o que outras competências medidas e não pagas já comprometeram.
    """
    notas = _resolver_notas(contrato, [n.nota_id for n in competencia.notas])
    reservado = compromissos(contrato, exceto=competencia.id)
    disponivel = sum((n.saldo - reservado.get(n.id, ZERO) for n in notas), ZERO)
    necessario = valor_a_pagar(competencia)
    return (notas, necessario, disponivel) if disponivel < necessario else None


@dataclass(frozen=True)
class SaldoItem:
    """Quanto pode ser medido de um item na competência: saldo − glosas do período = saldo líquido.

    ``saldo_acumulado_anterior`` é o excedente não medido de competências regulares anteriores da mesma
    vigência (apenas itens contínuos em competências regulares). O teto total é
    ``saldo_liquido + saldo_acumulado_anterior``; ao usar o acumulado, a justificativa é obrigatória.
    """
    saldo: Decimal
    glosas: Decimal
    saldo_liquido: Decimal
    saldo_acumulado_anterior: Decimal = ZERO


def saldos_da_medicao(contrato: Contrato, competencia: Competencia) -> dict[uuid.UUID, SaldoItem]:
    """Saldo, glosas e saldo líquido de cada linha da medição (chave: id da linha da competência).

    - Saldo do item contínuo: a quantidade prevista da competência (já com pró-rata);
    - saldo do item sob demanda: o que resta do item na vigência (limite − executado nas outras competências);
    - glosas: soma das glosas do diário de bordo das ocorrências que afetam a competência (apontada no registro, mesmo que a data seja de outro mês);
    - diferença de reajuste: sem glosas; o saldo é a quantidade já medida (fixa).
    """
    itens = {i.id: i for i in contrato.itens}
    regular = competencia.tipo == "regular"
    adicional = competencia.tipo == "adicional"
    # Glosas por período: cada trecho do mês (mês com virada) recebe as glosas das datas dele; sem trecho, as do período todo
    glosas_por_periodo: dict = {}

    def glosas_do_trecho(linha) -> dict:
        periodo = (linha.periodo_inicio or competencia.periodo_inicio, linha.periodo_fim or competencia.periodo_fim)
        if periodo not in glosas_por_periodo:
            glosas_por_periodo[periodo] = servico_diario.glosas_da_competencia(contrato, competencia, periodo) if regular else {}
        return glosas_por_periodo[periodo]

    resultado = {}
    for linha in competencia.itens:
        item = itens.get(linha.item_id)
        if not regular and not (adicional and item is not None and item.tipo == "sob_demanda"):
            # Diferença de reajuste e medição adicional (itens contínuos): sem teto; a adicional só avisa quando passa do previsto
            saldo = linha.quantidade_medida
        elif item is not None and item.tipo == "sob_demanda":
            sequencia = linha.sequencia_vigencia or competencia.sequencia_vigencia
            limite = valores.limite_na_vigencia(contrato, item, sequencia)
            executado = valores.executado_na_vigencia(contrato, item, sequencia, exceto=competencia.id)
            # Outras linhas do mesmo item (outros trechos) nesta competência e na mesma vigência já consomem parte do saldo
            vizinhas = sum((o.quantidade_medida for o in competencia.itens
                            if o is not linha and o.item_id == linha.item_id and (o.sequencia_vigencia or competencia.sequencia_vigencia) == sequencia), ZERO)
            saldo = max(ZERO, limite - executado - vizinhas)
        else:
            saldo = linha.quantidade_prevista
        glosa = glosas_do_trecho(linha).get(linha.item_id, ZERO)
        # Acumulado de meses anteriores: só para itens contínuos em competências regulares; soma o
        # não-medido de cada competência regular anterior da mesma vigência que já concluiu a medição.
        acumulado = ZERO
        if regular and item is not None and item.tipo == "continuo":
            seq = linha.sequencia_vigencia or competencia.sequencia_vigencia
            for ant in contrato.competencias:
                if (ant.tipo == "regular" and ant.medicao_concluida_em is not None
                        and ant.periodo_inicio < competencia.periodo_inicio
                        and ant.sequencia_vigencia == seq):
                    for ant_linha in ant.itens:
                        if ant_linha.item_id == linha.item_id:
                            # O não-medido deste mês anterior vira saldo disponível agora
                            nao_medido = max(ZERO, ant_linha.quantidade_prevista - ant_linha.quantidade_medida)
                            acumulado += nao_medido
        resultado[linha.id] = SaldoItem(saldo, glosa, max(ZERO, saldo - glosa), acumulado)
    return resultado


@dataclass(frozen=True)
class ImpactoItem:
    """Impacto da medição de uma linha no objeto do contrato (item na vigência da linha).

    - ``total``: contínuo, o previsto da vigência mês a mês (mensal × meses, com pró-rata e alterações);
      sob demanda, o limite da vigência;
    - ``executado``: medições concluídas do item na vigência, fora esta competência;
    - ``medicao``: o que esta competência mede do item na vigência (todas as linhas dele);
    - ``previsto_restante``: previsto dos meses da vigência ainda não medidos (fora esta); sob demanda, zero;
    - ``falta_estimada``: quanto o objeto não cobre se o restante for medido como previsto;
    - ``acima_da_base``: a linha passa da base do mês (saldo − glosas): exige a justificativa;
    - ``acima_do_objeto``: executado + medição passa do total: cada ciência precisa assumir.
    """
    total: Decimal
    executado: Decimal
    medicao: Decimal
    previsto_restante: Decimal
    falta_estimada: Decimal
    acima_da_base: bool
    acima_do_objeto: bool


def impactos_da_medicao(contrato: Contrato, competencia: Competencia) -> dict[uuid.UUID, ImpactoItem]:
    """Impacto de cada linha da medição no objeto (decisão de 2026-12-07: medir qualquer quantidade).

    Diferença de reajuste fica de fora (quantidades fixas, já medidas)."""
    if competencia.tipo not in ("regular", "adicional"):
        return {}
    saldos = saldos_da_medicao(contrato, competencia)
    itens = {i.id: i for i in contrato.itens}
    def sequencia(linha, comp) -> int:
        """Vigência da linha (a do trecho; sem ela, a da competência)."""
        return linha.sequencia_vigencia or comp.sequencia_vigencia

    resultado = {}
    for linha in competencia.itens:
        item = itens.get(linha.item_id)
        if item is None:
            continue
        seq = sequencia(linha, competencia)
        if item.tipo == "sob_demanda":
            total, restante = valores.limite_na_vigencia(contrato, item, seq), ZERO
        else:
            # Pelo plano mês a mês (as competências só ganham itens quando a medição começa)
            vigencia = next((v for v in vigencias(contrato) if v.sequencia == seq), None)
            por_mes = valores.quantidades_previstas_na_vigencia(contrato, item, vigencia) if vigencia else {}
            total = sum(por_mes.values(), ZERO)
            medidos = {c.competencia for c in contrato.competencias
                       if c.tipo == "regular" and c.sequencia_vigencia == seq and (c.medicao_concluida_em is not None or c.id == competencia.id)}
            restante = sum((q for mes, q in por_mes.items() if mes not in medidos), ZERO)
        executado = valores.executado_na_vigencia(contrato, item, seq, exceto=competencia.id)
        medicao = sum((l.quantidade_medida for l in competencia.itens if l.item_id == item.id and sequencia(l, competencia) == seq), ZERO)
        # Adicional de itens contínuos não tem base mensal (saldo = medido); a base vale na regular e no sob demanda
        acima_da_base = linha.quantidade_medida > saldos[linha.id].saldo_liquido
        resultado[linha.id] = ImpactoItem(total, executado, medicao, restante, max(ZERO, executado + medicao + restante - total),
                                          acima_da_base, executado + medicao > total)
    return resultado


def acima_do_objeto(contrato: Contrato, competencia: Competencia) -> list[dict]:
    """Itens (um por item e vigência) cuja medição leva o executado acima do total do objeto, com os números do alerta."""
    impactos = impactos_da_medicao(contrato, competencia)
    vistos, resultado = set(), []
    for linha in competencia.itens:
        imp = impactos.get(linha.id)
        chave = (linha.item_id, linha.sequencia_vigencia or competencia.sequencia_vigencia)
        if imp is None or not imp.acima_do_objeto or chave in vistos:
            continue
        vistos.add(chave)
        resultado.append({"item": linha.descricao, "total": f"{imp.total:.4f}", "executado": f"{imp.executado:.4f}", "medicao": f"{imp.medicao:.4f}",
                          "excesso": f"{imp.executado + imp.medicao - imp.total:.4f}"})
    return resultado


def excedentes_da_medicao(contrato: Contrato, competencia: Competencia) -> list[str]:
    """Avisos (não bloqueiam) das linhas medidas acima da base do mês e dos itens que passam do total do objeto.

    Decisão de 2026-12-07: pode-se medir qualquer quantidade. Acima da base, a medição exige a justificativa
    (validada em ``salvar_medicao``); acima do objeto, cada ciência precisa assumir (``registrar_ciencia``).
    Também aparece na carga histórica, para mostrar o que foi pago acima do previsto.
    """
    saldos = saldos_da_medicao(contrato, competencia)
    impactos = impactos_da_medicao(contrato, competencia)
    avisos = []
    for linha in competencia.itens:
        imp = impactos.get(linha.id)
        if imp is None or not imp.acima_da_base:
            continue
        saldo = saldos[linha.id]
        conta = f"saldo {saldo.saldo:.4f} − glosas {saldo.glosas:.4f}" if saldo.glosas else f"saldo {saldo.saldo:.4f}"
        avisos.append(f"\"{linha.descricao_completa}\": a medição ({linha.quantidade_medida:.4f}) passa da base do mês ({saldo.saldo_liquido:.4f} = {conta}).")
    for item in acima_do_objeto(contrato, competencia):
        avisos.append(f"\"{item['item']}\": executado {item['executado']} + esta medição {item['medicao']} passa do total do objeto na vigência "
                      f"({item['total']}) em {item['excesso']}.")
    return avisos


def salvar_medicao(sessao: Session, contrato_id: uuid.UUID, competencia_id: uuid.UUID, dados: GravacaoMedicao, autor: Usuario) -> None:
    """Etapa 1: grava as quantidades medidas e as NEs escolhidas (em ordem de consumo)."""
    contrato = obter_contrato(sessao, contrato_id)
    exigir_edicao(sessao, contrato, autor)
    competencia = _carregar_competencia(sessao, contrato, competencia_id)
    garantir_itens(contrato, competencia, sessao=sessao)
    sincronizar_se_defasada(contrato, competencia)
    _exigir_liberada(competencia)
    _exigir_etapa(competencia, "medicao", "A medição")
    # A medição precisa trazer todos os itens da competência, nem mais nem menos
    itens = {i.id: i for i in competencia.itens}
    if {i.id for i in dados.itens} != set(itens) or len(dados.itens) != len(itens):
        raise ErroRegraContrato("Informe a medição de todos os itens da competência.")
    notas = _resolver_notas(contrato, dados.notas_empenho_ids)
    # Competência de diferença de reajuste: quantidades fixas (já medidas); só as NEs mudam
    if competencia.tipo in TIPOS_DIFERENCA and any(itens[linha.id].quantidade_medida != linha.quantidade_medida for linha in dados.itens):
        raise ErroRegraContrato("Na competência de diferença as quantidades são as já medidas e não podem ser alteradas; escolha só as NEs.")
    # Aplica as quantidades, anotando se alguma mudou
    alterou = False
    for linha in dados.itens:
        item = itens[linha.id]
        acerto = linha.acerto if linha.acerto is not None else (item.acerto or ZERO)
        _validar_acerto(competencia, item, linha.quantidade_medida, acerto)
        alterou |= item.quantidade_medida != linha.quantidade_medida or (item.acerto or ZERO) != acerto
        item.acerto = acerto
        item.quantidade_medida = linha.quantidade_medida
        if linha.despesa_variavel is not None:
            alterou |= item.despesa_variavel != linha.despesa_variavel
            item.despesa_variavel = linha.despesa_variavel
    # Pode-se medir qualquer quantidade (decisão de 2026-12-07). Acima da base do mês (saldo − glosas),
    # a justificativa tem duas partes obrigatórias: por que mede a mais e o que será feito com o impacto no objeto
    impactos = impactos_da_medicao(contrato, competencia)
    acima_da_base = any(imp.acima_da_base for imp in impactos.values())
    justificativa_excedente = (dados.justificativa_excedente or "").strip()
    impacto_excedente = (dados.impacto_excedente or "").strip()
    if acima_da_base and not (justificativa_excedente and impacto_excedente):
        raise ErroRegraContrato("Há item medido acima da base do mês: informe por que está medindo a mais e o que será feito com o impacto no objeto.")
    alterou |= acima_da_base and (competencia.excedente_justificativa != justificativa_excedente or (competencia.excedente_impacto or "") != impacto_excedente)
    if acima_da_base:
        competencia.excedente_justificativa = justificativa_excedente
        competencia.excedente_impacto = impacto_excedente
        competencia.excedente_por_nome = _nome(autor)
    elif competencia.excedente_justificativa or competencia.excedente_impacto:
        competencia.excedente_justificativa = ""
        competencia.excedente_impacto = ""
        competencia.excedente_por_nome = ""
    # Se a seleção de NEs mudou, substitui a lista (a posição define a ordem de consumo)
    anteriores = [n.nota_id for n in competencia.notas]
    if anteriores != dados.notas_empenho_ids:
        alterou = True
        competencia.notas.clear()
        sessao.flush()
        competencia.notas.extend(SelecaoNotaEmpenho(nota_id=n.id, ordem=o) for o, n in enumerate(notas, start=1))
    # Ciências atestam a fotografia anterior: qualquer alteração as invalida
    if alterou and competencia.ciencias:
        competencia.ciencias.clear()
    competencia.medicao_iniciada_em = competencia.medicao_iniciada_em or agora_utc()
    _auditar(sessao, autor, "contrato.execucao.medicao.salvar", contrato, competencia, total=total_medido(competencia))
    sessao.commit()


def registrar_ciencia(sessao: Session, contrato_id: uuid.UUID, competencia_id: uuid.UUID, autor: Usuario, ciente_falta_saldo: bool = False,
                      ciente_acima_do_objeto: bool = False) -> None:
    """Etapa 1: registra a ciência do usuário logado na medição salva.

    Dois alertas (decisões de 2026-12-07), nesta ordem, para cada pessoa que dá ciência:
    - falta de saldo nas NEs: assumir com `ciente_falta_saldo`, senão `FaltaSaldoNotaEmpenho` (409);
    - item medido acima do total do objeto na vigência: assumir com `ciente_acima_do_objeto`, senão `MedicaoAcimaDoObjeto` (409).
    O que for assumido vai para a auditoria. Quem preferir corrigir antes usa `cancelar_ciencias_para_corrigir`.
    """
    contrato = obter_contrato(sessao, contrato_id)
    competencia = _carregar_competencia(sessao, contrato, competencia_id)
    garantir_itens(contrato, competencia, sessao=sessao)
    if sincronizar_se_defasada(contrato, competencia):
        sessao.commit()
        raise ErroRegraContrato("Os itens do contrato foram atualizados por uma correção de cadastro. Recarregue a página e confira os valores antes de dar ciência.")
    _exigir_liberada(competencia)
    _exigir_etapa(competencia, "medicao", "A medição")
    if competencia.medicao_iniciada_em is None:
        raise ErroRegraContrato("Salve a medição antes de registrar a ciência.")
    papel = papel_para_ciencia(sessao, contrato, autor)
    if papel is None:
        raise ErroRegraContrato("Somente integrantes da equipe de gestão e fiscalização registram ciência.")
    # Ciência repetida da mesma pessoa é ignorada (não gera erro)
    if any(c.usuario_id == autor.id for c in competencia.ciencias):
        return
    falta = falta_de_saldo(contrato, competencia)
    if falta is not None:
        notas, necessario, disponivel = falta
        if not ciente_falta_saldo:
            raise FaltaSaldoNotaEmpenho(contrato.numero, [n.numero for n in notas], necessario, disponivel, "ciência da medição")
        _auditar(sessao, autor, "contrato.execucao.saldo_ne.ciente", contrato, competencia, etapa="ciência da medição", papel=papel,
                 notas=[n.numero for n in notas], necessario=str(necessario), disponivel=str(disponivel), falta=str(necessario - disponivel))
    excedidos = acima_do_objeto(contrato, competencia)
    if excedidos:
        if not ciente_acima_do_objeto:
            raise MedicaoAcimaDoObjeto(contrato.numero, excedidos)
        _auditar(sessao, autor, "contrato.execucao.medicao.acima_do_objeto.ciente", contrato, competencia, papel=papel, itens=excedidos)
    competencia.ciencias.append(CienciaMedicao(usuario_id=autor.id, nome=_nome(autor), papel=papel, registrada_em=agora_utc()))
    _auditar(sessao, autor, "contrato.execucao.medicao.ciencia", contrato, competencia, papel=papel)
    sessao.commit()


def cancelar_ciencias_para_corrigir(sessao: Session, contrato_id: uuid.UUID, competencia_id: uuid.UUID, autor: Usuario) -> None:
    """Etapa 1: alguém da equipe ou com controle total prefere corrigir antes (falta de saldo ou item acima do objeto); cancela todas as ciências.

    Depois da correção (reforço cadastrado, outra NE escolhida), todos registram a ciência de novo.
    """
    contrato = obter_contrato(sessao, contrato_id)
    competencia = _carregar_competencia(sessao, contrato, competencia_id)
    _exigir_etapa(competencia, "medicao", "A medição")
    papel = papel_para_ciencia(sessao, contrato, autor)
    if papel is None:
        raise SemPermissaoContrato("Somente a equipe do contrato ou quem tem controle total pode pedir a correção antes das ciências.")
    canceladas = [c.nome for c in competencia.ciencias]
    competencia.ciencias.clear()
    _auditar(sessao, autor, "contrato.execucao.medicao.ciencias_canceladas", contrato, competencia, papel=papel, motivo="corrigir a falta de saldo nas NEs",
             canceladas=canceladas)
    sessao.commit()


def _validar_acerto(competencia: Competencia, item: ItemMedicao, quantidade_medida: Decimal, acerto: Decimal) -> None:
    """Acerto de centavos: até R$ 1,00 para mais ou para menos, só em item medido, sem deixar o valor do item negativo e não na diferença de reajuste."""
    if acerto == ZERO:
        return
    if acerto != acerto.quantize(Decimal("0.01")):
        raise ErroRegraContrato("O acerto é em centavos (duas casas decimais).")
    limite = servico_parametros.valor("limite_acerto_centavos")
    if abs(acerto) > limite:
        raise ErroRegraContrato(f"O acerto de \"{item.descricao_completa}\" passa de R$ {limite:.2f}".replace(".", ",") + ": é só para centavos de dízimas e arredondamentos.")
    if competencia.tipo in TIPOS_DIFERENCA:
        raise ErroRegraContrato("Na competência de diferença os valores vêm do reajuste ou da repactuação: não há acerto.")
    if quantidade_medida <= ZERO:
        raise ErroRegraContrato(f"Só se acerta item medido: \"{item.descricao_completa}\" está sem quantidade medida.")
    if calculos.arredondar(quantidade_medida * item.valor_unitario) + acerto < ZERO:
        raise ErroRegraContrato(f"O acerto de \"{item.descricao_completa}\" deixaria o valor do item negativo.")


def _hash_medicao(contrato: Contrato, competencia: Competencia) -> str:
    """Impressão digital dos dados da medição, para saber se a memória em PDF precisa de nova versão."""
    origem = {
        "contrato": contrato.numero,
        "competencia": competencia.competencia.isoformat(),
        "itens": [[i.ordem, i.descricao_completa, str(i.valor_unitario), str(i.quantidade_prevista), str(i.quantidade_medida), i.despesa_variavel, str(i.acerto or ZERO)] for i in competencia.itens],
        "ciencias": [[c.usuario_id, c.nome, c.papel] for c in competencia.ciencias],
        "notas": [str(n.nota_id) for n in competencia.notas],
        "desconto_reajuste": str(desconto_reajuste(competencia)),
    }
    # `sort_keys` garante o mesmo texto (e o mesmo hash) para os mesmos dados
    return hashlib.sha256(json.dumps(origem, sort_keys=True).encode()).hexdigest()


def _exigir_envio(contrato: Contrato, prepostos_ids: list[uuid.UUID] | None, prazo_dias: int | None) -> None:
    """Envio obrigatório do e-mail único: ao menos um preposto ativo, com e-mail, da empresa contratada e o prazo de contestação (dias úteis)."""
    if prazo_dias is None or prazo_dias < 1:
        raise ErroRegraContrato("Informe o prazo de contestação da contratada, em dias úteis (mínimo 1).")
    aptos = {p.id for p in contrato.empresa.prepostos if p.ativo and p.email}
    if not prepostos_ids or any(i not in aptos for i in prepostos_ids):
        raise ErroRegraContrato(
            "Escolha ao menos um preposto ativo, com e-mail, da empresa contratada para receber a medição. "
            "Se não houver nenhum, cadastre o preposto na empresa antes de concluir.")


def concluir_medicao(
    sessao: Session, contrato_id: uuid.UUID, competencia_id: uuid.UUID, notas_ids: list[uuid.UUID], autor: Usuario,
    prepostos_ids: list[uuid.UUID] | None = None, prazo_contestacao_dias: int | None = None,
) -> None:
    """Etapa 1: conclui a medição, gera a memória de cálculo e avança para a próxima etapa.

    O e-mail único à contratada é obrigatório: um ou mais prepostos e o prazo de contestação (dias úteis). Sem avaliação de qualidade, o fiscal
    os informa aqui e o e-mail sai logo em seguida. Com avaliação, eles são informados ao concluí-la (`enviar_avaliacao_assinada`) e o e-mail
    só sai depois, para a contratada receber o valor a faturar já com os descontos e as glosas."""
    from app.services.contratos.servico_correcao_itens import correcao_pendente

    contrato = obter_contrato(sessao, contrato_id)
    exigir_edicao(sessao, contrato, autor)
    if correcao_pendente(sessao, contrato_id) is not None:
        raise ErroRegraContrato("O contrato tem uma correção de itens pendente de aprovação. Conclua a votação antes de registrar a medição.", conflito=True)
    competencia = _carregar_competencia(sessao, contrato, competencia_id)
    garantir_itens(contrato, competencia, sessao=sessao)
    sincronizar_se_defasada(contrato, competencia)
    _exigir_liberada(competencia)
    _exigir_etapa(competencia, "medicao", "A medição")
    # Com avaliação, a escolha dos prepostos e o prazo ficam para o fim da avaliação; sem ela, são exigidos agora
    # (competência retroativa não envia e-mail à contratada: não exige preposto nem prazo)
    retroativa = e_retroativa(competencia)
    if not retroativa and (not tem_avaliacao(competencia) or prepostos_ids is not None or prazo_contestacao_dias is not None):
        _exigir_envio(contrato, prepostos_ids, prazo_contestacao_dias)
    if competencia.tipo == "adicional" and not any(i.quantidade_medida > 0 for i in competencia.itens):
        raise ErroRegraContrato("Informe a quantidade de ao menos um item para concluir a medição adicional.")
    # Regras para concluir: ciências mínimas, mesma seleção de NEs salva, saldo e limite dos itens sob demanda
    if len({c.usuario_id for c in competencia.ciencias}) < CIENCIAS_MINIMAS:
        raise ErroRegraContrato("A conclusão exige ao menos uma ciência de integrante da equipe.")
    if [n.nota_id for n in competencia.notas] != notas_ids:
        raise ErroRegraContrato("As Notas de Empenho foram alteradas na tela. Salve a medição novamente antes de concluir.")
    notas = _resolver_notas(contrato, notas_ids)
    # Desconto de reajuste maior que a medição: a sobra segue para a próxima competência
    ajustar_abatimentos(sessao, contrato, competencia)
    # De novo na conclusão: uma glosa registrada depois de salvar pode deixar um item acima da base sem a justificativa
    if any(imp.acima_da_base for imp in impactos_da_medicao(contrato, competencia).values()) and not (
            competencia.excedente_justificativa and competencia.excedente_impacto):
        raise ErroRegraContrato("Há item medido acima da base do mês sem a justificativa (uma glosa pode ter sido registrada depois). "
                                "Salve a medição de novo informando por que mede a mais e o que será feito com o impacto no objeto.")
    # Gera o PDF, marca a conclusão, avança a etapa e atualiza o executado dos itens do contrato
    gerar_memoria(sessao, contrato, competencia, autor)
    competencia.medicao_concluida_em = agora_utc()
    if prepostos_ids is not None and not retroativa:
        competencia.medicao_envio_solicitado = True
        competencia.medicao_envio_prepostos = [str(i) for i in prepostos_ids]
        competencia.prazo_contestacao_dias = prazo_contestacao_dias
    # A avaliação começa agora: copia o formulário ativo neste momento
    puxar_avaliacao(sessao, contrato, competencia)
    competencia.etapa_atual = proxima_etapa(competencia, "medicao")
    atualizar_executado(contrato)
    _auditar(sessao, autor, "contrato.execucao.medicao.concluir", contrato, competencia, total=total_medido(competencia))
    avisos.medicao_concluida(sessao, contrato, competencia, autor)
    sessao.commit()


def gerar_memoria(sessao: Session, contrato: Contrato, competencia: Competencia, autor: Usuario) -> MemoriaMedicao:
    """Memória de cálculo em PDF; nova versão só se os dados mudaram desde a última."""
    # Mesmos dados da última versão: reaproveita a memória existente
    origem = _hash_medicao(contrato, competencia)
    ultima = competencia.memorias[-1] if competencia.memorias else None
    if ultima and ultima.hash_origem == origem:
        return ultima
    versao = (ultima.versao + 1) if ultima else 1
    notas = {n.id: n for n in contrato.notas_empenho}
    conteudo = documentos_execucao.memoria_medicao(contrato, competencia, [notas[n.nota_id] for n in competencia.notas], versao, _nome(autor))
    nome = f"memoria-medicao-{contrato.numero_arquivo}-{competencia.competencia:%Y-%m}-v{versao}.pdf"
    # Documento intermediário: sem Folha de autenticação (só o consolidado final a leva)
    anexo = servico_anexos.guardar_pdf_gerado(sessao, conteudo, nome, "contrato-execucao-memoria", autor.id, contrato_id=contrato.id)
    # Com despesas variáveis, a medição delas sai em outro PDF (no consolidado vem depois da nota fiscal)
    anexo_despesas = None
    if tem_despesas_variaveis(competencia):
        conteudo_despesas = documentos_execucao.memoria_despesas_variaveis(contrato, competencia, versao, _nome(autor))
        anexo_despesas = servico_anexos.guardar_pdf_gerado(
            sessao, conteudo_despesas, f"medicao-despesas-variaveis-{contrato.numero_arquivo}-{competencia.competencia:%Y-%m}-v{versao}.pdf",
            "contrato-execucao-memoria", autor.id, contrato_id=contrato.id)
    memoria = MemoriaMedicao(versao=versao, anexo=anexo, anexo_despesas=anexo_despesas, hash_origem=origem, criado_por_id=autor.id, criado_em=agora_utc())
    competencia.memorias.append(memoria)
    return memoria


def atualizar_executado(contrato: Contrato) -> None:
    """Quantidade executada de cada item = soma das medições concluídas (todas as vigências)."""
    for item in contrato.itens:
        item.quantidade_executada = sum(
            (
                linha.quantidade_medida
                for c in contrato.competencias
                if c.medicao_concluida_em is not None and c.tipo in ("regular", "adicional")
                for linha in c.itens
                if linha.item_id == item.id
            ),
            ZERO,
        ).quantize(QUATRO_CASAS, rounding=ROUND_HALF_UP)


# ---------------------------------------------------------------------------------------------
# Etapa 2 — avaliação dos serviços
# ---------------------------------------------------------------------------------------------

def _itens_formulario(definicao: dict) -> dict[str, dict]:
    """Itens do formulário indexados pelo id: {item_id: item}."""
    return {item["id"]: item for grupo in definicao.get("grupos", []) for item in grupo.get("itens", [])}


def _nota_maxima(definicao: dict) -> Decimal:
    """Maior nota da escala do formulário."""
    return max(Decimal(str(n["valor"])) for n in definicao["escala"])


def _validar_respostas(definicao: dict, respostas: list[RespostaAvaliacao], exigir_justificativa: str,
                       impactados: set[str] | frozenset[str] = frozenset()) -> list[dict]:
    """Confere as respostas e as devolve no formato gravado em JSON.

    Exige nota para todos os itens, só valores da escala e justificativa quando a nota é abaixo da máxima — ou quando é a
    máxima num item com ocorrências do diário de bordo no período (`impactados`).
    """
    itens = _itens_formulario(definicao)
    escala = {Decimal(str(n["valor"])) for n in definicao["escala"]}
    maxima = _nota_maxima(definicao)
    por_item = {r.item_id: r for r in respostas}
    if set(por_item) != set(itens):
        raise ErroRegraContrato("Informe a nota de todos os itens do formulário.")
    for item_id, resposta in por_item.items():
        if resposta.nota not in escala:
            raise ErroRegraContrato(f"A nota {resposta.nota} não pertence à escala do formulário.")
        if resposta.nota < maxima and not resposta.justificativa:
            raise ErroRegraContrato(f"{exigir_justificativa} \"{itens[item_id]['nome']}\" (nota abaixo da máxima).")
        if resposta.nota == maxima and item_id in impactados and not (resposta.justificativa or "").strip():
            raise ErroRegraContrato(f"O item \"{itens[item_id]['nome']}\" tem ocorrências no diário de bordo no período: "
                                    "justifique a nota máxima.")
    return [{"item_id": r.item_id, "nota": str(r.nota), "justificativa": r.justificativa} for r in respostas]


def _notas_por_item(avaliacao: AvaliacaoCompetencia) -> dict[str, Decimal]:
    """Nota vigente de cada item: a do gestor, se houver; senão, a da avaliação inicial."""
    # O dicionário do gestor vem por último e, por isso, sobrepõe as notas iniciais
    iniciais = {r["item_id"]: Decimal(r["nota"]) for r in avaliacao.respostas_iniciais or []}
    gestor = {r["item_id"]: Decimal(r["nota"]) for r in avaliacao.respostas_gestor or []}
    return {**iniciais, **gestor}


def nota_final(avaliacao: AvaliacaoCompetencia) -> Decimal | None:
    """Soma das notas dos grupos; em cada grupo, soma de nota × peso (planilha oficial, célula "Nota Final")."""
    if not avaliacao.respostas_iniciais:
        return None
    notas = _notas_por_item(avaliacao)
    # Cada item contribui com nota × peso ÷ 100
    total = sum(
        (notas.get(i["id"], ZERO) * Decimal(str(i["peso"])) / CEM for g in avaliacao.definicao.get("grupos", []) for i in g["itens"]),
        ZERO,
    )
    return calculos.arredondar(total)


def maximo_de_notas_minimas_por_grupo(avaliacao: AvaliacaoCompetencia) -> int:
    """Maior quantidade, entre os grupos, de itens com a nota mínima da escala (a "nota 0" da planilha)."""
    definicao = avaliacao.definicao
    if not avaliacao.respostas_iniciais or not definicao.get("escala"):
        return 0
    minima = min(Decimal(str(n["valor"])) for n in definicao["escala"])
    # Conta, em cada grupo, os itens com a nota mínima, e fica com o maior valor
    notas = _notas_por_item(avaliacao)
    return max((sum(1 for i in g["itens"] if notas.get(i["id"]) == minima) for g in definicao.get("grupos", [])), default=0)


def percentual_da_nota(definicao: dict, nota: Decimal, notas_minimas_no_grupo: int = 0) -> Decimal:
    """% liberado. Pela nota: faixa com mínimo ≤ nota ≤ máximo (entre várias, a de maior mínimo).

    Faixas com `notas_zero` também se aplicam quando algum grupo tem ao menos essa quantidade de notas
    mínimas. Entre as faixas aplicáveis vale a de menor percentual. Sem faixa: 0%.
    """
    faixas = definicao.get("faixas", [])
    # Faixas em que a nota cabe; entre elas, vale a de maior mínimo (a mais específica)
    pela_nota = [
        f for f in faixas
        if Decimal(str(f["minimo"])) <= nota and (f.get("maximo") is None or nota <= Decimal(str(f["maximo"])))
    ]
    candidatas = [max(pela_nota, key=lambda f: Decimal(str(f["minimo"])))] if pela_nota else []
    # Faixas acionadas pela quantidade de notas mínimas em um grupo
    candidatas += [f for f in faixas if f.get("notas_zero") and notas_minimas_no_grupo >= int(f["notas_zero"])]
    # Entre as candidatas, vale a mais restritiva (menor percentual)
    if not candidatas:
        return ZERO
    return min(Decimal(str(f["percentual"])) for f in candidatas)


def percentual_liberado(competencia: Competencia) -> Decimal:
    """% do pagamento autorizado. Sem avaliação: 100%. Avaliação sem notas ainda: 100% (provisório)."""
    avaliacao = competencia.avaliacao
    if avaliacao is None:
        return CEM
    nota = nota_final(avaliacao)
    return CEM if nota is None else percentual_da_nota(avaliacao.definicao, nota, maximo_de_notas_minimas_por_grupo(avaliacao))


def ocorrencias_da_avaliacao(contrato: Contrato, competencia: Competencia) -> list[OcorrenciaAvaliacao]:
    """Ocorrências do período que impactam itens do formulário desta avaliação (com os ids desses itens)."""
    avaliacao = competencia.avaliacao
    if avaliacao is None:
        return []
    por_item = servico_diario.itens_impactados(contrato, competencia, avaliacao.definicao)
    itens_da: dict[uuid.UUID, list[str]] = {}
    ocorrencias: dict[uuid.UUID, object] = {}
    for item_id, lista in por_item.items():
        for o in lista:
            ocorrencias[o.id] = o
            itens_da.setdefault(o.id, []).append(item_id)
    return [OcorrenciaAvaliacao(id=o.id, data_ocorrencia=o.data_ocorrencia, descricao=texto_da_descricao(o.descricao), registrada_por_nome=o.registrada_por_nome,
                                itens=itens_da[o.id]) for o in sorted(ocorrencias.values(), key=lambda x: (x.data_ocorrencia, x.criado_em))]


def _utc(valor: datetime) -> datetime:
    """Data com fuso UTC (o SQLite dos testes devolve datas sem fuso)."""
    return valor if valor.tzinfo else valor.replace(tzinfo=timezone.utc)


def avisos_da_medicao_adicional(contrato: Contrato, competencia: Competencia) -> list[str]:
    """Aviso informativo (não bloqueia): itens contínuos cuja soma das medições do mesmo período passa da quantidade prevista."""
    if competencia.tipo != "adicional":
        return []
    do_periodo = [c for c in contrato.competencias if c.periodo_inicio == competencia.periodo_inicio and c.tipo in ("regular", "adicional")]
    previstas: dict = {}
    medidas: dict = {}
    for c in do_periodo:
        for linha in c.itens:
            if linha.tipo != "continuo" or linha.item_id is None:
                continue
            if c.tipo == "regular":
                previstas[linha.item_id] = previstas.get(linha.item_id, ZERO) + linha.quantidade_prevista
            medidas[linha.item_id] = medidas.get(linha.item_id, ZERO) + linha.quantidade_medida
    descricoes = {i.item_id: i.descricao for i in competencia.itens}
    return [
        f"\"{descricoes[item_id]}\": somando as medições do período ({total:.4f}), passa da quantidade prevista ({previstas[item_id]:.4f}); "
        "fica registrado como medição adicional."
        for item_id, total in medidas.items() if item_id in previstas and item_id in descricoes and total > previstas[item_id]
    ]


def excluir_medicao_adicional(sessao: Session, contrato_id: uuid.UUID, competencia_id: uuid.UUID, autor: Usuario) -> None:
    """Exclui a medição adicional com tudo o que ela tem (itens, ciências, avaliação, nota fiscal etc.), para a equipe refazê-la do zero.

    Só vale para `tipo = adicional` e para quem edita a execução. Uma adicional já paga precisa ser zerada antes (o estorno da OB
    fica no extrato das NEs). Os arquivos continuam guardados no histórico de anexos.
    """
    contrato = obter_contrato(sessao, contrato_id)
    exigir_edicao(sessao, contrato, autor)
    competencia = _carregar_competencia(sessao, contrato, competencia_id)
    if competencia.tipo != "adicional":
        raise ErroRegraContrato("Somente medições adicionais podem ser excluídas.", conflito=True)
    if competencia.etapa_atual == "concluida":
        raise ErroRegraContrato("Esta medição adicional já foi paga. Zere a competência (o que estorna a ordem bancária) antes de excluí-la.", conflito=True)
    auditar(sessao, autor.login, "contrato.execucao.adicional.excluir", f"Contrato {contrato.numero} · {competencia.numero_competencia}", autor_id=autor.id,
            alvo_tipo="contrato", alvo_id=contrato.id,
            dados={"competencia": competencia.competencia, "numero_adicional": competencia.numero_adicional, "etapa": competencia.etapa_atual,
                   "justificativa_original": competencia.adicional_justificativa})
    sessao.delete(competencia)
    sessao.commit()


def _itens_zerados_da_adicional(contrato: Contrato, periodo_inicio: date) -> list[ItemMedicao]:
    """Itens do contrato com quantidades zeradas e o preço do início do período (início de uma medição adicional)."""
    return [
        ItemMedicao(
            item_id=item.id, ordem=item.ordem, descricao=item.descricao, tipo=item.tipo, calcula_pro_rata=item.calcula_pro_rata,
            valor_unitario=valores.preco_em(contrato, item, periodo_inicio), fator_meses=Decimal(1), quantidade_prevista=ZERO,
            quantidade_medida=ZERO, segmento=1, periodo_rotulo="",
        )
        for item in contrato.itens
    ]


def incluir_medicao_adicional(sessao: Session, contrato_id: uuid.UUID, competencia_id: uuid.UUID, justificativa: str,
                              arquivo: BinaryIO | None, nome_arquivo: str, autor: Usuario) -> Competencia:
    """Cria outra medição (e outro pagamento) no período da competência, com justificativa e anexo opcional.

    Exige o contrato com "medição adicional" permitida. Os itens do contrato entram zerados, com o preço do início do período;
    o resto do rito (ciências, avaliação, nota fiscal, retenção, CADIN, checklist, consolidado e OB) é o das demais competências.
    """
    contrato = obter_contrato(sessao, contrato_id)
    exigir_edicao(sessao, contrato, autor)
    if not contrato.permite_medicao_adicional:
        raise ErroRegraContrato("Este contrato não permite medição adicional. Ative a opção no cadastro do contrato.", conflito=True)
    origem = _carregar_competencia(sessao, contrato, competencia_id)
    justificativa = justificativa.strip()
    if not justificativa:
        raise ErroRegraContrato("Informe a justificativa da nova medição.")
    numero = 1 + max((c.numero_adicional for c in contrato.competencias if c.tipo == "adicional" and c.periodo_inicio == origem.periodo_inicio), default=0)
    adicional = Competencia(
        tipo="adicional", numero_adicional=numero, competencia=origem.competencia, periodo_inicio=origem.periodo_inicio, periodo_fim=origem.periodo_fim,
        sequencia_vigencia=origem.sequencia_vigencia, etapa_atual="medicao", versao_cadastro_sincronizada=contrato.versao_cadastro,
        adicional_justificativa=justificativa, adicional_por_nome=_nome(autor),
    )
    adicional.itens.extend(_itens_zerados_da_adicional(contrato, origem.periodo_inicio))
    if arquivo is not None:
        adicional.adicional_anexo = servico_anexos.guardar_pdf(
            sessao, arquivo, nome_arquivo, "contrato-execucao-medicao-adicional", autor.id, contrato_id=contrato.id
        )
    contrato.competencias.append(adicional)
    sessao.flush()
    _auditar(sessao, autor, "contrato.execucao.adicional.incluir", contrato, adicional, numero=numero, justificativa=justificativa)
    avisos.medicao_adicional_incluida(sessao, contrato, adicional, autor)
    sessao.commit()
    return adicional


def avisos_de_impacto_tardio(contrato: Contrato, competencia: Competencia) -> list[str]:
    """Ocorrência que impacta a avaliação registrada depois de salva a avaliação (as notas foram dadas sem ela)."""
    avaliacao = competencia.avaliacao
    if avaliacao is None or avaliacao.avaliacao_inicial_em is None or avaliacao.concluida_em is not None:
        return []
    limite = _utc(avaliacao.avaliacao_gestor_em or avaliacao.avaliacao_inicial_em)
    tardias = [o for o in servico_diario.ocorrencias_que_impactam(contrato, competencia) if _utc(o.criado_em) > limite]
    return [f"Ocorrência de {o.data_ocorrencia:%d/%m/%Y} registrada no diário depois da avaliação impacta itens avaliados: revise as notas."
            for o in tardias]


def _leitura_avaliacao(avaliacao: AvaliacaoCompetencia, anexos: dict, contrato: Contrato | None = None) -> LeituraAvaliacao:
    """Converte a avaliação para o formato de leitura (com nota final e % liberado calculados)."""
    nota = nota_final(avaliacao)
    return LeituraAvaliacao(
        definicao=avaliacao.definicao,
        respostas_iniciais=avaliacao.respostas_iniciais or [], avaliacao_inicial_em=avaliacao.avaliacao_inicial_em,
        respostas_gestor=avaliacao.respostas_gestor or [], complemento_gestor=avaliacao.complemento_gestor,
        avaliacao_gestor_em=avaliacao.avaliacao_gestor_em, nota_final=nota,
        percentual_liberado=(
            percentual_da_nota(avaliacao.definicao, nota, maximo_de_notas_minimas_por_grupo(avaliacao)) if nota is not None else None
        ),
        precisa_avaliacao_gestor=precisa_avaliacao_gestor(avaliacao),
        ciencias=[
            LeituraCiencia(usuario_id=c["usuario_id"], nome=c["nome"], papel=c["papel"], registrada_em=c["ciencia_em"])
            for c in ciencias_ateste(avaliacao)
        ],
        pdf_gerado=_arquivo(anexos.get(avaliacao.pdf_gerado_anexo_id)), pdf_assinado=_arquivo(anexos.get(avaliacao.pdf_assinado_anexo_id)),
        concluida_em=avaliacao.concluida_em, reconsideracoes=avaliacao.reconsideracoes,
        reconsideracao=_arquivo(anexos.get(avaliacao.reconsideracao_anexo_id)),
        ocorrencias=ocorrencias_da_avaliacao(contrato, avaliacao.competencia) if contrato is not None else [],
        email=EmailMedicao(enviado_em=avaliacao.email_enviado_em, ok=avaliacao.email_ok,
                           destinatarios=avaliacao.email_destinatarios or [], erro=avaliacao.email_erro),
    )


def _avaliacao_aberta(sessao: Session, contrato_id: uuid.UUID, competencia_id: uuid.UUID, autor: Usuario, exigir_equipe: bool = True):
    """Valida e devolve (contrato, competência, avaliação) para as rotas da etapa 2.

    Exige edição no contrato, formulário na competência e a etapa de avaliação aberta; por padrão,
    também exige que o usuário seja da equipe.
    """
    contrato = obter_contrato(sessao, contrato_id)
    exigir_edicao(sessao, contrato, autor)
    competencia = _carregar_competencia(sessao, contrato, competencia_id)
    if competencia.avaliacao is None:
        raise ErroRegraContrato("Esta competência não tem formulário de avaliação.")
    _exigir_etapa(competencia, "avaliacao", "A avaliação")
    if exigir_equipe and not pode_dar_ciencia(sessao, contrato, autor):
        raise ErroRegraContrato("Somente integrantes da equipe de gestão e fiscalização avaliam os serviços.")
    return contrato, competencia, competencia.avaliacao


def ciencias_ateste(avaliacao: AvaliacaoCompetencia) -> list[dict]:
    """Ciências registradas no ateste: [{"papel", "usuario_id", "nome", "ciencia_em"}].

    Ficam na coluna JSON `assinaturas`. Registros antigos (e os migrados do SGI) podem trazer
    pessoas indicadas que não deram ciência (`ciencia_em` vazio): essas não contam e são omitidas.
    """
    return [a for a in avaliacao.assinaturas or [] if a.get("ciencia_em")]


def precisa_avaliacao_gestor(avaliacao: AvaliacaoCompetencia) -> bool:
    """A avaliação do gestor só é necessária quando alguma nota inicial ficou abaixo da máxima."""
    if not avaliacao.respostas_iniciais:
        return False
    maxima = _nota_maxima(avaliacao.definicao)
    return any(Decimal(r["nota"]) < maxima for r in avaliacao.respostas_iniciais)


def avaliacao_pronta_para_ciencia(avaliacao: AvaliacaoCompetencia) -> bool:
    """Notas fechadas: avaliação inicial salva e, se for necessária, a do gestor também."""
    if not avaliacao.respostas_iniciais:
        return False
    return not precisa_avaliacao_gestor(avaliacao) or avaliacao.avaliacao_gestor_em is not None


def _invalidar_documento(avaliacao: AvaliacaoCompetencia) -> None:
    """Mudanças nas notas apagam as ciências do ateste e invalidam o PDF já gerado (como na medição)."""
    avaliacao.assinaturas, avaliacao.assinaturas_definidas_em = [], None
    avaliacao.pdf_gerado_anexo_id = None


def salvar_avaliacao_inicial(sessao: Session, contrato_id, competencia_id, dados: GravacaoAvaliacaoInicial, autor: Usuario) -> None:
    """Etapa 2: grava as notas da avaliação inicial (qualquer integrante da equipe)."""
    contrato, competencia, avaliacao = _avaliacao_aberta(sessao, contrato_id, competencia_id, autor)
    impactados = set(servico_diario.itens_impactados(contrato, competencia, avaliacao.definicao))
    avaliacao.respostas_iniciais = _validar_respostas(avaliacao.definicao, dados.respostas, "Justifique a nota do item", impactados)
    avaliacao.avaliador_inicial_id, avaliacao.avaliacao_inicial_em = autor.id, agora_utc()
    # Todas as notas na máxima: a avaliação do gestor deixa de ser necessária, e uma feita antes
    # (sobre notas iniciais que mudaram) é descartada para não sobrepor as novas notas
    if not precisa_avaliacao_gestor(avaliacao):
        avaliacao.respostas_gestor, avaliacao.complemento_gestor = [], ""
        avaliacao.gestor_id, avaliacao.avaliacao_gestor_em = None, None
    _invalidar_documento(avaliacao)
    _auditar(sessao, autor, "contrato.execucao.avaliacao.inicial", contrato, competencia)
    sessao.commit()


def salvar_avaliacao_gestor(sessao: Session, contrato_id, competencia_id, dados: GravacaoAvaliacaoGestor, autor: Usuario) -> None:
    """Etapa 2: grava as notas do gestor e o complemento geral (definem a nota final)."""
    contrato, competencia, avaliacao = _avaliacao_aberta(sessao, contrato_id, competencia_id, autor)
    if not avaliacao.respostas_iniciais:
        raise ErroRegraContrato("Registre a avaliação inicial antes da avaliação do gestor.")
    # Só há avaliação do gestor quando alguma nota inicial ficou abaixo da máxima
    if not precisa_avaliacao_gestor(avaliacao):
        raise ErroRegraContrato("Todas as notas iniciais estão na máxima: a avaliação do gestor não é necessária.")
    impactados = set(servico_diario.itens_impactados(contrato, competencia, avaliacao.definicao))
    avaliacao.respostas_gestor = _validar_respostas(avaliacao.definicao, dados.respostas, "Complemente a nota do item", impactados)
    avaliacao.complemento_gestor = dados.complemento
    avaliacao.gestor_id, avaliacao.avaliacao_gestor_em = autor.id, agora_utc()
    _invalidar_documento(avaliacao)
    _auditar(sessao, autor, "contrato.execucao.avaliacao.gestor", contrato, competencia, nota=nota_final(avaliacao))
    sessao.commit()


def registrar_ciencia_ateste(sessao: Session, contrato_id, competencia_id, autor: Usuario) -> None:
    """Etapa 2: registra a ciência do usuário no ateste (qualquer integrante vigente da equipe).

    Funciona como a ciência da medição: uma por pessoa, com o papel da equipe fotografado.
    Uma ciência (`CIENCIAS_MINIMAS`) já libera a exportação do PDF.
    """
    contrato = obter_contrato(sessao, contrato_id)
    competencia = _carregar_competencia(sessao, contrato, competencia_id)
    avaliacao = competencia.avaliacao
    if avaliacao is None:
        raise ErroRegraContrato("Esta competência não tem formulário de avaliação.")
    _exigir_etapa(competencia, "avaliacao", "A avaliação")
    if not avaliacao_pronta_para_ciencia(avaliacao):
        raise ErroRegraContrato("Conclua as notas da avaliação antes de registrar a ciência no ateste.")
    papel = papel_para_ciencia(sessao, contrato, autor)
    if papel is None:
        raise ErroRegraContrato("Somente integrantes da equipe de gestão e fiscalização registram ciência.")
    # Ciência repetida da mesma pessoa é ignorada (não gera erro)
    if any(c["usuario_id"] == autor.id for c in ciencias_ateste(avaliacao)):
        return
    # Reatribui a lista (e não usa append) para o SQLAlchemy perceber a mudança na coluna JSON
    ciencia = {"papel": papel, "usuario_id": autor.id, "nome": _nome(autor), "ciencia_em": agora_utc().isoformat()}
    avaliacao.assinaturas = [*ciencias_ateste(avaliacao), ciencia]
    _auditar(sessao, autor, "contrato.execucao.avaliacao.ciencia_ateste", contrato, competencia, papel=papel)
    sessao.commit()


def gerar_pdf_avaliacao(sessao: Session, contrato_id, competencia_id, autor: Usuario) -> None:
    """Etapa 2: gera o PDF do relatório de avaliação, depois de ao menos uma ciência no ateste."""
    contrato, competencia, avaliacao = _avaliacao_aberta(sessao, contrato_id, competencia_id, autor, exigir_equipe=False)
    # Basta uma das pessoas indicadas ter dado ciência; as demais podem registrar depois, até a conclusão
    if len(ciencias_ateste(avaliacao)) < CIENCIAS_MINIMAS:
        raise ErroRegraContrato("Registre ao menos uma ciência da equipe no ateste antes de exportar o PDF.")
    conteudo = documentos_execucao.relatorio_avaliacao(contrato, competencia, nota_final(avaliacao), percentual_liberado(competencia), _nome(autor))
    nome = f"avaliacao-{contrato.numero_arquivo}-{competencia.competencia:%Y-%m}.pdf"
    # Documento intermediário: sem Folha de autenticação (só o consolidado final a leva); a via assinada pela contratada é enviada à parte
    anexo = servico_anexos.guardar_pdf_gerado(sessao, conteudo, nome, "contrato-execucao-avaliacao", autor.id, contrato_id=contrato.id)
    sessao.flush()
    avaliacao.pdf_gerado_anexo_id = anexo.id
    _auditar(sessao, autor, "contrato.execucao.avaliacao.pdf", contrato, competencia)
    sessao.commit()


def enviar_medicao_e_avaliacao(
    sessao: Session, contrato_id, competencia_id, prepostos_ids: list[uuid.UUID] | None, prazo_contestacao_dias: int | None, autor: Usuario,
) -> bool:
    """Etapa 2: finaliza a avaliação da equipe — gera o PDF do relatório (nova versão) e prepara o e-mail único da medição à contratada.

    Exige os prepostos (ao menos um) e o prazo de contestação, a menos que já tenham sido guardados (medição sem avaliação, reemissão).
    Devolve `True` quando o e-mail já tinha saído antes (então é uma reemissão, com nova versão do documento executivo)."""
    contrato, competencia, avaliacao = _avaliacao_aberta(sessao, contrato_id, competencia_id, autor, exigir_equipe=False)
    guardados = [uuid.UUID(i) for i in competencia.medicao_envio_prepostos or []]
    escolhidos = prepostos_ids if prepostos_ids is not None else guardados
    prazo = prazo_contestacao_dias if prazo_contestacao_dias is not None else competencia.prazo_contestacao_dias
    _exigir_envio(contrato, escolhidos, prazo)
    competencia.medicao_envio_solicitado = True
    competencia.medicao_envio_prepostos = [str(i) for i in escolhidos]
    competencia.prazo_contestacao_dias = prazo
    ja_enviado = competencia.email_medicao_ok is True
    gerar_pdf_avaliacao(sessao, contrato_id, competencia_id, autor)  # valida as ciências do ateste e grava tudo (commit)
    return ja_enviado


def enviar_avaliacao_assinada(sessao: Session, contrato_id, competencia_id, arquivo: BinaryIO, nome: str, autor: Usuario) -> None:
    """Etapa 2: recebe a via assinada pela contratada e conclui a avaliação (o e-mail único já saiu em `enviar_medicao_e_avaliacao`)."""
    contrato, competencia, avaliacao = _avaliacao_aberta(sessao, contrato_id, competencia_id, autor, exigir_equipe=False)
    if avaliacao.pdf_gerado_anexo_id is None:
        raise ErroRegraContrato("Exporte o PDF da avaliação antes de enviar a via assinada pela contratada.")
    if not competencia.medicao_envio_solicitado:
        raise ErroRegraContrato("Envie antes a Medição e a Avaliação à contratada (com os prepostos e o prazo de contestação): o relatório assinado é a resposta a esse envio.")
    anexo = servico_anexos.guardar_pdf(sessao, arquivo, nome, "contrato-execucao-avaliacao-assinada", autor.id, contrato_id=contrato.id)
    sessao.flush()
    avaliacao.pdf_assinado_anexo_id, avaliacao.concluida_em = anexo.id, agora_utc()
    competencia.etapa_atual = proxima_etapa(competencia, "avaliacao")
    # Com o % liberado definitivo, o desconto de reajuste que não couber segue para a próxima competência
    ajustar_abatimentos(sessao, contrato, competencia)
    _auditar(sessao, autor, "contrato.execucao.avaliacao.concluir", contrato, competencia, percentual=percentual_liberado(competencia))
    sessao.commit()


def reconsiderar_avaliacao(sessao: Session, contrato_id, competencia_id, arquivo: BinaryIO, nome: str, autor: Usuario) -> None:
    """A contratada pede reconsideração uma única vez, antes da nota fiscal: a avaliação reabre."""
    contrato = obter_contrato(sessao, contrato_id)
    exigir_edicao(sessao, contrato, autor)
    competencia = _carregar_competencia(sessao, contrato, competencia_id)
    avaliacao = competencia.avaliacao
    if avaliacao is None or avaliacao.concluida_em is None:
        raise ErroRegraContrato("A reconsideração só é possível depois de concluída a avaliação.")
    _exigir_etapa(competencia, "nota_fiscal", "A reconsideração")
    if avaliacao.reconsideracoes >= 1:
        raise ErroRegraContrato("A reconsideração já foi utilizada nesta competência.")
    anexo = servico_anexos.guardar_pdf(sessao, arquivo, nome, "contrato-execucao-reconsideracao", autor.id, contrato_id=contrato.id)
    sessao.flush()
    # Registra o pedido e desfaz a conclusão: a avaliação volta a ficar aberta para novas notas
    avaliacao.reconsideracao_anexo_id, avaliacao.reconsideracoes = anexo.id, avaliacao.reconsideracoes + 1
    avaliacao.concluida_em, avaliacao.pdf_assinado_anexo_id = None, None
    _invalidar_documento(avaliacao)
    competencia.etapa_atual = "avaliacao"
    _auditar(sessao, autor, "contrato.execucao.avaliacao.reconsiderar", contrato, competencia)
    sessao.commit()


# ---------------------------------------------------------------------------------------------
# Etapa 3 — nota fiscal
# ---------------------------------------------------------------------------------------------

def _ler_xml(arquivo_xml: tuple) -> tuple[bytes, dict]:
    """Lê o XML enviado (conteúdo e dados normalizados); XML ilegível ou de outro tipo vira `ErroRegraContrato`."""
    conteudo = arquivo_xml[0].read()
    dados = leitor_nota_xml.ler_nota(conteudo).como_dict()
    if not dados.get("valor_bruto"):
        raise ErroRegraContrato("O XML não traz o valor da nota fiscal.")
    return conteudo, dados


def _exigir_nota_inedita(sessao: Session, competencia: Competencia, chave: str | None, qual: str) -> None:
    """A mesma nota (chave) não pode ser juntada em outra competência."""
    if not chave:
        return
    outra = sessao.scalar(
        select(NotaFiscalCompetencia).where(NotaFiscalCompetencia.competencia_id != competencia.id, NotaFiscalCompetencia.chave == chave)
    )
    if outra is not None:
        raise ErroRegraContrato(
            f"A nota fiscal {qual} (chave {chave}) já foi juntada à competência {outra.competencia.numero_competencia} "
            f"do contrato {outra.competencia.contrato.numero}."
        )


def registrar_nota_fiscal(
    sessao: Session, contrato_id: uuid.UUID, competencia_id: uuid.UUID, dados: dict, notas: list[dict], arquivos: list[tuple],
    xmls: list[tuple], autor: Usuario, despesas: list[dict] | None = None, arquivos_despesas: list[tuple] | None = None,
) -> None:
    """Etapa 3: junta uma ou mais notas fiscais (PDF obrigatório; XML opcional); os valores vêm dos XMLs ou, sem XML, são informados.

    `dados`: recebida_em e prazo_pagamento_dias. `notas`: a lista final, na ordem desejada; cada item traz `id` (nota já
    registrada, que mantém os arquivos que não forem trocados) e/ou `arquivo` e `xml` (posições nas listas `arquivos` e `xmls`).
    Notas que ficam fora da lista são removidas. As retenções lidas dos XMLs ficam como sugestão para a etapa de retenção
    de tributos, onde o Financeiro confere e confirma.

    Com item marcado como despesa variável na medição, a etapa exige ao menos uma nota fiscal **e** ao menos um documento de despesa
    (`despesas`: nota de débito, recibo ou outros, com valor e PDF), e a soma dos documentos precisa ser igual ao Subtotal - Despesas
    Variáveis. Os documentos não vão para a retenção (só a nota fiscal passa pela validação do Financeiro); ficam juntados e entram no consolidado.
    """
    contrato = obter_contrato(sessao, contrato_id)
    exigir_edicao(sessao, contrato, autor)
    competencia = _carregar_competencia(sessao, contrato, competencia_id)
    _exigir_etapa(competencia, "nota_fiscal", "A nota fiscal")
    if not notas:
        raise ErroRegraContrato("Junte pelo menos uma nota fiscal.")
    maximo_notas = servico_parametros.valor("maximo_notas_fiscais")
    if len(notas) > maximo_notas:
        raise ErroRegraContrato(f"No máximo {maximo_notas} notas fiscais por competência.")
    existentes = {n.id: n for n in competencia.notas_fiscais}
    preparadas = []  # (nota existente | None, posição do PDF, posição do XML, conteúdo e dados lidos do XML | None, rótulo)
    chaves: dict[str, int] = {}
    for posicao, item in enumerate(notas, start=1):
        existente = existentes.get(item.get("id")) if item.get("id") else None
        if item.get("id") and existente is None:
            raise ErroRegraContrato(f"A nota fiscal {posicao} não pertence a esta competência.")
        ipdf, ixml = item.get("arquivo"), item.get("xml")
        for indice, lista, qual in ((ipdf, arquivos, "PDF"), (ixml, xmls, "XML")):
            if indice is not None and not 0 <= indice < len(lista):
                raise ErroRegraContrato(f"Arquivo {qual} da nota fiscal {posicao} não foi enviado.")
        # O PDF é obrigatório em cada nota (na correção depois de reabrir, o arquivo anterior pode ser mantido)
        if ipdf is None and (existente is None or existente.anexo_id is None):
            raise ErroRegraContrato(f"Selecione a nota fiscal {posicao} em PDF.")
        if ixml is not None:
            lido = _ler_xml(xmls[ixml])
        elif existente is not None and existente.dados_xml:
            lido = (None, existente.dados_xml)
        else:
            # Sem XML: o valor bruto (e, se quiser, o número) é informado; não há chave nem retenções sugeridas
            valor = item.get("valor_bruto") or (existente.valor_bruto if existente is not None else None)
            if not valor:
                raise ErroRegraContrato(f"Informe o valor bruto da nota fiscal {posicao} (ou selecione o XML).")
            lido = (None, {"valor_bruto": str(valor), "numero": item.get("numero") or (existente.numero if existente is not None else ""), "manual": True})
        chave = lido[1].get("chave")
        if chave:
            if chave in chaves:
                raise ErroRegraContrato(f"A nota fiscal {posicao} é a mesma da nota {chaves[chave]}.")
            chaves[chave] = posicao
            _exigir_nota_inedita(sessao, competencia, chave, str(posicao))
        preparadas.append((existente, ipdf, ixml, lido, posicao))
    preparadas_despesas = _preparar_despesas(competencia, despesas or [], arquivos_despesas or [])
    # Total bruto das notas (vai para a auditoria). A falta de saldo nas NEs não é conferida aqui: foi assumida na ciência da medição
    total = calculos.arredondar(sum((Decimal(lido[1]["valor_bruto"]) for _, _, _, lido, _ in preparadas), ZERO))

    # Remove as notas que ficaram de fora e libera a ordem (a restrição de unicidade é por competência e ordem)
    mantidas = {e.id for e, *_ in preparadas if e is not None}
    for nota in list(competencia.notas_fiscais):
        if nota.id not in mantidas:
            competencia.notas_fiscais.remove(nota)
    sessao.flush()
    for nota in competencia.notas_fiscais:
        nota.ordem += 1000
    sessao.flush()
    categoria_xml = "contrato-execucao-nf-xml"
    for existente, ipdf, ixml, lido, posicao in preparadas:
        nota = existente
        if nota is None:
            nota = NotaFiscalCompetencia(competencia_id=competencia.id, ordem=posicao)
            competencia.notas_fiscais.append(nota)
        nota.ordem = posicao
        if ipdf is not None:
            nota.anexo = servico_anexos.guardar_pdf(sessao, arquivos[ipdf][0], arquivos[ipdf][1], "contrato-execucao-nf", autor.id, contrato_id=contrato.id)
        if ixml is not None:
            nota.xml_anexo = servico_anexos.guardar_arquivo_gerado(
                sessao, lido[0], xmls[ixml][1] or "nota_fiscal.xml", "application/xml", categoria_xml, autor.id, contrato_id=contrato.id)
        _aplicar_nota(nota, lido[1])
    _gravar_despesas(sessao, contrato, competencia, preparadas_despesas, arquivos_despesas or [], autor)
    competencia.nf_recebida_em, competencia.prazo_pagamento_dias = dados["recebida_em"], dados["prazo_pagamento_dias"]
    competencia.origem_valor_nf = None
    competencia.nf_concluida_em = agora_utc()
    # Uma NF nova (ou corrigida) exige nova conferência de tributos
    competencia.retencao_concluida_em, competencia.retencao_pdf_anexo_id = None, None
    competencia.retencao_por_id, competencia.retencao_por_nome, competencia.retencao_discriminacao_conferida = None, "", False
    # As etapas paralelas começam agora: o checklist ativo é copiado neste momento (nas retroativas elas não existem)
    if not e_retroativa(competencia):
        puxar_checklist(contrato, competencia)
    competencia.etapa_atual = proxima_etapa(competencia, "nota_fiscal")
    sessao.flush()
    _auditar(sessao, autor, "contrato.execucao.nota_fiscal.concluir", contrato, competencia,
             notas=[{"numero": n.numero, "chave": n.chave, "bruto": n.valor_bruto} for n in competencia.notas_fiscais], bruto=total,
             despesas_variaveis=[{"tipo": d.tipo, "numero": d.numero, "valor": d.valor} for d in competencia.despesas_variaveis])
    avisos.nota_fiscal_juntada(sessao, contrato, competencia, autor)
    sessao.commit()


def _preparar_despesas(competencia: Competencia, despesas: list[dict], arquivos: list[tuple]) -> list[tuple]:
    """Confere os documentos de despesas variáveis: obrigatórios com item marcado, PDF em cada um e soma igual ao subtotal marcado.

    Devolve `(item, existente | None, posição do PDF)` na ordem final. Sem item marcado, não há documentos (a lista precisa vir vazia)."""
    if not tem_despesas_variaveis(competencia):
        if despesas:
            raise ErroRegraContrato("Esta competência não tem item marcado como despesa variável: não junte documentos de despesas variáveis.")
        return []
    if not despesas:
        raise ErroRegraContrato("Há itens de despesas variáveis na medição: junte ao menos uma nota de débito, recibo ou outro documento da despesa.")
    maximo_notas = servico_parametros.valor("maximo_notas_fiscais")
    if len(despesas) > maximo_notas:
        raise ErroRegraContrato(f"No máximo {maximo_notas} documentos de despesas variáveis por competência.")
    existentes = {d.id: d for d in competencia.despesas_variaveis}
    preparadas = []
    for posicao, item in enumerate(despesas, start=1):
        existente = existentes.get(item.get("id")) if item.get("id") else None
        if item.get("id") and existente is None:
            raise ErroRegraContrato(f"O documento de despesa {posicao} não pertence a esta competência.")
        indice = item.get("arquivo")
        if indice is not None and not 0 <= indice < len(arquivos):
            raise ErroRegraContrato(f"O PDF do documento de despesa {posicao} não foi enviado.")
        if indice is None and (existente is None or existente.anexo_id is None):
            raise ErroRegraContrato(f"Selecione o PDF do documento de despesa {posicao}.")
        preparadas.append((item, existente, indice))
    esperado, informado = subtotal_despesas_variaveis(competencia), calculos.arredondar(sum((item["valor"] for item, *_ in preparadas), ZERO))
    if informado != esperado:
        raise ErroRegraContrato(
            f"A soma dos documentos de despesas variáveis (R$ {informado:,.2f}) precisa ser igual ao Subtotal - Despesas Variáveis da medição (R$ {esperado:,.2f})."
        )
    return preparadas


def _gravar_despesas(sessao: Session, contrato: Contrato, competencia: Competencia, preparadas: list[tuple], arquivos: list[tuple], autor: Usuario) -> None:
    """Substitui a lista de documentos de despesas variáveis pela final (mantém o PDF dos que não foram trocados)."""
    mantidas = {e.id for _, e, _ in preparadas if e is not None}
    for documento in list(competencia.despesas_variaveis):
        if documento.id not in mantidas:
            competencia.despesas_variaveis.remove(documento)
    sessao.flush()
    for documento in competencia.despesas_variaveis:
        documento.ordem += 1000
    sessao.flush()
    for posicao, (item, existente, indice) in enumerate(preparadas, start=1):
        documento = existente
        if documento is None:
            documento = DespesaVariavel(competencia_id=competencia.id, ordem=posicao, tipo=item["tipo"], valor=item["valor"])
            competencia.despesas_variaveis.append(documento)
        documento.ordem, documento.tipo, documento.valor, documento.numero = posicao, item["tipo"], item["valor"], (item.get("numero") or "")[:100]
        if indice is not None:
            documento.anexo = servico_anexos.guardar_pdf(sessao, arquivos[indice][0], arquivos[indice][1], "contrato-execucao-despesa-variavel", autor.id, contrato_id=contrato.id)


def _aplicar_nota(nota: NotaFiscalCompetencia, dados: dict) -> None:
    """Grava número, chave, bruto e dados do XML; as retenções do XML ficam como sugestão para a conferência.

    Nota sem XML (`dados["manual"]`): só número e valor bruto; sem dados do XML, chave nem retenções sugeridas.
    """
    nota.numero = (dados.get("numero") or "")[:100]
    nota.chave = dados.get("chave")
    nota.valor_bruto = Decimal(dados["valor_bruto"])
    nota.dados_xml = None if dados.get("manual") else dados
    for tributo in ("ir", "inss", "iss", "pis", "cofins", "csll"):
        setattr(nota, f"retencao_{tributo}", Decimal((dados.get("retencoes") or {}).get(tributo) or "0"))


def _validar_retencoes(retencoes: dict[str, Decimal], bruto: Decimal, qual: str) -> None:
    """Retenções não podem ser negativas nem somar mais que o valor bruto da nota."""
    if any(v < 0 for v in retencoes.values()):
        raise ErroRegraContrato("As retenções não podem ser negativas.")
    if sum(retencoes.values(), ZERO) > bruto:
        raise ErroRegraContrato(f"A soma das retenções da nota {qual} passa do valor bruto.")


# ---------------------------------------------------------------------------------------------
# Etapa 4 — CADIN
# ---------------------------------------------------------------------------------------------

def registrar_cadin(
    sessao: Session, contrato_id, competencia_id, possui_pendencia: bool, pendencia: str, certidao: tuple, autor: Usuario,
) -> uuid.UUID:
    """Etapa 4: registra a consulta ao CADIN; sem pendência, a etapa é concluída. Devolve o id da consulta.

    Com pendência, o e-mail aos prepostos (cópia para a equipe) sai pela máscara "E-mail de CADIN" em segundo plano (`notificar_cadin`).
    """
    contrato = obter_contrato(sessao, contrato_id)
    exigir_edicao(sessao, contrato, autor)
    competencia = _carregar_competencia(sessao, contrato, competencia_id)
    _exigir_etapa(competencia, "cadin", "A consulta ao CADIN")
    # Com pendência, a descrição é obrigatória (ela vai no e-mail à contratada)
    if possui_pendencia and not pendencia.strip():
        raise ErroRegraContrato("Com pendência no CADIN, descreva a pendência: ela vai no e-mail à contratada.")
    # Cada consulta é guardada (histórico); a descrição só vale quando há pendência
    consulta = ConsultaCadin(
        possui_pendencia=possui_pendencia, pendencia=pendencia.strip() if possui_pendencia else "", texto_notificacao="",
        certidao_anexo=servico_anexos.guardar_pdf(sessao, certidao[0], certidao[1], "contrato-execucao-cadin-certidao", autor.id, contrato_id=contrato.id),
        criado_por_id=autor.id, criado_por_nome=_nome(autor), criado_em=agora_utc(),
    )
    competencia.consultas_cadin.append(consulta)
    # Pendência: vira ocorrência no diário de bordo, com a mesma data e hora do registro da consulta
    if possui_pendencia:
        servico_diario.registrar_pendencia_cadin(sessao, contrato, competencia, consulta, autor)
    # Com pendência, a etapa continua aberta até uma nova consulta sem pendência
    if not possui_pendencia:
        competencia.cadin_concluido_em = agora_utc()
        competencia.etapa_atual = proxima_etapa(competencia, "cadin")
    _auditar(sessao, autor, "contrato.execucao.cadin", contrato, competencia, possui_pendencia=possui_pendencia)
    sessao.flush()
    consulta_id = consulta.id
    sessao.commit()
    return consulta_id


# ---------------------------------------------------------------------------------------------
# Etapa 5 — checklist mensal
# ---------------------------------------------------------------------------------------------

def _candidatos_outros_contratos(sessao: Session, contrato: Contrato, competencia: Competencia) -> dict[str, tuple[DocumentoMensal, Competencia, Contrato]]:
    """Documentos da empresa ainda válidos, já juntados em OUTROS contratos da mesma empresa, por nome (sem diferenciar maiúsculas/espaços).

    Só entram os marcados como "documento da empresa": com validade, a que cubra o último dia do período desta competência (mesmo critério do
    reaproveitamento entre competências); sem validade, os juntados na mesma competência (mês) do outro contrato. Havendo mais de um com o mesmo nome, vale o de maior validade. Só procura se esta competência tem
    algum documento da empresa ainda sem anexo.
    """
    if not any(d.vale_outros_contratos and d.anexo_id is None for d in competencia.documentos):
        return {}
    consulta = (
        select(DocumentoMensal, Competencia, Contrato)
        .join(Competencia, DocumentoMensal.competencia_id == Competencia.id)
        .join(Contrato, Competencia.contrato_id == Contrato.id)
        .where(
            Contrato.empresa_id == contrato.empresa_id, Contrato.id != contrato.id,
            DocumentoMensal.vale_outros_contratos.is_(True), DocumentoMensal.anexo_id.is_not(None),
            or_(
                # Com validade: ainda vale no fim do período; sem validade: foi juntado na mesma competência (mês) do outro contrato
                and_(DocumentoMensal.com_validade.is_(True), DocumentoMensal.validade_ate >= competencia.periodo_fim),
                and_(DocumentoMensal.com_validade.is_(False), Competencia.tipo == "regular", Competencia.competencia == competencia.competencia),
            ),
        )
    )
    melhores: dict[str, tuple[DocumentoMensal, Competencia, Contrato]] = {}
    for documento, origem_competencia, origem_contrato in sessao.execute(consulta):
        chave = _nome_chave(documento.nome)
        atual = melhores.get(chave)
        if atual is None or (documento.validade_ate or date.min) > (atual[0].validade_ate or date.min):
            melhores[chave] = (documento, origem_competencia, origem_contrato)
    return melhores


def _sugestao(documento: DocumentoMensal, sugestoes: dict) -> SugestaoOutroContrato | None:
    """Sugestão de reaproveitamento para um documento da empresa ainda sem anexo."""
    par = sugestoes.get(_nome_chave(documento.nome)) if documento.vale_outros_contratos and documento.anexo_id is None else None
    if par is None:
        return None
    origem, origem_competencia, origem_contrato = par
    return SugestaoOutroContrato(
        origem_id=origem.id, contrato_numero=origem_contrato.numero, competencia=origem.reaproveitado_de or origem_competencia.competencia,
        validade_ate=origem.validade_ate, arquivo_nome=origem.anexo.nome_original if origem.anexo else "",
    )


def _copiar_de_outro_contrato(documento: DocumentoMensal, par: tuple[DocumentoMensal, Competencia, Contrato]) -> None:
    """Copia o arquivo e a validade; a origem fica guardada para a tela (em cadeia, mantém a origem original)."""
    origem, origem_competencia, origem_contrato = par
    documento.anexo_id, documento.enviado_em, documento.enviado_por_id = origem.anexo_id, origem.enviado_em, origem.enviado_por_id
    documento.validade_ate = origem.validade_ate
    documento.reaproveitado_de = origem.reaproveitado_de or origem_competencia.competencia
    documento.reaproveitado_contrato = origem.reaproveitado_contrato or origem_contrato.numero


def _concluir_se_completo(sessao: Session, contrato: Contrato, competencia: Competencia, autor: Usuario) -> None:
    """Com todos os documentos anexados (obrigatórios e opcionais), a etapa do checklist conclui sozinha."""
    if all(d.anexo_id for d in competencia.documentos):
        concluir_etapa_paralela(competencia, "checklist")
        _estender_validos(sessao, contrato, competencia, autor)


def reaproveitar_de_outro_contrato(sessao: Session, contrato_id, competencia_id, documento_id: uuid.UUID, origem_id: uuid.UUID, autor: Usuario) -> None:
    """Etapa 5: traz para o documento o arquivo do mesmo documento da empresa, ainda válido, de outro contrato da mesma empresa."""
    contrato = obter_contrato(sessao, contrato_id)
    exigir_edicao(sessao, contrato, autor)
    competencia = _carregar_competencia(sessao, contrato, competencia_id)
    _exigir_etapa(competencia, "checklist", "O checklist")
    documento = next((d for d in competencia.documentos if d.id == documento_id), None)
    if documento is None:
        raise RegistroNaoEncontrado("Documento do checklist")
    if not documento.vale_outros_contratos or documento.anexo_id is not None:
        raise ErroRegraContrato("Este documento não aceita reaproveitamento de outro contrato (precisa ser documento da empresa e estar sem anexo).")
    par = _candidatos_outros_contratos(sessao, contrato, competencia).get(_nome_chave(documento.nome))
    if par is None or par[0].id != origem_id:
        raise ErroRegraContrato("O documento de origem não está mais disponível ou não vale para esta competência.")
    _copiar_de_outro_contrato(documento, par)
    sessao.flush()
    _concluir_se_completo(sessao, contrato, competencia, autor)
    _auditar(sessao, autor, "contrato.execucao.checklist.reaproveitar_contrato", contrato, competencia,
             documentos=[documento.nome], contrato_origem=par[2].numero)
    sessao.commit()


def reaproveitar_todos_de_outros_contratos(sessao: Session, contrato_id, competencia_id, autor: Usuario) -> list[str]:
    """Etapa 5: traz de uma vez todos os documentos da empresa que têm um igual, ainda válido, em outro contrato. Devolve os nomes."""
    contrato = obter_contrato(sessao, contrato_id)
    exigir_edicao(sessao, contrato, autor)
    competencia = _carregar_competencia(sessao, contrato, competencia_id)
    _exigir_etapa(competencia, "checklist", "O checklist")
    candidatos = _candidatos_outros_contratos(sessao, contrato, competencia)
    trazidos, origens = [], set()
    for documento in competencia.documentos:
        par = candidatos.get(_nome_chave(documento.nome))
        if par is not None and documento.vale_outros_contratos and documento.anexo_id is None:
            _copiar_de_outro_contrato(documento, par)
            trazidos.append(documento.nome)
            origens.add(par[2].numero)
    if not trazidos:
        raise ErroRegraContrato("Não há documentos válidos de outros contratos da empresa para trazer.")
    sessao.flush()
    _concluir_se_completo(sessao, contrato, competencia, autor)
    _auditar(sessao, autor, "contrato.execucao.checklist.reaproveitar_contrato", contrato, competencia,
             documentos=trazidos, contratos_origem=sorted(origens))
    sessao.commit()
    return trazidos


def _estender_validos(sessao: Session, contrato: Contrato, competencia: Competencia, autor: Usuario) -> None:
    """Com o checklist concluído, os documentos com validade ainda válidos passam para a competência seguinte."""
    reaproveitados = reaproveitar_validos(contrato, competencia)
    if reaproveitados:
        _auditar(sessao, autor, "contrato.execucao.checklist.reaproveitar", contrato, competencia, documentos=reaproveitados)


def enviar_documento_mensal(sessao: Session, contrato_id, competencia_id, documento_id: uuid.UUID, arquivo: BinaryIO, nome: str, autor: Usuario,
                            validade_ate: date | None = None) -> None:
    """Etapa 5: anexa o PDF de um documento do checklist mensal (documento com validade exige a data de validade)."""
    contrato = obter_contrato(sessao, contrato_id)
    exigir_edicao(sessao, contrato, autor)
    competencia = _carregar_competencia(sessao, contrato, competencia_id)
    _exigir_etapa(competencia, "checklist", "O checklist")
    documento = next((d for d in competencia.documentos if d.id == documento_id), None)
    if documento is None:
        raise RegistroNaoEncontrado("Documento do checklist")
    if documento.com_validade and validade_ate is None:
        raise ErroRegraContrato("Informe até quando o documento é válido.")
    documento.anexo = servico_anexos.guardar_pdf(sessao, arquivo, nome, "contrato-execucao-checklist", autor.id, contrato_id=contrato.id)
    documento.enviado_em, documento.enviado_por_id = agora_utc(), autor.id
    # Um envio novo substitui o arquivo (inclusive um reaproveitado) e a validade
    documento.validade_ate, documento.reaproveitado_de, documento.reaproveitado_contrato = (validade_ate if documento.com_validade else None), None, None
    sessao.flush()
    # Com todos os documentos anexados (obrigatórios e opcionais), a etapa conclui sozinha
    if all(d.anexo_id for d in competencia.documentos):
        concluir_etapa_paralela(competencia, "checklist")
        _estender_validos(sessao, contrato, competencia, autor)
    _auditar(sessao, autor, "contrato.execucao.checklist.enviar", contrato, competencia, documento=documento.nome)
    sessao.commit()


def _ordem_documento(documento: DocumentoMensal) -> tuple[bool, bool, int]:
    """Itens do modelo (obrigatórios e depois opcionais) e, por último, os incluídos durante o processo, na ordem em que entraram."""
    return (documento.incluido_no_processo, not documento.obrigatorio, documento.ordem)


def incluir_documento_mensal(sessao: Session, contrato_id, competencia_id, nome_documento: str, descricao: str, arquivo: BinaryIO, nome_arquivo: str,
                             autor: Usuario) -> None:
    """Etapa 5: inclui no checklist desta competência um documento que não estava no modelo (nome, descrição e PDF).

    O checklist do contrato é o ponto de partida: o documento incluído vale só para esta competência, nunca é obrigatório
    (não trava a conclusão) e não muda o modelo. Só com a etapa do checklist aberta."""
    contrato = obter_contrato(sessao, contrato_id)
    exigir_edicao(sessao, contrato, autor)
    competencia = _carregar_competencia(sessao, contrato, competencia_id)
    _exigir_etapa(competencia, "checklist", "O checklist")
    nome_documento = " ".join((nome_documento or "").split())
    if not nome_documento:
        raise ErroRegraContrato("Informe o nome do documento.")
    documento = DocumentoMensal(
        ordem=max((d.ordem for d in competencia.documentos), default=0) + 1, nome=nome_documento[:500], observacao=(descricao or "").strip()[:1000],
        obrigatorio=False, incluido_no_processo=True, incluido_por_id=autor.id, incluido_em=agora_utc(),
    )
    documento.anexo = servico_anexos.guardar_pdf(sessao, arquivo, nome_arquivo, "contrato-execucao-checklist", autor.id, contrato_id=contrato.id)
    documento.enviado_em, documento.enviado_por_id = agora_utc(), autor.id
    competencia.documentos.append(documento)
    _auditar(sessao, autor, "contrato.execucao.checklist.incluir", contrato, competencia, documento=documento.nome)
    sessao.commit()


def excluir_documento_mensal(sessao: Session, contrato_id, competencia_id, documento_id: uuid.UUID, autor: Usuario) -> None:
    """Etapa 5: exclui um documento incluído durante o processo (os do modelo não saem). Só com a etapa do checklist aberta."""
    contrato = obter_contrato(sessao, contrato_id)
    exigir_edicao(sessao, contrato, autor)
    competencia = _carregar_competencia(sessao, contrato, competencia_id)
    _exigir_etapa(competencia, "checklist", "O checklist")
    documento = next((d for d in competencia.documentos if d.id == documento_id), None)
    if documento is None:
        raise RegistroNaoEncontrado("Documento do checklist")
    if not documento.incluido_no_processo:
        raise ErroRegraContrato("Só os documentos incluídos durante o processo podem ser excluídos; os do checklist do contrato ficam.")
    if documento.anexo is not None:
        servico_anexos.descartar(documento.anexo)
    competencia.documentos.remove(documento)
    _auditar(sessao, autor, "contrato.execucao.checklist.excluir", contrato, competencia, documento=documento.nome)
    sessao.commit()


def concluir_checklist(sessao: Session, contrato_id, competencia_id, autor: Usuario) -> None:
    """Conclui a etapa com os obrigatórios anexados; os opcionais podem ficar sem anexo."""
    contrato = obter_contrato(sessao, contrato_id)
    exigir_edicao(sessao, contrato, autor)
    competencia = _carregar_competencia(sessao, contrato, competencia_id)
    _exigir_etapa(competencia, "checklist", "O checklist")
    faltando = [d.nome for d in competencia.documentos if d.obrigatorio and not d.anexo_id]
    if faltando:
        raise ErroRegraContrato("Anexe os documentos obrigatórios: " + "; ".join(faltando) + ".")
    concluir_etapa_paralela(competencia, "checklist")
    _estender_validos(sessao, contrato, competencia, autor)
    _auditar(sessao, autor, "contrato.execucao.checklist.concluir", contrato, competencia,
             opcionais_sem_anexo=[d.nome for d in competencia.documentos if not d.anexo_id])
    sessao.commit()


# ---------------------------------------------------------------------------------------------
# Etapa 6 — documento consolidado
# ---------------------------------------------------------------------------------------------

def pode_gerar_consolidado_novamente(contrato: Contrato, usuario: Usuario) -> bool:
    """Gerar o consolidado **novamente** (já existe um) é de todos que podem editar o contrato, com os mesmos direitos da primeira geração.

    A edição já é exigida por `gerar_consolidado` e pelo detalhe da competência (`pode_gerar_consolidado_novamente and pode_editar`); aqui não há restrição extra."""
    return True


def montar_despacho(sessao: Session, contrato_id, competencia_id) -> dict:
    """Texto do despacho de pagamento da competência, a partir da máscara ativa (Contratos → Modelos), para mostrar na tela e copiar.

    `html` vem nulo quando não há máscara ativa. Os dados são os atuais do contrato e da competência (nada é gravado).
    """
    contrato = obter_contrato(sessao, contrato_id)
    competencia = _carregar_competencia(sessao, contrato, competencia_id)
    modelo = sessao.scalar(select(ModeloGlobal).where(ModeloGlobal.tipo == "despacho", ModeloGlobal.ativo.is_(True)))
    if modelo is None:
        return {"html": None, "titulo": ""}
    designados = {d.papel: d.usuario_id for d in designacoes_vigentes(contrato)}
    usuarios = {u.id: u for u in sessao.scalars(select(Usuario).where(Usuario.id.in_(list(designados.values()))))} if designados else {}
    equipe = {papel: usuarios[uid] for papel, uid in designados.items() if uid in usuarios}
    dados = despacho_documento.valores(contrato, competencia, vencimento_pagamento(competencia), equipe)
    return {"html": despacho_documento.texto_html(modelo.conteudo.get("html", ""), dados),
            "titulo": f"Despacho de pagamento · Contrato {contrato.numero} · {dados['mescompetencia']}"}


def gerar_consolidado(sessao: Session, contrato_id, competencia_id, autor: Usuario) -> None:
    """Etapa 6: gera o PDF consolidado (todos os documentos da competência, na ordem de execução).

    Quem pode editar o contrato gera e gera novamente (substituir um
    consolidado existente) é só do gestor do contrato ou do SuperRoot, inclusive depois da OB.
    """
    contrato = obter_contrato(sessao, contrato_id)
    exigir_edicao(sessao, contrato, autor)
    competencia = _carregar_competencia(sessao, contrato, competencia_id)
    if competencia.etapa_atual not in ("consolidado", "ordem_bancaria", "concluida"):
        rotulos = {"medicao": "medição", "avaliacao": "avaliação", "nota_fiscal": "nota fiscal", "retencao": "retenção de tributos",
                   "cadin": "CADIN", "checklist": "checklist"}
        faltam = [rotulos[e] for e in etapas_da_competencia(competencia) if e in rotulos and e not in etapas_concluidas(competencia)]
        raise ErroRegraContrato("O documento consolidado só é gerado com todas as etapas anteriores concluídas. Falta concluir: "
                                + ", ".join(faltam) + ".")
    # Reaproveita o detalhe (mesmos números da tela) para montar o resumo executivo do PDF
    anexos = {a.id: a for a in sessao.scalars(select(Anexo).where(Anexo.id.in_(_ids_anexos(competencia))))}
    # Nome completo de quem enviou cada arquivo (vai na contracapa: "Enviado em … por …")
    ids_envio = {a.enviado_por_id for a in anexos.values() if a.enviado_por_id}
    enviados_por = {u.id: _nome(u) for u in sessao.scalars(select(Usuario).where(Usuario.id.in_(ids_envio)))} if ids_envio else {}
    detalhe = detalhar(sessao, contrato_id, competencia_id, autor)
    # Ciências que valem para a Folha de autenticação: as da medição e as do ateste da avaliação
    ciencias = [{"nome": c.nome, "papel": c.papel, "em": c.registrada_em} for c in competencia.ciencias]
    if competencia.avaliacao is not None:
        ciencias += [{"nome": c["nome"], "papel": c["papel"], "em": c["ciencia_em"]} for c in ciencias_ateste(competencia.avaliacao)]
    # Memorial do CADIN: só quando alguma consulta acusou pendência (depois da última certidão, sem texto de conclusão)
    memorial_id = None
    if any(c.possui_pendencia for c in competencia.consultas_cadin):
        memorial = servico_anexos.guardar_pdf_gerado(
            sessao, documentos_execucao.memorial_cadin(contrato, competencia, _nome(autor)), f"memorial-cadin-{contrato.numero_arquivo}-{competencia.competencia:%Y-%m}.pdf",
            "contrato-execucao-cadin-memorial", autor.id, contrato_id=contrato.id)
        sessao.flush()
        anexos[memorial.id], memorial_id = memorial, memorial.id
    # Diário de bordo: sempre que alguma ocorrência afeta a competência (com ou sem avaliação de qualidade), entra no consolidado
    from app.services.contratos.servico_diario import gerar_pdf as diario_pdf, ocorrencias_da_competencia

    diario_id = None
    ocorrencias = ocorrencias_da_competencia(contrato, competencia)
    if ocorrencias:
        diario = servico_anexos.guardar_pdf_gerado(
            sessao, diario_pdf(contrato, competencia.periodo_inicio, competencia.periodo_fim, _nome(autor), ocorrencias=ocorrencias),
            f"diario-de-bordo-{contrato.numero_arquivo}-{competencia.competencia:%Y-%m}.pdf", "contrato-execucao-diario", autor.id, contrato_id=contrato.id)
        sessao.flush()
        anexos[diario.id], diario_id = diario, diario.id
    conteudo, sha_composicao = documentos_execucao.consolidado(contrato, competencia, detalhe, anexos, _nome(autor), enviados_por, ciencias, memorial_id, diario_id)
    nome = f"consolidado-{contrato.numero_arquivo}-{competencia.competencia:%Y-%m}.pdf"
    anexo = servico_anexos.guardar_pdf_gerado(sessao, conteudo, nome, "contrato-execucao-consolidado", autor.id, contrato_id=contrato.id)
    competencia.consolidado_anexo, competencia.consolidado_em = anexo, agora_utc()
    sessao.flush()
    servico_autenticacao.registrar(sessao, anexo, sha_composicao, "consolidado", contrato, competencia, _nome(autor), competencia.consolidado_em,
                                   servico_autenticacao.retrato_ciencias(ciencias))
    if competencia.etapa_atual == "consolidado":
        competencia.etapa_atual = "ordem_bancaria"
    _auditar(sessao, autor, "contrato.execucao.consolidado", contrato, competencia)
    avisos.consolidado_gerado(sessao, competencia)
    sessao.commit()


# ---------------------------------------------------------------------------------------------
# Etapa 7 — ordem bancária
# ---------------------------------------------------------------------------------------------

def registrar_ordem_bancaria(sessao: Session, contrato_id, competencia_id, arquivo: BinaryIO, nome: str, autor: Usuario) -> None:
    """Anexa a OB, debita o valor autorizado nas NEs (em ordem) e conclui a competência.

    Quem edita o contrato pode; quem tem no perfil a ação própria "Lançar ordem bancária" também, em qualquer contrato (e só para isto).
    """
    from app.services.acl_acoes import ACAO_LANCAR_OB

    contrato = obter_contrato(sessao, contrato_id)
    if not servico_acl.tem_acao_no_perfil(sessao, autor, "contratos", ACAO_LANCAR_OB):
        exigir_edicao(sessao, contrato, autor)
    competencia = _carregar_competencia(sessao, contrato, competencia_id)
    _exigir_etapa(competencia, "ordem_bancaria", "A ordem bancária")
    anexo = servico_anexos.guardar_pdf(sessao, arquivo, nome, "contrato-execucao-ob", autor.id, contrato_id=contrato.id)
    concluir_ordem_bancaria(sessao, contrato, competencia, anexo, autor, origem="manual")
    sessao.commit()


def concluir_ordem_bancaria(sessao: Session, contrato: Contrato, competencia: Competencia, anexo, autor: Usuario | None, *, origem: str,
                            numero: str | None = None, data: date | None = None, valor: Decimal | None = None, descricao: str | None = None) -> Decimal:
    """Núcleo comum da OB (PDF juntado pela equipe ou pagamento achado no SIGEO): debita o valor a pagar nas NEs, na ordem, e conclui a competência.

    Sem `commit` (o chamador decide). Sem saldo nas NEs, a última fica negativa até o reforço (ver `movimentos_em_ordem`):
    a falta de saldo já foi assumida na ciência da medição. Devolve o valor debitado.
    """
    notas = _resolver_notas(contrato, [n.nota_id for n in competencia.notas])
    debito = valor_a_pagar(competencia)
    # Divide o valor a pagar entre as NEs na ordem escolhida
    lancamentos = movimentos_em_ordem(notas, debito)
    competencia.ob_anexo = anexo
    agora = agora_utc()
    # Um lançamento de pagamento no extrato de cada NE usada
    for nota, parcela in lancamentos:
        nota.movimentos.append(
            MovimentoNotaEmpenho(competencia_id=competencia.id, tipo="pagamento", debito=parcela, criado_por_id=autor.id, criado_em=agora)
        )
    competencia.ob_enviada_em = competencia.concluida_em = agora
    competencia.etapa_atual = "concluida"
    competencia.ob_origem, competencia.ob_numero, competencia.ob_data, competencia.ob_valor = origem, numero, data, valor
    competencia.ob_descricao_sigeo, competencia.ob_sigeo_pendencia, competencia.ob_sigeo_sugestoes = descricao, None, None
    # Encerra os avisos de "OB do SIGEO para conferir" desta competência (a OB chegou por qualquer caminho)
    from app.services.contratos import avisos

    avisos.ob_concluida(sessao, competencia)
    _auditar(sessao, autor, "contrato.execucao.ordem_bancaria" if origem == "manual" else "contrato.execucao.ordem_bancaria.sigeo", contrato, competencia,
             debito=debito, notas={n.numero: v for n, v in lancamentos or []}, ob=numero)
    return debito


# ---------------------------------------------------------------------------------------------
# Reabertura (SuperRoot ou gestor do contrato)
# ---------------------------------------------------------------------------------------------

def _descartar_checklist(sessao: Session, competencia: Competencia) -> None:
    """Descarta a cópia do checklist (e os anexos dela); ela é copiada de novo do checklist ativo quando a etapa recomeçar.

    Os documentos incluídos durante o processo ficam: não vêm do modelo, então a nova cópia não os traria de volta."""
    for documento in [d for d in competencia.documentos if not d.incluido_no_processo]:
        competencia.documentos.remove(documento)
    sessao.flush()


def _descartar_nota_fiscal(competencia: Competencia) -> None:
    """Remove as notas fiscais juntadas, o histórico de recusas e os dados de recebimento e de e-mail da etapa."""
    competencia.notas_fiscais.clear()
    competencia.despesas_variaveis.clear()
    competencia.recusas.clear()
    competencia.nf_recebida_em = competencia.prazo_pagamento_dias = competencia.origem_valor_nf = None
    competencia.email_nf_enviado_em = competencia.email_nf_ok = competencia.email_nf_erro = None
    competencia.email_nf_destinatarios = []


def _descartar_avaliacao(sessao: Session, competencia: Competencia) -> None:
    """Apaga a avaliação (notas, ciências, PDFs); ela é copiada de novo do formulário ativo quando a etapa recomeçar."""
    competencia.avaliacao = None
    sessao.flush()


def pode_reabrir(sessao: Session, contrato: Contrato, usuario: Usuario) -> bool:
    """Quem edita o contrato (equipe vigente, criador, controle total ou SuperRoot) reabre etapas, estorna pagamentos e zera competências."""
    return eh_administrador(sessao, usuario) or pode_editar(sessao, contrato, usuario)


def reabrir(sessao: Session, contrato_id, competencia_id, dados: Reabertura, autor: Usuario) -> None:
    """Volta a competência para uma etapa anterior, desfazendo as conclusões posteriores.

    Reabrir a etapa X mantém X preenchida e DESCARTA as posteriores (começam vazias; a avaliação é refeita com o
    formulário ativo). Anexos e histórico são mantidos (auditoria). Se a competência já estava paga, cada débito
    da OB ganha um lançamento de **estorno** no extrato da NE (o pagamento original permanece registrado).
    """
    contrato = obter_contrato(sessao, contrato_id)
    if not pode_reabrir(sessao, contrato, autor):
        raise SemPermissaoContrato("Somente a equipe do contrato, o criador ou o SuperRoot podem reabrir etapas e estornar pagamentos.")
    competencia = _carregar_competencia(sessao, contrato, competencia_id)
    # Só é possível voltar para uma etapa anterior à atual
    etapas = etapas_da_competencia(competencia)
    if dados.etapa not in etapas or etapas.index(dados.etapa) >= etapas.index(competencia.etapa_atual):
        raise ErroRegraContrato("Escolha uma etapa anterior à etapa atual desta competência.")
    _reabrir_etapa(sessao, contrato, competencia, dados, autor)
    sessao.commit()


def _anexos_para_descartar(sessao: Session, competencia: Competencia) -> list[Anexo]:
    """Arquivos de todas as etapas da competência (memórias, avaliação, notas, despesas, retenção, CADIN, checklist, consolidado e OB).

    Documentos do checklist reaproveitados de outra competência (documento da empresa) são de quem os juntou e ficam de fora.
    O anexo da justificativa da medição adicional também fica (é de quem a incluiu, não de uma etapa).
    """
    achados: dict[uuid.UUID, Anexo] = {}

    def juntar(anexo: Anexo | None) -> None:
        if anexo is not None and anexo.excluido_em is None:
            achados[anexo.id] = anexo

    for m in competencia.memorias:
        juntar(m.anexo), juntar(m.anexo_despesas)
    juntar(competencia.documento_executivo_anexo)
    a = competencia.avaliacao
    if a is not None:
        juntar(a.pdf_gerado_anexo), juntar(a.pdf_assinado_anexo), juntar(a.reconsideracao_anexo)
    for n in competencia.notas_fiscais:
        juntar(n.anexo), juntar(n.xml_anexo)
    for d in competencia.despesas_variaveis:
        juntar(d.anexo)
    for r in competencia.recusas:
        juntar(r.pdf_anexo)
        for nota in r.notas or []:
            for chave in ("anexo_id", "xml_anexo_id"):
                if nota.get(chave):
                    juntar(sessao.get(Anexo, uuid.UUID(str(nota[chave]))))
    for c in competencia.consultas_cadin:
        juntar(c.certidao_anexo), juntar(c.email_anexo)
    for documento in competencia.documentos:
        compartilhado = documento.anexo_id is not None and sessao.scalar(
            select(func.count(DocumentoMensal.id)).where(DocumentoMensal.anexo_id == documento.anexo_id, DocumentoMensal.competencia_id != competencia.id))
        if not compartilhado:
            juntar(documento.anexo)
    juntar(competencia.retencao_pdf_anexo), juntar(competencia.consolidado_anexo), juntar(competencia.ob_anexo)
    return list(achados.values())


def zerar(sessao: Session, contrato_id, competencia_id, autor: Usuario) -> None:
    """Zera a competência: todas as etapas voltam ao início, inclusive a medição (SuperRoot ou gestor).

    Estorna a OB se já paga, descarta avaliação, nota fiscal, retenção, CADIN, checklist e consolidado e apaga a medição
    (itens copiados, quantidades medidas, ciências, memórias, NEs escolhidas e e-mail). Os **arquivos** dessas etapas (memórias, PDFs da
    avaliação, notas fiscais e XMLs, notas de débito, retenção, CADIN, checklist, consolidado e OB) são **excluídos** (exclusão lógica: ficam em
    disco para a auditoria, que registra quantos foram); o histórico e a auditoria continuam. Na medição adicional os itens são mantidos
    (só as quantidades voltam a zero), pois ela não os recopia.
    """
    contrato = obter_contrato(sessao, contrato_id)
    if not pode_reabrir(sessao, contrato, autor):
        raise SemPermissaoContrato("Somente a equipe do contrato, o criador ou o SuperRoot podem zerar a competência.")
    competencia = _carregar_competencia(sessao, contrato, competencia_id)
    # Os arquivos precisam ser levantados antes: reabrir solta os objetos das etapas e perde o caminho até eles
    arquivos = _anexos_para_descartar(sessao, competencia)
    _reabrir_etapa(sessao, contrato, competencia, Reabertura(etapa="medicao", justificativa="Competência zerada"), autor)
    for anexo in arquivos:
        servico_anexos.descartar(anexo)
    # Na regular os itens saem junto: a medição recomeça e copia o cadastro de novo no próximo acesso
    if competencia.tipo == "adicional" or competencia.diferencas_manuais:
        # Mês travado por diferença retroativa manual também fica com os itens (no preço de antes): recopiar daria o preço novo.
        # A adicional não recopia o cadastro sozinha (`garantir_itens` só atende a regular): os itens ficam e só as quantidades voltam a zero
        for item in competencia.itens:
            item.quantidade_medida = ZERO
    else:
        competencia.itens.clear()
    competencia.notas.clear()
    competencia.memorias.clear()
    competencia.medicao_iniciada_em = None
    competencia.email_medicao_enviado_em = competencia.email_medicao_ok = competencia.email_medicao_erro = None
    competencia.email_medicao_destinatarios = []
    competencia.medicao_envio_solicitado, competencia.medicao_envio_prepostos = False, None
    competencia.prazo_contestacao_dias = competencia.contestacao_inicio_em = competencia.contestacao_limite_em = None
    competencia.documento_executivo_anexo_id, competencia.documento_executivo_versao = None, 0
    atualizar_executado(contrato)
    _auditar(sessao, autor, "contrato.execucao.zerar", contrato, competencia, arquivos_descartados=[a.nome_original for a in arquivos])
    sessao.commit()


def _reabrir_etapa(sessao: Session, contrato: Contrato, competencia: Competencia, dados: Reabertura, autor: Usuario) -> None:
    """Corpo da reabertura (sem validar a etapa nem gravar): usado por `reabrir` e `zerar`."""
    etapas = etapas_da_competencia(competencia)
    alvo = etapas.index(dados.etapa)

    def posterior(etapa: str) -> bool:
        """Etapa depois da escolhida. Retenção e checklist são paralelos: reabrir um não descarta os outros."""
        if etapa not in etapas or etapas.index(etapa) <= alvo:
            return False
        return not (etapa in ETAPAS_PARALELAS and dados.etapa in ETAPAS_PARALELAS)

    # Competência paga: estorna no extrato de cada NE o valor líquido que ela debitou
    estornos = {}
    if competencia.etapa_atual == "concluida":
        agora = agora_utc()
        for nota in contrato.notas_empenho:
            liquido = sum((m.debito for m in nota.movimentos if m.competencia_id == competencia.id), ZERO)
            if liquido > 0:
                nota.movimentos.append(
                    MovimentoNotaEmpenho(
                        competencia_id=competencia.id, tipo="estorno", debito=-liquido, justificativa=dados.justificativa,
                        criado_por_id=autor.id, criado_em=agora,
                    )
                )
                estornos[nota.numero] = liquido
        competencia.concluida_em = competencia.ob_enviada_em = None
        competencia.ob_anexo_id = None
        competencia.ob_origem = competencia.ob_numero = competencia.ob_data = competencia.ob_valor = competencia.ob_descricao_sigeo = None
        competencia.email_ob_enviado_em = competencia.email_ob_ok = competencia.email_ob_erro = None
        competencia.email_ob_destinatarios = []
    # A etapa escolhida volta a ficar aberta mantendo o que foi preenchido; as POSTERIORES são descartadas e
    # começam vazias quando a competência chegar a elas (anexos antigos continuam guardados, sem vínculo)
    descartadas = [e for e in etapas if posterior(e)]
    if "consolidado" in descartadas or dados.etapa == "consolidado":
        competencia.consolidado_anexo_id, competencia.consolidado_em = None, None
    if "cadin" in descartadas:
        competencia.consultas_cadin.clear()
    if "cadin" in descartadas or dados.etapa == "cadin":
        competencia.cadin_concluido_em = None
    if "checklist" in descartadas:
        _descartar_checklist(sessao, competencia)
    if "checklist" in descartadas or dados.etapa == "checklist":
        competencia.checklist_concluido_em = None
    if "retencao" in descartadas or dados.etapa == "retencao":
        competencia.retencao_concluida_em, competencia.retencao_pdf_anexo_id = None, None
        competencia.retencao_por_id, competencia.retencao_por_nome, competencia.retencao_discriminacao_conferida = None, "", False
    if "retencao" in descartadas:
        competencia.email_retencao_enviado_em = competencia.email_retencao_ok = competencia.email_retencao_erro = None
        competencia.email_retencao_destinatarios = []
    if "nota_fiscal" in descartadas:
        _descartar_nota_fiscal(competencia)
    if "nota_fiscal" in descartadas or dados.etapa == "nota_fiscal":
        competencia.nf_concluida_em = None
    if "avaliacao" in descartadas:
        _descartar_avaliacao(sessao, competencia)
    elif dados.etapa == "avaliacao" and competencia.avaliacao:
        competencia.avaliacao.concluida_em, competencia.avaliacao.pdf_assinado_anexo_id = None, None
    # Reabrir a medição apaga as ciências e recalcula o executado dos itens
    if dados.etapa == "medicao":
        competencia.medicao_concluida_em = None
        competencia.ciencias.clear()
        # Sobras de desconto de reajuste ainda não usadas voltam para esta competência
        recolher_sobras(sessao, competencia)
        atualizar_executado(contrato)
    etapa_anterior = competencia.etapa_atual
    competencia.etapa_atual = dados.etapa
    _auditar(sessao, autor, "contrato.execucao.reabrir", contrato, competencia, de=etapa_anterior, para=dados.etapa,
             justificativa=dados.justificativa, estornos=estornos, descartadas=descartadas)
