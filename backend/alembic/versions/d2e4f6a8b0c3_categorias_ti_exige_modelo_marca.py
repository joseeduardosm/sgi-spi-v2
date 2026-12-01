# ARQUIVO: alembic/versions/d2e4f6a8b0c3_categorias_ti_exige_modelo_marca.py
# AUTOR: José Eduardo Santana Martins
# FINALIDADE: Migração — adiciona exige_modelo e exige_marca à tabela de categorias TI.
# RESUMO TÉCNICO: ALTER TABLE patrimonio_categorias_ti ADD COLUMN exige_modelo BOOLEAN DEFAULT FALSE
#                 e ADD COLUMN exige_marca BOOLEAN DEFAULT FALSE.
# FINALIDADE DE NEGÓCIO: Permite configurar, por categoria, se o campo "Modelo" e "Marca"
#                        são obrigatórios ao cadastrar um bem daquele tipo (ex.: Desktop exige marca).
# CONTEXTO NO SISTEMA: Patrimônio > Parâmetros > Categorias TI.
#                      Encadeia após c1a3e5b7d9f2 (criação da tabela patrimonio_categorias_ti).

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d2e4f6a8b0c3"
down_revision: str | Sequence[str] | None = "c1a3e5b7d9f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Adiciona as duas novas flags de obrigatoriedade — padrão False para não afetar categorias existentes
    op.add_column("patrimonio_categorias_ti", sa.Column("exige_modelo", sa.Boolean(), nullable=False, server_default="false"))
    op.add_column("patrimonio_categorias_ti", sa.Column("exige_marca", sa.Boolean(), nullable=False, server_default="false"))


def downgrade() -> None:
    op.drop_column("patrimonio_categorias_ti", "exige_marca")
    op.drop_column("patrimonio_categorias_ti", "exige_modelo")
