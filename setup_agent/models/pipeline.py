"""
===============================================================================
ARQUIVO: models/pipeline.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Modelo ORM para execuções do pipeline CI do Setup Agent.

RESUMO TÉCNICO:
PipelineExecucao rastreia o estado e o log de uma execução do CI associada
a uma RevisaoRelease. O log é acumulado em texto para polling do frontend.
Mesmo padrão do PassoWizard (background thread + polling).

CONTEXTO NO SISTEMA:
Importado por banco.py. Usado por svc_pipeline.py e routes/releases.py.
===============================================================================
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from setup_agent.banco import Base


class PipelineExecucao(Base):
    """Uma execução do pipeline CI associada a uma RevisaoRelease.

    Cada ciclo de CI gera uma PipelineExecucao. Se falhou, uma nova revisão
    cria uma nova execução. O log é acumulado por svc_pipeline.py enquanto
    as etapas rodam em background.
    """
    __tablename__ = "pipeline_execucoes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # Revisão da release a que esta execução pertence
    revisao_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("revisoes_release.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    # Estados possíveis: pendente | em_andamento | concluido | falhou
    estado: Mapped[str] = mapped_column(String(20), nullable=False, default="pendente")
    # Etapa em andamento agora (nome legível para o frontend)
    etapa_atual: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    # Log acumulado de todas as etapas (linha por linha, appended)
    log: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # Hash SHA-256 do pacote gerado; preenchido apenas quando concluido com sucesso
    hash_pacote: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Timestamps
    iniciado_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    concluido_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Relacionamento inverso (não declarado no lado RevisaoRelease para manter release.py simples)
