# ARQUIVO: alembic/versions/b2c3d4e5f6a7_contratos_itens_versao.py
# AUTOR: José Eduardo Santana Martins
# FINALIDADE: Migration — adiciona campo versao em contratos_itens para versionamento de itens
# RESUMO TÉCNICO: ADD COLUMN versao INT NOT NULL DEFAULT 1
# NEGÓCIO: Permite rastrear versões do item após correções via CorrecaoItens; exibir sufixo _v{n} na UI
# CONTEXTO: Componente 1 do versionamento de itens do contrato
"""contratos_itens: adiciona campo versao

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-11-30
"""

from alembic import op
import sqlalchemy as sa

revision = "b2c3d4e5f6a7"
down_revision = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("contratos_itens", sa.Column("versao", sa.Integer(), server_default="1", nullable=False))


def downgrade() -> None:
    op.drop_column("contratos_itens", "versao")
