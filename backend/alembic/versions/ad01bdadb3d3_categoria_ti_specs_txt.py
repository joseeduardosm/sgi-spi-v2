"""categoria_ti_specs_txt

Revision ID: ad01bdadb3d3
Revises: 7b8c21fcc5a5
Create Date: 2026-11-24 14:26:22.589198

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'ad01bdadb3d3'
down_revision: Union[str, Sequence[str], None] = '7b8c21fcc5a5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Adiciona coluna exige_specs_txt em patrimonio_categorias_ti.

    Quando True, o formulário do bem exibe o botão 'Importar especificações (.txt)' para
    preencher processador, RAM, armazenamento, IP e MAC a partir do arquivo gerado pelo inventario_v2.bat.
    """
    op.add_column('patrimonio_categorias_ti', sa.Column('exige_specs_txt', sa.Boolean(), nullable=False, server_default='false'))


def downgrade() -> None:
    """Remove coluna exige_specs_txt."""
    op.drop_column('patrimonio_categorias_ti', 'exige_specs_txt')
