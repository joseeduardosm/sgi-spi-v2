# Criado por José Eduardo Santana Martins
# Este arquivo serve para definir as tabelas das correções de itens do contrato e o histórico dos itens.
"""Correção de erro de cadastro dos itens do contrato (preço e quantidades).

O autor **propõe**; todos os demais membros da equipe vigente precisam **aprovar** (ou um controle_total aprova sozinho).
Uma reprova cancela imediatamente. `HistoricoItemContrato` guarda o antes e o depois de cada mudança.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.banco import Base, agora_utc
from app.models.auditoria import TipoJson
from app.models.contratos.contrato import Contrato

SITUACOES_CORRECAO = ("pendente", "aplicada", "recusada", "cancelada")


class CorrecaoItens(Base):
    """Proposta de correção dos itens: pendente até todos da equipe aprovarem (ou um controle_total aprovar sozinho)."""

    __tablename__ = "contratos_correcoes_itens"
    __table_args__ = (CheckConstraint("situacao IN ('pendente', 'aplicada', 'recusada', 'cancelada')", name="ck_contratos_correcoes_situacao"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    contrato_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contratos.id", ondelete="CASCADE"), index=True)
    autor_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    autor_nome: Mapped[str] = mapped_column(String(250))
    justificativa: Mapped[str] = mapped_column(Text)
    # [{"item_id", "descricao", "campos": {campo: {"de", "para"}}}]
    mudancas: Mapped[list[dict[str, Any]]] = mapped_column(TipoJson)
    # Prévia no momento da proposta: competências abertas afetadas e variação do valor
    previa: Mapped[dict[str, Any]] = mapped_column(TipoJson)
    situacao: Mapped[str] = mapped_column(String(12), default="pendente")
    decidido_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    decidido_por_nome: Mapped[str] = mapped_column(String(250), default="")
    decidido_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    motivo_decisao: Mapped[str] = mapped_column(Text, default="")
    versao_cadastro: Mapped[int | None] = mapped_column(Integer)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    contrato: Mapped[Contrato] = relationship()
    votos: Mapped[list["VotoCorrecaoItens"]] = relationship(cascade="all, delete-orphan", lazy="selectin",
                                                            order_by="VotoCorrecaoItens.criado_em")


class VotoCorrecaoItens(Base):
    """Voto de aprovação ou reprovação de um membro da equipe numa proposta de correção."""

    __tablename__ = "contratos_correcoes_itens_votos"
    __table_args__ = (
        UniqueConstraint("correcao_id", "usuario_id", name="uq_correcoes_itens_votos_correcao_usuario"),
        CheckConstraint("decisao IN ('aprovado', 'reprovado')", name="ck_correcoes_itens_votos_decisao"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    correcao_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contratos_correcoes_itens.id", ondelete="CASCADE"), index=True)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    usuario_nome: Mapped[str] = mapped_column(String(250))
    decisao: Mapped[str] = mapped_column(String(10))
    justificativa: Mapped[str] = mapped_column(Text)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)


class HistoricoItemContrato(Base):
    """Uma linha por item alterado: o que mudou, quem, quando e a versão do cadastro resultante."""

    __tablename__ = "contratos_itens_historico"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    contrato_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contratos.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contratos_itens.id", ondelete="SET NULL"), index=True)
    descricao_item: Mapped[str] = mapped_column(String(1000))
    versao_cadastro: Mapped[int] = mapped_column(Integer)
    correcao_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contratos_correcoes_itens.id", ondelete="SET NULL"))
    autor_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    autor_nome: Mapped[str] = mapped_column(String(250))
    motivo: Mapped[str] = mapped_column(Text, default="")
    # {campo: {"de", "para"}}
    campos: Mapped[dict[str, Any]] = mapped_column(TipoJson)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)
