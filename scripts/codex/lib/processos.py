"""
===============================================================================
ARQUIVO: processos.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Wrappers seguros para subprocess — a única forma de executar comandos no
instalador, garantindo boas práticas em todos os lugares.

RESUMO TÉCNICO:
Encapsula subprocess.run com: stdin=DEVNULL (sem TTY), shell=False (sem
injeção), capture_output=True, timeout configurável. Funções especializadas
para sudo, postgres (sempre sudo -n) e systemctl.

NEGÓCIO:
Evita toda uma classe de bugs — travamento por TTY, injeção de comandos,
timeouts silenciosos — que afetaram o instalador anterior.

CONTEXTO NO SISTEMA:
Importado por todas as etapas. Nenhuma etapa deve chamar subprocess diretamente.
===============================================================================
"""

import os
import subprocess
from typing import Optional


def rodar(
    cmd: list[str],
    *,
    timeout: int = 120,
    env: Optional[dict] = None,
    cwd: Optional[str] = None,
    input_texto: Optional[str] = None,
) -> tuple[int, str]:
    """
    Executa um comando e retorna (código_de_saída, saída_combinada).

    Regras sempre aplicadas:
    - Nunca usa shell=True (evita injeção de comandos)
    - stdin=DEVNULL quando não há input (evita espera de TTY)
    - Captura stdout e stderr juntos
    - Timeout obrigatório (nunca trava para sempre)
    """
    stdin = subprocess.PIPE if input_texto else subprocess.DEVNULL

    try:
        resultado = subprocess.run(
            cmd,
            stdin=stdin,
            input=input_texto.encode() if input_texto else None,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            env=env,
            cwd=cwd,
        )
        saida = resultado.stdout.decode("utf-8", errors="replace").strip()
        return resultado.returncode, saida

    except subprocess.TimeoutExpired:
        return -1, f"TIMEOUT após {timeout}s"

    except FileNotFoundError:
        return -2, f"Comando não encontrado: {cmd[0]}"

    except Exception as e:
        return -3, f"Erro ao executar {cmd[0]}: {e}"


def rodar_como_postgres(cmd: list[str], *, timeout: int = 60) -> tuple[int, str]:
    """
    Executa comando como usuário postgres via sudo -n.

    O -n (non-interactive) impede que sudo abra /dev/tty para pedir senha,
    o que travaria o processo quando não há terminal real.
    """
    return rodar(["sudo", "-n", "-u", "postgres"] + cmd, timeout=timeout)


def psql(sql: str, *, banco: str = "postgres", timeout: int = 60) -> tuple[int, str]:
    """
    Executa um comando SQL como postgres.
    Retorna (código, saída).
    """
    return rodar_como_postgres(
        ["psql", "-d", banco, "-c", sql],
        timeout=timeout,
    )


def psql_query(sql: str, *, banco: str = "postgres", timeout: int = 60) -> tuple[int, str]:
    """
    Executa uma query SQL como postgres e retorna resultado sem cabeçalho.
    Usa -tAc (tuplas apenas, sem alinhamento) para parsing mais fácil.
    """
    return rodar_como_postgres(
        ["psql", "-d", banco, "-tAc", sql],
        timeout=timeout,
    )


def systemctl(acao: str, servico: str, *, timeout: int = 30) -> tuple[int, str]:
    """
    Executa uma ação do systemctl: start, stop, restart, enable, disable, status.
    """
    return rodar(["systemctl", acao, servico], timeout=timeout)


def apt_instalar(pacotes: list[str], *, timeout: int = 300) -> tuple[int, str]:
    """
    Instala pacotes via apt-get de forma não-interativa.
    """
    env = {**os.environ, "DEBIAN_FRONTEND": "noninteractive"}
    return rodar(
        ["apt-get", "install", "-y", "--no-install-recommends"] + pacotes,
        timeout=timeout,
        env=env,
    )


def apt_update(*, timeout: int = 120) -> tuple[int, str]:
    """Atualiza a lista de pacotes apt."""
    env = {**os.environ, "DEBIAN_FRONTEND": "noninteractive"}
    return rodar(["apt-get", "update", "-q"], timeout=timeout, env=env)


def comando_existe(nome: str) -> bool:
    """Verifica se um comando está disponível no PATH."""
    cod, _ = rodar(["which", nome], timeout=5)
    return cod == 0


def checar_ou_errar(cod: int, saida: str, contexto: str) -> None:
    """
    Lança RuntimeError se o código de saída não for 0.
    Usado pelas etapas para interromper em caso de falha.
    """
    if cod != 0:
        raise RuntimeError(f"{contexto}: {saida[:300]}")
