"""chamados: coluna fcr (First Contact Resolution)

Revision ID: a1b3c5d7e9f2
Revises: fbe529eab4b1
Create Date: 2026-11-28
"""
from alembic import op
import sqlalchemy as sa

revision = 'a1b3c5d7e9f2'
down_revision = '2e326642988a'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # NULL = não avaliado (chamado não resolvido ou importado sem dado);
    # True = resolvido no primeiro contato (FCR = sim);
    # False = exigiu retorno ao usuário (FCR = não).
    op.add_column('chamados', sa.Column('fcr', sa.Boolean(), nullable=True))


def downgrade() -> None:
    op.drop_column('chamados', 'fcr')
