# Criado por José Eduardo Santana Martins
# Este arquivo serve para concentrar os cálculos de vigência, situação, pró-rata e valores dos contratos.
"""Cálculos do módulo de contratos: datas de vigência, situação e valores.

Funções puras (sem banco), para que carteira, detalhe, previsão e execução usem exatamente a
mesma regra. Valores monetários em `Decimal`, arredondados com meio para cima (ROUND_HALF_UP).
"""

import calendar
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

# Precisão do dinheiro (2 casas)
CENTAVO = Decimal("0.01")
# Preço unitário de item: 9 casas (cadastro, reajuste, repactuação, competências). Totais continuam em centavos.
PRECO_UNITARIO = Decimal("0.000000001")


class TipoItem(StrEnum):
    """Tipos de item: contínuo (quantidade fixa por mês) ou sob demanda (consumo variável)."""
    CONTINUO = "continuo"
    SOB_DEMANDA = "sob_demanda"


class Situacao(StrEnum):
    """Situações do contrato exibidas na carteira."""
    ATIVO = "ativo"
    A_VENCER = "a_vencer"
    ENCERRADO = "encerrado"
    SUSPENSO = "suspenso"


def arredondar(valor: Decimal) -> Decimal:
    """Arredonda para centavos, com meio para cima (0,005 → 0,01), como na contabilidade."""
    return valor.quantize(CENTAVO, rounding=ROUND_HALF_UP)


def somar_meses(data: date, meses: int) -> date:
    """Soma meses mantendo o dia; se o mês de destino for mais curto, usa o último dia dele."""
    # Converte para um índice de meses (0 = janeiro) para somar sem se preocupar com a virada de ano
    indice = data.month - 1 + meses
    ano, mes = data.year + indice // 12, indice % 12 + 1
    # `monthrange` devolve o número de dias do mês; evita datas inválidas como 31/02
    return date(ano, mes, min(data.day, calendar.monthrange(ano, mes)[1]))


def calcular_data_fim(inicio: date, meses: int) -> date:
    """Fim inclusivo de um prazo em meses: 01/01/2026 + 12 meses → 31/12/2026."""
    return somar_meses(inicio, meses) - timedelta(days=1)


def meses_em(inicio: date, fim: date) -> int:
    """Meses completos entre as datas (fim inclusivo). Períodos menores que um mês contam como 1."""
    if fim < inicio:
        return 0
    # Conta quantos meses cheios cabem no período, somando um mês de cada vez
    fim_exclusivo = fim + timedelta(days=1)
    meses = 0
    while somar_meses(inicio, meses + 1) <= fim_exclusivo:
        meses += 1
    return max(1, meses)


@dataclass(frozen=True)
class Vigencia:
    """Bloco fechado de vigência, numerado em ordem de início: as retroativas primeiro, depois a original e as prorrogações."""

    sequencia: int
    inicio: date
    fim: date
    # Vigência retroativa: anterior ao início original do contrato (cadastrada para expedir o reajuste retroativo)
    retroativa: bool = False

    @property
    def meses(self) -> int:
        """Duração da vigência em meses completos."""
        return meses_em(self.inicio, self.fim)


def montar_vigencias(
    data_inicio: date, data_fim: date, vigencia_inicial_meses: int, prorrogacoes: Iterable[tuple[date, date]] = (),
    retroativas: Iterable[tuple[date, date]] = (),
) -> list[Vigencia]:
    """Vigências retroativas, a original e uma vigência por prorrogação (`(inicio, novo_fim)`), em ordem.

    `data_inicio` é o início do contrato (o da vigência retroativa mais antiga, quando há). A vigência original
    começa no dia seguinte ao fim da última retroativa. Sem prorrogações, `data_fim` do contrato é o fim da
    original (vale para dados importados); com prorrogações, ele é reconstruído pela vigência inicial em meses.
    """
    antigas = sorted(retroativas)
    # A original começa depois da última retroativa
    inicio_original = antigas[-1][1] + timedelta(days=1) if antigas else data_inicio
    termos = sorted(prorrogacoes)
    fim_inicial = data_fim if not termos else calcular_data_fim(inicio_original, vigencia_inicial_meses)
    vigencias = [Vigencia(n, inicio, fim, retroativa=True) for n, (inicio, fim) in enumerate(antigas, start=1)]
    vigencias.append(Vigencia(len(antigas) + 1, inicio_original, fim_inicial))
    # Cada prorrogação vira uma vigência numerada depois da original
    vigencias += [Vigencia(n, inicio, fim) for n, (inicio, fim) in enumerate(termos, start=len(antigas) + 2)]
    return vigencias


