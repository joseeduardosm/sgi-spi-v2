"""
===============================================================================
ARQUIVO: fbe529eab4b1_tarefas_em_aprovacao_atrasado.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Adiciona os status "em_aprovacao" e "atrasado" ao módulo Tarefas, bem como
o evento "rdm" na linha do tempo e o campo que registra quando uma tarefa
entrou em aprovação.

RESUMO TÉCNICO:
- Recria os CheckConstraints ck_tarefas_status, ck_tarefas_estagios_categoria
  e ck_tarefas_eventos_tipo com os novos valores (PostgreSQL não suporta
  ALTER para adicionar itens ao IN de uma constraint: é preciso dropar e recriar).
- Adiciona a coluna em_aprovacao_desde (TIMESTAMP WITH TIME ZONE NULL) na
  tabela tarefas para medir o tempo de espera por aprovação.

FINALIDADE DE NEGÓCIO:
Permite que tarefas de equipe passem por uma etapa de aprovação de RDM antes
de serem iniciadas; e que tarefas em andamento com prazo vencido sejam
marcadas automaticamente como atrasadas (coluna separada no quadro).

CONTEXTO NO SISTEMA:
Tabelas afetadas: tarefas, tarefas_estagios, tarefas_eventos.
Dados existentes não são migrados: as tarefas continuam nos status antigos.

===============================================================================
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "fbe529eab4b1"
down_revision: str | Sequence[str] | None = "ad01bdadb3d3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Valores completos antes e depois de cada constraint
_STATUS_ANTIGO = "'a_fazer', 'em_andamento', 'em_validacao', 'concluida'"
_STATUS_NOVO    = "'a_fazer', 'em_aprovacao', 'em_andamento', 'atrasado', 'em_validacao', 'concluida'"

_TIPOS_EVENTO_ANTIGO = ("'criada', 'editada', 'status', 'entregue', 'validada', 'devolvida', 'reaberta', "
                        "'prazo', 'transferida', 'comentario', 'participantes', 'marcadores', "
                        "'checklist', 'removido', 'escalonada', 'atividade', 'contrato'")
_TIPOS_EVENTO_NOVO   = (_TIPOS_EVENTO_ANTIGO + ", 'rdm'")


def upgrade() -> None:
    # --- tarefas: status ---
    op.drop_constraint("ck_tarefas_status", "tarefas")
    op.create_check_constraint("ck_tarefas_status", "tarefas", f"status IN ({_STATUS_NOVO})")

    # --- tarefas: nova coluna em_aprovacao_desde ---
    op.add_column("tarefas", sa.Column("em_aprovacao_desde", sa.DateTime(timezone=True), nullable=True))

    # --- tarefas_estagios: categoria ---
    op.drop_constraint("ck_tarefas_estagios_categoria", "tarefas_estagios")
    op.create_check_constraint("ck_tarefas_estagios_categoria", "tarefas_estagios", f"categoria IN ({_STATUS_NOVO})")

    # --- tarefas_eventos: tipo ---
    op.drop_constraint("ck_tarefas_eventos_tipo", "tarefas_eventos")
    op.create_check_constraint("ck_tarefas_eventos_tipo", "tarefas_eventos", f"tipo IN ({_TIPOS_EVENTO_NOVO})")


def downgrade() -> None:
    op.drop_constraint("ck_tarefas_eventos_tipo", "tarefas_eventos")
    op.create_check_constraint("ck_tarefas_eventos_tipo", "tarefas_eventos", f"tipo IN ({_TIPOS_EVENTO_ANTIGO})")

    op.drop_constraint("ck_tarefas_estagios_categoria", "tarefas_estagios")
    op.create_check_constraint("ck_tarefas_estagios_categoria", "tarefas_estagios", f"categoria IN ({_STATUS_ANTIGO})")

    op.drop_column("tarefas", "em_aprovacao_desde")

    op.drop_constraint("ck_tarefas_status", "tarefas")
    op.create_check_constraint("ck_tarefas_status", "tarefas", f"status IN ({_STATUS_ANTIGO})")
