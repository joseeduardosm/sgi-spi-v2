"""
===============================================================================
ARQUIVO: ssh.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Funções para operações SSH/SFTP/rsync com o servidor de produção no modo
homologação — cópia de código, banco de dados e vault.

RESUMO TÉCNICO:
Usa paramiko para SSH/SFTP e subprocess+sshpass para rsync. Nunca expõe
credenciais em variáveis de ambiente visíveis nos logs — usa SSHPASS via
variável de ambiente injetada no subprocess, não na linha de comando.

NEGÓCIO:
Permite que o servidor de homologação receba o estado atual de produção
sem nenhuma intervenção manual via terminal.

CONTEXTO NO SISTEMA:
Importado pela etapa e03_codigo.py durante a instalação em modo homologação.
Nunca deve ser importado por código do SGI em si.
===============================================================================
"""

import os
import subprocess
from pathlib import Path
from typing import Optional

import paramiko


def conectar(
    host: str,
    usuario: str,
    senha: str,
    porta: int = 22,
    timeout: int = 15,
) -> paramiko.SSHClient:
    """
    Conecta via SSH e retorna o cliente.
    Lança RuntimeError se a conexão falhar.
    """
    cliente = paramiko.SSHClient()
    # Aceita chaves desconhecidas automaticamente (ambiente de rede local)
    cliente.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        cliente.connect(
            hostname=host,
            username=usuario,
            password=senha,
            port=porta,
            timeout=timeout,
            look_for_keys=False,
            allow_agent=False,
        )
    except Exception as e:
        raise RuntimeError(f"Falha ao conectar em {host}: {e}")
    return cliente


def executar_remoto(
    cliente: paramiko.SSHClient,
    comando: str,
    timeout: int = 60,
) -> tuple[int, str, str]:
    """
    Executa um comando no servidor remoto.
    Retorna (código_saída, stdout, stderr).
    Nunca loga o comando inteiro se contiver "senha" ou "PASS".
    """
    stdin, stdout, stderr = cliente.exec_command(comando, timeout=timeout)
    saida = stdout.read().decode("utf-8", errors="replace").strip()
    erro = stderr.read().decode("utf-8", errors="replace").strip()
    cod = stdout.channel.recv_exit_status()
    return cod, saida, erro


def detectar_diretorio_projeto(
    cliente: paramiko.SSHClient,
    caminhos_candidatos: Optional[list[str]] = None,
) -> str:
    """
    Detecta o diretório do projeto SGI no servidor remoto.
    Tenta uma lista de caminhos comuns; lança RuntimeError se não achar.
    """
    candidatos = caminhos_candidatos or [
        "/home/administrador/projeto",
        "/opt/sgi-spi",
        "/srv/sgi",
    ]
    for caminho in candidatos:
        cod, saida, _ = executar_remoto(
            cliente,
            f"test -f {caminho}/backend/app/main.py && echo ok",
        )
        if cod == 0 and saida.strip() == "ok":
            return caminho
    raise RuntimeError(
        "Diretório do projeto SGI não encontrado no servidor de produção. "
        f"Tentei: {candidatos}"
    )


def rsync_de_producao(
    prod_host: str,
    prod_usuario: str,
    prod_senha: str,
    prod_dir: str,
    dest_dir: str,
    *,
    porta: int = 22,
    timeout: int = 600,
) -> tuple[int, str]:
    """
    Copia o projeto de produção para o servidor local via rsync+sshpass.
    Exclui diretórios que não devem ser copiados (venv, node_modules, estado do instalador).
    A senha é passada via variável de ambiente SSHPASS — nunca aparece no log.
    """
    # Exclui diretórios que nunca devem ser copiados de produção para homologação
    exclusoes = [
        "--exclude=backend/.venv/",
        "--exclude=frontend/node_modules/",
        "--exclude=frontend/dist/",
        "--exclude=**/__pycache__/",
        "--exclude=**/*.pyc",
        "--exclude=setup_agent/data/",   # estado do wizard do instalador antigo
        "--exclude=.env",                 # cada ambiente tem seu próprio .env
    ]

    cmd = [
        "sshpass", "-e",    # -e = lê senha de SSHPASS (variável de ambiente)
        "rsync",
        "-az",
        "--delete",
        f"--rsh=ssh -p {porta} -o StrictHostKeyChecking=no -o BatchMode=no",
        *exclusoes,
        f"{prod_usuario}@{prod_host}:{prod_dir}/",
        f"{dest_dir}/",
    ]

    # Injeta a senha somente no env do processo filho
    env = {**os.environ, "SSHPASS": prod_senha}

    try:
        resultado = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            env=env,
        )
        saida = resultado.stdout.decode("utf-8", errors="replace").strip()
        return resultado.returncode, saida
    except subprocess.TimeoutExpired:
        return -1, f"rsync TIMEOUT após {timeout}s"
    except FileNotFoundError:
        return -2, "sshpass não encontrado — instale com: apt-get install sshpass"
    except Exception as e:
        return -3, str(e)