def data_limite_maxima(data_inicio: date, vigencia_maxima_meses: int) -> date:
    """Último dia permitido somando todas as prorrogações possíveis (vigência máxima)."""
    return calcular_data_fim(data_inicio, vigencia_maxima_meses)


def calcular_situacao(data_fim: date, situacao_forcada: str | None, hoje: date) -> Situacao:
    """Situação do contrato na data `hoje`: a forçada manualmente (se houver) ou a calculada pelas datas."""
    if situacao_forcada:
        return Situacao(situacao_forcada)
    if hoje > data_fim:
        return Situacao.ENCERRADO
    # Um contrato fica "a vencer" quando faltam N dias ou menos para o fim da vigência (parâmetro de Contratos)
    from app.services.contratos.servico_parametros import valor

    return Situacao.A_VENCER if hoje + timedelta(days=valor("dias_vigencia_a_vencer")) >= data_fim else Situacao.ATIVO


@dataclass(frozen=True)
class ItemValor:
    """Dados do item necessários aos cálculos (desacoplado do modelo do banco)."""

    tipo: str
    quantidade_mensal: Decimal
    quantidade_total: Decimal
    valor_unitario: Decimal
    quantidade_executada: Decimal = Decimal(0)


def subtotal_mensal(item: ItemValor) -> Decimal:
    """Valor de um mês cheio do item: quantidade mensal × preço unitário."""
    return item.quantidade_mensal * item.valor_unitario


def base_mensal(itens: Sequence[ItemValor]) -> Decimal:
    """Soma dos subtotais mensais dos itens contínuos (itens sob demanda não têm base fixa)."""
    return arredondar(sum((subtotal_mensal(i) for i in itens if i.tipo == TipoItem.CONTINUO), Decimal(0)))


def quantidade_acumulada(item: ItemValor, meses_vigencia: int, limite_sob_demanda: Decimal | None = None) -> Decimal:
    """Quantidade total da vigência: mensal × meses (contínuo) ou o limite da vigência (sob demanda)."""
    if item.tipo == TipoItem.SOB_DEMANDA:
        return item.quantidade_total if limite_sob_demanda is None else limite_sob_demanda
    return item.quantidade_mensal * meses_vigencia


def quantidade_disponivel(item: ItemValor, meses_vigencia: int, limite_sob_demanda: Decimal | None = None) -> Decimal:
    """Quanto do item ainda pode ser executado na vigência (nunca negativo)."""
    return max(Decimal(0), quantidade_acumulada(item, meses_vigencia, limite_sob_demanda) - item.quantidade_executada)


def valor_global(
    itens: Sequence[ItemValor],
    meses_vigencia_atual: int,
    limites_sob_demanda: Sequence[Decimal | None] | None = None,
    valor_reajustado: Decimal | None = None,
) -> Decimal:
    """Valor da vigência atual. Prorrogações anteriores não somam: cada vigência é um período próprio.

    Depois de um reajuste, vale a fotografia `valor_reajustado`. `limites_sob_demanda` traz, na
    mesma ordem de `itens`, o limite do item na vigência atual (nulo = quantidade total original).
    """
    if valor_reajustado is not None:
        return arredondar(valor_reajustado)
    # Um limite por item; sem lista, todos usam a quantidade original
    limites = limites_sob_demanda or [None] * len(itens)
    total = sum(
        (quantidade_acumulada(item, meses_vigencia_atual, limite) * item.valor_unitario for item, limite in zip(itens, limites, strict=True)),
        Decimal(0),
    )
    return arredondar(total)


