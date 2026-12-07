# Criado por José Eduardo Santana Martins
# Este arquivo serve para definir as tabelas do Protocolo (numeração institucional de ofícios, portarias, resoluções etc.).
"""Módulo Protocolo.

- `TipoProtocolo`: tipo de documento (Ofício, Portaria…), cadastrado pela administração (CONTROLE_TOTAL).
- `SequenciaProtocolo`: faixa de números de um tipo **em um exercício** (a numeração reinicia a cada ano: "005/2026").
  A administração pode ampliá-la para trás e para frente.
- `NumeroProtocolo`: cada posição da faixa, materializada em linha para a reserva ser atômica e para a grade da tela.
  Estado derivado: livre, reservado, utilizado (tem documento) ou anulado.
- `EventoProtocolo`: linha do tempo do número (reservou, anexou, liberou, anulou…), que sobrevive a liberações.
- `ParametrosProtocolo`: configurações editáveis pelo admin (linha única, id = 1): prefixo SEI e prazo de alerta.
- `UnidadeSEI`: lista gerenciada de unidades do SEI (sigla + nome completo).
- `ProcessoSEI`: registro de processos do SEI (021.00000009/2023-27) com assunto, unidade e link.
"""

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.banco import Base, agora_utc
from app.models.anexo import Anexo
from app.models.auditoria import TipoJson
from app.models.setor import Setor

TIPOS_EVENTO = ("reservou", "lancou", "anexou", "liberou", "anulou", "sigilo", "vinculou", "ampliou")


class TipoProtocolo(Base):
    """Tipo de documento numerado."""
    __tablename__ = "protocolo_tipos"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    nome: Mapped[str] = mapped_column(String(200))
    # Nome em minúsculas (sem diferenciar maiúsculas) para garantir a unicidade no banco
    nome_chave: Mapped[str] = mapped_column(String(200), unique=True)
    # Origem no SGI SPI antigo (recarga idempotente da migração)
    origem_sgi_id: Mapped[str | None] = mapped_column(String(40), unique=True)
    # Setor que pode consumir os números do tipo (com os setores filhos); nulo = todos os usuários do Protocolo
    setor_id: Mapped[int | None] = mapped_column(ForeignKey("setores.id", ondelete="SET NULL"), index=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc, onupdate=agora_utc)

    setor: Mapped[Setor | None] = relationship(foreign_keys=[setor_id])
    sequencias: Mapped[list["SequenciaProtocolo"]] = relationship(back_populates="tipo", cascade="all, delete-orphan", order_by="SequenciaProtocolo.exercicio.desc()")


class SequenciaProtocolo(Base):
    """Faixa de números de um tipo em um exercício (ano)."""
    __tablename__ = "protocolo_sequencias"
    __table_args__ = (
        UniqueConstraint("tipo_id", "exercicio", name="uq_protocolo_sequencias_tipo_exercicio"),
        # A faixa reservada cabe dentro da sequência (fim + 1 = nenhum número liberado aos demais setores); migração f8b3c5d7e9a1
        CheckConstraint("liberar_a_partir_de IS NULL OR (liberar_a_partir_de >= inicio AND liberar_a_partir_de <= fim + 1)",
                        name="ck_protocolo_sequencias_liberar"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tipo_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("protocolo_tipos.id", ondelete="CASCADE"), index=True)
    exercicio: Mapped[int] = mapped_column(Integer)
    inicio: Mapped[int] = mapped_column(Integer)
    fim: Mapped[int] = mapped_column(Integer)
    # Números de `inicio` até `liberar_a_partir_de - 1` ficam "Reservado CGI" (só a Coordenadoria de Gestão e Infraestrutura dá andamento); nulo = nada reservado
    liberar_a_partir_de: Mapped[int | None] = mapped_column(Integer)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    tipo: Mapped[TipoProtocolo] = relationship(back_populates="sequencias")
    numeros: Mapped[list["NumeroProtocolo"]] = relationship(back_populates="sequencia", cascade="all, delete-orphan", order_by="NumeroProtocolo.numero")


class NumeroProtocolo(Base):
    """Um número da sequência: livre, reservado CGI (livre dentro da faixa da CGI), reservado, utilizado (com documento) ou anulado."""
    __tablename__ = "protocolo_numeros"
    __table_args__ = (
        UniqueConstraint("sequencia_id", "numero", name="uq_protocolo_numeros_sequencia_numero"),
        Index("ix_protocolo_numeros_reservado_por", "reservado_por_id", "reservado_em"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    sequencia_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("protocolo_sequencias.id", ondelete="CASCADE"), index=True)
    numero: Mapped[int] = mapped_column(Integer)
    finalidade: Mapped[str] = mapped_column(Text, default="")
    reservado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    reservado_por_nome: Mapped[str] = mapped_column(String(200), default="")
    reservado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    contrato_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contratos.id", ondelete="SET NULL"), index=True)
    anexo_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("anexos.id", ondelete="RESTRICT"))
    usado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Documento sigiloso: só quem reservou e o SuperRoot veem o conteúdo do arquivo (os dados e a linha do tempo seguem visíveis)
    sigiloso: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    anulado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    anulado_por_nome: Mapped[str | None] = mapped_column(String(200))
    motivo_anulacao: Mapped[str | None] = mapped_column(Text)
    origem_sgi_id: Mapped[str | None] = mapped_column(String(40), unique=True)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc, onupdate=agora_utc)

    sequencia: Mapped[SequenciaProtocolo] = relationship(back_populates="numeros")
    anexo: Mapped[Anexo | None] = relationship(foreign_keys=[anexo_id])
    eventos: Mapped[list["EventoProtocolo"]] = relationship(back_populates="numero", cascade="all, delete-orphan", order_by="EventoProtocolo.ocorrido_em")

    @property
    def estado(self) -> str:
        """`anulado` prevalece; depois `utilizado` (tem documento ou foi concluído sem documento), `reservado` e `livre`."""
        if self.anulado_em is not None:
            return "anulado"
        if self.anexo_id is not None or self.usado_em is not None:
            return "utilizado"
        if self.reservado_em is not None:
            return "reservado"
        return "reservado_cgi" if self.na_reserva_cgi else "livre"

    @property
    def na_reserva_cgi(self) -> bool:
        """O número está dentro da faixa reservada à CGI (do início da faixa até `liberar_a_partir_de`, exclusive)."""
        liberar = self.sequencia.liberar_a_partir_de if self.sequencia is not None else None
        return liberar is not None and self.numero < liberar