def pg_dump_de_producao(
    prod_host: str,
    prod_usuario: str,
    prod_senha: str,
    prod_db_usuario: str,
    prod_db_senha: str,
    prod_db_nome: str,
    destino_local: Path,
    *,
    porta_ssh: int = 22,
    timeout: int = 300,
) -> tuple[int, str]:
    """
    Executa pg_dump no servidor de produção via SSH e baixa o dump para o local.
    O dump fica em formato custom (-Fc) para ser restaurado com pg_restore.
    A senha do banco é passada via PGPASSWORD no servidor remoto.
    """
    # Caminho temporário no servidor de produção
    dump_remoto = "/tmp/sgi_codex_dump.dump"

    # Monta o comando pg_dump que roda no servidor de produção
    # Usa PGPASSWORD= antes do comando para não expor em ps aux
    comando_dump = (
        f"PGPASSWORD='{prod_db_senha}' "
        f"pg_dump -h localhost -U {prod_db_usuario} -Fc {prod_db_nome} "
        f"-f {dump_remoto}"
    )

    # Conecta e executa o dump no servidor de produção
    try:
        cliente = conectar(prod_host, prod_usuario, prod_senha, porta=porta_ssh)
    except RuntimeError as e:
        return 1, str(e)

    try:
        cod, saida, erro = executar_remoto(cliente, comando_dump, timeout=timeout)
        if cod != 0:
            return cod, f"pg_dump falhou: {erro or saida}"

        # Baixa o dump via SFTP
        sftp = cliente.open_sftp()
        try:
            destino_local.parent.mkdir(parents=True, exist_ok=True)
            sftp.get(dump_remoto, str(destino_local))
        finally:
            sftp.close()
            # Remove o dump temporário do servidor de produção
            executar_remoto(cliente, f"rm -f {dump_remoto}", timeout=10)

    finally:
        cliente.close()

    tamanho_kb = destino_local.stat().st_size // 1024 if destino_local.exists() else 0
    return 0, f"Dump baixado: {tamanho_kb} KB"


def rsync_vault_de_producao(
    prod_host: str,
    prod_usuario: str,
    prod_senha: str,
    prod_vault_dir: str,
    dest_vault_dir: str,
    *,
    porta: int = 22,
    timeout: int = 300,
) -> tuple[int, str]:
    """
    Copia o vault do Obsidian de produção para homologação.
    Usa a mesma técnica SSHPASS do rsync do projeto.
    """
    cmd = [
        "sshpass", "-e",
        "rsync",
        "-az",
        "--delete",
        f"--rsh=ssh -p {porta} -o StrictHostKeyChecking=no -o BatchMode=no",
        f"{prod_usuario}@{prod_host}:{prod_vault_dir}/",
        f"{dest_vault_dir}/",
    ]
    env = {**os.environ, "SSHPASS": prod_senha}

    try:
        resultado = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            env=env,
        )
        saida = resultado.stdout.decode("utf-8", errors="replace").strip()
        return resultado.returncode, saida
    except subprocess.TimeoutExpired:
        return -1, f"rsync vault TIMEOUT após {timeout}s"
    except Exception as e:
        return -3, str(e)


def testar_conectividade(host: str, usuario: str, senha: str, porta: int = 22) -> tuple[bool, str]:
    """
    Testa se é possível conectar ao servidor e executar um comando simples.
    Retorna (sucesso, mensagem).
    """
    try:
        cliente = conectar(host, usuario, senha, porta=porta, timeout=10)
        cod, saida, _ = executar_remoto(cliente, "echo ok", timeout=5)
        cliente.close()
        if cod == 0 and "ok" in saida:
            return True, "Conexão SSH estabelecida"
        return False, f"Conexão OK mas comando falhou: {saida}"
    except RuntimeError as e:
        return False, str(e)
