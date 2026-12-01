# Criado por José Eduardo Santana Martins
# ARQUIVO: absorcao.py
# FINALIDADE: Schemas da operação de absorção de contrato (merge/migração de dados)
# RESUMO TÉCNICO: GravacaoAbsorcao (entrada), PreviaAbsorcao (simulação sem gravar), LeituraAbsorcao (histórico)
# NEGÓCIO: Permite corrigir erros estruturantes de cadastro transferindo dados do contrato errado para um novo correto
# CONTEXTO: Absorção atômica executada por controle_total; grupos são seções de dados que podem ser transferidas seletivamente
"""Schemas da absorção de contrato (`/api/contratos/{id}/absorcao`)."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

# Todos os grupos de dados transferíveis (mapeados em servico_absorcao.py)
GRUPOS_VALIDOS = frozenset({
    "dados_gerais", "numero", "sei",
    "equipe", "portarias",
    "notas_empenho", "competencias",
    "reajustes", "repactuacoes", "prorrogacoes", "alteracoes", "itens",
    "checklists", "diario", "documentos",
})

NumeroModo = Literal["manter_provisorio", "usar_origem", "sufixo_v2"]


class GravacaoAbsorcao(BaseModel):
    """Dados enviados pelo controle_total para executar a absorção."""
    contrato_origem_id: uuid.UUID = Field(..., description="Contrato de onde os dados serão puxados.")
    grupos: list[str] = Field(..., min_length=1, description="Grupos de dados a absorver. Deve conter ao menos um.")
    numero_modo: NumeroModo = Field("manter_provisorio", description="Como tratar o número quando grupo 'numero' é selecionado.")
    excluir_origem: bool = Field(False, description="Excluir o contrato origem após a absorção bem-sucedida.")
    justificativa: str = Field(..., min_length=20, max_length=4000)

    def grupos_validos(self) -> list[str]:
        return [g for g in self.grupos if g in GRUPOS_VALIDOS]


class ContagemGrupo(BaseModel):
    """Contagem de registros no origem e no destino para um grupo, usada na pré-visualização."""
    grupo: str
    secao: str
    rotulo: str
    quantidade_origem: int
    quantidade_destino: int
    # Se True, o grupo está pré-marcado como "não selecionar" porque destino já tem dados
    destino_tem_dados: bool


class AvisioDependencia(BaseModel):
    grupos_afetados: list[str]
    mensagem: str


class PreviaAbsorcao(BaseModel):
    """Simulação da absorção: contagens por grupo, avisos de dependência cruzada e resultado do número."""
    contrato_origem_id: uuid.UUID
    numero_origem: str
    contagens: list[ContagemGrupo]
    avisos: list[AvisioDependencia]
    numero_resultado: str = Field(..., description="Número que o contrato destino terá após a absorção (conforme numero_modo).")
    pode_absorver: bool


class LeituraAbsorcao(BaseModel):
    """Registro de uma absorção já realizada (auditoria)."""
    id: uuid.UUID
    contrato_destino_id: uuid.UUID
    contrato_origem_id: uuid.UUID | None
    numero_origem: str
    grupos: list[str]
    numero_modo: str
    excluir_origem: bool
    justificativa: str
    autor_nome: str
    criado_em: datetime
