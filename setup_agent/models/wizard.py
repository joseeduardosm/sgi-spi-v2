"""
===============================================================================
ARQUIVO: models/wizard.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Modelos SQLAlchemy para o wizard de instalação — estado persistido em setup.db.

RESUMO TÉCNICO:
PassoWizard: um registro por passo (1–9), com estado, configuração JSON e log.
ConfigWizard: chave-valor para configuração global do wizard (modo, completed_em).

CONTEXTO NO SISTEMA:
Lido e escrito exclusivamente por svc_wizard.py e routes/wizard.py.
Não é sincronizado com o banco PostgreSQL do SGI.
===============================================================================
"""

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from setup_agent.banco import Base


class PassoWizard(Base):
    """Estado de cada passo do wizard de instalação."""
    __tablename__ = "passos_wizard"

    numero: Mapped[int] = mapped_column(Integer, primary_key=True)
    nome: Mapped[str] = mapped_column(String(80))
    # pendente | em_andamento | concluido | erro
    estado: Mapped[str] = mapped_column(String(20), default="pendente")
    # Configuração submetida pelo usuário (JSON serializado como texto)
    configuracao: Mapped[str] = mapped_column(Text, default="{}")
    # Log de execução acumulado
    log: Mapped[str] = mapped_column(Text, default="")
    iniciado_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    concluido_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
