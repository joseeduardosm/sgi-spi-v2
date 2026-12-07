# Criado por José Eduardo Santana Martins
# Este arquivo serve para definir os dados da correção de itens do contrato (proposta, prévia, decisão e histórico).
"""Formatos da correção de itens (`/api/contratos/{id}/itens/correcoes`)."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field


class ItemCorrecao(BaseModel):
    """Valores novos de um item (só os campos enviados mudam)."""
    id: uuid.UUID
    tipo: str | None = Field(None, pattern="^(continuo|sob_demanda)$", description="Muda o tipo do item. Requer quantidade_mensal (contínuo) ou quantidade_total (sob demanda) se esses campos ficarem zerados.")
    valor_unitario: Decimal | None = Field(None, ge=0, max_digits=18, decimal_places=9, description="Preço unitário, até 9 casas.")
    quantidade_mensal: Decimal | None = Field(None, ge=0, max_digits=22, decimal_places=4)
    quantidade_total: Decimal | None = Field(None, ge=0, max_digits=22, decimal_places=4, description="Só sob demanda (teto da vigência).")
    unidade_fornecimento: str | None = Field(None, max_length=50)
    codigo_classe: str | None = Field(None, max_length=80)
    codigo_natureza_despesa: str | None = Field(None, max_length=80)
    codigo_siafisico: str | None = Field(None, max_length=80)
    codigo_catmat_catser: str | None = Field(None, max_length=80)
    calcula_pro_rata: bool | None = Field(None, description="Corrige a regra de pró-rata (proporcional ou sempre integral). Requer aprovação da equipe.")


class GravacaoCorrecao(BaseModel):
    """Proposta de correção: justificativa e os itens com os valores corretos."""
    justificativa: str = Field(..., min_length=20, max_length=4000, description="Por que o cadastro está errado (mínimo 20 caracteres).")
    itens: list[ItemCorrecao] = Field(..., min_length=1, max_length=200)


class Motivo(BaseModel):
    motivo: str = Field(..., min_length=3, max_length=2000)


class GravacaoVoto(BaseModel):
    """Voto num proposta de correção: aprovar ou reprovar com justificativa obrigatória."""
    decisao: str = Field(..., pattern="^(aprovado|reprovado)$")
    justificativa: str = Field(..., min_length=10, max_length=2000, description="Por que aprova ou reprova.")


class LeituraVoto(BaseModel):
    usuario_nome: str
    decisao: str
    justificativa: str
    criado_em: datetime


class PreviaCompetencia(BaseModel):
    competencia: str
    identificador: str
    itens_alterados: list[str]
    itens_incluidos: list[str]
    itens_removidos: list[str]
    valor_antes: str
    valor_depois: str
    variacao: str
    medicao_iniciada: bool
    ciencias_invalidadas: bool


class Previa(BaseModel):
    """O que a correção faria, sem gravar nada."""
    competencias_abertas: list[PreviaCompetencia]
    variacao_total: str = Field(..., description="Soma da variação do valor previsto das competências abertas.")
    congeladas: int = Field(..., description="Competências com medição concluída: nunca mudam.")
    fora_do_calendario: int = Field(..., description="Abertas que não seguem o calendário atual (ex.: migradas do SGI): não são sincronizadas.")
    avisos: list[str]


class MudancaItem(BaseModel):
    item_id: uuid.UUID
    descricao: str
    campos: dict[str, dict[str, Any]]


class LeituraCorrecao(BaseModel):
    id: uuid.UUID
    autor_id: int | None
    autor_nome: str
    justificativa: str
    mudancas: list[MudancaItem]
    previa: dict[str, Any]
    situacao: str
    decidido_por_nome: str
    decidido_em: datetime | None
    motivo_decisao: str
    criado_em: datetime
    votos: list[LeituraVoto] = Field(default_factory=list)
    faltam_votar: list[str] = Field(default_factory=list, description="Nomes dos membros da equipe vigente que ainda não votaram.")
    pode_votar: bool = Field(False, description="O usuário logado ainda pode votar nesta correção.")
    pode_cancelar: bool


class ListaCorrecoes(BaseModel):
    pode_propor: bool = Field(..., description="Equipe vigente, controle total ou SuperRoot.")
    ha_pendente: bool = Field(False, description="Há uma correção pendente: contrato suspenso para medição, reajuste e repactuação.")
    itens: list[LeituraCorrecao]


class EntradaHistorico(BaseModel):
    id: uuid.UUID
    item_id: uuid.UUID | None
    descricao_item: str
    versao_cadastro: int
    autor_nome: str
    motivo: str
    campos: dict[str, dict[str, Any]]
    criado_em: datetime
