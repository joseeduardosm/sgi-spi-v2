"""
===============================================================================
ARQUIVO: 42d3abe4f0b8_wiki_base_conhecimento.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Cria o módulo Wiki (Base de Conhecimento) com hierarquia Livro → Artigo,
histórico de revisões, visibilidade em três níveis (pública/setor/interna)
e busca full-text em português. Remove as tabelas provisórias do itsm-1
(chamados_artigos e chamados_artigos_servicos), que foram substituídas pela
estrutura mais completa do wiki.

RESUMO TÉCNICO:
- wiki_livros: coleções pertencentes a setores (visibilidade padrão herdada)
- wiki_artigos: artigos com status, proprietário, prazo de revisão e FTS GIN
- wiki_revisoes: histórico de versões de cada artigo (título + corpo completo)
- Remove chamados_artigos_servicos e chamados_artigos (criadas em f4a58cb26c7c,
  ainda vazias)

FINALIDADE DE NEGÓCIO:
Substitui o BookStack externo (10.23.1.240) para manuais e procedimentos
internos da SPI. Artigos surgem de edição direta ou da resolução de chamados,
e são sugeridos ao solicitante ao abrir um novo chamado.

CONTEXTO NO SISTEMA:
Tabelas afetadas: wiki_livros (nova), wiki_artigos (nova), wiki_revisoes (nova),
chamados_artigos (removida), chamados_artigos_servicos (removida).
===============================================================================
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "42d3abe4f0b8"
down_revision: str | Sequence[str] | None = "f4a58cb26c7c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "wiki_livros",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("titulo", sa.String(200), nullable=False),
        sa.Column("descricao", sa.Text, nullable=True),
        sa.Column("setor_id", sa.Integer, sa.ForeignKey("setores.id", ondelete="SET NULL"), nullable=True),
        sa.Column("visibilidade_padrao", sa.String(20), nullable=False, server_default=sa.text("'setor'")),
        sa.Column("criado_por_id", sa.Integer, sa.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True),
        sa.Column("ativo", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("ordem", sa.Integer, nullable=False, server_default="0"),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )

    op.create_table(
        "wiki_artigos",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("livro_id", sa.Uuid, sa.ForeignKey("wiki_livros.id", ondelete="SET NULL"), nullable=True),
        sa.Column("titulo", sa.String(300), nullable=False),
        sa.Column("corpo", sa.Text, nullable=False),
        sa.Column("visibilidade", sa.String(20), nullable=False, server_default=sa.text("'setor'")),
        sa.Column("status", sa.String(20), nullable=False, server_default=sa.text("'publicado'")),
        sa.Column("tags", sa.JSON, nullable=False, server_default=sa.text("'[]'")),
        sa.Column("proprietario_id", sa.Integer, sa.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True),
        sa.Column("revisar_ate", sa.Date, nullable=True),
        sa.Column("chamado_origem_numero", sa.Integer, sa.ForeignKey("chamados.numero", ondelete="SET NULL"), nullable=True),
        sa.Column("criado_por_id", sa.Integer, sa.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True),
        sa.Column("versao_atual", sa.Integer, nullable=False, server_default="1"),
        sa.Column("visualizacoes", sa.Integer, nullable=False, server_default="0"),
        sa.Column("ativo", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )

    op.create_table(
        "wiki_revisoes",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("artigo_id", sa.Uuid, sa.ForeignKey("wiki_artigos.id", ondelete="CASCADE"), nullable=False),
        sa.Column("titulo", sa.String(300), nullable=False),
        sa.Column("corpo", sa.Text, nullable=False),
        sa.Column("numero", sa.Integer, nullable=False),
        sa.Column("autor_id", sa.Integer, sa.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )

    # Índice GIN para full-text search em português
    op.execute(
        "CREATE INDEX ix_wiki_artigos_fts ON wiki_artigos "
        "USING gin(to_tsvector('portuguese', titulo || ' ' || coalesce(corpo, '')))"
    )

    # Remove tabelas provisórias do itsm-1 (ainda vazias)
    op.drop_table("chamados_artigos_servicos")
    op.drop_table("chamados_artigos")


def downgrade() -> None:
    # Recria tabelas itsm-1 ao reverter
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
    op.execute("DROP INDEX IF EXISTS ix_wiki_artigos_fts")
    op.drop_table("wiki_revisoes")
    op.drop_table("wiki_artigos")
    op.drop_table("wiki_livros")