class EventoProtocolo(Base):
    """Linha do tempo de um número. Visível para quem tem acesso ao Protocolo, inclusive em documentos sigilosos."""
    __tablename__ = "protocolo_eventos"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    numero_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("protocolo_numeros.id", ondelete="CASCADE"), index=True)
    tipo: Mapped[str] = mapped_column(String(12))
    autor_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    autor_nome: Mapped[str] = mapped_column(String(200), default="")
    texto: Mapped[str] = mapped_column(Text, default="")
    dados: Mapped[dict | None] = mapped_column(TipoJson)
    ocorrido_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    numero: Mapped[NumeroProtocolo] = relationship(back_populates="eventos")


class ParametrosProtocolo(Base):
    """Configurações editáveis do Protocolo (linha única, id = 1).

    Separadas de rh_parametros porque são específicas do módulo Protocolo e não têm dependência do RH.
    O prazo de alerta migra da variável de ambiente para cá para ser editável pelo admin sem redeploy.
    """
    __tablename__ = "protocolo_parametros"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    # Prefixo do número SEI da unidade (ex.: "021"); gravado em cada processo no momento do cadastro
    prefixo_sei: Mapped[str] = mapped_column(String(10), default="021")
    # Prazo em dias; depois desse prazo sem documento, o responsável recebe aviso (e de novo ao dobro)
    dias_aviso: Mapped[int] = mapped_column(Integer, default=5)
    atualizado_por_nome: Mapped[str | None] = mapped_column(String(200))
    atualizado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class UnidadeSEI(Base):
    """Unidade organizacional que pode gerar processos SEI (sigla + nome completo).

    Gerenciada pelo admin em Parâmetros; usada como autocomplete no cadastro de ProcessoSEI.
    O processo grava sigla e nome por extenso para preservar o histórico se a unidade for renomeada.
    """
    __tablename__ = "protocolo_sei_unidades"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    sigla: Mapped[str] = mapped_column(String(50), index=True)
    nome: Mapped[str] = mapped_column(String(200))
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)


class ProcessoSEI(Base):
    """Processo do Sistema Eletrônico de Informações (SEI) registrado no Protocolo.

    O número formatado é: `{prefixo}.{numero_sequencial:08d}/{ano}-{verificador:02d}`.
    O prefixo é copiado de ParametrosProtocolo no momento do cadastro (imutabilidade histórica):
    mesmo que o parâmetro mude depois, o processo conserva o número com que foi registrado.
    Restrição UNIQUE em (prefixo, numero_sequencial, ano) evita duplicidade.
    """
    __tablename__ = "protocolo_processos_sei"
    __table_args__ = (
        UniqueConstraint("prefixo", "numero_sequencial", "ano", name="uq_protocolo_sei_prefixo_seq_ano"),
        Index("ix_protocolo_processos_sei_unidade", "sigla_unidade"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    # Prefixo gravado no cadastro; não muda mesmo que o parâmetro seja alterado depois
    prefixo: Mapped[str] = mapped_column(String(10))
    ano: Mapped[int] = mapped_column(Integer, index=True)
    numero_sequencial: Mapped[int] = mapped_column(Integer)
    verificador: Mapped[int] = mapped_column(Integer)
    data_geracao: Mapped[date] = mapped_column(Date)
    assunto: Mapped[str] = mapped_column(String(200))
    # Sigla e nome gravados por extenso; não são FK para preservar o histórico se a unidade for renomeada
    sigla_unidade: Mapped[str] = mapped_column(String(50))
    nome_unidade: Mapped[str] = mapped_column(String(200))
    link: Mapped[str | None] = mapped_column(String(2000))
    criado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    criado_por_nome: Mapped[str] = mapped_column(String(200), default="")
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc, onupdate=agora_utc)

    @property
    def numero_formatado(self) -> str:
        """Monta o número completo: ex. `021.00000009/2023-27`."""
        return f"{self.prefixo}.{self.numero_sequencial:08d}/{self.ano}-{self.verificador:02d}"
