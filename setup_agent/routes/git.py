"""
===============================================================================
ARQUIVO: routes/git.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
API REST de análise e comparação Git para o Setup Agent.

RESUMO TÉCNICO:
GET  /git/status           — status detalhado de /projeto e /vault
GET  /git/log              — commits recentes (query: repo, limite, desde)
GET  /git/arquivos         — arquivos alterados desde um commit (query: repo, desde)
GET  /git/migracoes        — migrações Alembic novas desde o último deploy
GET  /git/comparar/{id}    — compara HEAD local com HEAD do parceiro via SSH
POST /git/marcar-deploy    — registra commit atual como baseline do último deploy

CONTEXTO NO SISTEMA:
Todos os endpoints exigem autenticação de admin do Setup Agent. Nenhum aceita
comandos arbitrários — os paths dos repositórios vêm da configuração, não do
usuário.
===============================================================================
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from setup_agent import autenticacao
from setup_agent.configuracao import obter_configuracao
from setup_agent.services.svc_git import (
    arquivos_modificados_desde,
    comparar_com_parceiro,
    log_commits,
    migracoes_novas_desde,
    obter_ultimo_deploy_commit,
    registrar_commit_deploy,
    status_local,
)

roteador = APIRouter(
    prefix="/git",
    tags=["Git"],
    dependencies=[Depends(autenticacao.obter_admin_autenticado)],
)


def _path_do_repo(repo: str) -> str:
    """Retorna o path absoluto do repositório — somente 'projeto' ou 'vault'.

    Nunca usa o valor `repo` diretamente como path: busca na configuração.
    """
    config = obter_configuracao()
    mapa = {
        "projeto": str(config.projeto_path),
        "vault": str(config.vault_path),
    }
    if repo not in mapa:
        raise HTTPException(
            status_code=400,
            detail=f"Repositório inválido: '{repo}'. Use 'projeto' ou 'vault'.",
        )
    return mapa[repo]


@roteador.get("/status")
def status_git():
    """Status detalhado dos dois repositórios: branch, commit, ahead/behind, modificações."""
    config = obter_configuracao()
    s_projeto = status_local(str(config.projeto_path))
    s_vault = status_local(str(config.vault_path))

    # Inclui o commit do último deploy como referência para o diff
    deploy_projeto = obter_ultimo_deploy_commit("projeto")
    deploy_vault = obter_ultimo_deploy_commit("vault")

    # Conta migrações novas desde o último deploy (rápido)
    n_migracoes = len(migracoes_novas_desde(str(config.projeto_path), deploy_projeto))

    return {
        "projeto": {**s_projeto, "ultimo_deploy_commit": deploy_projeto},
        "vault": {**s_vault, "ultimo_deploy_commit": deploy_vault},
        "migracoes_novas": n_migracoes,
    }


@roteador.get("/log")
def log_git(
    repo: str = Query("projeto", description="'projeto' ou 'vault'"),
    limite: int = Query(15, ge=1, le=100),
    desde: str | None = Query(None, description="Hash do commit base (opcional)"),
):
    """Lista de commits recentes.

    Se `desde` for fornecido, retorna apenas os commits posteriores a esse hash
    (o que mudou desde o último deploy, por exemplo).
    """
    path = _path_do_repo(repo)
    commits = log_commits(path, limite=limite, desde=desde or None)
    return {"repo": repo, "commits": commits, "total": len(commits)}


@roteador.get("/arquivos")
def arquivos_git(
    repo: str = Query("projeto", description="'projeto' ou 'vault'"),
    desde: str = Query(..., description="Hash do commit base (obrigatório)"),
):
    """Arquivos modificados entre <desde> e HEAD."""
    path = _path_do_repo(repo)
    arquivos = arquivos_modificados_desde(path, desde)
    return {"repo": repo, "desde": desde, "arquivos": arquivos, "total": len(arquivos)}


@roteador.get("/migracoes")
def migracoes_git(
    desde: str | None = Query(None, description="Hash base. Se omitido, usa o último deploy registrado."),
):
    """Migrações Alembic adicionadas desde o commit base.

    Detecta arquivos .py ADICIONADOS em backend/migrations/versions/ — esses
    são candidatos a migrações pendentes no ambiente de destino do deploy.
    """
    config = obter_configuracao()
    repo_path = str(config.projeto_path)
    base = desde or obter_ultimo_deploy_commit("projeto")
    migracoes = migracoes_novas_desde(repo_path, base)
    return {
        "base_commit": base or "(sem referência — janela de 90 dias)",
        "migracoes": migracoes,
        "quantidade": len(migracoes),
    }


@roteador.get("/comparar/{parceiro_id}")
def comparar_git(parceiro_id: int):
    """Compara o HEAD local com o HEAD do servidor parceiro via SSH.

    Retorna:
    - commit_local, commit_parceiro
    - commits_a_frente: commits que o local tem e o parceiro não
    - arquivos_modificados: diff de arquivos entre os dois pontos
    - migracoes_novas: migrações que o parceiro ainda não tem

    Requer que a chave SSH pública esteja no authorized_keys do parceiro.
    """
    try:
        resultado = comparar_com_parceiro(parceiro_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro na comparação: {e}")

    # Enriquece com migrações, se a comparação foi bem-sucedida
    if resultado.get("ok") and resultado.get("em_comum"):
        config = obter_configuracao()
        commit_parceiro_full = None
        # Busca hash completo a partir do curto
        try:
            import subprocess
            r = subprocess.run(
                ["git", "-C", str(config.projeto_path), "rev-parse", resultado["commit_parceiro"]],
                capture_output=True, text=True, timeout=5,
            )
            if r.returncode == 0:
                commit_parceiro_full = r.stdout.strip()
        except Exception:
            pass

        migracoes = migracoes_novas_desde(
            str(config.projeto_path),
            commit_parceiro_full or resultado["commit_parceiro"],
        )
        resultado["migracoes_novas"] = migracoes
    else:
        resultado["migracoes_novas"] = []

    return resultado


class MarcacaoDeploy(BaseModel):
    repo: str              # "projeto" ou "vault"
    commit: str | None = None  # hash específico; None = HEAD atual


@roteador.post("/marcar-deploy")
def marcar_deploy(corpo: MarcacaoDeploy):
    """Registra um commit como baseline do último deploy.

    Usado pelo admin para marcar o estado atual após um deploy manual,
    ou pelo Release Engine (Fase 6) ao concluir um deploy automatizado.
    """
    path = _path_do_repo(corpo.repo)

    if corpo.commit:
        # Valida que o commit existe no repositório
        try:
            import subprocess
            r = subprocess.run(
                ["git", "-C", path, "rev-parse", "--verify", corpo.commit],
                capture_output=True, text=True, timeout=5,
            )
            if r.returncode != 0:
                raise HTTPException(status_code=400, detail=f"Commit não encontrado: {corpo.commit}")
            commit_hash = r.stdout.strip()
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))
    else:
        # Usa o HEAD atual
        from setup_agent.services.svc_git import _git
        code, commit_hash = _git(path, ["rev-parse", "HEAD"])
        if code != 0:
            raise HTTPException(status_code=500, detail="Não foi possível obter o HEAD do repositório")

    registrar_commit_deploy(corpo.repo, commit_hash)
    return {
        "mensagem": f"Commit {commit_hash[:8]} registrado como último deploy de '{corpo.repo}'",
        "repo": corpo.repo,
        "commit": commit_hash[:8],
    }
