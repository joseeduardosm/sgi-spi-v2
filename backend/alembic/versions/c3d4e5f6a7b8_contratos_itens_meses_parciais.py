# ARQUIVO: alembic/versions/c3d4e5f6a7b8_contratos_itens_meses_parciais.py
# AUTOR: José Eduardo Santana Martins
# FINALIDADE: Migration — cria tabela contratos_itens_meses_parciais para override de quantidade em meses parciais
# RESUMO TÉCNICO: CREATE TABLE contratos_itens_meses_parciais com UNIQUE(item_id, competencia)
# NEGÓCIO: Permite que o fiscal defina a quantidade exata de um mês parcial (início/fim fora do dia 1/último)
# CONTEXTO: Componente 2 do plano de versionamento de itens / meses parciais
"""contratos_itens_meses_parciais: override de quantidade em meses parciais

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-11-30
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "c3d4e5f6a7b8"
down_revision = "b2c3d4e5f6a7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "contratos_itens_meses_parciais",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("item_id", UUID(as_uuid=True), sa.ForeignKey("contratos_itens.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("competencia", sa.Date(), nullable=False),
        sa.Column("quantidade_manual", sa.Numeric(18, 4), nullable=False),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("criado_por_id", sa.Integer(), sa.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True),
        sa.UniqueConstraint("item_id", "competencia", name="uq_contratos_itens_meses_parciais_item_comp"),
    )


def downgrade() -> None:
    op.drop_table("contratos_itens_meses_parciais")
