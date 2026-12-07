"""
===============================================================================
ARQUIVO: c3f8a1d6e2b9_restricoes_com_os_nomes_dos_models.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Renomear as 46 restrições (chaves primárias, estrangeiras, de unicidade e um
check) cujo nome no banco difere do declarado nos models, igualando os dois.

RESUMO TÉCNICO:
Só ALTER TABLE ... RENAME CONSTRAINT: o PostgreSQL troca o nome no catálogo
(e o do índice da chave primária ou de unicidade, que acompanha), sem recriar
nada nem tocar nos dados; colunas, referências, ON DELETE e regras continuam
iguais. O downgrade devolve os nomes antigos na ordem inversa.
Em rh_parametros os nomes estavam trocados: a FK de setor_reserva_protocolo_id
se chamava ..._setor_apoio_administrativo_id_fkey e a da coluna certa ficou
com sufixo 1. Primeiro libera-se o nome, depois ele é reaproveitado.

FINALIDADE DE NEGÓCIO:
Restos das renomeações "categorias" → "serviços" (Chamados) e "participantes"
→ "responsáveis" (Tarefas), e nomes escolhidos à mão nas migrações. Com os
nomes divergentes, toda migração automática propunha apagar e recriar essas
restrições, e o teste de paridade da esteira não ficava verde.

CONTEXTO NO SISTEMA:
Nomes novos = os gerados a partir de app/models (padrão do PostgreSQL:
<tabela>_<coluna>_fkey, <tabela>_pkey, <tabela>_<coluna>_key). Conferido antes
no banco de produção (os 46 nomes antigos existem, nenhum novo colide; revisão
b7e1d4c9a2f6). Verificado por tests/test_paridade_migracoes.py.
===============================================================================
"""
from alembic import op

revision = "c3f8a1d6e2b9"
down_revision = "b7e1d4c9a2f6"
branch_labels = None
depends_on = None

