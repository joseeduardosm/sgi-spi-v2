# ============================================================
# ARQUIVO: c4d8f2a1e9b3_contratos_valor_unitario_9_casas.py
# AUTOR: José Eduardo Santana Martins
# FINALIDADE: Ampliar casas decimais de preços unitários de 4 para 9
# RESUMO TÉCNICO: ALTER COLUMN NUMERIC(18,4) → NUMERIC(18,9) em todos
#   os campos de valor unitário de itens de contratos, reajustes e
#   repactuações.
# NEGÓCIO: Permite cadastrar itens com preços unitários de até 9 casas
#   decimais (ex.: R$ 0,000075000 por unidade).
# CONTEXTO: Contratos com itens de custo unitário muito baixo
#   (serviços de massa, impressão por página etc.) precisam de mais
#   precisão para que o cálculo do total não perca centavos.
# ============================================================
"""contratos: valor_unitario de 4 para 9 casas decimais

Revision ID: c4d8f2a1e9b3
Revises: b3c7d9e1f5a2
Create Date: 2026-12-01
"""
from alembic import op
import sqlalchemy as sa

revision = "c4d8f2a1e9b3"
down_revision = "b3c7d9e1f5a2"
branch_labels = None
depends_on = None

# Tabelas e colunas afetadas (somente preço unitário; quantidades ficam em 4 casas)
_COLUNAS = [
    ("contratos_itens",                    "valor_unitario"),
    ("contratos_reajustes_itens",          "valor_unitario_atual"),
    ("contratos_reajustes_itens",          "valor_referencial"),
    ("contratos_reajustes_itens",          "valor_unitario_reajustado"),
    ("contratos_repactuacoes_linhas",      "valor_vigente"),
    ("contratos_repactuacoes_linhas",      "valor_repactuado"),
    ("contratos_repactuacoes_itens",       "valor_unitario_atual"),
    ("contratos_repactuacoes_itens",       "valor_unitario_repactuado"),
    ("contratos_alteracoes_itens",          "valor_unitario"),
]


def upgrade() -> None:
    for tabela, coluna in _COLUNAS:
        op.alter_column(tabela, coluna,
                        existing_type=sa.Numeric(18, 4),
                        type_=sa.Numeric(18, 9),
                        existing_nullable=True)


def downgrade() -> None:
    for tabela, coluna in reversed(_COLUNAS):
        op.alter_column(tabela, coluna,
                        existing_type=sa.Numeric(18, 9),
                        type_=sa.Numeric(18, 4),
                        existing_nullable=True)
