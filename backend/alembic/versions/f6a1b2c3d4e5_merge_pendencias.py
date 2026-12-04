"""merge_pendencias

Revision ID: f6a1b2c3d4e5
Revises: 0e9de1585dc6, e5f6a1b2c3d4
Create Date: 2026-12-04

Merge: chamado_tipo_pendencia + drop_tarefas_dependencias
"""
from alembic import op

revision = 'f6a1b2c3d4e5'
down_revision = ('0e9de1585dc6', 'e5f6a1b2c3d4')
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
