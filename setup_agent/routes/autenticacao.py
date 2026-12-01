"""
===============================================================================
ARQUIVO: routes/autenticacao.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Rotas de login/logout do Setup Agent.

RESUMO TÉCNICO:
POST /auth/login — recebe usuário ("admin") e senha, verifica o hash bcrypt
configurado em SETUP_ADMIN_HASH, devolve JWT local.
POST /auth/sgi — recebe um Bearer token do SGI, valida e emite JWT local.
GET /auth/eu — retorna informações do usuário autenticado.

FINALIDADE DE NEGÓCIO:
Ponto de entrada para o admin local e para usuários SuperRoot do SGI.
Depois do login, o cliente usa o JWT local em todas as requisições.

CONTEXTO NO SISTEMA:
Registrado em main.py sem autenticação obrigatória (login é rota pública).
Importa autenticacao.py para verificar credenciais e emitir tokens.
===============================================================================
"""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from setup_agent import autenticacao

roteador = APIRouter(prefix="/auth", tags=["Autenticação"])


class EntradaLogin(BaseModel):
    """Dados do formulário de login local."""
    usuario: str    # deve ser "admin"
    senha: str


class EntradaTokenSgi(BaseModel):
    """Token Bearer do SGI para autenticar como SuperRoot."""
    token: str


@roteador.post("/login")
def login_local(entrada: EntradaLogin):
    """Login com senha do admin local.

    Verifica o hash bcrypt em SETUP_ADMIN_HASH. Único usuário local é "admin".
    Devolve JWT local válido por 60 minutos.
    """
    # O único usuário local é "admin"
    if entrada.usuario != "admin":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Usuário inválido")

    if not autenticacao.verificar_senha_admin(entrada.senha):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Senha incorreta")

    return autenticacao.emitir_token_local("admin_local")


@roteador.post("/sgi")
async def login_via_sgi(entrada: EntradaTokenSgi):
    """Login com token do SGI SPI (SuperRoot).

    Valida assinatura do JWT do SGI e confirma papel SuperRoot chamando /api/autenticacao/eu.
    Se o SGI estiver indisponível, retorna 503.
    """
    autenticado = await autenticacao.autenticar_via_token_sgi(entrada.token)
    if not autenticado:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token do SGI inválido, expirado ou usuário não é SuperRoot",
        )
    return autenticacao.emitir_token_local("sgi_superroot")


@roteador.get("/eu")
def usuario_atual(admin: dict = Depends(autenticacao.obter_admin_autenticado)):
    """Retorna informações do usuário autenticado no Setup Agent."""
    return {"usuario": admin["sub"], "origem": admin.get("origem", "desconhecida")}
