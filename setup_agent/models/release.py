"""
===============================================================================
ARQUIVO: models/release.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Modelos ORM para releases, revisões, aprovações e implantações (Fase 5–6).

RESUMO TÉCNICO:
Implementa a máquina de estados da Release e as entidades relacionadas:
RevisaoRelease (versão candidata), AprovadorRelease (quem deve aprovar),
ManifestacaoRelease (aprovação ou reprovação com justificativa),
Implantacao (execução do deploy) e LogImplantacao (log de cada etapa).

FINALIDADE DE NEGÓCIO:
Rastreia o ciclo formal de aprovação e implantação de cada entrega do SGI,
com histórico imutável de quem aprovou, quando e com qual justificativa.

CONTEXTO NO SISTEMA:
Importado por banco.py na inicialização. Usado pelos serviços de Fase 5 e 6.
===============================================================================
"""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from setup_agent.banco import Base


class Release(Base):
    """Uma entrega do SGI com ciclo formal de aprovação.

    Estado segue máquina de estados estrita:
    rascunho → em_preparacao → em_validacao_ci → (falha_ci → em_correcao) |
    aguardando_aprovacao → (reprovada → em_correcao) | autorizada →
    agendada → em_implantacao → implantada | (falha → em_rollback → revertida)
    Cancelada e obsoleta são estados finais alternativos.
    """
    __tablename__ = "releases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # Título legível da release (ex.: "v2026.12.01 — Competência de diferença + Setup Agent Fase 0")
    titulo: Mapped[str] = mapped_column(String(200), nullable=False)
    # Objetivo de negócio desta release (preenchido pelo desenvolvedor)
    descricao_objetivo: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # Estado atual na máquina de estados
    estado: Mapped[str] = mapped_column(String(30), nullable=False, default="rascunho")
    # Commits dos dois repos no momento de criação da release
    commit_projeto: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    commit_vault: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    # Número da revisão atual (incrementado a cada nova candidatura CI)
    revisao_atual: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Hash SHA-256 do pacote aprovado (imutável após CI concluir com sucesso)
    hash_pacote: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Responsável pela release (id do usuário no SGI ou "admin" para o admin local)
    responsavel_id: Mapped[str] = mapped_column(String(50), nullable=False, default="admin")
    # Timestamps
    criado_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    atualizado_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    # Relacionamentos
    revisoes: Mapped[list["RevisaoRelease"]] = relationship("RevisaoRelease", back_populates="release", cascade="all, delete-orphan")
    aprovadores: Mapped[list["AprovadorRelease"]] = relationship("AprovadorRelease", back_populates="release", cascade="all, delete-orphan")
    implantacoes: Mapped[list["Implantacao"]] = relationship("Implantacao", back_populates="release", cascade="all, delete-orphan")


class RevisaoRelease(Base):
    """Uma versão candidata da release (resultado de um ciclo de CI).

    Cada vez que o pipeline CI é executado, uma nova revisão é criada.
    A revisão congela os commits e o hash do pacote gerado.
    Nova revisão invalida todas as manifestações anteriores.
    """
    __tablename__ = "revisoes_release"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    release_id: Mapped[int] = mapped_column(Integer, ForeignKey("releases.id", ondelete="CASCADE"), nullable=False, index=True)
    # Número sequencial da revisão dentro da release (1, 2, 3...)
    numero: Mapped[int] = mapped_column(Integer, nullable=False)
    # Commits exatos desta revisão
    commit_hash_projeto: Mapped[str] = mapped_column(String(40), nullable=False)
    commit_hash_vault: Mapped[str] = mapped_column(String(40), nullable=False)
    # Hash SHA-256 do pacote .tar.gz gerado pelo CI (imutável após geração)
    hash_pacote_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Providências tomadas para resolver a reprovação anterior (opcional, relevante a partir da revisão 2)
    providencias_sobre_reprovacao: Mapped[str] = mapped_column(Text, nullable=False, default="")
    criado_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    release: Mapped["Release"] = relationship("Release", back_populates="revisoes")
    manifestacoes: Mapped[list["ManifestacaoRelease"]] = relationship("ManifestacaoRelease", back_populates="revisao", cascade="all, delete-orphan")


