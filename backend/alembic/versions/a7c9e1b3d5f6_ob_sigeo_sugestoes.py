"""
===============================================================================
ARQUIVO: a7c9e1b3d5f6_ob_sigeo_sugestoes.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Guardar, na competência, as OBs do SIGEO que a conferência diária achou mas
não pôde juntar sozinha.

RESUMO TÉCNICO:
Migração Alembic: cria a coluna JSON ob_sigeo_sugestoes (lista de
{codigo, numero, lancamento, valor, descricao}) em contratos_competencias.
Coluna nula, sem preenchimento retroativo: a próxima conferência a preenche.

FINALIDADE DE NEGÓCIO:
Pedido do usuário (18/11/2026): quando a OB do SIGEO não traz o mês (ex.:
"NF 1101 DE 06/10/26"), a tela da competência mostra a OB sugerida com o
botão "Juntar esta OB", sem precisar baixar o PDF e anexar à mão.

CONTEXTO NO SISTEMA:
Preenchida por app/services/contratos/servico_ob_sigeo.py (conferir) e lida
em servico_competencias (detalhe da competência) e no juntar_sugerida.

===============================================================================
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

# Identificadores da revisão (o Alembic usa para encadear as migrações)
revision = "a7c9e1b3d5f6"
down_revision = "f6b8d0a2c4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Mesmo tipo do TipoJson dos modelos: JSONB no PostgreSQL, JSON (texto) no SQLite dos testes
    op.add_column("contratos_competencias", sa.Column("ob_sigeo_sugestoes", sa.JSON().with_variant(JSONB(), "postgresql"), nullable=True))


def downgrade() -> None:
    op.drop_column("contratos_competencias", "ob_sigeo_sugestoes")
