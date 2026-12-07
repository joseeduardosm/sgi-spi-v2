"""
===============================================================================
ARQUIVO: a9c4e2f7b1d3_chamados_indices_categoria_para_servico.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Renomear os 9 índices dos Chamados que ficaram com o nome antigo ("categoria")
quando as tabelas passaram a se chamar "serviços", igualando o banco aos models.

RESUMO TÉCNICO:
Só ALTER INDEX ... RENAME TO: o PostgreSQL troca o nome no catálogo, sem
recriar o índice nem tocar nos dados; colunas, unicidade, condição parcial e
expressões continuam exatamente as mesmas. O downgrade devolve os nomes
antigos pelo mesmo comando.

FINALIDADE DE NEGÓCIO:
Com os nomes divergentes, cada migração gerada automaticamente propunha apagar
e recriar esses índices, poluindo as revisões e arriscando uma aceitação por
engano. Alinhar os nomes deixa a esteira de releases conferir a paridade entre
banco e código sem falsos alarmes.

CONTEXTO NO SISTEMA:
Nomes novos = os declarados em app/models/chamados.py. Conferido antes no banco
de produção (mesmos 9 nomes antigos, revisão f6a1b2c3d4e5). Verificado pelo
teste tests/test_paridade_migracoes.py.
===============================================================================
"""
from alembic import op

revision = "a9c4e2f7b1d3"
down_revision = "f6a1b2c3d4e5"
branch_labels = None
depends_on = None

# (nome antigo, nome novo)
RENOMEAR = [
    ("ix_chamados_categoria_id", "ix_chamados_servico_id"),
    ("ix_chamados_campos_categoria_id", "ix_chamados_campos_servico_id"),
    ("ix_chamados_marcadores_servico", "ix_chamados_marcadores_servico_id"),
    ("ix_recorrentes_dest_recorrente", "ix_chamados_recorrentes_destinatarios_recorrente_id"),
    ("ix_chamados_categorias_pai_id", "ix_chamados_servicos_pai_id"),
    ("ix_chamados_categorias_setor_id", "ix_chamados_servicos_setor_id"),
    ("ux_chamados_categorias_glpi", "ux_chamados_servicos_glpi"),
    ("ux_chamados_categorias_pai_nome", "ux_chamados_servicos_pai_nome"),
    ("ix_chamados_categorias_setores_setor_id", "ix_chamados_servicos_setores_setor_id"),
]


def upgrade() -> None:
    for antigo, novo in RENOMEAR:
        op.execute(f'ALTER INDEX "{antigo}" RENAME TO "{novo}"')


def downgrade() -> None:
    for antigo, novo in reversed(RENOMEAR):
        op.execute(f'ALTER INDEX "{novo}" RENAME TO "{antigo}"')
