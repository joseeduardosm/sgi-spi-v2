"""
===============================================================================
ARQUIVO: a7e3c5b8d4f1_chamados_categoria_para_servico_e_marcadores.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Duas mudanças no módulo Chamados:

1. Renomeia "categoria" para "serviço" (alinhamento com a linguagem do usuário):
   - Tabelas: chamados_categorias → chamados_servicos;
     chamados_categorias_setores → chamados_servicos_setores
   - Coluna categoria_id → servico_id em chamados, chamados_campos,
     chamados_recorrentes e chamados_servicos_rh

2. Adiciona marcadores por serviço:
   - chamados_marcadores: marcadores coloridos (paleta de 12 cores) por serviço
   - chamados_marcadores_vinculos: N:N entre chamado e marcador

RESUMO TÉCNICO:
- op.rename_table para as tabelas de serviços
- op.alter_column new_column_name para as colunas categoria_id
- op.create_table para as duas tabelas novas de marcadores

FINALIDADE DE NEGÓCIO:
O painel de TV passa a exibir marcadores coloridos ao lado do título do chamado,
permitindo que a equipe organize os atendimentos por tipo (Suporte, Redes, etc.)
sem mudar o serviço do chamado. Cada serviço pode ter um marcador padrão que é
atribuído automaticamente ao abrir o chamado.

CONTEXTO NO SISTEMA:
Tabelas afetadas: chamados_categorias (renomear), chamados_categorias_setores
(renomear), chamados (coluna), chamados_campos (coluna), chamados_recorrentes
(coluna), chamados_servicos_rh (coluna), + 2 novas tabelas.

A tabela chamados_categorias_itil (classificação técnica ITIL) não é alterada.
===============================================================================
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a7e3c5b8d4f1"
down_revision: str | Sequence[str] | None = "fbe529eab4b1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # -------------------------------------------------------------------------
    # 1. Renomear tabelas
    # -------------------------------------------------------------------------
    op.rename_table("chamados_categorias", "chamados_servicos")
    op.rename_table("chamados_categorias_setores", "chamados_servicos_setores")

    # -------------------------------------------------------------------------
    # 2. Renomear coluna categoria_id → servico_id
    # -------------------------------------------------------------------------
    # Tabela principal
    op.alter_column("chamados", "categoria_id", new_column_name="servico_id")
    # Tabela de setores permitidos (recém-renomeada)
    op.alter_column("chamados_servicos_setores", "categoria_id", new_column_name="servico_id")
    # Campos adicionais por serviço
    op.alter_column("chamados_campos", "categoria_id", new_column_name="servico_id")
    # Chamados recorrentes
    op.alter_column("chamados_recorrentes", "categoria_id", new_column_name="servico_id")
    # Serviços do RH (campo legado, não mais em uso, mas mantido para evitar quebra)
    op.alter_column("chamados_servicos_rh", "categoria_id", new_column_name="servico_id")

    # -------------------------------------------------------------------------
    # 3. Criar tabelas de marcadores
    # -------------------------------------------------------------------------
    op.create_table(
        "chamados_marcadores",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("servico_id", sa.Uuid(), nullable=False),
        sa.Column("nome", sa.String(120), nullable=False),
        sa.Column("cor_indice", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("ordem", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("padrao", sa.Boolean(), nullable=False, server_default="false"),
        sa.ForeignKeyConstraint(["servico_id"], ["chamados_servicos.id"], ondelete="CASCADE", name="fk_chamados_marcadores_servico"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("servico_id", "nome", name="uq_chamados_marcadores_servico_nome"),
    )
    op.create_index("ix_chamados_marcadores_servico", "chamados_marcadores", ["servico_id"])

    op.create_table(
        "chamados_marcadores_vinculos",
        sa.Column("chamado_id", sa.Uuid(), nullable=False),
        sa.Column("marcador_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["chamado_id"], ["chamados.id"], ondelete="CASCADE", name="fk_chamados_marcadores_vinculos_chamado"),
        sa.ForeignKeyConstraint(["marcador_id"], ["chamados_marcadores.id"], ondelete="CASCADE", name="fk_chamados_marcadores_vinculos_marcador"),
        sa.PrimaryKeyConstraint("chamado_id", "marcador_id"),
    )


def downgrade() -> None:
    # Remover tabelas novas
    op.drop_table("chamados_marcadores_vinculos")
    op.drop_index("ix_chamados_marcadores_servico", "chamados_marcadores")
    op.drop_table("chamados_marcadores")

    # Reverter renomear colunas
    op.alter_column("chamados_servicos_rh", "servico_id", new_column_name="categoria_id")
    op.alter_column("chamados_recorrentes", "servico_id", new_column_name="categoria_id")
    op.alter_column("chamados_campos", "servico_id", new_column_name="categoria_id")
    op.alter_column("chamados_servicos_setores", "servico_id", new_column_name="categoria_id")
    op.alter_column("chamados", "servico_id", new_column_name="categoria_id")

    # Reverter renomear tabelas
    op.rename_table("chamados_servicos_setores", "chamados_categorias_setores")
    op.rename_table("chamados_servicos", "chamados_categorias")
