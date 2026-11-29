"""wiki_artigo_autores — tabela de autores adicionais por artigo

Revision ID: 5aca11b59afc
Revises: a2cc9bef9723
Create Date: 2026-11-29
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '5aca11b59afc'
down_revision: Union[str, Sequence[str], None] = 'a2cc9bef9723'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'wiki_artigo_autores',
        sa.Column('artigo_id', postgresql.UUID(as_uuid=True),
                  sa.ForeignKey('wiki_artigos.id', ondelete='CASCADE'), nullable=False),
        sa.Column('usuario_id', sa.Integer(),
                  sa.ForeignKey('usuarios.id', ondelete='CASCADE'), nullable=False),
        sa.PrimaryKeyConstraint('artigo_id', 'usuario_id', name='wiki_artigo_autores_pkey'),
    )
    op.create_index('ix_wiki_artigo_autores_artigo_id', 'wiki_artigo_autores', ['artigo_id'])
    op.create_index('ix_wiki_artigo_autores_usuario_id', 'wiki_artigo_autores', ['usuario_id'])


def downgrade() -> None:
    op.drop_index('ix_wiki_artigo_autores_usuario_id', table_name='wiki_artigo_autores')
    op.drop_index('ix_wiki_artigo_autores_artigo_id', table_name='wiki_artigo_autores')
    op.drop_table('wiki_artigo_autores')
