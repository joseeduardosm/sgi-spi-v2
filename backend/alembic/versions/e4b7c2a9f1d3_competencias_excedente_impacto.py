"""
===============================================================================
ARQUIVO: e4b7c2a9f1d3_competencias_excedente_impacto.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Guardar, na competência, a segunda parte da justificativa da medição acima
da base do mês: o que será feito com o impacto no objeto.

RESUMO TÉCNICO:
ADD COLUMN contratos_competencias.excedente_impacto TEXT NOT NULL DEFAULT ''.
As linhas existentes ficam vazias; a justificativa antiga (uso do saldo
acumulado) continua em excedente_justificativa.

FINALIDADE DE NEGÓCIO:
Decisão de 2026-12-07: pode-se medir qualquer quantidade. Acima da base do
mês, a medição exige o porquê (excedente_justificativa) e o que será feito
com o impacto no objeto (este campo).

CONTEXTO NO SISTEMA:
Model Competencia (app/models/contratos/execucao.py); gravado em
salvar_medicao (servico_competencias.py).
===============================================================================
"""
import sqlalchemy as sa
from alembic import op

revision = "e4b7c2a9f1d3"
down_revision = "d8a2f5c1e7b4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("contratos_competencias", sa.Column("excedente_impacto", sa.Text(), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("contratos_competencias", "excedente_impacto")
