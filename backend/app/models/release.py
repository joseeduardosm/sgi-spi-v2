"""
===============================================================================
ARQUIVO: release.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Modelo da tabela `releases` — rastreia cada release (branch de feature) desde
a criação até o deploy em produção.

RESUMO TÉCNICO:
Uma release representa um branch do GitHub e percorre os estados:
desenvolvimento → em_holog → aprovada/reprovada → em_producao → concluida.
Se o provisionamento da holog ou o deploy falhar: falha_holog / falha_producao
(dá para tentar a mesma etapa de novo).
O histórico de quem aprovou, quando foi para holog e quando foi para produção
fica registrado nos campos de auditoria.

NEGÓCIO:
Permite que toda a esteira de CI/CD (criar branch, provisionar ambientes,
aprovar e fazer deploy) seja operada pelo frontend do SGI sem usar o terminal.

CONTEXTO NO SISTEMA:
Lido pelo módulo de releases (app/api/routes/releases.py).
===============================================================================
"""

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy import DateTime, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.banco import Base, agora_utc

# Estados válidos de uma release
ESTADO_DESENVOLVIMENTO = "desenvolvimento"
ESTADO_EM_HOLOG = "em_holog"
ESTADO_APROVADA = "aprovada"
ESTADO_REPROVADA = "reprovada"
ESTADO_EM_PRODUCAO = "em_producao"
ESTADO_CONCLUIDA = "concluida"
# Falhas: a release pode tentar de novo a etapa que falhou
ESTADO_FALHA_HOLOG = "falha_holog"
ESTADO_FALHA_PRODUCAO = "falha_producao"

# Resultado dos testes da homologação
TESTES_EM_EXECUCAO = "em_execucao"
TESTES_APROVADOS = "aprovados"
TESTES_FALHARAM = "falharam"
TESTES_NAO_EXECUTADOS = "nao_executados"

ESTADOS_VALIDOS = (
    ESTADO_DESENVOLVIMENTO,
    ESTADO_EM_HOLOG,
    ESTADO_APROVADA,
    ESTADO_REPROVADA,
    ESTADO_EM_PRODUCAO,
    ESTADO_CONCLUIDA,
    ESTADO_FALHA_HOLOG,
    ESTADO_FALHA_PRODUCAO,
)


class Release(Base):
    """Representa uma release (branch de feature) na esteira de CI/CD."""

    __tablename__ = "releases"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    # Nome legível para o usuário (ex.: "Vinculação chamado-patrimônio")
    nome: Mapped[str] = mapped_column(String(100), nullable=False)
    # Nome do branch no GitHub (ex.: "feat/chamados-patrimonio")
    ramo: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    descricao: Mapped[str | None] = mapped_column(Text)
    # Estado atual na esteira
    estado: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default=ESTADO_DESENVOLVIMENTO,
        server_default=ESTADO_DESENVOLVIMENTO,
    )

    # Quem criou e quando
    criado_por: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc, server_default=sa.func.now())

    # Quem aprovou/reprovou e quando
    aprovado_por: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    aprovado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Comentário de aprovação ou motivo de reprovação
    comentario: Mapped[str | None] = mapped_column(Text)

    # Carimbos de quando passou por cada ambiente
    holog_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Testes automáticos da última homologação: rodam depois que a holog sobe e não impedem a validação pelo
    # frontend, mas o deploy em produção só sai com `aprovados` e instala exatamente `testes_commit`
    testes_situacao: Mapped[str | None] = mapped_column(String(20))
    testes_resumo: Mapped[str | None] = mapped_column(Text)
    testes_commit: Mapped[str | None] = mapped_column(String(40))
    testes_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    prod_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Relacionamentos para leitura fácil nos schemas
    criador = relationship("Usuario", foreign_keys=[criado_por], lazy="select")
    aprovador = relationship("Usuario", foreign_keys=[aprovado_por], lazy="select")
