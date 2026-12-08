"""
===============================================================================
ARQUIVO: a7c3e9d2b4f6_tarefas_subtarefa_sem_validacao.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Leva para Em andamento as subtarefas que estavam em Em validação, situação
que deixou de existir para subtarefas.

RESUMO TÉCNICO:
Migração só de dados. Cada subtarefa (tarefa_pai_id preenchido) em
"em_validacao" passa a "em_andamento", com:
- o primeiro estágio "em_andamento" da equipe;
- em_andamento_desde = agora;
- versão + 1;
- um evento "status" na linha do tempo.
Sem downgrade: não há como saber quais voltariam.

FINALIDADE DE NEGÓCIO:
Decisão de 2026-12-08: subtarefas não têm RDM nem validação (Não iniciado,
Em andamento, Atrasado e Concluída). O responsável conclui a subtarefa de
novo.

CONTEXTO NO SISTEMA:
Regras em app/services/tarefas/servico_tarefas.py (`_acoes_subtarefa`) e
servico_subtarefas.py.
===============================================================================
"""
from alembic import op

revision = "a7c3e9d2b4f6"
down_revision = "f1a6d3b8c2e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Evento antes da mudança, enquanto ainda dá para achar as subtarefas em validação
    op.execute("""
        INSERT INTO tarefas_eventos (id, tarefa_id, tipo, autor_id, autor_nome, titulo, texto, dados, criado_em)
        SELECT gen_random_uuid(), t.id, 'status', NULL, 'Sistema',
               'Validação de subtarefa extinta: voltou para Em andamento',
               'Subtarefas não passam mais por validação (decisão de 2026-12-08). Conclua a subtarefa quando terminar.',
               '{"de": "em_validacao", "para": "em_andamento"}'::json, now()
        FROM tarefas t
        WHERE t.tarefa_pai_id IS NOT NULL AND t.status = 'em_validacao'
    """)
    op.execute("""
        UPDATE tarefas t
        SET status = 'em_andamento',
            em_andamento_desde = now(),
            versao = t.versao + 1,
            estagio_id = (SELECT e.id FROM tarefas_estagios e
                          WHERE e.equipe_id = t.equipe_id AND e.categoria = 'em_andamento'
                          ORDER BY e.posicao LIMIT 1)
        WHERE t.tarefa_pai_id IS NOT NULL AND t.status = 'em_validacao'
    """)


def downgrade() -> None:
    pass
