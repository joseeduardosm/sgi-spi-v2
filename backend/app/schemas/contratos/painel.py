# Criado por José Eduardo Santana Martins
# Este arquivo serve para definir o formato dos dados do painel de contratos.
"""Schemas do painel de contratos (`/contratos/painel`) e do painel de vigências (`/contratos/painel/vigencias`).

O painel tem quatro blocos: minhas pendências (tarefas do usuário), alertas de risco da
carteira, execução orçamentária do exercício e números da carteira. O painel de vigências mostra a
vigência de cada contrato vigente, do que vence primeiro ao último.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.contratos.orcamento import OrcamentoCarteira
from app.schemas.contratos.tipos import ValorMonetario

# Tipos de pendência (cada um aponta para uma etapa ou tela onde o usuário precisa agir)
TipoPendencia = Literal[
    "medicao", "ciencia_medicao", "avaliacao", "ciencia_ateste", "nota_fiscal", "retencao", "cadin", "checklist", "consolidado", "ordem_bancaria",
    "prorrogacao", "reajuste", "repactuacao", "alteracao", "ciencia_alteracao", "base_execucao",
]
# Tipos de risco verificados em todos os contratos
TipoRisco = Literal["a_vencer_sem_prorrogacao", "vigencia_maxima", "reajuste_pendente", "empenho_insuficiente", "pagamento_vencido",
                    "pagamento_vencendo", "competencias_atrasadas"]


class Pendencia(BaseModel):
    """Uma tarefa do usuário logado, com o link direto para a tela onde ela é resolvida."""
    tipo: TipoPendencia
    contrato_id: uuid.UUID
    contrato_numero: str
    contrato_apelido: str
    descricao: str
    rota: str = Field(..., description="Caminho da tela no Angular (ex.: `/contratos/<id>/execucao/2026-05`).")
    desde: date | None = Field(None, description="Data de referência (fim do período, vencimento…) para ordenar por urgência.")


class Risco(BaseModel):
    """Um risco detectado em um contrato."""
    tipo: TipoRisco
    gravidade: Literal["alta", "media"]
    descricao: str
    rota: str = Field(..., description="Tela onde o risco é tratado.")
    data: date | None = Field(None, description="Data de referência (vencimento, fim da vigência…).")
    valor: ValorMonetario | None = Field(None, description="Valor em risco, quando se aplica (ex.: falta de empenho).")


class AlertasContrato(BaseModel):
    """Riscos de um contrato. Só entram riscos; as tarefas do dia a dia ficam em "Minhas pendências"."""

    contrato_id: uuid.UUID
    contrato_numero: str
    contrato_apelido: str
    empresa: str
    gravidade: Literal["alta", "media"] = Field(..., description="A maior gravidade entre os riscos do contrato.")
    riscos: list[Risco]


class MesExecucao(BaseModel):
    """Valores de um mês do exercício (alimenta o gráfico previsto × medido × pago)."""
    competencia: date
    previsto: ValorMonetario
    medido: ValorMonetario
    pago: ValorMonetario


class ExecucaoOrcamentaria(BaseModel):
    """Execução orçamentária do exercício: totais por mês e situação dos empenhos."""
    exercicio: int
    meses: list[MesExecucao]
    total_previsto: ValorMonetario
    total_medido: ValorMonetario
    total_pago: ValorMonetario
    empenhado: ValorMonetario = Field(..., description="Soma das NEs dos contratos filtrados.")
    consumido: ValorMonetario
    saldo_empenho: ValorMonetario


class NumerosCarteira(BaseModel):
    """Contagens e somas gerais da carteira de contratos."""
    contratos_ativos: int
    contratos_a_vencer: int
    contratos_encerrados: int
    valor_global_ativos: ValorMonetario
    base_mensal_ativos: ValorMonetario


class OpcaoFiltro(BaseModel):
    """Opção de um filtro (empresa ou contrato) no topo do painel."""
    id: uuid.UUID
    rotulo: str


class IndicadoresPainel(BaseModel):
    """Linha de indicadores do topo do painel (mesmos filtros de exercício, empresa e contrato)."""
    contratos_ativos: int
    valor_global_ativos: ValorMonetario
    percentual_pago: Decimal = Field(..., description="Pago ÷ previsto no exercício, em % (0 sem previsão).")
    percentual_previsto_ate_hoje: Decimal = Field(..., description="Parte do previsto do exercício que vence até o mês atual, em % (a marca na barra de execução).")
    competencias_em_andamento: int = Field(..., description="Competências com o período encerrado e ainda não concluídas (sem as anteriores ao corte de alertas).")
    valor_em_andamento: ValorMonetario = Field(..., description="Soma do valor a pagar dessas competências.")
    competencias_atrasadas: int = Field(..., description="Em andamento com a etapa atual além do prazo de referência.")
    atrasadas_criticas: int = Field(..., description="Atrasadas há mais que o próprio prazo de referência (o dobro do esperado).")
    contratos_a_vencer: int
    obs_para_conferir: int = Field(..., description="Competências com OB do SIGEO esperando a conferência da equipe.")


class EtapaPainel(BaseModel):
    """Quantas competências estão em uma etapa agora, no prazo e atrasadas, e o valor delas."""
    etapa: str
    rotulo: str
    no_prazo: int
    atrasadas: int
    valor: ValorMonetario


class GargaloEtapa(BaseModel):
    """Tempo médio de uma etapa nas competências que a concluíram no exercício, contra o prazo de referência."""
    etapa: str
    rotulo: str
    dias_medios: Decimal | None = Field(None, description="Média de dias corridos; nula se nenhuma competência concluiu a etapa no exercício.")
    referencia: int = Field(..., description="Prazo de referência em dias (Parâmetros de Contratos).")
    quantidade: int = Field(..., description="Competências que entraram na média.")


class CompetenciaAtencao(BaseModel):
    """Competência atrasada na etapa atual (tabela "Competências que exigem atenção")."""
    contrato_id: uuid.UUID
    contrato_numero: str
    contrato_apelido: str
    empresa: str
    competencia: str = Field(..., description="Rótulo, ex.: `09/2026`.")
    etapa: str
    etapa_rotulo: str
    valor: ValorMonetario
    dias_na_etapa: int
    referencia: int
    excesso: int = Field(..., description="Dias além do prazo de referência.")
    gravidade: Literal["alta", "media", "no_prazo"] = Field(..., description="`alta` quando o excesso passa do próprio prazo de referência; `media` quando passou; `no_prazo` quando não passou.")
    pendencia: str
    rota: str


class ContratoPainelLinha(BaseModel):
    """Linha de contrato nas listas do painel (execução do exercício por contrato e contratos a vencer)."""
    contrato_id: uuid.UUID
    numero: str
    apelido: str
    empresa: str
    situacao: str
    data_fim: date
    dias_restantes: int
    valor_global: ValorMonetario
    previsto: ValorMonetario = Field(..., description="Previsto no exercício (previsão mensal).")
    medido: ValorMonetario
    pago: ValorMonetario
    percentual_pago: Decimal = Field(..., description="Pago ÷ previsto no exercício, em %.")
    rota: str = Field(..., description="Tela do contrato no Angular.")


RecortePainel = Literal["andamento", "atrasadas", "etapa", "gargalo", "execucao", "a_vencer"]


class ListaPainel(BaseModel):
    """Dados por trás de um elemento do painel (resposta de `GET /api/contratos/painel/lista`)."""
    recorte: RecortePainel
    titulo: str
    descricao: str
    tipo: Literal["competencias", "contratos"] = Field(..., description="Qual das duas listas vem preenchida.")
    competencias: list[CompetenciaAtencao] = Field(default_factory=list)
    contratos: list[ContratoPainelLinha] = Field(default_factory=list)


class Painel(BaseModel):
    """Resposta completa do `GET /api/contratos/painel`."""
    hoje: date
    minhas_pendencias: list[Pendencia]
    alertas: list[AlertasContrato] = Field(..., description="Riscos agrupados por contrato, mais graves primeiro.")
    execucao: ExecucaoOrcamentaria
    numeros: NumerosCarteira
    orcamento: OrcamentoCarteira = Field(..., description="Saldo remanescente e decisões de empenho somados dos contratos visíveis (mesmos filtros).")
    empresas: list[OpcaoFiltro] = Field(..., description="Opções do filtro de empresa.")
    contratos: list[OpcaoFiltro] = Field(..., description="Opções do filtro de contrato.")
    atualizado_em: datetime = Field(..., description="Momento em que o painel foi calculado (a tela mostra \"Atualizado às\").")
    indicadores: IndicadoresPainel
    etapas: list[EtapaPainel] = Field(..., description="Competências em andamento por etapa, na ordem do fluxo.")
    gargalos: list[GargaloEtapa] = Field(..., description="Tempo médio de cada etapa no exercício × prazo de referência.")
    atencao: list[CompetenciaAtencao] = Field(..., description="Competências atrasadas, das mais além do prazo para as menos (até 30).")


# ---------------------------------------------------------------------------------------------
# Painel de vigências
# ---------------------------------------------------------------------------------------------

class VigenciaSegmento(BaseModel):
    """Um bloco de vigência: a inicial (sequência 1) ou uma prorrogação (2, 3…)."""
    sequencia: int
    inicio: date
    fim: date


class VigenciaContratoPainel(BaseModel):
    """Linha do painel de vigências: a linha do tempo de um contrato vigente, de `data_inicio` a `data_fim`."""
    contrato_id: uuid.UUID
    numero: str
    rotulo: str = Field(..., description="Apelido do contrato ou, sem apelido, a razão social da empresa.")
    empresa: str
    situacao: Literal["ativo", "a_vencer"] = Field(..., description="`a_vencer`: termina em até 90 dias.")
    data_inicio: date
    data_fim: date = Field(..., description="Fim da vigência atual.")
    dias_restantes: int = Field(..., description="Dias corridos de hoje até `data_fim` (0 = vence hoje).")
    data_limite_maxima: date = Field(..., description="Início + vigência máxima − 1 dia.")
    meses_prorrogaveis: int = Field(..., description="Meses que ainda cabem até a vigência máxima (0 = no limite).")
    vigencias: list[VigenciaSegmento] = Field(..., description="Vigência inicial e uma por termo aditivo de prorrogação, em ordem.")
    reajustes: list[date] = Field(..., description="Meses de referência dos reajustes concluídos.")


class PainelVigencias(BaseModel):
    """Resposta do `GET /api/contratos/painel/vigencias`."""
    hoje: date
    contratos: list[VigenciaContratoPainel] = Field(..., description="Contratos vigentes (ativos e a vencer), do que vence primeiro ao último.")
    empresas: list[OpcaoFiltro] = Field(..., description="Opções do filtro de empresa (empresas com contrato vigente).")
