"""
===============================================================================
ARQUIVO: models/ambiente.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Modelos SQLAlchemy para gestão de ambientes (prod ↔ homolog) e servidores parceiros.

RESUMO TÉCNICO:
ServidorParceiro: registra IP, usuário SSH, paths e modo de cada servidor parceiro.
Um ambiente pode ter 0 ou 1 parceiros ativos (prod conhece homolog e vice-versa).

CONTEXTO NO SISTEMA:
Lido e escrito por svc_ambiente.py e routes/ambiente.py.
Nunca sincronizado com o PostgreSQL do SGI.
===============================================================================
"""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from setup_agent.banco import Base


class ServidorParceiro(Base):
    """Servidor parceiro: produção conhece a homologação e vice-versa."""
    __tablename__ = "servidores_parceiros"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    nome: Mapped[str] = mapped_column(String(80))                 # ex.: "Homologação"
    ip: Mapped[str] = mapped_column(String(64))                   # IP ou hostname
    usuario_ssh: Mapped[str] = mapped_column(String(80))          # usuário do SSH
    path_projeto: Mapped[str] = mapped_column(String(512))        # /home/admin/projeto no parceiro
    path_vault: Mapped[str] = mapped_column(String(512))          # /home/admin/vault
    modo: Mapped[str] = mapped_column(String(20))                 # producao | homologacao
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    verificado_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # ok | erro | pendente | desconhecido
    estado_ssh: Mapped[str] = mapped_column(String(20), default="desconhecido")
    mensagem_ssh: Mapped[str] = mapped_column(String(512), default="")
