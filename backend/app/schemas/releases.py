"""
===============================================================================
ARQUIVO: releases.py (schemas)
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Schemas Pydantic para entrada e saída do módulo de releases.

RESUMO TÉCNICO:
EntradaCriarRelease: dados para criar uma nova release (nome + ramo).
SaidaRelease: dados de uma release para exibição no frontend.
EntradaAprovarRelease / EntradaReprovarRelease: ações de aprovação.
SaidaLogLinha: linha do log de provisionamento em tempo real.

NEGÓCIO:
O ramo é validado para seguir o padrão de branches de feature (feat/, fix/,
chore/ etc.) e não colidir com branches reservados.

CONTEXTO NO SISTEMA:
Usados pelas rotas em app/api/routes/releases.py.
===============================================================================
"""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator


# Branches reservados que não podem ser usados como ramo de release
_RAMOS_RESERVADOS = {"main", "master", "estado-atual-servidor", "HEAD"}


class EntradaCriarRelease(BaseModel):
    """Dados para criar uma nova release."""
    nome: str = Field(..., min_length=3, max_length=100, description="Nome legível da release")
    ramo: str = Field(..., min_length=3, max_length=100, description="Nome do branch no GitHub (ex.: feat/chamados-patrimonio)")
    descricao: str | None = Field(None, max_length=500)

    @field_validator("ramo")
    @classmethod
    def validar_ramo(cls, v: str) -> str:
        # Converte espaços em hífens e deixa minúsculo
        v = v.strip().lower().replace(" ", "-")
        if v in _RAMOS_RESERVADOS:
            raise ValueError(f"O ramo '{v}' é reservado e não pode ser usado para uma release.")
        # Permite: letras, números, hífens, underlines e barras (feat/nome)
        import re
        if not re.match(r'^[a-z0-9_/-]+$', v):
            raise ValueError("O ramo deve conter apenas letras minúsculas, números, hífens, underlines e barras.")
        return v


class SaidaUsuarioSimples(BaseModel):
    """Dados mínimos de um usuário para exibição."""
    id: int
    # validation_alias: lê nome_completo do ORM; serializa como "nome" (o que o frontend usa)
    nome: str = Field(validation_alias="nome_completo")

    model_config = {"from_attributes": True, "populate_by_name": True}


class SaidaRelease(BaseModel):
    """Dados de uma release para exibição no frontend."""
    id: uuid.UUID
    nome: str
    ramo: str
    descricao: str | None
    estado: str
    # No model ORM: `criador` é a relação (objeto Usuario), `criado_por` é o FK int.
    # Usamos alias para mapear o campo do schema ao nome da relação.
    criado_por: SaidaUsuarioSimples | None = Field(None, alias="criador")
    criado_em: datetime
    aprovado_por: SaidaUsuarioSimples | None = Field(None, alias="aprovador")
    aprovado_em: datetime | None
    comentario: str | None
    holog_em: datetime | None
    prod_em: datetime | None
    # Testes automáticos da última homologação (em_execucao | aprovados | falharam | nao_executados)
    testes_situacao: str | None = None
    testes_resumo: str | None = None
    testes_commit: str | None = None
    testes_em: datetime | None = None

    model_config = {"from_attributes": True, "populate_by_name": True}


class EntradaAprovarRelease(BaseModel):
    """Dados para aprovar uma release (comentário opcional)."""
    comentario: str | None = Field(None, max_length=500)


class EntradaCommitPush(BaseModel):
    mensagem: str = Field(..., min_length=1, max_length=500)


class EntradaReprovarRelease(BaseModel):
    """Dados para reprovar uma release (motivo obrigatório)."""
    comentario: str = Field(..., min_length=5, max_length=500, description="Motivo da reprovação")
