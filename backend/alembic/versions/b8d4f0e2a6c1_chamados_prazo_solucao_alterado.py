"""
===============================================================================
ARQUIVO: b8d4f0e2a6c1_chamados_prazo_solucao_alterado.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Estrutura para alterar o prazo de solução do chamado com justificativa.

RESUMO TÉCNICO:
- Tabela `chamados_prazos_alterados`: de, para, justificativa, autor, se o
  prazo já tinha estourado e quando.
- Colunas novas em `chamados`:
  - `prazo_ttr_alterado_em`: marca o prazo como definido à mão;
  - `ttr_estouro_registrado_em`: estouro que continua nos indicadores;
  - `prioridade_antes_estouro` e `prioridade_origem_antes_estouro`: o que
    volta quando o prazo estourado é alterado.
Os chamados existentes ficam com tudo vazio.

FINALIDADE DE NEGÓCIO:
Decisão de 2026-12-08: além do SLA aplicado na abertura, o responsável e a
gestão da fila alteram o prazo de solução (data e hora) com justificativa.

CONTEXTO NO SISTEMA:
Modelo em app/models/chamados.py; regra em
app/services/chamados/acoes.py (`alterar_prazo_solucao`).
===============================================================================
"""
import sqlalchemy as sa
from alembic import op

revision = "b8d4f0e2a6c1"
down_revision = "a7c3e9d2b4f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "chamados_prazos_alterados",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("chamado_id", sa.Uuid(), sa.ForeignKey("chamados.id", ondelete="CASCADE"), nullable=False),
        sa.Column("autor_id", sa.Integer(), sa.ForeignKey("usuarios.id", ondelete="SET NULL")),
        sa.Column("de", sa.DateTime(timezone=True)),
        sa.Column("para", sa.DateTime(timezone=True), nullable=False),
        sa.Column("justificativa", sa.Text(), nullable=False),
        sa.Column("estava_estourado", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_chamados_prazos_alterados_chamado", "chamados_prazos_alterados", ["chamado_id", "criado_em"])
    op.add_column("chamados", sa.Column("prazo_ttr_alterado_em", sa.DateTime(timezone=True)))
    op.add_column("chamados", sa.Column("ttr_estouro_registrado_em", sa.DateTime(timezone=True)))
    op.add_column("chamados", sa.Column("prioridade_antes_estouro", sa.String(20)))
    op.add_column("chamados", sa.Column("prioridade_origem_antes_estouro", sa.String(20)))


def downgrade() -> None:
    op.drop_column("chamados", "prioridade_origem_antes_estouro")
    op.drop_column("chamados", "prioridade_antes_estouro")
    op.drop_column("chamados", "ttr_estouro_registrado_em")
    op.drop_column("chamados", "prazo_ttr_alterado_em")
    op.drop_index("ix_chamados_prazos_alterados_chamado", table_name="chamados_prazos_alterados")
    op.drop_table("chamados_prazos_alterados")
