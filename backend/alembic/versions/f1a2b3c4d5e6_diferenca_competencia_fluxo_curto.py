"""
===============================================================================
ARQUIVO: f1a2b3c4d5e6_diferenca_competencia_fluxo_curto.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Migração de dados para aplicar o fluxo curto nas competências de diferença
de reajuste e repactuação.

RESUMO TÉCNICO:
Avança para 'ordem_bancaria' todas as competências do tipo diferenca_reajuste
ou diferenca_repactuacao cujo etapa_atual seja retencao, checklist, cadin ou
consolidado — etapas que passam a ser dispensadas nesses tipos.

FINALIDADE DE NEGÓCIO:
Competências de diferença só pagam a diferença de preço já calculada pelo
reajuste/repactuação. Não precisam de checklist de documentos mensais nem de
retenção/CADIN: o fluxo correto é medição → nota fiscal → OB.
===============================================================================
"""
from alembic import op

revision = "f1a2b3c4d5e6"
down_revision = "e1f2g3h4i5j6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Avança competências de diferença presas em etapas que passam a ser dispensadas
    op.execute("""
        UPDATE contratos_competencias
           SET etapa_atual = 'ordem_bancaria'
         WHERE tipo IN ('diferenca_reajuste', 'diferenca_repactuacao')
           AND etapa_atual IN ('retencao', 'checklist', 'cadin', 'consolidado')
    """)


def downgrade() -> None:
    # Não é possível saber o etapa_atual original de cada linha; downgrade não reverte dados
    pass
