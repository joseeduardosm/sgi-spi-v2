"""
===============================================================================
ARQUIVO: c2e6a8f4b0d3_chamados_pendente_volta_e_painel.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Guarda o status de antes do pendente e grava o layout novo do painel de
Chamados.

RESUMO TÉCNICO:
- Coluna `chamados.status_antes_pendente` (vazia nos chamados existentes;
  sem ela, a retomada segue a regra antiga).
- Parâmetro `painel_colunas` = abertura, titulo, usuario, responsavel,
  espera, prazo (só se a linha existir; sem ela já vale o padrão do código).
O downgrade tira a coluna; o parâmetro fica como está.

FINALIDADE DE NEGÓCIO:
Decisão de 2026-12-08: o chamado pendente volta ao status que tinha; no
painel, sai "Situação" e entram Técnico responsável e Prazo final.

CONTEXTO NO SISTEMA:
app/services/chamados/servico.py (`retomar_relogio`, `status_de_volta`) e
app/services/chamados/painel.py (`COLUNAS`).
===============================================================================
"""
import sqlalchemy as sa
from alembic import op

revision = "c2e6a8f4b0d3"
down_revision = "b8d4f0e2a6c1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("chamados", sa.Column("status_antes_pendente", sa.String(20), nullable=True))
    op.execute("UPDATE chamados_parametros SET valor = 'abertura,titulo,usuario,responsavel,espera,prazo' WHERE chave = 'painel_colunas'")


def downgrade() -> None:
    op.drop_column("chamados", "status_antes_pendente")
