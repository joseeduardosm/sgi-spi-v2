"""
===============================================================================
ARQUIVO: services/svc_git.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Operações git para o Setup Agent: status detalhado, log, diff, comparação
entre ambientes via SSH e rastreamento do commit do último deploy.

RESUMO TÉCNICO:
Todas as operações usam `git -C <path> <args>` via subprocess — sem shell=True,
sem interpolação de entrada do usuário. Comparação com parceiro faz SSH para
obter o HEAD remoto e depois compara localmente (funciona offline, sem GitHub).

Funções exportadas:
  status_local(repo_path)              — branch, commit, ahead/behind, modificações
  log_commits(repo_path, limite, desde) — lista de commits recentes
  arquivos_modificados_desde(repo_path, desde) — arquivos alterados desde commit
  migracoes_novas_desde(repo_path, desde) — arquivos de migração Alembic adicionados
  comparar_com_parceiro(parceiro_id)   — HEAD local vs HEAD do parceiro (via SSH)
  obter_ultimo_deploy_commit(repo)     — hash do último deploy registrado em setup.db
  registrar_commit_deploy(repo, hash)  — salva hash do deploy em setup.db (ConfigAdmin)

CONTEXTO NO SISTEMA:
Importado pelas rotas /git/*. Não importa código do backend do SGI.
===============================================================================
"""

import subprocess
from pathlib import Path

from setup_agent.banco import obter_sessao_sincrona
from setup_agent.configuracao import obter_configuracao


# ---------------------------------------------------------------------------
# Helper interno
# ---------------------------------------------------------------------------

