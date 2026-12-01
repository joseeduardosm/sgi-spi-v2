"""
===============================================================================
ARQUIVO: models/banco.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Modelo de rastreamento das sincronizações do banco de dados.

RESUMO TÉCNICO:
SincronizacaoBanco: registra cada operação de sync prod → homolog com log
persistido etapa a etapa (sobrevive a reinicializações).

CONTEXTO NO SISTEMA:
Só existe em ambiente de homologação. Nunca é sobrescrito pelo sync —
o setup.db é banco separado do PostgreSQL do SGI.
===============================================================================
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from setup_agent.banco import Base


class SincronizacaoBanco(Base):
    __tablename__ = "sincronizacoes_banco"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    parceiro_id: Mapped[int] = mapped_column(Integer, ForeignKey("servidores_parceiros.id", ondelete="SET NULL"), nullable=True)
    parceiro_nome: Mapped[str] = mapped_column(String(80), default="")  # snapshot do nome no momento
    estado: Mapped[str] = mapped_column(String(20), default="em_andamento")  # em_andamento|concluida|falhou
    log: Mapped[str] = mapped_column(Text, default="")
    iniciada_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    concluida_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    iniciada_por: Mapped[str] = mapped_column(String(80), default="admin")