# ---------------------------------------------------------------------------------------------
# Períodos mensais e pró-rata (convenção comercial 30/360)
# ---------------------------------------------------------------------------------------------

# Precisão dos fatores de pró-rata (8 casas)
FATOR = Decimal("0.00000001")


def primeiro_dia(data: date) -> date:
    """Primeiro dia do mês da data."""
    return data.replace(day=1)


def ultimo_dia(data: date) -> date:
    """Último dia do mês da data (28, 29, 30 ou 31)."""
    return data.replace(day=calendar.monthrange(data.year, data.month)[1])


def dias_comerciais(inicio: date, fim: date) -> int:
    """Dias no mês pela convenção 30/360: o último dia civil de qualquer mês vale 30.

    Ex.: 15/01 a 31/01 = 16 dias (15 a 30); 01/02 a 28/02 = 30 dias; só 28/02 (último dia) = 1 dia.
    """
    # Pela convenção comercial, o último dia de qualquer mês é o dia 30 (fevereiro também "tem" 30 dias)
    dia_inicio = 30 if inicio == ultimo_dia(inicio) else min(inicio.day, 30)
    dia_fim = 30 if fim == ultimo_dia(fim) else min(fim.day, 30)
    # +1 porque início e fim entram na contagem
    return max(0, dia_fim - dia_inicio + 1)


@dataclass(frozen=True)
class PeriodoMensal:
    """Parte de um mês civil coberta por uma vigência."""

    competencia: date  # dia 1 do mês
    inicio: date
    fim: date
    sequencia_vigencia: int

    @property
    def fator(self) -> Decimal:
        """Fração do mês (1 = mês cheio)."""
        return (Decimal(dias_comerciais(self.inicio, self.fim)) / Decimal(30)).quantize(FATOR, rounding=ROUND_HALF_UP)


def meses_da_vigencia(vigencia: Vigencia) -> list[PeriodoMensal]:
    """Divide a vigência em meses civis; o primeiro e o último podem ser parciais."""
    periodos = []
    mes = primeiro_dia(vigencia.inicio)
    while mes <= vigencia.fim:
        # Cada mês é recortado pelo início e pelo fim da vigência
        periodos.append(
            PeriodoMensal(mes, max(mes, vigencia.inicio), min(ultimo_dia(mes), vigencia.fim), vigencia.sequencia)
        )
        mes = somar_meses(mes, 1)
    return periodos


def meses_parciais_do_contrato(vigencias: Sequence[Vigencia]) -> list[date]:
    """Retorna as datas de competência (dia 1) dos meses parciais do contrato.

    "Mês parcial" = primeiro ou último mês de uma vigência cujo fator < 1 (início após dia 1 ou
    fim antes do último dia). Vigências contínuas compartilham o mês de virada — se a virada
    acontece sem intervalo, esse mês é cheio na vigência mais recente e NÃO é parcial.
    """
    parciais: set[date] = set()
    for i, v in enumerate(vigencias):
        periodos = meses_da_vigencia(v)
        if not periodos:
            continue
        proximo_inicio = vigencias[i + 1].inicio if i + 1 < len(vigencias) else None
        ultimo_deste = periodos[-1]
        virada_continua = proximo_inicio is not None and v.fim + timedelta(days=1) == proximo_inicio
        for p in periodos:
            # Mês de virada contínua: será cheio na vigência seguinte, não é parcial aqui
            if p is ultimo_deste and virada_continua:
                continue
            if p.fator < Decimal(1):
                parciais.add(p.competencia)
    return sorted(parciais)


