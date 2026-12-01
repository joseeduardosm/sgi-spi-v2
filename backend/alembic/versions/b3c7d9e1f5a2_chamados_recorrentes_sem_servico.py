"""
===============================================================================
ARQUIVO: b3c7d9e1f5a2_chamados_recorrentes_sem_servico.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Remove o vínculo obrigatório com serviço dos chamados recorrentes, substituindo
pelo seletor de equipe (recorrente_destinatarios). Os chamados gerados por
recorrentes passam a ter servico_id nullable.

RESUMO TÉCNICO:
- Cria tabela chamados_recorrentes_destinatarios (recorrente_id, usuario_id | setor_id)
- Migra dados: para cada recorrente existente, insere o setor efetivo do serviço
  que ele tinha (sobe a árvore até achar setor_id não-nulo)
- Torna chamados.servico_id nullable
- Remove chamados_recorrentes.servico_id

RESUMO DE NEGÓCIO:
Tarefa cíclica: recorrentes que não precisam de serviço ITIL. O setor de destino
é definido diretamente no recorrente pelo seletor de equipe.

CONTEXTO:
Decisão: recorrentes não têm mais servico_id. SLA vem dos parâmetros globais.
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import text

revision: str = "b3c7d9e1f5a2"
down_revision: str | None = "f1a2b3c4d5e6"
depends_on: str | Sequence[str] | None = None


def _setor_efetivo(bind, servico_id):
    """Sobe a árvore do serviço até achar setor_id não-nulo."""
    sid = str(servico_id)
    while sid is not None:
        row = bind.execute(
            text("SELECT setor_id, pai_id FROM chamados_servicos WHERE id = :id"), {"id": sid}
        ).first()
        if row is None:
            return None
        if row.setor_id is not None:
            return row.setor_id
        sid = str(row.pai_id) if row.pai_id is not None else None
    return None


def upgrade() -> None:
    op.create_table(
        "chamados_recorrentes_destinatarios",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("recorrente_id", sa.Uuid(), nullable=False),
        sa.Column("usuario_id", sa.Integer(), nullable=True),
        sa.Column("setor_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["recorrente_id"], ["chamados_recorrentes.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["usuario_id"], ["usuarios.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["setor_id"], ["setores.id"], ondelete="CASCADE"),
        sa.CheckConstraint("(usuario_id IS NULL) <> (setor_id IS NULL)", name="ck_recorrentes_dest_alvo"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_recorrentes_dest_recorrente", "chamados_recorrentes_destinatarios", ["recorrente_id"])

    # Migra: para cada recorrente existente, insere o setor efetivo do serviço que tinha
    bind = op.get_bind()
    recorrentes = bind.execute(text("SELECT id, servico_id FROM chamados_recorrentes")).fetchall()
    for rec in recorrentes:
        setor_id = _setor_efetivo(bind, rec.servico_id)
        if setor_id is not None:
            bind.execute(
                text(
                    "INSERT INTO chamados_recorrentes_destinatarios (id, recorrente_id, setor_id) "
                    "VALUES (:id, :recorrente_id, :setor_id)"
                ),
                {"id": str(uuid.uuid4()), "recorrente_id": str(rec.id), "setor_id": setor_id},
            )

    # Torna servico_id nullable no chamado (recorrentes cíclicos geram chamados sem serviço)
    op.alter_column("chamados", "servico_id", existing_type=sa.Uuid(), nullable=True)

    # Remove servico_id de chamados_recorrentes
    op.drop_constraint("chamados_recorrentes_categoria_id_fkey", "chamados_recorrentes", type_="foreignkey")
    op.drop_column("chamados_recorrentes", "servico_id")


def downgrade() -> None:
    # Restaura servico_id em chamados_recorrentes (nullable primeiro, depois preenche)
    op.add_column("chamados_recorrentes", sa.Column("servico_id", sa.Uuid(), nullable=True))

    # Preenche servico_id com NULL (não há como recuperar o serviço original)
    # Downgrade deixa o dado inconsistente — aceitável só em ambiente de desenvolvimento

    op.alter_column("chamados", "servico_id", existing_type=sa.Uuid(), nullable=False)

    op.drop_index("ix_recorrentes_dest_recorrente", table_name="chamados_recorrentes_destinatarios")
    op.drop_table("chamados_recorrentes_destinatarios")
