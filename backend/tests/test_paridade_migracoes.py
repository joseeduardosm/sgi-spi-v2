"""
===============================================================================
ARQUIVO: test_paridade_migracoes.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Garantir que o banco criado pelas migrações do Alembic é idêntico ao descrito
pelos models do SQLAlchemy, e que a migração mais recente pode ser desfeita.

RESUMO TÉCNICO:
No PostgreSQL temporário da suíte (tests/postgres_temporario.py) monta dois
bancos: um só com `alembic upgrade head` e outro com `Base.metadata.create_all`.
Lê os dois pelo catálogo do próprio PostgreSQL (format_type, pg_get_expr,
pg_get_indexdef, pg_get_constraintdef), que devolve as definições já
normalizadas, e compara: tabelas, colunas (tipo, nulidade e valor padrão quando
o model declara um), índices, chaves primárias, estrangeiras, unicidade e
checks. Também desce uma revisão e sobe de novo (downgrade reversível).

FINALIDADE DE NEGÓCIO:
O banco de produção é construído pelas migrações e o código confia nos models.
Uma divergência entre os dois (coluna esquecida, índice com outro nome, padrão
diferente) só aparecia em produção ou numa migração automática que propunha
apagar tabelas e índices. Este teste bloqueia a release antes disso.

CONTEXTO NO SISTEMA:
Roda com a suíte do backend (pytest) e, portanto, na esteira de releases.
Usa alembic/ e app.models. As poucas diferenças conhecidas e aceitas ficam em
ACEITAS, cada uma com o motivo.
===============================================================================
"""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

from app.core.banco import Base
from tests import postgres_temporario

RAIZ_BACKEND = Path(__file__).resolve().parent.parent
ALEMBIC = str(Path(sys.executable).with_name("alembic"))

# Diferenças conhecidas e aceitas: (tipo, objeto) → motivo
ACEITAS: dict[tuple[str, str], str] = {
    ("padrao", "contratos_competencias_notas_fiscais.retencao_csll"):
        "mesmo valor: a migração gravou '0'::numeric e o model gera 0",
}


def _normalizar(definicao: str | None) -> str | None:
    """Listas de valores permitidos (ARRAY[...] de um CHECK ... IN) comparadas sem a ordem: a regra é a mesma."""
    if definicao is None:
        return None
    return re.sub(r"ARRAY\[([^\]]*)\]", lambda m: "ARRAY[" + ", ".join(sorted(m.group(1).split(", "))) + "]", definicao)


def _alembic(url: str, *argumentos: str) -> None:
    """Roda o Alembic noutro processo apontado para `url` (o env.py lê a URL da configuração da aplicação)."""
    r = subprocess.run([ALEMBIC, *argumentos], cwd=RAIZ_BACKEND, env={**os.environ, "URL_BANCO_DADOS": url},
                       capture_output=True, text=True)
    assert r.returncode == 0, f"alembic {' '.join(argumentos)} falhou:\n{r.stderr[-3000:]}"


def _retrato(url: str) -> dict[tuple[str, str], str]:
    """Estrutura do banco como {(tipo, objeto): definição}, lida do catálogo do PostgreSQL."""
    consultas = {
        "tabela": """select c.relname, '' from pg_class c join pg_namespace n on n.oid = c.relnamespace
                     where n.nspname = 'public' and c.relkind = 'r' and c.relname <> 'alembic_version'""",
        "coluna": """select c.relname || '.' || a.attname,
                            format_type(a.atttypid, a.atttypmod) || case when a.attnotnull then ' not null' else '' end
                     from pg_attribute a join pg_class c on c.oid = a.attrelid join pg_namespace n on n.oid = c.relnamespace
                     where n.nspname = 'public' and c.relkind = 'r' and c.relname <> 'alembic_version'
                       and a.attnum > 0 and not a.attisdropped""",
        "padrao": """select c.relname || '.' || a.attname, pg_get_expr(d.adbin, d.adrelid)
                     from pg_attrdef d join pg_attribute a on a.attrelid = d.adrelid and a.attnum = d.adnum
                     join pg_class c on c.oid = d.adrelid join pg_namespace n on n.oid = c.relnamespace
                     where n.nspname = 'public' and c.relname <> 'alembic_version'""",
        # Índices que não pertencem a uma constraint (os das constraints são comparados abaixo)
        "indice": """select i.relname, pg_get_indexdef(i.oid) from pg_index x
                     join pg_class i on i.oid = x.indexrelid join pg_class t on t.oid = x.indrelid
                     join pg_namespace n on n.oid = t.relnamespace
                     where n.nspname = 'public' and t.relname <> 'alembic_version'
                       and not exists (select 1 from pg_constraint k where k.conindid = x.indexrelid)""",
        "constraint": """select t.relname || ' ' || k.conname, pg_get_constraintdef(k.oid) from pg_constraint k
                         join pg_class t on t.oid = k.conrelid join pg_namespace n on n.oid = t.relnamespace
                         where n.nspname = 'public' and t.relname <> 'alembic_version' and k.contype in ('p', 'f', 'u', 'c', 'x')""",
    }
    motor = create_engine(url)
    try:
        with motor.connect() as conexao:
            return {(tipo, nome): definicao for tipo, sql in consultas.items() for nome, definicao in conexao.execute(text(sql))}
    finally:
        motor.dispose()


@pytest.fixture(scope="module")
def bancos():
    """URLs dos dois bancos: (pelas migrações, pelos models). Um par por processo do pytest-xdist."""
    sufixo = os.environ.get("PYTEST_XDIST_WORKER", "principal")
    socket = os.environ[postgres_temporario.VARIAVEL_SOCKET]
    pelas_migracoes = postgres_temporario.criar_banco(socket, f"paridade_migracoes_{sufixo}")
    pelos_models = postgres_temporario.criar_banco(socket, f"paridade_models_{sufixo}")
    _alembic(pelas_migracoes, "upgrade", "head")
    motor = create_engine(pelos_models)
    Base.metadata.create_all(motor)
    motor.dispose()
    return pelas_migracoes, pelos_models


def test_banco_das_migracoes_e_igual_ao_dos_models(bancos):
    """Cada diferença aparece com o tipo, o objeto e as duas definições, para corrigir a migração ou o model."""
    migracoes, models = (_retrato(u) for u in bancos)
    problemas = []
    for chave in sorted(set(migracoes) | set(models)):
        if chave in ACEITAS:
            continue
        tipo, nome = chave
        m, d = _normalizar(migracoes.get(chave)), _normalizar(models.get(chave))
        if tipo == "padrao" and d is None:
            continue  # padrão só no banco (o model usa o default do Python): aceito
        if m != d:
            problemas.append(f"{tipo} {nome}\n    migrações: {m}\n    models:    {d}")
    assert not problemas, f"{len(problemas)} diferença(s) entre migrações e models:\n" + "\n".join(problemas)


def test_ultima_migracao_desce_e_sobe(bancos):
    """O downgrade da revisão mais recente funciona e o upgrade seguinte reconstrói a mesma estrutura."""
    migracoes, _ = bancos
    antes = _retrato(migracoes)
    _alembic(migracoes, "downgrade", "-1")
    _alembic(migracoes, "upgrade", "head")
    assert _retrato(migracoes) == antes
