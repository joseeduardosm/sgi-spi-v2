"""
===============================================================================
ARQUIVO: a1b2c3d4e5f6_chamados_recorrentes_necessita_patrimonio.py
AUTOR: José Eduardo Santana Martins
FINALIDADE: Migration — adiciona campo necessita_patrimonio em chamados_recorrentes
RESUMO TÉCNICO: Adiciona coluna booleana necessita_patrimonio (default false) à
    tabela chamados_recorrentes. Registros existentes recebem false automaticamente
    via server_default.
NEGÓCIO: Cada chamado recorrente pode ou não exigir validação de localização pelo
    setor de Patrimônio. Quando False (padrão), chamados gerados pelo recorrente
    ignoram a trava de aguarda_patrimonio_em ao ser solucionados.
CONTEXTO: Solicitado em 2026-11-30.
===============================================================================
"""

from alembic import op
import sqlalchemy as sa

revision: str = "a1b2c3d4e5f6"
down_revision: str | None = "5aca11b59afc"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "chamados_recorrentes",
        sa.Column("necessita_patrimonio", sa.Boolean(), server_default="false", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("chamados_recorrentes", "necessita_patrimonio")