def _git(repo_path: str, args: list[str], timeout: int = 15) -> tuple[int, str]:
    """Executa `git -C <repo_path> <args>` sem shell. Retorna (código, stdout)."""
    # Nunca usa shell=True; repo_path e args são fixos ou validados pelo chamador
    try:
        r = subprocess.run(
            ["git", "-C", repo_path] + args,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return r.returncode, r.stdout.strip()
    except subprocess.TimeoutExpired:
        return 1, ""
    except FileNotFoundError:
        return 1, ""


# ---------------------------------------------------------------------------
# Funções públicas
# ---------------------------------------------------------------------------

def status_local(repo_path: str) -> dict:
    """Retorna branch, commit atual, contagem de ahead/behind e arquivos modificados."""
    if not Path(repo_path).exists():
        return {"erro": f"Diretório não encontrado: {repo_path}"}

    # Branch atual
    _, branch = _git(repo_path, ["rev-parse", "--abbrev-ref", "HEAD"])
    # Commit atual (curto e completo)
    _, commit_curto = _git(repo_path, ["rev-parse", "--short", "HEAD"])
    _, commit = _git(repo_path, ["rev-parse", "HEAD"])

    # Ahead/behind em relação ao tracking remoto (pode não existir)
    ahead, behind = 0, 0
    if branch and branch not in ("HEAD", ""):
        code_ab, ab = _git(
            repo_path,
            ["rev-list", "--left-right", "--count", f"{branch}...origin/{branch}"],
        )
        if code_ab == 0 and "\t" in ab:
            partes = ab.split("\t")
            try:
                ahead = int(partes[0])
                behind = int(partes[1])
            except ValueError:
                pass

    # Arquivos com modificação
    _, status_txt = _git(repo_path, ["status", "--short"])
    n_mod = len([l for l in status_txt.splitlines() if l.strip()])

    return {
        "branch": branch or "?",
        "commit": commit or "?",
        "commit_curto": commit_curto or "?",
        "ahead": ahead,
        "behind": behind,
        "n_modificacoes": n_mod,
        "status_texto": status_txt or "(limpo)",
    }


def log_commits(repo_path: str, limite: int = 15, desde: str | None = None) -> list[dict]:
    """Retorna lista de commits recentes.

    Se `desde` for fornecido, retorna apenas os commits posteriores a esse hash
    (commits que o local tem e o `desde` não tem). Útil para ver o que mudou
    desde o último deploy.
    """
    # Separador que dificilmente aparece em mensagens de commit
    SEP = "|||"
    fmt = f"%H{SEP}%h{SEP}%ai{SEP}%aN{SEP}%s"

    if desde:
        args = ["log", f"--pretty={fmt}", f"{desde}..HEAD"]
    else:
        args = ["log", f"--pretty={fmt}", f"-{limite}"]

    code, out = _git(repo_path, args)
    if code != 0 or not out:
        return []

    resultado = []
    for linha in out.splitlines():
        partes = linha.split(SEP, 4)
        if len(partes) == 5:
            resultado.append({
                "hash": partes[0],
                "hash_curto": partes[1],
                "data": partes[2][:19],   # "2026-12-01 10:30:00"
                "autor": partes[3],
                "mensagem": partes[4],
            })
    return resultado[:limite]


def arquivos_modificados_desde(repo_path: str, desde: str) -> list[dict]:
    """Lista arquivos com suas operações (A=adicionado, M=modificado, D=deletado) desde <desde>."""
    code, out = _git(repo_path, ["diff", "--name-status", f"{desde}..HEAD"])
    if code != 0 or not out:
        return []

    resultado = []
    for linha in out.splitlines():
        partes = linha.split("\t", 1)
        if len(partes) == 2:
            resultado.append({"operacao": partes[0], "arquivo": partes[1]})
    return resultado


def migracoes_novas_desde(repo_path: str, desde: str | None) -> list[str]:
    """Arquivos de migração Alembic adicionados desde <desde>.

    Detecta arquivos .py ADICIONADOS em backend/migrations/versions/.
    Se `desde` for None, usa os últimos 90 dias como janela de busca.
    Essas são migrações que podem não ter sido aplicadas no destino do deploy.
    """
    migrations_subpath = "backend/migrations/versions"

    if desde:
        # Verifica se <desde> existe no repositório antes de usar
        code_check, _ = _git(repo_path, ["cat-file", "-t", desde])
        if code_check != 0:
            # Commit não encontrado — janela de 90 dias como fallback
            desde = None

    if desde:
        args = [
            "diff", "--name-only", "--diff-filter=A",
            f"{desde}..HEAD", "--", f"{migrations_subpath}/",
        ]
    else:
        args = [
            "log", "--pretty=", "--name-only",
            "--diff-filter=A", "--since=90.days", "--", f"{migrations_subpath}/",
        ]

    code, out = _git(repo_path, args)
    if code != 0:
        return []

    return [f for f in out.splitlines() if f.strip() and f.endswith(".py")]


def comparar_com_parceiro(parceiro_id: int) -> dict:
    """Compara HEAD local com HEAD do servidor parceiro via SSH.

    Fluxo:
    1. SSH → `git rev-parse HEAD` no parceiro (BatchMode — sem senha)
    2. Verifica se o commit do parceiro existe localmente (cat-file)
    3. Se sim: lista commits que o local tem e o parceiro não, e arquivos alterados
    4. Se não: informa divergência sem histórico comum

    Retorna sempre um dict com `ok` (bool) e os campos relevantes.
    """
    # Carrega dados do parceiro do banco
    with obter_sessao_sincrona() as sessao:
        from setup_agent.models.ambiente import ServidorParceiro
        parceiro = sessao.get(ServidorParceiro, parceiro_id)
        if not parceiro or not parceiro.ativo:
            raise ValueError(f"Parceiro {parceiro_id} não encontrado ou inativo")
        ip = parceiro.ip
        usuario = parceiro.usuario_ssh
        path_remoto = parceiro.path_projeto

    config = obter_configuracao()
    repo_local = str(config.projeto_path)
    commit_local = status_local(repo_local).get("commit_curto", "?")

    # SSH para obter commit HEAD do parceiro — sem senha (BatchMode=yes)
    try:
        r = subprocess.run(
            [
                "ssh",
                "-o", "BatchMode=yes",
                "-o", "ConnectTimeout=5",
                "-o", "StrictHostKeyChecking=accept-new",
                f"{usuario}@{ip}",
                f"git -C {path_remoto} rev-parse HEAD 2>/dev/null",
            ],
            capture_output=True,
            text=True,
            timeout=12,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "mensagem": "Timeout na conexão SSH com o parceiro"}
    except Exception as e:
        return {"ok": False, "mensagem": f"Erro SSH: {e}"}

    if r.returncode != 0 or not r.stdout.strip():
        return {
            "ok": False,
            "mensagem": f"SSH falhou: {r.stderr.strip() or 'sem resposta do parceiro'}",
        }

    commit_parceiro = r.stdout.strip()[:40]
    commit_parceiro_curto = commit_parceiro[:8]

    # Verifica se temos o commit do parceiro no histórico local
    code_check, _ = _git(repo_local, ["cat-file", "-t", commit_parceiro])
    if code_check != 0:
        return {
            "ok": True,
            "commit_local": commit_local,
            "commit_parceiro": commit_parceiro_curto,
            "em_comum": False,
            "commits_a_frente": [],
            "arquivos_modificados": [],
            "mensagem": (
                "Histórico divergente — commit do parceiro não está localmente. "
                "Pode ser necessário fazer fetch do remoto."
            ),
        }

    # Commits que o local tem a mais que o parceiro
    commits_a_frente = log_commits(repo_local, limite=50, desde=commit_parceiro)
    arquivos = arquivos_modificados_desde(repo_local, commit_parceiro)

    return {
        "ok": True,
        "commit_local": commit_local,
        "commit_parceiro": commit_parceiro_curto,
        "em_comum": True,
        "commits_a_frente": commits_a_frente,
        "arquivos_modificados": arquivos,
        "mensagem": f"{len(commits_a_frente)} commit(s) a frente do parceiro",
    }


# ---------------------------------------------------------------------------
# Rastreamento do último deploy
# ---------------------------------------------------------------------------

def obter_ultimo_deploy_commit(repo: str) -> str | None:
    """Retorna o hash do último deploy registrado para 'projeto' ou 'vault'."""
    chave = f"ultimo_deploy_commit_{repo}"
    with obter_sessao_sincrona() as sessao:
        from setup_agent.models.admin import ConfigAdmin
        cfg = sessao.get(ConfigAdmin, chave)
        return cfg.valor if cfg else None


def registrar_commit_deploy(repo: str, commit_hash: str) -> None:
    """Salva o hash do deploy em ConfigAdmin para uso como baseline de diff.

    Chamado pelo Release Engine (Fase 6) ao concluir um deploy com sucesso.
    Pode também ser chamado manualmente pelo admin para marcar o estado atual.
    """
    chave = f"ultimo_deploy_commit_{repo}"
    with obter_sessao_sincrona() as sessao:
        from setup_agent.models.admin import ConfigAdmin
        cfg = sessao.get(ConfigAdmin, chave)
        if cfg:
            cfg.valor = commit_hash
        else:
            cfg = ConfigAdmin(chave=chave, valor=commit_hash)
            sessao.add(cfg)
        sessao.commit()
