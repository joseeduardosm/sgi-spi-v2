# Criado por José Eduardo Santana Martins
# ARQUIVO: absorcao.py
# FINALIDADE: Modelo de auditoria da operação de absorção entre contratos
# RESUMO TÉCNICO: Registra o que foi transferido (grupos) e o resultado (numero_modo, excluir_origem)
# NEGÓCIO: Corrige erros estruturantes de cadastro transferindo dados do contrato errado para um novo correto
# CONTEXTO: Operação atômica executada por controle_total; substitui a necessidade de excluir e recriar o contrato
"""Modelo de auditoria da absorção (merge) de contratos."""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.banco import Base, agora_utc
from app.models.auditoria import TipoJson


class AbsorcaoContrato(Base):
    """Registra cada absorção realizada: quem fez, o que foi transferido, o que aconteceu com o número e a origem.

    A absorção é atômica — não há estado pendente. Este registro existe apenas para auditoria.
    `contrato_origem_id` usa RESTRICT para que a origem não seja deletada em cascata por este registro;
    a exclusão da origem (quando `excluir_origem=True`) é feita manualmente pelo serviço ANTES de gravar.
    """
    __tablename__ = "contratos_absorcoes"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    # Contrato que recebeu os dados (o novo, correto)
    contrato_destino_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contratos.id", ondelete="CASCADE"), index=True)
    # Contrato que cedeu os dados (o antigo, com erros). SET NULL: se a origem for excluída, não perde o registro de auditoria
    contrato_origem_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contratos.id", ondelete="SET NULL"), index=True)
    # Número do contrato origem no momento da absorção (preserva auditoria mesmo se origem for excluída)
    numero_origem: Mapped[str] = mapped_column(String(60))
    # Grupos que foram absorvidos (ex.: ["competencias", "reajustes", "equipe"])
    grupos: Mapped[list] = mapped_column(TipoJson)  # JSONB no PostgreSQL
    # Como o número foi tratado: "manter_provisorio" | "usar_origem" | "sufixo_v2"
    numero_modo: Mapped[str] = mapped_column(String(30))
    # Se True, a origem foi excluída após a absorção
    excluir_origem: Mapped[bool] = mapped_column(Boolean, default=False)
    # Obrigatória: por que esta absorção foi necessária
    justificativa: Mapped[str] = mapped_column(Text)
    autor_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    autor_nome: Mapped[str] = mapped_column(String(250))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)
