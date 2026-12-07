"""
===============================================================================
ARQUIVO: wiki.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Models SQLAlchemy do módulo Wiki (Base de Conhecimento): livros por setor,
artigos com visibilidade em três níveis e histórico de revisões.

RESUMO TÉCNICO:
- WikiLivro: coleção pertencente a um setor, com visibilidade padrão herdada
- WikiArtigo: artigo com status, proprietário, prazo de revisão e FTS
- WikiRevisao: snapshot de cada versão salva do artigo

FINALIDADE DE NEGÓCIO:
Manuais, procedimentos e soluções reutilizáveis da SPI; substitui o BookStack
externo. Artigos são sugeridos ao solicitante ao abrir chamados.

CONTEXTO NO SISTEMA:
Tabelas: wiki_livros, wiki_artigos, wiki_revisoes, wiki_artigo_autores.
Migrations: 42d3abe4f0b8_wiki_base_conhecimento.py, 5aca11b59afc_wiki_artigo_autores.py
===============================================================================
"""

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, JSON, String, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.banco import Base, agora_utc
from app.models.setor import Setor
from app.models.usuario import Usuario


class WikiLivro(Base):
    """Coleção de artigos pertencente a um setor. A visibilidade padrão é herdada pelos artigos."""
    __tablename__ = "wiki_livros"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    titulo: Mapped[str] = mapped_column(String(200), nullable=False)
    descricao: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Setor dono do livro; NULL = livro transversal (visível por regra de visibilidade)
    setor_id: Mapped[int | None] = mapped_column(ForeignKey("setores.id", ondelete="SET NULL"), nullable=True)
    # Padrão de visibilidade herdado pelos artigos: 'publica' | 'setor' | 'interna'
    visibilidade_padrao: Mapped[str] = mapped_column(String(20), nullable=False, default="setor", server_default=text("'setor'"))
    criado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True)
    icone: Mapped[str] = mapped_column(String(10), nullable=False, default="📖", server_default=text("'📖'"))
    ativo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    ordem: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc, onupdate=agora_utc)

    setor: Mapped["Setor | None"] = relationship("Setor", foreign_keys=[setor_id], lazy="selectin")
    criado_por: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[criado_por_id], lazy="selectin")
    artigos: Mapped[list["WikiArtigo"]] = relationship("WikiArtigo", back_populates="livro", lazy="select",
                                                        order_by="WikiArtigo.titulo")


class WikiArtigo(Base):
    """Artigo da Base de Conhecimento. Pode ter origem em um chamado resolvido ou ser escrito diretamente."""
    __tablename__ = "wiki_artigos"
    # Busca textual em português (título + corpo); criado pela migração 42d3abe4f0b8 e declarado aqui para o
    # autogenerate não propor apagá-lo. Só existe no PostgreSQL (o GIN e o to_tsvector não existem em outros bancos).
    __table_args__ = (
        Index("ix_wiki_artigos_fts", text("to_tsvector('portuguese', titulo || ' ' || coalesce(corpo, ''))"),
              postgresql_using="gin").ddl_if(dialect="postgresql"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    # NULL = artigo sem livro (legado / em rascunho sem categoria)
    livro_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("wiki_livros.id", ondelete="SET NULL"), nullable=True)
    titulo: Mapped[str] = mapped_column(String(300), nullable=False)
    corpo: Mapped[str] = mapped_column(Text, nullable=False)
    # Sobrescreve o visibilidade_padrao do livro quando diferente
    visibilidade: Mapped[str] = mapped_column(String(20), nullable=False, default="setor", server_default=text("'setor'"))
    # 'rascunho' | 'publicado' | 'desatualizado'
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="publicado", server_default=text("'publicado'"))
    tags: Mapped[list] = mapped_column(JSON, nullable=False, default=list, server_default=text("'[]'"))
    proprietario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True)
    revisar_ate: Mapped[date | None] = mapped_column(Date, nullable=True)
    chamado_origem_numero: Mapped[int | None] = mapped_column(ForeignKey("chamados.numero", ondelete="SET NULL"), nullable=True)
    criado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True)
    versao_atual: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    visualizacoes: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    ativo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc, onupdate=agora_utc)

    livro: Mapped["WikiLivro | None"] = relationship("WikiLivro", back_populates="artigos", lazy="selectin")
    proprietario: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[proprietario_id], lazy="selectin")
    criado_por: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[criado_por_id], lazy="selectin")
    revisoes: Mapped[list["WikiRevisao"]] = relationship("WikiRevisao", back_populates="artigo",
                                                          order_by="WikiRevisao.numero.desc()", lazy="select")
    autores: Mapped[list["WikiArtigoAutor"]] = relationship("WikiArtigoAutor", cascade="all, delete-orphan",
                                                             lazy="selectin")


class WikiArtigoAutor(Base):
    """Autores adicionais de um artigo avulso (sem livro). O proprietário já está em WikiArtigo.proprietario_id."""
    __tablename__ = "wiki_artigo_autores"

    artigo_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("wiki_artigos.id", ondelete="CASCADE"),
                                                   primary_key=True, index=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"), primary_key=True, index=True)

    usuario: Mapped["Usuario"] = relationship("Usuario", lazy="selectin")


class WikiRevisao(Base):
    """Snapshot de cada versão salva de um artigo wiki. Permite ver o histórico e comparar versões."""
    __tablename__ = "wiki_revisoes"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    artigo_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("wiki_artigos.id", ondelete="CASCADE"), nullable=False)
    titulo: Mapped[str] = mapped_column(String(300), nullable=False)
    corpo: Mapped[str] = mapped_column(Text, nullable=False)
    numero: Mapped[int] = mapped_column(Integer, nullable=False)
    autor_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    artigo: Mapped["WikiArtigo"] = relationship("WikiArtigo", back_populates="revisoes")
    autor: Mapped["Usuario | None"] = relationship("Usuario", foreign_keys=[autor_id], lazy="selectin")
