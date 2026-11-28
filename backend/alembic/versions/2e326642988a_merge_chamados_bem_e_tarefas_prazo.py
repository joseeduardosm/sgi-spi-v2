"""merge_chamados_bem_e_tarefas_prazo

Revision ID: 2e326642988a
Revises: 0f1212a37749, c4d6e8a2b0f5
Create Date: 2026-11-27 22:59:14.877188

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '2e326642988a'
down_revision: Union[str, Sequence[str], None] = ('0f1212a37749', 'c4d6e8a2b0f5')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
