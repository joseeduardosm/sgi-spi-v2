"""contratos_correcoes_itens_votos

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-11-30
"""
from alembic import op
import sqlalchemy as sa

revision = "d4e5f6a7b8c9"
down_revision = "c3d4e5f6a7b8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "contratos_correcoes_itens_votos",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("correcao_id", sa.Uuid(), nullable=False),
        sa.Column("usuario_id", sa.Integer(), nullable=True),
        sa.Column("usuario_nome", sa.String(250), nullable=False),
        sa.Column("decisao", sa.String(10), nullable=False),
        sa.Column("justificativa", sa.Text(), nullable=False),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["correcao_id"], ["contratos_correcoes_itens.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["usuario_id"], ["usuarios.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("correcao_id", "usuario_id", name="uq_correcoes_itens_votos_correcao_usuario"),
        sa.CheckConstraint("decisao IN ('aprovado', 'reprovado')", name="ck_correcoes_itens_votos_decisao"),
    )
    op.create_index("ix_contratos_correcoes_itens_votos_correcao_id", "contratos_correcoes_itens_votos", ["correcao_id"])


def downgrade() -> None:
    op.drop_index("ix_contratos_correcoes_itens_votos_correcao_id", table_name="contratos_correcoes_itens_votos")
    op.drop_table("contratos_correcoes_itens_votos")
