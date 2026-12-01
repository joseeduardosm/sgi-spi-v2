"""absorcao_contrato: tabela contratos_absorcoes e campo em_preparacao em contratos

Revision ID: e1f2g3h4i5j6
Revises: d4e5f6a7b8c9
Create Date: 2026-11-30
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "e1f2g3h4i5j6"
down_revision = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Campo em_preparacao no contrato (padrão False: não afeta contratos existentes)
    op.add_column("contratos", sa.Column("em_preparacao", sa.Boolean(), nullable=False, server_default="false"))

    # Tabela de auditoria das absorções
    op.create_table(
        "contratos_absorcoes",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("contrato_destino_id", sa.Uuid(), sa.ForeignKey("contratos.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("contrato_origem_id", sa.Uuid(), sa.ForeignKey("contratos.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("numero_origem", sa.String(60), nullable=False),
        sa.Column("grupos", postgresql.JSONB(), nullable=False),
        sa.Column("numero_modo", sa.String(30), nullable=False),
        sa.Column("excluir_origem", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("justificativa", sa.Text(), nullable=False),
        sa.Column("autor_id", sa.Integer(), sa.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True),
        sa.Column("autor_nome", sa.String(250), nullable=False),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("contratos_absorcoes")
    op.drop_column("contratos", "em_preparacao")
