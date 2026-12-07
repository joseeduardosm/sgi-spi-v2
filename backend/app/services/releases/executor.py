"""
===============================================================================
ARQUIVO: executor.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Executa as operações da esteira de releases nos servidores remotos via SSH
(provisionar homologação, deploy em produção) e o commit & push local no srvdev, e
entrega o log em tempo real para a tela.

RESUMO TÉCNICO:
- iniciar_operacao: roda o SSH numa tarefa de fundo da API, DESACOPLADA da
  requisição: fechar o navegador não interrompe nada. O log vai para
  DIR_LOGS/<release>_<op>.log e, ao terminar, uma linha "__fim__:<código>"
  marca o fim e o estado da release é gravado pelo código de saída.
- Uma operação por vez (holog/prod), controlada por um arquivo de trava com o
  PID do processo dono: funciona com vários workers do uvicorn e se recupera
  sozinha se a API for reiniciada no meio.
- acompanhar_log: lê o arquivo de log e entrega as linhas (SSE) até o fim.
- No servidor remoto roda scripts/atualizar-servidor.sh (manutenção, git pull,
  deploy.sh, rollback). A senha do sudo vai pelo stdin, nunca na linha de comando.

NEGÓCIO:
Permite acompanhar provisionamentos e deploys sem acessar o terminal, com o
servidor de destino em manutenção enquanto atualiza.

CONTEXTO NO SISTEMA:
Chamado pelas rotas de app/api/routes/releases.py.
===============================================================================
"""

import asyncio
import json
import logging
import os
import shlex
import time
import uuid
from collections.abc import AsyncGenerator
from pathlib import Path

import paramiko

from app.core.banco import FabricaSessao
from app.core.configuracao import obter_configuracao
from app.models.release import TESTES_APROVADOS, TESTES_FALHARAM, TESTES_NAO_EXECUTADOS
from app.services.releases import servico_releases

registro_log = logging.getLogger(__name__)

# Diretório onde os logs de cada operação são persistidos (acessível pelo usuário da app)
DIR_LOGS = Path("/home/administrador/sgi-releases")
# Trava "uma operação por vez" (holog/prod), compartilhada entre os workers
ARQUIVO_TRAVA = DIR_LOGS / "operacao-em-andamento.json"
MARCADOR_FIM = "__fim__:"
OPERACOES = ("holog", "prod", "commit")

# Referência às tarefas de fundo (o asyncio só guarda referência fraca)
_tarefas: set[asyncio.Task] = set()


class OperacaoEmAndamento(Exception):
    """Já existe um provisionamento ou deploy rodando."""


def _garantir_dir_logs() -> None:
    DIR_LOGS.mkdir(parents=True, exist_ok=True)


def caminho_log(release_id: uuid.UUID, operacao: str) -> Path:
    """Caminho do arquivo de log para uma operação específica de uma release."""
    if operacao not in OPERACOES:
        raise ValueError(f"Operação desconhecida: {operacao}")
    return DIR_LOGS / f"{release_id}_{operacao}.log"


