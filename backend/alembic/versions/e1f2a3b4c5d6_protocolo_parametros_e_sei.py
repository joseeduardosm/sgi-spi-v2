"""
===============================================================================
ARQUIVO: e1f2a3b4c5d6_protocolo_parametros_e_sei.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Cria três tabelas para o submódulo Parâmetros e Processos SEI do Protocolo:
- protocolo_parametros: configurações editáveis pelo admin (linha única, id = 1)
- protocolo_sei_unidades: lista gerenciada de unidades (sigla + nome)
- protocolo_processos_sei: registro de processos do SEI com número formatado
  (ex.: 021.00000009/2023-27)

RESUMO TÉCNICO:
Tabelas relacionais sem remoção de dados existentes.
protocolo_processos_sei tem restrição UNIQUE em (prefixo, numero_sequencial, ano)
para evitar duplicidade de número SEI.
O campo `prefixo` é gravado por processo (imutabilidade histórica); idem
sigla_unidade e nome_unidade.

FINALIDADE DE NEGÓCIO:
Permite que o administrador configure o prefixo do SEI e o prazo de alerta,
e que qualquer usuário com acesso ao Protocolo registre processos SEI sem
precisar de planilha externa.

CONTEXTO NO SISTEMA:
Tabelas usadas por app/models/protocolo.py (ParametrosProtocolo, UnidadeSEI,
ProcessoSEI) e app/api/routes/protocolo.py.

===============================================================================
"""

from collections.abc import Sequence
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision: str = "e1f2a3b4c5d6"
down_revision: str | Sequence[str] | None = "fbe529eab4b1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # --- protocolo_parametros: configurações editáveis (linha única) ---
    op.create_table(
        "protocolo_parametros",
        sa.Column("id", sa.Integer(), primary_key=True, default=1),
        sa.Column("prefixo_sei", sa.String(10), nullable=False, server_default="021"),
        sa.Column("dias_aviso", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("atualizado_por_nome", sa.String(200), nullable=True),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=True),
    )
    # Insere a linha inicial com valores padrão
    op.execute(
        "INSERT INTO protocolo_parametros (id, prefixo_sei, dias_aviso) VALUES (1, '021', 5)"
    )

    # --- protocolo_sei_unidades: unidades gerenciadas pelo admin ---
    op.create_table(
        "protocolo_sei_unidades",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("sigla", sa.String(50), nullable=False),
        sa.Column("nome", sa.String(200), nullable=False),
        sa.Column("ativo", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_protocolo_sei_unidades_sigla", "protocolo_sei_unidades", ["sigla"])

    # --- protocolo_processos_sei: processos do SEI ---
    op.create_table(
        "protocolo_processos_sei",
        sa.Column("id", sa.Uuid(), primary_key=True),
        # Prefixo gravado no momento do cadastro (imutabilidade histórica)
        sa.Column("prefixo", sa.String(10), nullable=False),
        sa.Column("ano", sa.Integer(), nullable=False),
        sa.Column("numero_sequencial", sa.Integer(), nullable=False),
        sa.Column("verificador", sa.Integer(), nullable=False),
        sa.Column("data_geracao", sa.Date(), nullable=False),
        sa.Column("assunto", sa.String(200), nullable=False),
        # Sigla e nome gravados por extenso; independentes da tabela de unidades
        sa.Column("sigla_unidade", sa.String(50), nullable=False),
        sa.Column("nome_unidade", sa.String(200), nullable=False),
        sa.Column("link", sa.String(2000), nullable=True),
        sa.Column("criado_por_id", sa.Integer(), sa.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True),
        sa.Column("criado_por_nome", sa.String(200), nullable=False, server_default=""),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("prefixo", "numero_sequencial", "ano", name="uq_protocolo_sei_prefixo_seq_ano"),
    )
    op.create_index("ix_protocolo_processos_sei_ano", "protocolo_processos_sei", ["ano"])
    op.create_index("ix_protocolo_processos_sei_unidade", "protocolo_processos_sei", ["sigla_unidade"])


def downgrade() -> None:
    op.drop_table("protocolo_processos_sei")
    op.drop_table("protocolo_sei_unidades")
    op.drop_table("protocolo_parametros")
