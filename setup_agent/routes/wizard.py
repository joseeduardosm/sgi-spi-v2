"""
===============================================================================
ARQUIVO: routes/wizard.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
API REST do wizard de instalação. Acessível sem autenticação enquanto o wizard
não estiver concluído (evita travar o instalador antes de qualquer senha existir).
Após conclusão, exige autenticação de admin.

RESUMO TÉCNICO:
GET  /wizard/estado            — estado de todos os passos
POST /wizard/passo/{n}/configurar — salva config (sem executar)
POST /wizard/passo/{n}/executar   — dispara execução em background
GET  /wizard/passo/{n}/log        — log atual do passo

CONTEXTO NO SISTEMA:
Registrado em main.py sem prefixo de autenticação obrigatório.
O próprio endpoint verifica se o wizard está concluído para exigir auth.
===============================================================================
"""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from setup_agent import autenticacao
from setup_agent.services.svc_wizard import (
    executar_passo_em_background,
    garantir_passos_no_banco,
    obter_estado_wizard,
    obter_log_passo,
    salvar_configuracao_passo,
)

roteador = APIRouter(prefix="/wizard", tags=["Wizard"])


def _exigir_auth_se_concluido(token_local: str | None = Depends(autenticacao.token_bearer_opcional)):
    """Exige autenticação apenas se o wizard já foi concluído."""
    estado = obter_estado_wizard()
    if not estado["wizard_concluido"]:
        return None  # Wizard em andamento: acesso livre
    # Wizard concluído: exige admin
    if not token_local:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Wizard concluído. Autenticação obrigatória.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return autenticacao.decodificar_token_local(token_local)


class ConfiguracaoPasso(BaseModel):
    configuracao: dict = {}


@roteador.get("/estado")
def estado_wizard(_=Depends(_exigir_auth_se_concluido)):
    """Estado completo do wizard (todos os passos)."""
    garantir_passos_no_banco()
    return obter_estado_wizard()


@roteador.post("/passo/{numero}/configurar")
def configurar_passo(
    numero: int,
    corpo: ConfiguracaoPasso,
    _=Depends(_exigir_auth_se_concluido),
):
    """Salva a configuração de um passo sem executá-lo."""
    if numero < 1 or numero > 9:
        raise HTTPException(status_code=400, detail="Passo inválido (1–9)")
    salvar_configuracao_passo(numero, corpo.configuracao)
    return {"mensagem": f"Configuração do passo {numero} salva."}


@roteador.post("/passo/{numero}/executar")
def executar_passo(
    numero: int,
    _=Depends(_exigir_auth_se_concluido),
):
    """Dispara a execução do passo em background. Consulte /wizard/passo/{n}/log para acompanhar."""
    if numero < 1 or numero > 9:
        raise HTTPException(status_code=400, detail="Passo inválido (1–9)")
    try:
        executar_passo_em_background(numero)
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e))
    return {"mensagem": f"Passo {numero} iniciado em background."}


@roteador.get("/passo/{numero}/log")
def log_passo(
    numero: int,
    _=Depends(_exigir_auth_se_concluido),
):
    """Retorna o log atual do passo (para polling do frontend)."""
    if numero < 1 or numero > 9:
        raise HTTPException(status_code=400, detail="Passo inválido (1–9)")
    return {"log": obter_log_passo(numero)}
