"""
===============================================================================
ARQUIVO: b7e1d4c9a2f6_releases_resultado_dos_testes.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Guardar na release o resultado dos testes automáticos da homologação.

RESUMO TÉCNICO:
Quatro colunas novas e opcionais em `releases`: testes_situacao
(em_execucao | aprovados | falharam | nao_executados), testes_resumo,
testes_commit (o commit testado) e testes_em. Nenhum dado existente muda;
o downgrade remove as colunas.

FINALIDADE DE NEGÓCIO:
A homologação fica disponível para validação pelo frontend mesmo com testes
falhando, mas a falha fica registrada e visível, e a produção só recebe o
commit que passou em todos os testes obrigatórios.

CONTEXTO NO SISTEMA:
Model app/models/release.py; gravado por app/services/releases/executor.py e
conferido por servico_releases.marcar_em_producao.
===============================================================================
"""
import sqlalchemy as sa
from alembic import op

revision = "b7e1d4c9a2f6"
down_revision = "a9c4e2f7b1d3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("releases", sa.Column("testes_situacao", sa.String(20), nullable=True))
    op.add_column("releases", sa.Column("testes_resumo", sa.Text(), nullable=True))
    op.add_column("releases", sa.Column("testes_commit", sa.String(40), nullable=True))
    op.add_column("releases", sa.Column("testes_em", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("releases", "testes_em")
    op.drop_column("releases", "testes_commit")
    op.drop_column("releases", "testes_resumo")
    op.drop_column("releases", "testes_situacao")
