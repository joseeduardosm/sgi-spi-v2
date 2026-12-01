"""
===============================================================================
ARQUIVO: c1a3e5b7d9f2_patrimonio_categorias_ti.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Migração Alembic que cria a tabela de categorias de equipamentos de TI e
acrescenta os campos de TI ao bem patrimonial.

RESUMO TÉCNICO:
- patrimonio_categorias_ti: lista configurável de tipos de equipamento TI
  (Notebook, Monitor, Desktop, Impressora, Telefone IP, Servidor, Nobreak)
  com flags que definem quais campos são obrigatórios e as regras de conexão.
- patrimonio_bens.categoria_ti_id: FK para a categoria de TI (nulo = não é TI).
- patrimonio_bens.ip: endereço IP (IPv4 ou IPv6, máx. 45 caracteres).
- patrimonio_bens.mac: endereço MAC no formato XX:XX:XX:XX:XX:XX.
- patrimonio_bens.bem_principal_id: FK auto-referencial para o equipamento
  principal ao qual este bem está conectado como periférico.

A migração semeia as categorias padrão (ativo = True) para o sistema já
funcionar sem configuração adicional.

FINALIDADE DE NEGÓCIO:
Permite identificar equipamentos de TI dentro do inventário patrimonial e
registrar dados específicos (IP, MAC) e conexões entre equipamentos
(ex.: monitor conectado ao notebook do usuário), com herança de localização
e responsável.

CONTEXTO NO SISTEMA:
Tabelas patrimonio_categorias_ti e patrimonio_bens; serviço de bens do
patrimônio. Aplicada com 'alembic upgrade head'.

Revision ID: c1a3e5b7d9f2
Revises: b8d0f2a4c6e7
Create Date: 2026-11-23 00:00:00

===============================================================================
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Identificação da migração: esta revisão e a anterior
revision: str = "c1a3e5b7d9f2"
down_revision: str | Sequence[str] | None = "b8d0f2a4c6e7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Cria a tabela de categorias TI, acrescenta colunas ao bem e semeia os tipos padrão."""
    # 1) Nova tabela de categorias de equipamentos de TI
    op.create_table(
        "patrimonio_categorias_ti",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("nome", sa.String(length=80), nullable=False),
        sa.Column("exige_ip", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("exige_mac", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("permite_ser_periferico", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("permite_ter_perifericos", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("ativo", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    # 2) Novas colunas no bem patrimonial
    op.add_column("patrimonio_bens", sa.Column("categoria_ti_id", sa.Uuid(), nullable=True))
    op.add_column("patrimonio_bens", sa.Column("ip", sa.String(length=45), nullable=True))
    op.add_column("patrimonio_bens", sa.Column("mac", sa.String(length=17), nullable=True))
    op.add_column("patrimonio_bens", sa.Column("bem_principal_id", sa.Uuid(), nullable=True))

    # 3) Chaves estrangeiras e índices das novas colunas
    op.create_index("ix_patrimonio_bens_categoria_ti", "patrimonio_bens", ["categoria_ti_id"])
    op.create_index("ix_patrimonio_bens_bem_principal", "patrimonio_bens", ["bem_principal_id"])
    op.create_foreign_key(
        "patrimonio_bens_categoria_ti_id_fkey",
        "patrimonio_bens", "patrimonio_categorias_ti",
        ["categoria_ti_id"], ["id"], ondelete="SET NULL",
    )
    op.create_foreign_key(
        "patrimonio_bens_bem_principal_id_fkey",
        "patrimonio_bens", "patrimonio_bens",
        ["bem_principal_id"], ["id"], ondelete="SET NULL",
    )

    # 4) Semeadura das categorias padrão
    # As flags seguem a lógica: computadores e telefones exigem IP e MAC;
    # computadores, servidores e nobreaks podem ter periféricos;
    # todos (exceto impressora e nobreak) podem ser periféricos de outro equipamento.
    op.execute("""
        INSERT INTO patrimonio_categorias_ti
            (id, nome, exige_ip, exige_mac, permite_ser_periferico, permite_ter_perifericos, ativo, criado_em)
        VALUES
            (gen_random_uuid(), 'Desktop',      true,  true,  false, true,  true, now()),
            (gen_random_uuid(), 'Notebook',     true,  true,  false, true,  true, now()),
            (gen_random_uuid(), 'Servidor',     true,  true,  false, true,  true, now()),
            (gen_random_uuid(), 'Monitor',      false, false, true,  false, true, now()),
            (gen_random_uuid(), 'Impressora',   false, false, false, false, true, now()),
            (gen_random_uuid(), 'Telefone IP',  true,  true,  false, false, true, now()),
            (gen_random_uuid(), 'Nobreak',      false, false, true,  false, true, now()),
            (gen_random_uuid(), 'Outro',        false, false, true,  false, true, now())
    """)


def downgrade() -> None:
    """Remove as colunas TI do bem e apaga a tabela de categorias."""
    op.drop_constraint("patrimonio_bens_bem_principal_id_fkey", "patrimonio_bens", type_="foreignkey")
    op.drop_constraint("patrimonio_bens_categoria_ti_id_fkey", "patrimonio_bens", type_="foreignkey")
    op.drop_index("ix_patrimonio_bens_bem_principal", table_name="patrimonio_bens")
    op.drop_index("ix_patrimonio_bens_categoria_ti", table_name="patrimonio_bens")
    op.drop_column("patrimonio_bens", "bem_principal_id")
    op.drop_column("patrimonio_bens", "mac")
    op.drop_column("patrimonio_bens", "ip")
    op.drop_column("patrimonio_bens", "categoria_ti_id")
    op.drop_table("patrimonio_categorias_ti")
