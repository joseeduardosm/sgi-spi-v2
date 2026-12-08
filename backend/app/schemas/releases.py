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


class SaidaAprovador(BaseModel):
    """Aprovador de uma rodada e a resposta dele."""
    id: uuid.UUID
    usuario: SaidaUsuarioSimples
    situacao: str = Field(..., description="pendente, aprovado, reprovado ou encerrado (a rodada terminou sem a resposta dele).")
    justificativa: str | None = Field(None, description="Da reprovação, ou da aprovação feita pelo root no lugar dele.")
    respondido_em: datetime | None = None
    respondido_por: int | None = Field(None, description="Preenchido quando quem respondeu foi o root (prazo vencido).")
    email_enviado_em: datetime | None = Field(None, description="Convite enviado (a holog subiu).")
    lembrete_vespera_em: datetime | None = None
    lembrete_prazo_em: datetime | None = None

    model_config = {"from_attributes": True}


class SaidaEventoHistorico(BaseModel):
    """Evento da aprovação: enviada, convites_enviados, holog_falhou, aprovado, reprovado, aprovado_em_nome, release_aprovada, cobranca, lembrete, aprovador_trocado."""
    rodada: int
    evento: str
    autor_nome: str
    texto: str | None = Field(None, description="Instruções (enviada; HTML limpo) ou justificativa.")
    dados: dict
    em: datetime

    model_config = {"from_attributes": True}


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
    # Aprovação (decisão de 2026-12-07)
    rodada: int = Field(0, description="Rodada de aprovação atual (cada envio para a homologação abre uma; 0 = nunca enviada).")
    instrucoes_teste: str | None = Field(None, description="O que os aprovadores devem testar (HTML limpo).")
    prazo_teste: datetime | None = Field(None, description="Prazo para testar (data e hora).")
    aprovadores_atuais: list[SaidaAprovador] = Field(default_factory=list, description="Aprovadores da rodada atual.")
    rodada_liberada: bool = Field(False, description="Holog desta rodada no ar: os aprovadores já podem responder (mesmo se algum convite falhou).")

    model_config = {"from_attributes": True, "populate_by_name": True}


class EntradaEnvioHolog(BaseModel):
    """Envio para a homologação: aprovadores, o que testar e o prazo."""
    aprovadores_ids: list[int] = Field(..., min_length=1, description="1 ou N usuários que aprovam a release (todos precisam aprovar).")
    instrucoes: str = Field(..., min_length=1, max_length=50000, description="O que os aprovadores devem testar (HTML; limpo no servidor).")
    prazo: datetime = Field(..., description="Prazo para testar (data e hora, no futuro; sem fuso, vale o de São Paulo).")


class EntradaTrocarAprovador(BaseModel):
    """Troca de um aprovador pendente."""
    usuario_id: int


class EntradaJustificativa(BaseModel):
    """Justificativa (reprovação ou aprovação no lugar do aprovador)."""
    justificativa: str = Field(..., min_length=5, max_length=2000)


class EntradaProducaoDireta(BaseModel):
    """Subida direta para a produção (exceção do root): justificativa e o nome da release digitado para confirmar."""
    justificativa: str = Field(..., min_length=1, max_length=2000, description="Por que subir sem homologação/aprovação (mínimo 10 caracteres).")
    nome_confirmado: str = Field(..., max_length=200, description="O nome da release, digitado para confirmar.")


class SaidaAprovadorResumo(BaseModel):
    """Aprovador como o próprio aprovador vê (nome e situação)."""
    nome: str
    situacao: str


class SaidaAprovacao(BaseModel):
    """Release vista pelo aprovador (tela dedicada do dev)."""
    release_id: uuid.UUID
    nome: str
    descricao: str | None
    estado: str
    rodada: int
    instrucoes_teste: str | None
    prazo_teste: datetime | None
    prazo_vencido: bool
    link_homologacao: str
    minha_situacao: str = Field(..., description="Situação do usuário logado nesta rodada.")
    minha_justificativa: str | None = None
    pode_responder: bool = Field(..., description="Rodada liberada (holog no ar) e resposta dele pendente.")
    aprovadores: list[SaidaAprovadorResumo]


class EntradaCommitPush(BaseModel):
    mensagem: str = Field(..., min_length=1, max_length=500)