class AprovadorRelease(Base):
    """Aprovador designado para uma release.

    A aprovação é unânime: todos os aprovadores devem manifestar-se.
    Nova revisão invalida as manifestações mas os aprovadores permanecem designados.
    """
    __tablename__ = "aprovadores_release"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    release_id: Mapped[int] = mapped_column(Integer, ForeignKey("releases.id", ondelete="CASCADE"), nullable=False, index=True)
    # ID do usuário no SGI (ou "admin" para o admin local do Setup Agent)
    usuario_id: Mapped[str] = mapped_column(String(50), nullable=False)
    # Nome legível para exibição
    usuario_nome: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    papel: Mapped[str] = mapped_column(String(50), nullable=False, default="aprovador")
    designado_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    release: Mapped["Release"] = relationship("Release", back_populates="aprovadores")


class ManifestacaoRelease(Base):
    """Aprovação ou reprovação de um aprovador em uma revisão específica.

    Vinculada à revisão, não à release: quando uma nova revisão é criada,
    as manifestações anteriores ficam registradas mas são consideradas inválidas.
    Reprovação SEMPRE exige justificativa (validado na rota).
    """
    __tablename__ = "manifestacoes_release"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    revisao_id: Mapped[int] = mapped_column(Integer, ForeignKey("revisoes_release.id", ondelete="CASCADE"), nullable=False, index=True)
    usuario_id: Mapped[str] = mapped_column(String(50), nullable=False)
    # "aprovado" ou "reprovado"
    decisao: Mapped[str] = mapped_column(String(20), nullable=False)
    # Obrigatório quando decisao == "reprovado"; deve ser rejeitado pela rota se vazio
    justificativa: Mapped[str] = mapped_column(Text, nullable=False, default="")
    em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    revisao: Mapped["RevisaoRelease"] = relationship("RevisaoRelease", back_populates="manifestacoes")


class Implantacao(Base):
    """Registro de uma execução do Release Engine para uma release.

    Cada tentativa de deploy cria uma Implantacao. Se falhar e houver rollback,
    o registro permanece com estado "revertida" para auditoria.
    """
    __tablename__ = "implantacoes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    release_id: Mapped[int] = mapped_column(Integer, ForeignKey("releases.id", ondelete="CASCADE"), nullable=False, index=True)
    # Como o pacote chegou ao servidor de destino
    modalidade: Mapped[str] = mapped_column(String(30), nullable=False)  # push_ssh | pull_github | download_ssh
    estado: Mapped[str] = mapped_column(String(30), nullable=False, default="iniciada")
    # Quem acionou (SuperRoot)
    acionado_por: Mapped[str] = mapped_column(String(50), nullable=False, default="admin")
    iniciada_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    concluida_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    release: Mapped["Release"] = relationship("Release", back_populates="implantacoes")
    logs: Mapped[list["LogImplantacao"]] = relationship("LogImplantacao", back_populates="implantacao", cascade="all, delete-orphan")


class LogImplantacao(Base):
    """Linha de log de uma etapa do Release Engine.

    Persistido no SQLite: sobrevive à reinicialização do servidor.
    Streamado via SSE para o frontend enquanto o deploy está em andamento.
    """
    __tablename__ = "logs_implantacao"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    implantacao_id: Mapped[int] = mapped_column(Integer, ForeignKey("implantacoes.id", ondelete="CASCADE"), nullable=False, index=True)
    # Nome da etapa (ex.: "backup_banco", "rsync_vault", "alembic_upgrade")
    etapa: Mapped[str] = mapped_column(String(50), nullable=False)
    mensagem: Mapped[str] = mapped_column(Text, nullable=False)
    # "info", "sucesso", "aviso", "erro"
    nivel: Mapped[str] = mapped_column(String(10), nullable=False, default="info")
    em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    implantacao: Mapped["Implantacao"] = relationship("Implantacao", back_populates="logs")
