"""drop_tarefas_dependencias

Revision ID: e5f6a1b2c3d4
Revises: d1e2f3a4b5c6
Create Date: 2026-12-04

Remove a tabela tarefas_dependencias do banco (funcionalidade de bloqueio/
dependências removida do sistema).
"""
from alembic import op
import sqlalchemy as sa

revision = 'e5f6a1b2c3d4'
down_revision = 'd1e2f3a4b5c6'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DROP TABLE IF EXISTS tarefas_dependencias CASCADE")


def downgrade() -> None:
    op.create_table(
        'tarefas_dependencias',
        sa.Column('tarefa_id', sa.UUID(), nullable=False),
        sa.Column('bloqueada_por_id', sa.UUID(), nullable=False),
        sa.PrimaryKeyConstraint('tarefa_id', 'bloqueada_por_id'),
    )
