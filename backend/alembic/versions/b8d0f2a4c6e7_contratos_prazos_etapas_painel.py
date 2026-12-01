"""
===============================================================================
ARQUIVO: b8d0f2a4c6e7_contratos_prazos_etapas_painel.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Criar os parâmetros de prazo de referência de cada etapa da execução, usados
pelo novo Painel de contratos.

RESUMO TÉCNICO:
Migração Alembic: acrescenta seis colunas inteiras em contratos_parametros
(prazo_etapa_*_dias), já preenchidas com o valor inicial na linha única.

FINALIDADE DE NEGÓCIO:
Pedido do usuário (19/11/2026): o painel mostra os gargalos (dias médios de
cada etapa contra um prazo de referência) e as competências atrasadas. Os
prazos são ajustáveis em Contratos > Parâmetros.

CONTEXTO NO SISTEMA:
Lidos por app/services/contratos/painel_fluxo.py via servico_parametros.valor.
A medição continua usando dias_atraso, que já existia.

===============================================================================
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Identificação da migração: esta revisão e a anterior
revision: str = "b8d0f2a4c6e7"
down_revision: str | Sequence[str] | None = "a7c9e1b3d5f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Parâmetros novos: coluna e valor inicial (dias corridos)
PARAMETROS = [
    ("prazo_etapa_avaliacao_dias", 5), ("prazo_etapa_nota_fiscal_dias", 10), ("prazo_etapa_retencao_dias", 3),
    ("prazo_etapa_checklist_cadin_dias", 5), ("prazo_etapa_consolidado_dias", 3), ("prazo_etapa_ob_dias", 30),
]


def upgrade() -> None:
    # A linha única de parâmetros já existe: cada coluna nova nasce com o valor inicial
    for nome, valor in PARAMETROS:
        op.add_column("contratos_parametros", sa.Column(nome, sa.Integer(), nullable=False, server_default=str(valor)))


def downgrade() -> None:
    for nome, _ in reversed(PARAMETROS):
        op.drop_column("contratos_parametros", nome)
