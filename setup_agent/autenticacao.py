"""
===============================================================================
ARQUIVO: autenticacao.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Autenticação do Setup Agent: duas modalidades independentes.

RESUMO TÉCNICO:
Modalidade 1 (local): login/senha com hash bcrypt em SETUP_ADMIN_HASH — funciona
sempre, sem depender de nada externo. Emite JWT próprio assinado com chave local.

Modalidade 2 (token SGI): Bearer token emitido pelo SGI SPI. O agente valida a
assinatura (usando CHAVE_SECRETA_JWT do backend/.env) e confirma que o usuário é
SuperRoot chamando GET /api/autenticacao/eu no SGI. Se o SGI estiver down, esta
modalidade falha graciosamente (401) sem impedir a modalidade local.

FINALIDADE DE NEGÓCIO:
Garante que apenas administradores autorizados acessem o Setup Agent, e que o
acesso continue funcionando mesmo quando o SGI principal está indisponível.

CONTEXTO NO SISTEMA:
Importado por main.py (middleware de auth) e por routes/autenticacao.py (login).
Independente do backend do SGI.
===============================================================================
"""

import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

import bcrypt
import httpx
import jwt
from fastapi import Depends, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from setup_agent.configuracao import obter_configuracao

# Chave local do Setup Agent (gerada na memória a cada inicialização do processo)
# Tokens locais expiram quando o agente reinicia — isso é intencional
_CHAVE_LOCAL = secrets.token_hex(32)
_ALGORITMO = "HS256"
_EXPIRACAO_MINUTOS = 60


esquema_bearer = HTTPBearer(auto_error=False)


# ---------------------------------------------------------------------------
# Utilitários de hash e token local
# ---------------------------------------------------------------------------

def verificar_senha_admin(senha: str) -> bool:
    """Confere a senha informada contra o hash configurado em SETUP_ADMIN_HASH."""
    config = obter_configuracao()
    try:
        hash_gravado = config.admin_hash.get_secret_value()
        return bcrypt.checkpw(senha.encode("utf-8"), hash_gravado.encode("utf-8"))
    except (ValueError, Exception):
        # Hash malformado ou bcrypt error → trata como senha inválida
        return False


def emitir_token_local(origem: str = "admin_local") -> dict[str, Any]:
    """Gera um JWT local do Setup Agent para o admin.

    Retorna o token e a data de expiração. Este JWT é assinado com a chave
    local (_CHAVE_LOCAL) — diferente da chave do SGI — e só é aceito por este agente.
    """
    agora = datetime.now(UTC)
    expira = agora + timedelta(minutes=_EXPIRACAO_MINUTOS)
    payload = {
        "sub": "admin",
        "origem": origem,  # "admin_local" ou "sgi_superroot"
        "iat": agora,
        "exp": expira,
    }
    token = jwt.encode(payload, _CHAVE_LOCAL, algorithm=_ALGORITMO)
    return {"token_acesso": token, "tipo": "bearer", "expira_em": expira.isoformat()}


def decodificar_token_local(token: str) -> dict[str, Any] | None:
    """Decodifica e valida um token local do Setup Agent. None se inválido ou expirado."""
    try:
        return jwt.decode(token, _CHAVE_LOCAL, algorithms=[_ALGORITMO])
    except jwt.PyJWTError:
        return None


# ---------------------------------------------------------------------------
# Validação de token do SGI
# ---------------------------------------------------------------------------

def _validar_assinatura_jwt_sgi(token: str) -> dict[str, Any] | None:
    """Valida a assinatura do JWT emitido pelo SGI usando a chave secreta do backend.

    Retorna o payload se válido, None se a chave não está configurada ou o token é inválido.
    Não verifica papel/permissão — só a assinatura criptográfica.
    """
    config = obter_configuracao()
    if config.chave_secreta_jwt is None:
        return None
    try:
        chave = config.chave_secreta_jwt.get_secret_value()
        # O SGI usa HS256 (mesmo algoritmo)
        return jwt.decode(token, chave, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None


async def _verificar_superroot_no_sgi(token: str) -> bool:
    """Chama GET /api/autenticacao/eu no SGI para confirmar que o usuário é SuperRoot.

    Retorna False se o SGI estiver down, se a chamada falhar ou se o usuário não
    for SuperRoot. O timeout é curto (3s) para não travar o agente.
    """
    config = obter_configuracao()
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(
                f"{config.sgi_url}/api/autenticacao/eu",
                headers={"Authorization": f"Bearer {token}"},
            )
            if resp.status_code == 200:
                dados = resp.json()
                # O SGI retorna {"papel": "SUPER_ROOT", ...}
                return dados.get("papel") == "SUPER_ROOT"
    except (httpx.RequestError, Exception):
        # SGI indisponível — falha silenciosa
        pass
    return False


async def autenticar_via_token_sgi(token: str) -> bool:
    """Valida um token do SGI e confirma papel SuperRoot.

    Dois passos:
    1. Valida assinatura JWT (sem chamar a API do SGI)
    2. Confirma SuperRoot nos claims do próprio payload (o SGI inclui `papeis` no JWT)

    Fallback: se `papeis` não estiver no payload (token antigo), confirma via API do SGI.
    """
    payload = _validar_assinatura_jwt_sgi(token)
    if payload is None:
        return False
    # Caminho rápido: o SGI inclui papeis=['SuperRoot'] no JWT — sem chamada de volta
    if "papeis" in payload:
        return "SuperRoot" in payload["papeis"]
    # Fallback para tokens que não carregam papeis no payload
    return await _verificar_superroot_no_sgi(token)


# ---------------------------------------------------------------------------
# Dependência FastAPI
# ---------------------------------------------------------------------------

class AdminNaoAutenticado(Exception):
    """Lançado quando a requisição não tem credenciais válidas."""
    pass


async def obter_admin_autenticado(
    credenciais: HTTPAuthorizationCredentials | None = Depends(esquema_bearer),
) -> dict[str, Any]:
    """Dependência FastAPI: exige token válido (local ou do SGI).

    Retorna o payload do token se autenticado; lança 401 caso contrário.
    Prioridade: token local primeiro (rápido, offline); token SGI como alternativa.
    """
    from fastapi import HTTPException

    if credenciais is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Credenciais não informadas",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = credenciais.credentials

    # Tenta token local primeiro (funciona offline)
    payload_local = decodificar_token_local(token)
    if payload_local is not None:
        return {"sub": payload_local["sub"], "origem": payload_local.get("origem", "admin_local")}

    # Tenta token do SGI (requer SGI up)
    if await autenticar_via_token_sgi(token):
        return {"sub": "sgi_superroot", "origem": "sgi_superroot"}

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Token inválido ou expirado",
        headers={"WWW-Authenticate": "Bearer"},
    )


def token_bearer_opcional(
    credenciais: HTTPAuthorizationCredentials | None = Depends(esquema_bearer),
) -> str | None:
    """Dependência FastAPI: retorna o token Bearer se presente, None caso contrário.
    Usada pelo wizard para permitir acesso anônimo enquanto o wizard não foi concluído.
    """
    return credenciais.credentials if credenciais else None
