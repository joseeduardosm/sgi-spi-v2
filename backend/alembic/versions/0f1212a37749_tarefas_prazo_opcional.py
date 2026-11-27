"""tarefas_prazo_opcional

Revision ID: 0f1212a37749
Revises: b377d1897aa6
Create Date: 2026-11-27 16:00:57.332917

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0f1212a37749'
down_revision: Union[str, Sequence[str], None] = 'b377d1897aa6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column("tarefas", "prazo", existing_type=sa.DateTime(timezone=True), nullable=True)
    op.alter_column("tarefas", "prazo_original", existing_type=sa.DateTime(timezone=True), nullable=True)


def downgrade() -> None:
    op.alter_column("tarefas", "prazo_original", existing_type=sa.DateTime(timezone=True), nullable=False)
    op.alter_column("tarefas", "prazo", existing_type=sa.DateTime(timezone=True), nullable=False)