# ---------------------------------------------------------------------------
# Trava: uma operação de holog/prod por vez
# ---------------------------------------------------------------------------
def _processo_vivo(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def operacao_em_andamento() -> dict | None:
    """Devolve {release_id, operacao, inicio} da operação rodando, ou None. Limpa trava órfã."""
    try:
        dados = json.loads(ARQUIVO_TRAVA.read_text())
    except (FileNotFoundError, ValueError):
        return None
    if not _processo_vivo(int(dados.get("pid", 0))):
        # A API foi reiniciada no meio: a operação não está mais sendo acompanhada
        ARQUIVO_TRAVA.unlink(missing_ok=True)
        return None
    return {k: dados[k] for k in ("release_id", "operacao", "inicio")}


def _adquirir_trava(release_id: uuid.UUID, operacao: str) -> None:
    _garantir_dir_logs()
    operacao_em_andamento()  # remove trava órfã, se houver
    dados = json.dumps({"release_id": str(release_id), "operacao": operacao, "pid": os.getpid(), "inicio": time.time()})
    try:
        fd = os.open(ARQUIVO_TRAVA, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as exc:
        raise OperacaoEmAndamento("Já existe um provisionamento ou deploy em andamento. Aguarde terminar.") from exc
    with os.fdopen(fd, "w") as f:
        f.write(dados)


def _liberar_trava() -> None:
    ARQUIVO_TRAVA.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# SSH
# ---------------------------------------------------------------------------
def _conectar_ssh(host: str, usuario: str, senha: str) -> paramiko.SSHClient:
    """Abre conexão SSH com senha."""
    if not senha:
        raise RuntimeError(f"Senha SSH de {host} não configurada no backend/.env.")
    cliente = paramiko.SSHClient()
    # Aceita a chave do servidor sem perguntar (servidores internos conhecidos)
    cliente.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    cliente.connect(host, username=usuario, password=senha, timeout=15, allow_agent=False, look_for_keys=False)
    return cliente


def _executar_ssh(host: str, usuario: str, senha: str, comando: str, arquivo, senha_sudo: bool) -> int:
    """
    Roda `comando` no servidor (bloqueante; chamar em thread), grava cada linha em
    `arquivo` assim que chega e devolve o código de saída.
    Com senha_sudo=True a senha é enviada pelo stdin para `sudo -S`.
    """
    cliente = _conectar_ssh(host, usuario, senha)
    try:
        canal = cliente.get_transport().open_session()
        canal.set_combine_stderr(True)
        canal.settimeout(3600)
        canal.exec_command(comando)
        if senha_sudo:
            canal.sendall((senha + "\n").encode())
        canal.shutdown_write()
        resto = b""
        while True:
            bloco = canal.recv(4096)
            if not bloco:
                break
            resto += bloco
            *linhas, resto = resto.split(b"\n")
            for linha in linhas:
                arquivo.write(linha.decode("utf-8", "replace").rstrip("\r") + "\n")
            arquivo.flush()
        if resto:
            arquivo.write(resto.decode("utf-8", "replace") + "\n")
        return canal.recv_exit_status()
    finally:
        cliente.close()


async def _rodar(release_id: uuid.UUID, operacao: str, host: str, usuario: str, senha: str,
                 comando: str, senha_sudo: bool, trava: bool) -> None:
    """Tarefa de fundo: executa, grava o log, registra o resultado e libera a trava."""
    codigo = 1
    try:
        with caminho_log(release_id, operacao).open("a", encoding="utf-8") as arquivo:
            try:
                codigo = await asyncio.to_thread(_executar_ssh, host, usuario, senha, comando, arquivo, senha_sudo)
            except Exception as exc:  # noqa: BLE001 — qualquer erro vira falha registrada no log
                arquivo.write(f"[ERRO] {exc}\n")
                codigo = 1
            if operacao in ("holog", "prod"):
                try:
                    with FabricaSessao() as sessao:
                        servico_releases.registrar_resultado(sessao, release_id, operacao, codigo == 0)
                        sessao.commit()
                    if operacao == "holog":
                        arquivo.flush()
                        _registrar_testes(release_id, codigo, caminho_log(release_id, operacao))
                except Exception as exc:  # noqa: BLE001
                    registro_log.exception("Falha ao gravar o resultado da release %s", release_id)
                    arquivo.write(f"[ERRO] Não consegui gravar o resultado: {exc}\n")
            arquivo.write(f"{MARCADOR_FIM}{codigo}\n")
    finally:
        if trava:
            _liberar_trava()


def _comando_atualizar(projeto: str, ramo: str, commit: str | None, opcoes: str) -> str:
    """Comando SSH que roda o atualizar-servidor.sh da versão a instalar (lida do git), não a que está no disco.

    Sem isso o servidor executaria o script da instalação anterior e uma mudança no próprio script só valeria
    na vez seguinte. O fetch roda como o usuário do SSH (dono do projeto); só o script roda como root.
    """
    proj_q, ramo_q = shlex.quote(projeto), shlex.quote(ramo)
    origem = f"origin/{ramo}"
    alvo = shlex.quote(commit or origem)
    extra = f" --commit {shlex.quote(commit)}" if commit else ""
    return (
        f"cd {proj_q} && git fetch -q origin {shlex.quote(f'+refs/heads/{ramo}:refs/remotes/{origem}')} "
        f"&& T=$(mktemp) && git show {alvo}:scripts/atualizar-servidor.sh > \"$T\" "
        f"&& {{ sudo -S -p '' env SGI_PROJETO={proj_q} bash \"$T\" --ramo {ramo_q}{extra} {opcoes}; c=$?; rm -f \"$T\"; exit $c; }}"
    )


MARCADOR_TESTES = "__testes__:"
MARCADOR_COMMIT = "__commit__:"


def _registrar_testes(release_id: uuid.UUID, codigo: int, log: Path) -> None:
    """Holog: lê do log o commit instalado e o resultado dos testes (a linha __testes__ do rodar-testes.sh)."""
    commit = situacao = resumo = None
    for linha in log.read_text(encoding="utf-8", errors="replace").splitlines():
        if linha.startswith(MARCADOR_COMMIT):
            commit = linha[len(MARCADOR_COMMIT):].strip() or None
        elif linha.startswith(MARCADOR_TESTES):
            situacao, _, resumo = linha[len(MARCADOR_TESTES):].partition(":")
    if codigo != 0:
        return  # holog não subiu: falha_holog já diz tudo
    if situacao not in (TESTES_APROVADOS, TESTES_FALHARAM):
        situacao, resumo = TESTES_NAO_EXECUTADOS, "O provisionamento terminou sem o resultado dos testes."
    with FabricaSessao() as sessao:
        servico_releases.registrar_testes(sessao, release_id, situacao, resumo, commit)
        sessao.commit()


def iniciar_operacao(release_id: uuid.UUID, operacao: str, ramo: str, commit: str | None = None) -> None:
    """
    Inicia holog, prod ou commit em segundo plano. Levanta OperacaoEmAndamento se
    já houver holog/prod rodando. O estado inicial da release é gravado pela rota.
    """
    cfg = obter_configuracao()
    trava = operacao in ("holog", "prod")
    senha_sudo = trava

    if operacao == "holog":
        host, usuario, senha, projeto = cfg.holog_host, cfg.holog_user, cfg.holog_pass.get_secret_value(), cfg.holog_proj
        # Holog: banco copiado da produção, alterações locais descartadas (fica idêntica ao branch) e testes
        # automáticos depois que o sistema sobe (o resultado é lido do log em _registrar_testes)
        comando = _comando_atualizar(projeto, ramo, None, "--copiar-banco-producao --descartar-alteracoes-locais")
    elif operacao == "prod":
        host, usuario, senha, projeto = cfg.prod_host, cfg.prod_user, cfg.prod_pass.get_secret_value(), cfg.prod_proj
        if not commit:
            raise ValueError("O deploy em produção precisa do commit aprovado nos testes da homologação.")
        # Produção: exatamente o commit testado na holog, com backup + rollback; sem testes (já rodaram na holog)
        comando = _comando_atualizar(projeto, ramo, commit, "--backup-rollback --sem-testes")
    elif operacao == "commit":
        raise ValueError("Use iniciar_commit_push para commit.")
    else:
        raise ValueError(f"Operação desconhecida: {operacao}")

    if trava:
        _adquirir_trava(release_id, operacao)
    try:
        _novo_log(release_id, operacao)
        tarefa = asyncio.create_task(_rodar(release_id, operacao, host, usuario, senha, comando, senha_sudo, trava))
    except BaseException:
        if trava:
            _liberar_trava()
        raise
    _tarefas.add(tarefa)
    tarefa.add_done_callback(_tarefas.discard)


def _ambiente_git_com_token() -> dict[str, str]:
    """
    Ambiente para o git falar com o GitHub por HTTPS usando o GITHUB_TOKEN.
    O token vai por variáveis de ambiente (GIT_CONFIG_*): não aparece na linha de
    comando (ps), no log nem no .git/config. O remoto SSH (git@github.com:) é
    trocado por HTTPS só nesta execução.
    """
    import base64

    token = obter_configuracao().github_token.get_secret_value()
    if not token:
        raise RuntimeError("GITHUB_TOKEN não configurado no backend/.env.")
    basico = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    return {
        **os.environ,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_CONFIG_COUNT": "3",
        "GIT_CONFIG_KEY_0": "url.https://github.com/.insteadOf",
        "GIT_CONFIG_VALUE_0": "git@github.com:",
        "GIT_CONFIG_KEY_1": "http.https://github.com/.extraHeader",
        "GIT_CONFIG_VALUE_1": f"Authorization: Basic {basico}",
        "GIT_CONFIG_KEY_2": "credential.helper",
        "GIT_CONFIG_VALUE_2": "",
    }


def _commit_push_local(projeto: str, ramo: str, mensagem: str, arquivo) -> int:
    """
    Roda no próprio srvdev (onde a API está): troca para o branch da release
    levando as alterações pendentes, commita tudo e envia ao GitHub.
    Bloqueante; chamar em thread. Devolve 0 se deu certo.
    """
    import subprocess

    env = _ambiente_git_com_token()

    def git(*args: str, permitir_falha: bool = False) -> subprocess.CompletedProcess:
        arquivo.write(f"$ git {' '.join(args)}\n")
        arquivo.flush()
        r = subprocess.run(["git", "-C", projeto, *args], env=env, capture_output=True, text=True, timeout=300)
        saida = (r.stdout + r.stderr).strip()
        if saida:
            arquivo.write(saida + "\n")
        arquivo.flush()
        if r.returncode != 0 and not permitir_falha:
            raise RuntimeError(f"git {args[0]} falhou (código {r.returncode}).")
        return r

    try:
        git("fetch", "origin", ramo)
        atual = git("branch", "--show-current").stdout.strip()
        if atual != ramo:
            existe_local = git("rev-parse", "--verify", "--quiet", f"refs/heads/{ramo}", permitir_falha=True).returncode == 0
            # As alterações não commitadas vão junto; se conflitarem com o branch, o git recusa e nada muda
            if existe_local:
                git("checkout", ramo)
            else:
                git("checkout", "-b", ramo, "--track", f"origin/{ramo}")
            arquivo.write(f"✓ srvdev agora está no branch {ramo} (antes: {atual or 'sem branch'})\n")
        git("add", "-A")
        if git("diff", "--cached", "--quiet", permitir_falha=True).returncode == 0:
            arquivo.write("Nada novo para commitar; enviando o que já está commitado.\n")
        else:
            git("commit", "-m", mensagem)
        git("push", "origin", f"HEAD:refs/heads/{ramo}")
        arquivo.write(f"✓ Commit enviado para o branch {ramo} no GitHub\n")
        return 0
    except (RuntimeError, subprocess.TimeoutExpired) as exc:
        arquivo.write(f"[ERRO] {exc}\n")
        return 1


async def _rodar_commit(release_id: uuid.UUID, ramo: str, mensagem: str) -> None:
    """Tarefa de fundo do Commit & Push: executa localmente e grava a linha de fim."""
    codigo = 1
    with caminho_log(release_id, "commit").open("a", encoding="utf-8") as arquivo:
        try:
            codigo = await asyncio.to_thread(_commit_push_local, obter_configuracao().dev_proj, ramo, mensagem, arquivo)
        except Exception as exc:  # noqa: BLE001
            arquivo.write(f"[ERRO] {exc}\n")
        arquivo.write(f"{MARCADOR_FIM}{codigo}\n")


def iniciar_commit_push(release_id: uuid.UUID, ramo: str, mensagem: str) -> None:
    """git add + commit + push no srvdev (local: a API roda nele), em segundo plano."""
    _novo_log(release_id, "commit")
    tarefa = asyncio.create_task(_rodar_commit(release_id, ramo, mensagem))
    _tarefas.add(tarefa)
    tarefa.add_done_callback(_tarefas.discard)


def _novo_log(release_id: uuid.UUID, operacao: str) -> None:
    _garantir_dir_logs()
    caminho_log(release_id, operacao).write_text(
        f"$ {operacao} iniciado em {time.strftime('%d/%m/%Y %H:%M:%S')}\n", encoding="utf-8"
    )


# ---------------------------------------------------------------------------
# Leitura do log
# ---------------------------------------------------------------------------
async def acompanhar_log(release_id: uuid.UUID, operacao: str) -> AsyncGenerator[str, None]:
    """
    Entrega as linhas do log desde o início e segue o arquivo até a linha de fim.
    Funciona em qualquer worker (lê só o arquivo). Para se a operação não estiver
    mais rodando e o arquivo não tiver fim (API reiniciada no meio).
    """
    caminho = caminho_log(release_id, operacao)
    posicao = 0
    parado_desde = time.monotonic()
    while True:
        novas = []
        if caminho.exists():
            with caminho.open("r", encoding="utf-8", errors="replace") as f:
                f.seek(posicao)
                bloco = f.read()
                # Só entrega linhas completas
                if "\n" in bloco:
                    completo = bloco[: bloco.rfind("\n") + 1]
                    posicao += len(completo.encode("utf-8"))
                    novas = completo.splitlines()
        for linha in novas:
            if linha.startswith(MARCADOR_FIM):
                return
            yield linha
        if novas:
            parado_desde = time.monotonic()
        elif time.monotonic() - parado_desde > 10:
            andamento = operacao_em_andamento()
            rodando = andamento and andamento["release_id"] == str(release_id) and andamento["operacao"] == operacao
            if not rodando and operacao != "commit":
                return
            if operacao == "commit" and time.monotonic() - parado_desde > 300:
                return
        await asyncio.sleep(0.5)


def ler_log(release_id: uuid.UUID, operacao: str) -> dict:
    """Lê o log salvo de uma operação: linhas e código de saída (None se não terminou)."""
    caminho = caminho_log(release_id, operacao)
    if not caminho.exists():
        return {"linhas": [], "codigo_saida": None}
    linhas = caminho.read_text(encoding="utf-8", errors="replace").splitlines()
    codigo = None
    if linhas and linhas[-1].startswith(MARCADOR_FIM):
        codigo = int(linhas.pop()[len(MARCADOR_FIM):] or 1)
    return {"linhas": linhas, "codigo_saida": codigo}
