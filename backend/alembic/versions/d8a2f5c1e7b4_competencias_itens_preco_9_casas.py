"""
===============================================================================
ARQUIVO: d8a2f5c1e7b4_competencias_itens_preco_9_casas.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Passar o preço unitário da fotografia do item na competência
(contratos_competencias_itens.valor_unitario) de 4 para 9 casas, como o preço
do item no cadastro.

RESUMO TÉCNICO:
ALTER COLUMN TYPE NUMERIC(18,9). Os valores existentes não mudam (ganham só
zeros à direita); conferido na produção: 5.690 linhas, maior valor
207.241,72, todas cabem nos 9 dígitos inteiros. O downgrade volta a (18,4) e
arredondaria preços com mais de 4 casas gravados depois do upgrade.

FINALIDADE DE NEGÓCIO:
O 6897afb passou o cadastro para 9 casas, mas a competência copiava o preço
arredondado para 4: um item de R$ 0,000075 seria medido e pago a R$ 0,0001
(33% a mais). Decisão de 2026-12-07: preço unitário com 9 casas em todo o
sistema; totais e valores a pagar continuam em centavos.

CONTEXTO NO SISTEMA:
Model ItemMedicao (app/models/contratos/execucao.py). Mesmo tipo de
contratos_itens.valor_unitario (migração do 6897afb).
===============================================================================
"""
import sqlalchemy as sa
from alembic import op

revision = "d8a2f5c1e7b4"
down_revision = "c3f8a1d6e2b9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("contratos_competencias_itens", "valor_unitario",
                    type_=sa.Numeric(18, 9), existing_type=sa.Numeric(18, 4), existing_nullable=False)


def downgrade() -> None:
    op.alter_column("contratos_competencias_itens", "valor_unitario",
                    type_=sa.Numeric(18, 4), existing_type=sa.Numeric(18, 9), existing_nullable=False)
