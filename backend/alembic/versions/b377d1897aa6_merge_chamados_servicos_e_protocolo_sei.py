"""merge_chamados_servicos_e_protocolo_sei

Revision ID: b377d1897aa6
Revises: a7e3c5b8d4f1, e1f2a3b4c5d6
Create Date: 2026-11-26 15:07:01.891174

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b377d1897aa6'
down_revision: Union[str, Sequence[str], None] = ('c4d6e8a2b0f5', 'e1f2a3b4c5d6')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
