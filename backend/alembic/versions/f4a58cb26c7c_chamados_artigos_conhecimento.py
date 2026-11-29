"""
===============================================================================
ARQUIVO: f4a58cb26c7c_chamados_artigos_conhecimento.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Cria as tabelas da Base de Conhecimento do módulo Chamados (itsm-1):
artigos criados a partir de soluções de chamados, sugeridos ao solicitante
enquanto digita a descrição (busca full-text em português).

RESUMO TÉCNICO:
- Tabela `chamados_artigos`: artigo com título, corpo HTML, tags, visibilidade
  (interna/pública), referência ao chamado de origem e contador de visualizações.
- Tabela `chamados_artigos_servicos`: N:N entre artigo e serviços.
- Índice GIN de full-text search (portuguese) em titulo + corpo.

FINALIDADE DE NEGÓCIO:
Permite que analistas publiquem soluções como artigos reutilizáveis; solicitantes
veem sugestões automáticas ao digitar a descrição do chamado, podendo resolver
sem abrir chamado (métrica de deflexão).

CONTEXTO NO SISTEMA:
Tabelas afetadas: chamados_artigos (nova), chamados_artigos_servicos (nova).
===============================================================================
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f4a58cb26c7c"
down_revision: str | Sequence[str] | None = "b2c4d6e8f0a3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "chamados_artigos",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("titulo", sa.String(300), nullable=False),
        sa.Column("corpo", sa.Text, nullable=False),
        sa.Column("tags", sa.JSON, nullable=False, server_default=sa.text("'[]'")),
        sa.Column("visibilidade", sa.String(20), nullable=False, server_default=sa.text("'interna'")),
        sa.Column("publicado_por_id", sa.Integer, sa.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True),
        sa.Column("chamado_origem_numero", sa.Integer, sa.ForeignKey("chamados.numero", ondelete="SET NULL"), nullable=True),
        sa.Column("ativo", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("visualizacoes", sa.Integer, nullable=False, server_default="0"),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )

    op.create_table(
        "chamados_artigos_servicos",
        sa.Column("artigo_id", sa.Uuid, sa.ForeignKey("chamados_artigos.id", ondelete="CASCADE"), nullable=False),
        sa.Column("servico_id", sa.Uuid, sa.ForeignKey("chamados_servicos.id", ondelete="CASCADE"), nullable=False),
        sa.PrimaryKeyConstraint("artigo_id", "servico_id"),
    )

    # Índice GIN para full-text search em português
    op.execute(
        "CREATE INDEX ix_artigos_fts ON chamados_artigos "
        "USING gin(to_tsvector('portuguese', titulo || ' ' || coalesce(corpo, '')))"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_artigos_fts")
    op.drop_table("chamados_artigos_servicos")
    op.drop_table("chamados_artigos")
