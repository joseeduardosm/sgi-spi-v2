"""wiki: icone em livros e campo icone

Revision ID: a2cc9bef9723
Revises: 42d3abe4f0b8
Create Date: 2026-11-29

"""
from alembic import op
import sqlalchemy as sa

revision = 'a2cc9bef9723'
down_revision = '42d3abe4f0b8'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        'wiki_livros',
        sa.Column('icone', sa.String(10), nullable=False, server_default='📖'),
    )


def downgrade() -> None:
    op.drop_column('wiki_livros', 'icone')
