"""
===============================================================================
ARQUIVO: f1a6d3b8c2e5_releases_aprovadores.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Aprovadores da release: rodada, o que testar e prazo na release; tabelas dos
aprovadores de cada rodada e do histórico da aprovação.

RESUMO TÉCNICO:
releases ganha rodada (int, 0), instrucoes_teste (text) e prazo_teste
(timestamptz). Novas tabelas releases_aprovadores (uma linha por aprovador e
rodada, única) e releases_historico (eventos). Releases existentes ficam com
rodada 0 e sem aprovadores.

FINALIDADE DE NEGÓCIO:
Decisão de 2026-12-07: a release enviada para a homologação tem 1 ou N
aprovadores, que recebem e-mail e aprovam ou reprovam (com justificativa)
numa tela dedicada do dev; todos precisam aprovar.

CONTEXTO NO SISTEMA:
Models Release, ReleaseAprovador e ReleaseHistorico (app/models/release.py);
regras em app/services/releases/aprovacao.py.
===============================================================================
"""
import sqlalchemy as sa
from alembic import op

revision = "f1a6d3b8c2e5"
down_revision = "e4b7c2a9f1d3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("releases", sa.Column("rodada", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("releases", sa.Column("instrucoes_teste", sa.Text(), nullable=True))
    op.add_column("releases", sa.Column("prazo_teste", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "releases_aprovadores",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("release_id", sa.Uuid(), sa.ForeignKey("releases.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("rodada", sa.Integer(), nullable=False),
        sa.Column("usuario_id", sa.Integer(), sa.ForeignKey("usuarios.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("situacao", sa.String(20), nullable=False, server_default="pendente"),
        sa.Column("justificativa", sa.Text(), nullable=True),
        sa.Column("respondido_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("respondido_por", sa.Integer(), sa.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True),
        sa.Column("email_enviado_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lembrete_vespera_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lembrete_prazo_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("release_id", "rodada", "usuario_id", name="uq_releases_aprovadores_rodada_usuario"),
    )
    op.create_table(
        "releases_historico",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("release_id", sa.Uuid(), sa.ForeignKey("releases.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("rodada", sa.Integer(), nullable=False),
        sa.Column("evento", sa.String(40), nullable=False),
        sa.Column("autor_id", sa.Integer(), sa.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True),
        sa.Column("autor_nome", sa.String(200), nullable=False, server_default=""),
        sa.Column("texto", sa.Text(), nullable=True),
        sa.Column("dados", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("em", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("releases_historico")
    op.drop_table("releases_aprovadores")
    op.drop_column("releases", "prazo_teste")
    op.drop_column("releases", "instrucoes_teste")
    op.drop_column("releases", "rodada")
