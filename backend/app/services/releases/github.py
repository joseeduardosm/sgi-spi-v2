"""
===============================================================================
ARQUIVO: github.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Cliente assíncrono para a API do GitHub. Cria branches, lista branches e
faz merge de uma branch para a branch principal.

RESUMO TÉCNICO:
Usa httpx.AsyncClient com o token configurado em GITHUB_TOKEN. Endpoints:
- POST /repos/{repo}/git/refs → criar branch
- GET  /repos/{repo}/git/ref/heads/{ramo_base} → obter SHA do HEAD
- GET  /repos/{repo}/branches → listar branches
- POST /repos/{repo}/merges → merge de feature → principal

NEGÓCIO:
Permite que o desenvolvedor crie e mescle branches sem abrir o terminal.
O token nunca aparece em logs (SecretStr).

CONTEXTO NO SISTEMA:
Chamado por servico_releases.py nas operações de criar release e fazer deploy.
===============================================================================
"""

import httpx

from app.core.configuracao import obter_configuracao

_BASE = "https://api.github.com"


def _headers() -> dict:
    """Cabeçalhos de autenticação para a API do GitHub."""
    cfg = obter_configuracao()
    token = cfg.github_token.get_secret_value()
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


async def obter_sha_base() -> str:
    """Retorna o SHA do HEAD da branch principal (base para novas features)."""
    cfg = obter_configuracao()
    url = f"{_BASE}/repos/{cfg.github_repo}/git/ref/heads/{cfg.github_ramo_base}"
    async with httpx.AsyncClient(timeout=15) as client:
        resposta = await client.get(url, headers=_headers())
        resposta.raise_for_status()
        return resposta.json()["object"]["sha"]


async def obter_sha_ramo(ramo: str) -> str:
    """SHA do topo de `ramo` no GitHub agora (o commit que a subida direta para a produção instala)."""
    cfg = obter_configuracao()
    url = f"{_BASE}/repos/{cfg.github_repo}/git/ref/heads/{ramo}"
    async with httpx.AsyncClient(timeout=15) as client:
        resposta = await client.get(url, headers=_headers())
        resposta.raise_for_status()
        return resposta.json()["object"]["sha"]


async def avancar_ramo_base(sha: str) -> None:
    """Avança a branch base (`github_ramo_base`) até `sha`, o commit que acabou de ir para a produção.

    Assim as releases novas nascem do código que a produção roda. `force: false`: o GitHub recusa (422)
    se não for um avanço puro, então nada que esteja na base se perde.
    """
    cfg = obter_configuracao()
    url = f"{_BASE}/repos/{cfg.github_repo}/git/refs/heads/{cfg.github_ramo_base}"
    async with httpx.AsyncClient(timeout=15) as client:
        resposta = await client.patch(url, json={"sha": sha, "force": False}, headers=_headers())
        resposta.raise_for_status()


async def criar_branch(ramo: str) -> None:
    """Cria uma nova branch no GitHub a partir do HEAD da branch principal."""
    cfg = obter_configuracao()
    sha = await obter_sha_base()
    url = f"{_BASE}/repos/{cfg.github_repo}/git/refs"
    payload = {"ref": f"refs/heads/{ramo}", "sha": sha}
    async with httpx.AsyncClient(timeout=15) as client:
        resposta = await client.post(url, json=payload, headers=_headers())
        if resposta.status_code == 422:
            # Branch já existe: não é erro (idempotente)
            return
        resposta.raise_for_status()


async def listar_branches() -> list[str]:
    """Retorna a lista de nomes de todas as branches do repositório."""
    cfg = obter_configuracao()
    url = f"{_BASE}/repos/{cfg.github_repo}/branches"
    branches: list[str] = []
    pagina = 1
    async with httpx.AsyncClient(timeout=15) as client:
        while True:
            resposta = await client.get(url, headers=_headers(), params={"per_page": 100, "page": pagina})
            resposta.raise_for_status()
            dados = resposta.json()
            if not dados:
                break
            branches.extend(b["name"] for b in dados)
            pagina += 1
    return branches


async def merge_para_principal(ramo: str, mensagem: str | None = None) -> None:
    """Mescla a branch da release para a branch principal."""
    cfg = obter_configuracao()
    url = f"{_BASE}/repos/{cfg.github_repo}/merges"
    payload = {
        "base": cfg.github_ramo_base,
        "head": ramo,
        "commit_message": mensagem or f"Merge release: {ramo}",
    }
    async with httpx.AsyncClient(timeout=30) as client:
        resposta = await client.post(url, json=payload, headers=_headers())
        if resposta.status_code == 204:
            # Já estava atualizado — sem conflito
            return
        resposta.raise_for_status()
