"""
===============================================================================
ARQUIVO: routes/setup/proxy.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Proxy transparente para o SGI Setup Agent a partir do backend do SGI.

RESUMO TÉCNICO:
Todas as requisições para /api/setup/** são:
1. Validadas: o usuário deve ser SuperRoot (papel Papel.SUPER_ROOT)
2. Encaminhadas para o Setup Agent (http://127.0.0.1:SETUP_PORTA)
3. A resposta é devolvida ao cliente intacta (status, corpo, headers)

O proxy usa o token original do SGI no cabeçalho Authorization — o Setup Agent
valida esse token novamente de forma independente. Isso cria dupla verificação:
o backend do SGI valida que é SuperRoot (via banco), e o Setup Agent valida a
assinatura JWT e confirma o papel via /api/autenticacao/eu.

FINALIDADE DE NEGÓCIO:
Permite que o Angular do SGI acesse o Setup Agent pela URL /api/setup/** quando
o SGI está operacional, sem expor a porta 8080 diretamente para o usuário.
Quando o SGI está down, o acesso direto via :8080 ainda funciona.

CONTEXTO NO SISTEMA:
Registrado em main.py do backend do SGI. Exige SuperRoot.
O Setup Agent é o único que implementa a lógica — este proxy não tem lógica.
===============================================================================
"""

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api.dependencias import exigir_papeis
from app.core.configuracao import obter_configuracao
from app.models.usuario import Papel, Usuario

roteador = APIRouter(
    prefix="/setup",
    tags=["Setup Agent (proxy)"],
)

# Exige SuperRoot para qualquer rota deste proxy
_exigir_super_root = exigir_papeis(Papel.SUPER_ROOT)

# Esquema para extrair o token original da requisição
_bearer = HTTPBearer(auto_error=False)

# URL base do Setup Agent (mesma máquina, porta 8080)
_PORTA_AGENTE = 8080


def _url_agente(caminho: str) -> str:
    """Monta a URL completa do Setup Agent para o caminho informado."""
    return f"http://127.0.0.1:{_PORTA_AGENTE}/{caminho.lstrip('/')}"


@roteador.api_route("/{caminho:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
async def proxy_setup(
    caminho: str,
    request: Request,
    _usuario: Usuario = Depends(_exigir_super_root),
    credenciais: HTTPAuthorizationCredentials | None = Depends(_bearer),
):
    """Encaminha qualquer requisição /api/setup/** para o Setup Agent.

    O token original do SGI é repassado no cabeçalho Authorization para que
    o Setup Agent possa verificar o papel SuperRoot de forma independente.
    """
    # Lê o corpo da requisição (pode ser vazio em GET)
    corpo = await request.body()

    # Headers encaminhados: Content-Type e Authorization (token do SGI)
    headers = {"Content-Type": request.headers.get("Content-Type", "application/json")}
    if credenciais:
        headers["Authorization"] = f"Bearer {credenciais.credentials}"

    # Monta a URL no Setup Agent
    url_destino = _url_agente(caminho)
    if request.query_params:
        url_destino += "?" + str(request.query_params)

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resposta = await client.request(
                method=request.method,
                url=url_destino,
                content=corpo if corpo else None,
                headers=headers,
            )
    except httpx.ConnectError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Setup Agent indisponível. Acesse diretamente em :8080.",
        )
    except httpx.TimeoutException:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Setup Agent não respondeu a tempo.",
        )

    # Repassa a resposta do Setup Agent intacta
    return Response(
        content=resposta.content,
        status_code=resposta.status_code,
        media_type=resposta.headers.get("content-type", "application/json"),
    )