# (tabela, nome antigo, nome novo), na ordem em que são aplicadas
RENOMEAR = [
    ("tarefas_responsaveis", "tarefas_participantes_tarefa_id_fkey", "tarefas_responsaveis_tarefa_id_fkey"),
    ("tarefas_responsaveis", "tarefas_participantes_usuario_id_fkey", "tarefas_responsaveis_usuario_id_fkey"),
    ("tarefas_responsaveis", "tarefas_participantes_pkey", "tarefas_responsaveis_pkey"),
    ("contratos_competencias", "fk_contratos_competencias_adicional_anexo", "contratos_competencias_adicional_anexo_id_fkey"),
    ("tarefas", "fk_tarefas_estagio", "tarefas_estagio_id_fkey"),
    ("tarefas", "fk_tarefas_recorrencia", "tarefas_recorrencia_id_fkey"),
    ("tarefas", "fk_tarefas_tarefa_pai", "tarefas_tarefa_pai_id_fkey"),
    ("tarefas", "fk_tarefas_marco", "tarefas_marco_id_fkey"),
    ("contratos_competencias_memorias", "fk_memorias_anexo_despesas", "contratos_competencias_memorias_anexo_despesas_id_fkey"),
    ("patrimonio_classificacoes", "uq_patrimonio_classificacoes_numero", "patrimonio_classificacoes_numero_key"),
    ("patrimonio_baixas", "uq_patrimonio_baixas_numero", "patrimonio_baixas_numero_key"),
    ("contratos", "fk_contratos_autoridade_despacho", "contratos_autoridade_despacho_id_fkey"),
    ("contratos_portarias", "fk_contratos_portarias_evidencia", "contratos_portarias_evidencia_anexo_id_fkey"),
    ("patrimonio_baixas", "fk_baixas_classificacao_origem", "patrimonio_baixas_classificacao_origem_id_fkey"),
    ("patrimonio_baixas", "fk_baixas_doe_anexo", "patrimonio_baixas_doe_anexo_id_fkey"),
    ("contratos_competencias", "fk_competencia_doc_executivo", "contratos_competencias_documento_executivo_anexo_id_fkey"),
    ("chamados_servicos", "ck_chamados_categorias_prioridade", "ck_chamados_servicos_prioridade"),
    ("chamados_servicos", "chamados_categorias_pkey", "chamados_servicos_pkey"),
    ("chamados_servicos", "chamados_categorias_pai_id_fkey", "chamados_servicos_pai_id_fkey"),
    ("chamados_servicos", "chamados_categorias_setor_id_fkey", "chamados_servicos_setor_id_fkey"),
    ("chamados_servicos", "chamados_categorias_responsavel_id_fkey", "chamados_servicos_responsavel_id_fkey"),
    ("chamados_servicos", "chamados_categorias_sla_tto_id_fkey", "chamados_servicos_sla_tto_id_fkey"),
    ("chamados_servicos", "chamados_categorias_sla_ttr_id_fkey", "chamados_servicos_sla_ttr_id_fkey"),
    ("chamados", "chamados_categoria_id_fkey", "chamados_servico_id_fkey"),
    ("chamados_campos", "chamados_campos_categoria_id_fkey", "chamados_campos_servico_id_fkey"),
    ("chamados_servicos_rh", "chamados_servicos_rh_categoria_id_fkey", "chamados_servicos_rh_servico_id_fkey"),
    ("rede_portas", "fk_rede_portas_vlan_voz", "rede_portas_vlan_voz_id_fkey"),
    ("chamados_servicos", "fk_chamados_categorias_itil_padrao", "chamados_servicos_categoria_itil_id_fkey"),
    ("chamados", "fk_chamados_categoria_itil", "chamados_categoria_itil_id_fkey"),
    ("chamados_servicos_setores", "chamados_categorias_setores_pkey", "chamados_servicos_setores_pkey"),
    ("chamados_servicos_setores", "chamados_categorias_setores_categoria_id_fkey", "chamados_servicos_setores_servico_id_fkey"),
    ("chamados_servicos_setores", "chamados_categorias_setores_setor_id_fkey", "chamados_servicos_setores_setor_id_fkey"),
    ("chamados_servicos_rh", "fk_chamados_servicos_rh_setor", "chamados_servicos_rh_setor_id_fkey"),
    ("chamados_servicos_rh", "fk_chamados_servicos_rh_tto", "chamados_servicos_rh_sla_tto_id_fkey"),
    ("chamados_servicos_rh", "fk_chamados_servicos_rh_ttr", "chamados_servicos_rh_sla_ttr_id_fkey"),
    ("contratos_competencias", "fk_contratos_competencias_repactuacao", "contratos_competencias_repactuacao_id_fkey"),
    ("contratos_abatimentos_reajuste", "fk_contratos_abatimentos_repactuacao", "contratos_abatimentos_reajuste_repactuacao_id_fkey"),
    ("contratos_competencias", "fk_contratos_competencias_diferenca_manual", "contratos_competencias_diferenca_manual_id_fkey"),
    ("contratos_abatimentos_reajuste", "fk_contratos_abatimentos_reajuste_diferenca_manual", "contratos_abatimentos_reajuste_diferenca_manual_id_fkey"),
    ("chamados_marcadores", "fk_chamados_marcadores_servico", "chamados_marcadores_servico_id_fkey"),
    ("chamados_marcadores_vinculos", "fk_chamados_marcadores_vinculos_chamado", "chamados_marcadores_vinculos_chamado_id_fkey"),
    ("chamados_marcadores_vinculos", "fk_chamados_marcadores_vinculos_marcador", "chamados_marcadores_vinculos_marcador_id_fkey"),
    ("chamados", "fk_chamados_bem_id", "chamados_bem_id_fkey"),
    ("chamados", "fk_chamados_movimentacao_id", "chamados_movimentacao_id_fkey"),
    # Nomes trocados: libera o nome da FK de "apoio" antes de reaproveitá-lo
    ("rh_parametros", "rh_parametros_setor_apoio_administrativo_id_fkey", "rh_parametros_setor_reserva_protocolo_id_fkey"),
    ("rh_parametros", "rh_parametros_setor_apoio_administrativo_id_fkey1", "rh_parametros_setor_apoio_administrativo_id_fkey"),
]


def upgrade() -> None:
    for tabela, antigo, novo in RENOMEAR:
        op.execute(f'ALTER TABLE "{tabela}" RENAME CONSTRAINT "{antigo}" TO "{novo}"')


def downgrade() -> None:
    for tabela, antigo, novo in reversed(RENOMEAR):
        op.execute(f'ALTER TABLE "{tabela}" RENAME CONSTRAINT "{novo}" TO "{antigo}"')
