-- =============================================================================
-- ARQUIVO: transferir_dono_do_banco.sql
-- AUTOR: José Eduardo Santana Martins
--
-- FINALIDADE:
-- Tornar o usuário da aplicação dono de todos os objetos do schema public
-- (tabelas, sequências, views, funções e tipos), como na produção.
--
-- RESUMO TÉCNICO:
-- Rodar como superusuário, com a variável `papel`:
--   sudo -u postgres psql -d <banco> -v papel=<role> -f scripts/sql/transferir_dono_do_banco.sql
-- ALTER ... OWNER TO em cada objeto; índices e sequências ligadas a colunas
-- acompanham a tabela. Não mexe em dados. Pode rodar mais de uma vez.
--
-- FINALIDADE DE NEGÓCIO:
-- O banco da homologação e o do desenvolvimento são cópias da produção
-- restauradas com --no-owner: os objetos ficavam do postgres e o usuário da
-- aplicação só tinha GRANT. Toda migração que altera uma tabela existente
-- (ALTER TABLE/INDEX) falhava com "must be owner", e a esteira não conseguia
-- homologar a release.
--
-- CONTEXTO NO SISTEMA:
-- Usado por scripts/provisionar_homologacao.py depois do pg_restore e,
-- manualmente, para corrigir o banco do desenvolvimento.
-- =============================================================================
\set ON_ERROR_STOP on
SELECT set_config('sgi.papel', :'papel', false);
DO $$
DECLARE
    papel text := current_setting('sgi.papel');
    r record;
BEGIN
    FOR r IN SELECT c.oid::regclass AS nome, c.relkind FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
             WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p', 'v', 'm', 'S', 'f')
               -- sequências ligadas a uma coluna acompanham a tabela
               AND NOT (c.relkind = 'S' AND EXISTS (SELECT 1 FROM pg_depend d WHERE d.objid = c.oid AND d.deptype IN ('a', 'i')))
    LOOP
        EXECUTE format('ALTER %s %s OWNER TO %I',
                       CASE r.relkind WHEN 'v' THEN 'VIEW' WHEN 'm' THEN 'MATERIALIZED VIEW' WHEN 'S' THEN 'SEQUENCE'
                                      WHEN 'f' THEN 'FOREIGN TABLE' ELSE 'TABLE' END, r.nome, papel);
    END LOOP;
    FOR r IN SELECT p.oid::regprocedure AS nome, p.prokind FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
             WHERE n.nspname = 'public'
    LOOP
        EXECUTE format('ALTER %s %s OWNER TO %I', CASE r.prokind WHEN 'p' THEN 'PROCEDURE' ELSE 'FUNCTION' END, r.nome, papel);
    END LOOP;
    -- Tipos próprios (enums, domínios); os tipos de linha das tabelas acompanham a tabela
    FOR r IN SELECT t.oid::regtype AS nome FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace
             WHERE n.nspname = 'public' AND t.typtype IN ('e', 'd', 'r', 'm')
    LOOP
        EXECUTE format('ALTER TYPE %s OWNER TO %I', r.nome, papel);
    END LOOP;
END $$;
SELECT tableowner AS dono, count(*) AS tabelas FROM pg_tables WHERE schemaname = 'public' GROUP BY 1;
