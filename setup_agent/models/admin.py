"""
===============================================================================
ARQUIVO: models/admin.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Modelos ORM para configurações internas e controle de operações do Setup Agent.

RESUMO TÉCNICO:
ConfigAdmin: tabela chave-valor para configurações persistidas do agente
(ex.: versão implantada, URL do parceiro confirmada, estado do wizard).
OperacaoAtiva: lock de operação — garante que só uma operação crítica
(deploy, backup, restore) rode por vez.

FINALIDADE DE NEGÓCIO:
Permite que o agente "lembre" do estado entre reinicializações (ex.: wizard
interrompido na etapa 3 pode ser retomado sem perda de progresso).

CONTEXTO NO SISTEMA:
Importado por banco.py na inicialização das tabelas.
===============================================================================
"""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from setup_agent.banco import Base


class ConfigAdmin(Base):
    """Tabela de configurações chave-valor do Setup Agent.

    Usada para guardar estado persistente: qual etapa do wizard foi concluída,
    qual versão foi implantada pela última vez, configurações de ambiente etc.
    """
    __tablename__ = "config_admin"

    # Identificador da configuração (ex.: "wizard_etapa_atual", "ultima_versao_implantada")
    chave: Mapped[str] = mapped_column(String(100), primary_key=True)
    # Valor em texto (números, paths, datas são serialized como string)
    valor: Mapped[str] = mapped_column(Text, nullable=False)
    # Quando foi gravado pela última vez
    atualizado_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class OperacaoAtiva(Base):
    """Lock de operação crítica — impede deploys/backups/restores simultâneos.

    Apenas uma operação crítica pode estar ativa por vez. Ao iniciar, o agente
    cria este registro; ao concluir (sucesso ou falha), remove. Se o servidor
    reiniciar com um registro aqui, o agente entra em modo de recuperação.
    """
    __tablename__ = "operacao_ativa"

    # Nome da operação em andamento (ex.: "deploy", "backup", "restore_banco")
    operacao: Mapped[str] = mapped_column(String(50), primary_key=True)
    # Identificador da release ou do objeto relacionado (pode ser vazio)
    referencia: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    # Quando a operação começou — permite calcular timeout e detectar travamentos
    iniciada_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    # Se True, a operação foi interrompida (ex.: reinicialização do servidor); aguarda ação manual
    interrompida: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
