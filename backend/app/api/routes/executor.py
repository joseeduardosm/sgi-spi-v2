"""
===============================================================================
ARQUIVO: executor.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Executa comandos remotos via SSH (paramiko) e produz um AsyncGenerator de
linhas de log para transmissão via SSE ao frontend.

RESUMO TÉCNICO:
- _conectar_ssh: abre conexão paramiko (padrão do servico_migracao_sgi.py)
- stream_provisionar_holog: executa o provisioner no servidor de holog via SSH,
  fazendo yield de cada linha do stdout + persiste em /var/lib/sgi-releases/
- stream_provisionar_dev: igual para o servidor de dev
- stream_deploy_producao: git pull + restart no servidor de produção

O log é persistido em disco (um arquivo por release) para ser relido depois.

NEGÓCIO:
Permite acompanhar em tempo real o progresso de provisionamentos e deploys
sem precisar acessar o terminal do servidor.

CONTEXTO NO SISTEMA:
Chamado pelas rotas SSE de releases.py.
===============================================================================
"""

import asyncio
import uuid
from collections.abc import AsyncGenerator
from pathlib import Path

import paramiko

from app.core.configuracao import obter_configuracao

# Diretório onde os logs de cada operação são persistidos (acessível pelo usuário da app)
DIR_LOGS = Path("/home/administrador/sgi-releases")


def _garantir_dir_logs() -> None:
    """Cria o diretório de logs se não existir."""
    DIR_LOGS.mkdir(parents=True, exist_ok=True)


def _caminho_log(release_id: uuid.UUID, operacao: str) -> Path:
    """Caminho do arquivo de log para uma operação específica de uma release."""
    return DIR_LOGS / f"{release_id}_{operacao}.log"


def _conectar_ssh(host: str, usuario: str, senha: str) -> paramiko.SSHClient:
    """Abre conexão SSH com senha. Padrão copiado de servico_migracao_sgi.py."""
    cliente = paramiko.SSHClient()
    # Aceita a chave do servidor sem perguntar (servidores internos conhecidos)
    cliente.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    cliente.connect(host, username=usuario, password=senha, timeout=15, allow_agent=False, look_for_keys=False)
    return cliente


async def _stream_ssh(
    host: str,
    usuario: str,
    senha: str,
    comando: str,
    release_id: uuid.UUID,
    operacao: str,
) -> AsyncGenerator[str, None]:
    """
    Executa `comando` via SSH e faz yield de cada linha do stdout+stderr.
    Persiste o log em disco para permitir releitura posterior.
    """
    _garantir_dir_logs()
    log_path = _caminho_log(release_id, operacao)

    loop = asyncio.get_event_loop()
    fila: asyncio.Queue[str | None] = asyncio.Queue()

    def _executar_ssh():
        """Roda em thread separada; envia linhas para a fila async conforme chegam."""
        try:
            cliente = _conectar_ssh(host, usuario, senha)
            stdin, stdout, stderr = cliente.exec_command(
                comando,
                timeout=3600,
                get_pty=True,
            )
            stdin.close()
            for linha in stdout:
                loop.call_soon_threadsafe(fila.put_nowait, linha.rstrip("\n"))
            cliente.close()
        except Exception as exc:
            loop.call_soon_threadsafe(fila.put_nowait, f"[ERRO SSH] {exc}")
        finally:
            loop.call_soon_threadsafe(fila.put_nowait, None)  # sentinela de fim

    # Inicia a thread sem bloquear o event loop
    asyncio.get_event_loop().run_in_executor(None, _executar_ssh)

    with log_path.open("w", encoding="utf-8") as f:
        while True:
            linha = await fila.get()
            if linha is None:
                break
            f.write(linha + "\n")
            yield linha


