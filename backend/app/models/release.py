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
Aprovação (decisão de 2026-12-07): ao enviar para a homologação, o dev escolhe
1 ou N aprovadores, escreve o que testar (texto rico) e o prazo (data e hora).
Cada envio é uma rodada. Com a holog no ar, cada aprovador recebe e-mail; a
release fica aprovada quando todos aprovam, e uma reprovação (com
justificativa) reprova a rodada na hora. Tudo fica em ReleaseHistorico.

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
from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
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

    # Rodada de aprovação atual (cada envio para a homologação abre uma nova; 0 = nunca enviada)
    rodada: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # O que os aprovadores devem testar (HTML limpo) e até quando
    instrucoes_teste: Mapped[str | None] = mapped_column(Text)
    prazo_teste: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Relacionamentos para leitura fácil nos schemas
    criador = relationship("Usuario", foreign_keys=[criado_por], lazy="select")
    aprovador = relationship("Usuario", foreign_keys=[aprovado_por], lazy="select")
    aprovadores = relationship("ReleaseAprovador", back_populates="release", cascade="all, delete-orphan",
                               order_by="ReleaseAprovador.criado_em", lazy="selectin")
    historico = relationship("ReleaseHistorico", back_populates="release", cascade="all, delete-orphan",
                             order_by="ReleaseHistorico.em", lazy="select")

    @property
    def aprovadores_atuais(self) -> list["ReleaseAprovador"]:
        """Aprovadores da rodada atual (lido pelo schema de saída)."""
        return self.aprovadores_da_rodada()

    @property
    def rodada_liberada(self) -> bool:
        """Rodada aberta para resposta: release em homologação e a holog desta rodada já subiu (evento `convites_enviados`),
        mesmo que algum convite não tenha saído (o aprovador responde pela tela)."""
        return self.estado == ESTADO_EM_HOLOG and any(h.evento == "convites_enviados" and h.rodada == self.rodada for h in self.historico)

    def aprovadores_da_rodada(self) -> list["ReleaseAprovador"]:
        """Aprovadores da rodada atual (sem os substituídos)."""
        return [a for a in self.aprovadores if a.rodada == self.rodada and a.situacao != APROVADOR_SUBSTITUIDO]


# Situação de cada aprovador numa rodada
APROVADOR_PENDENTE = "pendente"
APROVADOR_APROVADO = "aprovado"
APROVADOR_REPROVADO = "reprovado"
APROVADOR_ENCERRADO = "encerrado"  # a rodada terminou (reprovada por outro ou reenviada) sem a resposta dele
APROVADOR_SUBSTITUIDO = "substituido"  # o root trocou o aprovador


class ReleaseAprovador(Base):
    """Um aprovador de uma rodada da release: a resposta dele e os e-mails enviados."""

    __tablename__ = "releases_aprovadores"
    __table_args__ = (UniqueConstraint("release_id", "rodada", "usuario_id", name="uq_releases_aprovadores_rodada_usuario"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    release_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("releases.id", ondelete="CASCADE"), index=True)
    rodada: Mapped[int] = mapped_column(Integer)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"), index=True)
    situacao: Mapped[str] = mapped_column(String(20), default=APROVADOR_PENDENTE, server_default=APROVADOR_PENDENTE)
    # Justificativa da reprovação (obrigatória) ou da aprovação feita pelo root no lugar do aprovador
    justificativa: Mapped[str | None] = mapped_column(Text)
    respondido_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Quem respondeu, quando não foi o próprio aprovador (o root, no prazo vencido)
    respondido_por: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    # E-mails: convite (depois que a holog sobe) e lembretes (véspera e no prazo)
    email_enviado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lembrete_vespera_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lembrete_prazo_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc, server_default=sa.func.now())

    release = relationship("Release", back_populates="aprovadores")
    usuario = relationship("Usuario", foreign_keys=[usuario_id], lazy="joined")


class ReleaseHistorico(Base):
    """Evento da aprovação da release (envio, e-mails, aprovação, reprovação, lembretes, ações do root)."""

    __tablename__ = "releases_historico"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    release_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("releases.id", ondelete="CASCADE"), index=True)
    rodada: Mapped[int] = mapped_column(Integer)
    # Ex.: enviada, convites_enviados, holog_falhou, aprovado, reprovado, release_aprovada, cobranca, lembrete, aprovador_trocado
    evento: Mapped[str] = mapped_column(String(40))
    autor_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    autor_nome: Mapped[str] = mapped_column(String(200), default="", server_default="")
    texto: Mapped[str | None] = mapped_column(Text)
    dados: Mapped[dict] = mapped_column(JSON, default=dict)
    em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc, server_default=sa.func.now())

    release = relationship("Release", back_populates="historico")
