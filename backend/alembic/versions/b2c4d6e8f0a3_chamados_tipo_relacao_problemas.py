"""itsm-5: tipo_relacao no chamado; itsm-2: tabela problemas + chamado.problema_id

Revision ID: b2c4d6e8f0a3
Revises: a1b3c5d7e9f2
Create Date: 2026-11-28
"""
from alembic import op
import sqlalchemy as sa

revision = 'b2c4d6e8f0a3'
down_revision = 'a1b3c5d7e9f2'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # itsm-5: semântica da relação chamado → chamado
    op.execute("CREATE TYPE tipo_relacao_chamado AS ENUM ('duplicata_de', 'causado_por_problema', 'relacionado')")
    op.execute("ALTER TABLE chamados ADD COLUMN tipo_relacao tipo_relacao_chamado")

    # itsm-2: entidade Problema — tudo via SQL puro para controle total dos tipos
    op.execute("CREATE TYPE status_problema AS ENUM ('investigando', 'contornado', 'resolvido')")
    op.execute("""
        CREATE TABLE problemas (
            id UUID NOT NULL PRIMARY KEY,
            codigo VARCHAR(20) NOT NULL UNIQUE,
            titulo VARCHAR(300) NOT NULL,
            causa_raiz TEXT,
            workaround TEXT,
            status status_problema NOT NULL DEFAULT 'investigando',
            responsavel_id INTEGER REFERENCES usuarios(id) ON DELETE SET NULL,
            setor_id INTEGER REFERENCES setores(id) ON DELETE SET NULL,
            criado_em TIMESTAMPTZ NOT NULL DEFAULT now(),
            resolvido_em TIMESTAMPTZ
        )
    """)
    op.execute("ALTER TABLE chamados ADD COLUMN problema_id UUID REFERENCES problemas(id) ON DELETE SET NULL")


def downgrade() -> None:
    op.drop_column('chamados', 'problema_id')
    op.drop_table('problemas')
    op.execute("DROP TYPE IF EXISTS status_problema")
    op.execute("ALTER TABLE chamados DROP COLUMN IF EXISTS tipo_relacao")
    op.execute("DROP TYPE IF EXISTS tipo_relacao_chamado")
