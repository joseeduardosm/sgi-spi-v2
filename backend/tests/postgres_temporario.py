"""
===============================================================================
ARQUIVO: postgres_temporario.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Sobe um PostgreSQL temporário e isolado para a suíte de testes, com o mesmo
motor de banco da produção, sem tocar nos bancos reais.

RESUMO TÉCNICO:
- `iniciar()` roda `initdb` numa pasta temporária e sobe o `postgres` só num
  socket Unix dentro dessa pasta (listen_addresses vazio: nenhuma porta de rede).
  fsync e synchronous_commit desligados: os dados são descartáveis.
- O processo principal do pytest sobe o servidor e publica o socket na
  variável SGI_TESTES_PG_SOCKET. Os processos do pytest-xdist herdam a variável
  e cada um cria o seu próprio banco (`teste_gw0`, `teste_gw1`…).
- `parar()` desliga o servidor e apaga a pasta ao fim da execução.

FINALIDADE DE NEGÓCIO:
Os testes só são confiáveis se rodarem no mesmo banco da produção: o SQLite
aceitava ou recusava coisas que o PostgreSQL trata diferente (tipos JSONB,
valores padrão, índices parciais). Com o banco descartável, a suíte roda em
qualquer servidor do SGI sem risco para os dados de homologação ou produção.

CONTEXTO NO SISTEMA:
Usado por tests/conftest.py. Requer os binários do PostgreSQL
(/usr/lib/postgresql/<versão>/bin), já instalados em todos os servidores do SGI.
Roda como o usuário comum (initdb recusa root).
===============================================================================
"""
import glob
import os
import shutil
import subprocess
import tempfile

VARIAVEL_SOCKET = "SGI_TESTES_PG_SOCKET"
USUARIO = "sgi_testes"
_pasta: str | None = None


def _binario(nome: str) -> str:
    """Binário da versão mais nova do PostgreSQL instalada (o servidor usa a mesma)."""
    candidatos = sorted(glob.glob(f"/usr/lib/postgresql/*/bin/{nome}"), key=lambda c: int(c.split("/")[4]))
    if candidatos:
        return candidatos[-1]
    caminho = shutil.which(nome)
    if caminho:
        return caminho
    raise RuntimeError(
        f"Os testes usam um PostgreSQL temporário e não encontrei o '{nome}'. "
        "Instale o pacote postgresql (mesma versão da produção)."
    )


def iniciar() -> str:
    """Cria e sobe o servidor temporário; devolve a pasta do socket."""
    global _pasta
    _pasta = tempfile.mkdtemp(prefix="sgi-spi-pg-testes-")
    dados = os.path.join(_pasta, "dados")
    subprocess.run(
        [_binario("initdb"), "-D", dados, "-U", USUARIO, "--auth=trust", "-E", "UTF8", "--locale=C.UTF-8"],
        check=True, capture_output=True,
    )
    opcoes = (
        f"-c listen_addresses='' -c unix_socket_directories='{_pasta}' "
        "-c fsync=off -c synchronous_commit=off -c full_page_writes=off -c max_connections=200"
    )
    resultado = subprocess.run(
        [_binario("pg_ctl"), "-D", dados, "-o", opcoes, "-l", os.path.join(_pasta, "postgres.log"), "-w", "start"],
        capture_output=True, text=True,
    )
    if resultado.returncode != 0:
        log = open(os.path.join(_pasta, "postgres.log"), encoding="utf-8", errors="replace").read()[-2000:]
        parar()
        raise RuntimeError(f"PostgreSQL temporário não subiu:\n{resultado.stderr}\n{log}")
    return _pasta


def parar() -> None:
    """Desliga o servidor temporário e apaga a pasta (só no processo que o iniciou)."""
    global _pasta
    if not _pasta:
        return
    dados = os.path.join(_pasta, "dados")
    if os.path.exists(os.path.join(dados, "postmaster.pid")):
        subprocess.run([_binario("pg_ctl"), "-D", dados, "-m", "immediate", "stop"], capture_output=True)
    shutil.rmtree(_pasta, ignore_errors=True)
    _pasta = None


def criar_banco(socket: str, nome: str) -> str:
    """Cria (ou recria) um banco vazio no servidor temporário; devolve a URL do SQLAlchemy."""
    import psycopg

    with psycopg.connect(host=socket, user=USUARIO, dbname="postgres", autocommit=True) as conexao:
        conexao.execute(f'DROP DATABASE IF EXISTS "{nome}"')
        conexao.execute(f'CREATE DATABASE "{nome}"')
    return f"postgresql+psycopg://{USUARIO}@/{nome}?host={socket}"