@dataclass(frozen=True)
class PeriodoExecucao:
    """Período de uma competência de execução: N meses civis (periodicidade), recortados pela vigência."""

    competencia: date
    inicio: date
    fim: date
    sequencia_vigencia: int
    meses: tuple[PeriodoMensal, ...]


def juntar_viradas_sem_interrupcao(partes: Iterable[PeriodoMensal]) -> list[PeriodoMensal]:
    """Partes de um mesmo mês civil, com as vigências **contínuas** juntadas numa parte só, da vigência mais recente.

    Regra da execução: o mês só é quebrado no início e no fim **de fato** do contrato. Na virada de uma vigência para a
    seguinte (prorrogação ou vigência retroativa) sem interrupção, a operação não parou: o mês é tratado **cheio**, na vigência
    nova (ex.: vigência 2 até 05/08 e vigência 3 a partir de 06/08 → agosto inteiro, 01 a 31/08, na vigência 3). Se houver
    intervalo entre as vigências (dias sem contrato), as partes continuam separadas, cada uma pelos seus dias.
    """
    juntas: list[PeriodoMensal] = []
    for parte in sorted(partes, key=lambda p: p.inicio):
        anterior = juntas[-1] if juntas else None
        # Sem nenhum dia de intervalo entre o fim da anterior e o início desta: a operação seguiu, o mês é um só
        if anterior is not None and anterior.fim + timedelta(days=1) == parte.inicio:
            juntas[-1] = PeriodoMensal(parte.competencia, anterior.inicio, parte.fim, parte.sequencia_vigencia)
        else:
            juntas.append(parte)
    return juntas


def periodos_de_execucao(vigencias: Sequence[Vigencia], periodicidade_meses: int) -> list[PeriodoExecucao]:
    """Competências por mês civil: a 1ª começa no início do contrato; cada uma agrupa N meses.

    **Uma prorrogação nunca corta a competência**, qualquer que seja a periodicidade: os meses de todas as vigências formam uma
    sequência só, agrupada de N em N, e a competência leva a sequência da vigência mais recente. O mês em que uma vigência
    termina e a seguinte começa **sem interrupção** é tratado cheio, na vigência nova (`juntar_viradas_sem_interrupcao`); só o
    início e o fim de fato do contrato (ou um intervalo entre vigências) deixam o mês parcial.
    """
    por_mes: dict[date, list[PeriodoMensal]] = {}
    for vigencia in vigencias:
        for parte in meses_da_vigencia(vigencia):
            por_mes.setdefault(parte.competencia, []).append(parte)
    # Vigências contínuas no mesmo mês viram uma parte só (mês cheio na vigência nova)
    por_mes = {mes: juntar_viradas_sem_interrupcao(partes) for mes, partes in por_mes.items()}
    meses_civis = sorted(por_mes)
    periodos = []
    for indice in range(0, len(meses_civis), periodicidade_meses):
        partes = sorted((p for m in meses_civis[indice : indice + periodicidade_meses] for p in por_mes[m]), key=lambda p: p.inicio)
        periodos.append(PeriodoExecucao(partes[0].competencia, partes[0].inicio, partes[-1].fim, partes[-1].sequencia_vigencia, tuple(partes)))
    return periodos


def quantidade_prevista_continua(quantidade_mensal: Decimal, calcula_pro_rata: bool, meses: Iterable[PeriodoMensal]) -> tuple[Decimal, Decimal]:
    """(quantidade prevista, fator em meses) de um item contínuo em um conjunto de meses.

    Com pró-rata, cada mês parcial conta pela fração 30/360; "sempre integral" conta mês cheio.
    """
    # Soma as frações dos meses (ou 1 por mês, se o item é sempre integral)
    fator = sum(((m.fator if calcula_pro_rata else Decimal(1)) for m in meses), Decimal(0))
    return (quantidade_mensal * fator).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP), fator