async def stream_provisionar_holog(
    release_id: uuid.UUID,
    ramo: str | None = None,
) -> AsyncGenerator[str, None]:
    """Executa o provisioner de homologação no servidor 0.253 e retorna as linhas do log."""
    cfg = obter_configuracao()

    # O provisioner está em /home/administrador depois do primeiro provisionamento
    args = ""
    if ramo:
        args = f" --ramo {ramo}"

    comando = (
        f"echo '{cfg.holog_pass.get_secret_value()}' | sudo -S "
        f"bash /home/administrador/provisionar-homologacao.sh{args}"
    )

    async for linha in _stream_ssh(
        host=cfg.holog_host,
        usuario=cfg.holog_user,
        senha=cfg.holog_pass.get_secret_value(),
        comando=comando,
        release_id=release_id,
        operacao="holog",
    ):
        yield linha


async def stream_provisionar_dev(
    release_id: uuid.UUID,
    ramo: str | None = None,
) -> AsyncGenerator[str, None]:
    """Executa o provisioner de dev no servidor 0.252 e retorna as linhas do log."""
    cfg = obter_configuracao()

    args = ""
    if ramo:
        args = f" --ramo {ramo}"

    comando = (
        f"echo '{cfg.dev_pass.get_secret_value()}' | sudo -S "
        f"bash /home/administrador/provisionar-homologacao.sh --modo desenvolvimento{args}"
    )

    async for linha in _stream_ssh(
        host=cfg.dev_host,
        usuario=cfg.dev_user,
        senha=cfg.dev_pass.get_secret_value(),
        comando=comando,
        release_id=release_id,
        operacao="dev",
    ):
        yield linha


async def stream_deploy_producao(
    release_id: uuid.UUID,
    ramo: str,
) -> AsyncGenerator[str, None]:
    """
    Faz deploy em produção (0.254): git pull do ramo + restart da API.
    Executado no próprio servidor local (loop de SSH para 127.0.0.1 seria circular).
    """
    import subprocess
    from pathlib import Path

    _garantir_dir_logs()
    log_path = _caminho_log(release_id, "prod")

    cfg = obter_configuracao()
    proj = Path(cfg.dev_proj).parent  # /home/administrador/projeto (relativo ao dev_proj)
    # Em produção o projeto está em /home/administrador/projeto
    proj_prod = "/home/administrador/projeto"

    comandos = [
        f"git -C {proj_prod} fetch origin",
        f"git -C {proj_prod} checkout {ramo}",
        f"git -C {proj_prod} pull --ff-only origin {ramo}",
        "sudo -n systemctl restart sgi-spi-api",
        "sleep 5",
        "curl -sk http://127.0.0.1:8000/api/saude",
    ]

    linhas_total: list[str] = []
    for cmd in comandos:
        yield f"$ {cmd}"
        linhas_total.append(f"$ {cmd}")
        resultado = await asyncio.to_thread(
            lambda c=cmd: subprocess.run(
                c, shell=True,
                capture_output=True, text=True, timeout=120
            )
        )
        saida = (resultado.stdout + resultado.stderr).strip()
        for linha in saida.splitlines():
            yield linha
            linhas_total.append(linha)
        await asyncio.sleep(0)

    with log_path.open("w", encoding="utf-8") as f:
        f.write("\n".join(linhas_total) + "\n")


async def stream_commit_push(
    release_id: uuid.UUID,
    ramo: str,
    mensagem: str,
) -> AsyncGenerator[str, None]:
    """
    Executa git add -A, git commit e git push no srvdev (0.252) via SSH.
    Transmite cada linha do log em tempo real.
    """
    cfg = obter_configuracao()

    # Escapa aspas duplas na mensagem para não quebrar o shell
    mensagem_segura = mensagem.replace('"', '\\"')

    comando = (
        f'cd {cfg.dev_proj} && '
        f'git add -A && '
        f'git commit -m "{mensagem_segura}" && '
        f'git push origin {ramo}'
    )

    async for linha in _stream_ssh(
        host=cfg.dev_host,
        usuario=cfg.dev_user,
        senha=cfg.dev_pass.get_secret_value(),
        comando=comando,
        release_id=release_id,
        operacao="commit",
    ):
        yield linha


def ler_log(release_id: uuid.UUID, operacao: str) -> list[str]:
    """Lê o log salvo de uma operação já concluída."""
    caminho = _caminho_log(release_id, operacao)
    if not caminho.exists():
        return []
    return caminho.read_text(encoding="utf-8").splitlines()
