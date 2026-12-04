"""chamado_tipo_pendencia

Revision ID: 0e9de1585dc6
Revises: 5aca11b59afc
Create Date: 2026-12-04

"""
from alembic import op
import sqlalchemy as sa

revision = '0e9de1585dc6'
down_revision = 'd1e2f3a4b5c6'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('chamados', sa.Column('tipo_pendencia', sa.String(20), nullable=True))
    op.add_column('chamados', sa.Column('retorno_agendado_em', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('chamados', 'retorno_agendado_em')
    op.drop_column('chamados', 'tipo_pendencia')
