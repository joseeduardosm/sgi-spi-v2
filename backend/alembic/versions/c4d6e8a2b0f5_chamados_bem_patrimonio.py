"""
===============================================================================
ARQUIVO: c4d6e8a2b0f5_chamados_bem_patrimonio.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Vincula chamados a bens do patrimônio (CMDB leve).

RESUMO TÉCNICO:
- chamados_servicos: adiciona exige_patrimonio (BOOLEAN NOT NULL DEFAULT FALSE)
  → serviços marcados exigem vínculo com bem antes de resolver o chamado.
- chamados: adiciona bem_id (UUID FK → patrimonio_bens), aguarda_patrimonio_em
  (TIMESTAMPTZ) e movimentacao_id (UUID FK → patrimonio_movimentacoes).
  bem_id e movimentacao_id usam ON DELETE SET NULL.

FINALIDADE DE NEGÓCIO:
Permite que chamados de TI sejam associados ao bem patrimonial atendido,
com verificação de localização: divergência gera movimentação pendente e
bloqueia a conclusão até o setor de patrimônio validar ou recusar.

CONTEXTO NO SISTEMA:
Tabelas afetadas: chamados_servicos, chamados.
Chamados existentes ficam com bem_id NULL (sem patrimônio vinculado).

===============================================================================
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c4d6e8a2b0f5"
down_revision: str | Sequence[str] | None = "a7e3c5b8d4f1"  # depende de chamados_servicos existir
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # --- chamados_servicos: exige vínculo com bem patrimonial ---
    op.add_column("chamados_servicos", sa.Column("exige_patrimonio", sa.Boolean(), nullable=False, server_default="false"))

    # --- chamados: bem vinculado e controle de validação de localização ---
    op.add_column("chamados", sa.Column("bem_id", sa.Uuid(), nullable=True))
    op.add_column("chamados", sa.Column("aguarda_patrimonio_em", sa.DateTime(timezone=True), nullable=True))
    op.add_column("chamados", sa.Column("movimentacao_id", sa.Uuid(), nullable=True))

    op.create_foreign_key(
        "fk_chamados_bem_id", "chamados", "patrimonio_bens", ["bem_id"], ["id"], ondelete="SET NULL"
    )
    op.create_foreign_key(
        "fk_chamados_movimentacao_id", "chamados", "patrimonio_movimentacoes", ["movimentacao_id"], ["id"], ondelete="SET NULL"
    )
    op.create_index("ix_chamados_bem_id", "chamados", ["bem_id"])


def downgrade() -> None:
    op.drop_index("ix_chamados_bem_id", "chamados")
    op.drop_constraint("fk_chamados_movimentacao_id", "chamados", type_="foreignkey")
    op.drop_constraint("fk_chamados_bem_id", "chamados", type_="foreignkey")
    op.drop_column("chamados", "movimentacao_id")
    op.drop_column("chamados", "aguarda_patrimonio_em")
    op.drop_column("chamados", "bem_id")
    op.drop_column("chamados_servicos", "exige_patrimonio")
