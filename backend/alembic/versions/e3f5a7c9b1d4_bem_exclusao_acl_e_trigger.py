# ARQUIVO: alembic/versions/e3f5a7c9b1d4_bem_exclusao_acl_e_trigger.py
# AUTOR: José Eduardo Santana Martins
# FINALIDADE: Migração — habilita exclusão de bens via ACL e ajusta o trigger de imutabilidade.
# RESUMO TÉCNICO: 1) Atualiza a função do trigger `tg_patrimonio_eventos_imutavel` para aceitar
#                    a variável de sessão `patrimonio.allow_event_delete = 'true'` (SET LOCAL),
#                    permitindo que a aplicação limpe os eventos de um bem antes de excluí-lo.
#                 2) Semeia o recurso ACL `patrimonio-excluir-bem` em `acl_recursos`.
# FINALIDADE DE NEGÓCIO: Permite que administradores com a ACL certa excluam bens permanentemente
#                        (ex.: cadastros de teste ou importações erradas), sem precisar de acesso
#                        direto ao banco.
# CONTEXTO NO SISTEMA: Patrimônio > Detalhe do bem > botão Excluir (visível só com ACL).
#                      Encadeia após d2e4f6a8b0c3 (exige_modelo/exige_marca nas categorias TI).

from collections.abc import Sequence

from alembic import op

revision: str = "e3f5a7c9b1d4"
down_revision: str | Sequence[str] | None = "d2e4f6a8b0c3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Atualiza a função do trigger: se a variável de sessão estiver ativa, permite o DELETE
    op.execute("""
        CREATE OR REPLACE FUNCTION public.patrimonio_eventos_imutavel()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            -- A aplicação define SET LOCAL patrimonio.allow_event_delete = 'true' apenas
            -- durante a exclusão autorizada de um bem (rota DELETE /bens/{id}, ACL obrigatória).
            IF current_setting('patrimonio.allow_event_delete', true) = 'true' THEN
                RETURN OLD;
            END IF;
            RAISE EXCEPTION 'O histórico do patrimônio não pode ser alterado nem apagado.';
        END;
        $$;
    """)

    # Semeia o recurso ACL de exclusão de bens
    op.execute(
        "INSERT INTO acl_recursos (nome, slug, descricao, url_base, ativo, criado_em, atualizado_em) "
        "SELECT 'Excluir bens', 'patrimonio-excluir-bem', "
        "'Permite excluir bens permanentemente do patrimônio (ação irreversível).', "
        "'/patrimonio', true, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP "
        "WHERE NOT EXISTS (SELECT 1 FROM acl_recursos WHERE slug = 'patrimonio-excluir-bem')"
    )


def downgrade() -> None:
    # Restaura o trigger original sem a exceção da variável de sessão
    op.execute("""
        CREATE OR REPLACE FUNCTION public.patrimonio_eventos_imutavel()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'O histórico do patrimônio não pode ser alterado nem apagado.';
        END;
        $$;
    """)
    op.execute("DELETE FROM acl_recursos WHERE slug = 'patrimonio-excluir-bem'")
