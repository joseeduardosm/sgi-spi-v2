# Criado por José Eduardo Santana Martins
# Este arquivo serve para criar a tabela releases (esteira CI/CD dev → holog → produção).
"""releases: tabela da esteira CI/CD

Revision ID: d1e2f3a4b5c6
Revises: c4d8f2a1e9b3
Create Date: 2026-12-04 15:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'd1e2f3a4b5c6'
down_revision: Union[str, Sequence[str], None] = 'c4d8f2a1e9b3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "releases",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("nome", sa.String(100), nullable=False),
        sa.Column("ramo", sa.String(100), nullable=False),
        sa.Column("descricao", sa.Text(), nullable=True),
        sa.Column("estado", sa.String(30), nullable=False, server_default="desenvolvimento"),
        sa.Column("criado_por", sa.Integer(), nullable=True),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("aprovado_por", sa.Integer(), nullable=True),
        sa.Column("aprovado_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("comentario", sa.Text(), nullable=True),
        sa.Column("holog_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("prod_em", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["aprovado_por"], ["usuarios.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["criado_por"], ["usuarios.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("ramo"),
    )


def downgrade() -> None:
    op.drop_table("releases")
