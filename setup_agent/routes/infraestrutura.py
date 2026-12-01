"""
===============================================================================
ARQUIVO: routes/infraestrutura.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Rotas de gestão de infraestrutura do SGI: serviços, nginx e status geral.

RESUMO TÉCNICO:
GET  /infra/servicos       — estado de todos os serviços systemd do SGI
POST /infra/servicos/{nome}/reiniciar — reinicia um serviço
POST /infra/servicos/{nome}/parar     — para um serviço
POST /infra/servicos/{nome}/iniciar   — inicia um serviço
POST /infra/nginx/validar  — executa nginx -t
POST /infra/nginx/recarregar — recarrega a configuração do nginx
GET  /infra/git/status     — status git dos dois repos

FINALIDADE DE NEGÓCIO:
Permite que o admin do Setup Agent gerencie os serviços do SGI sem precisar
acessar o servidor via SSH para operações rotineiras.

CONTEXTO NO SISTEMA:
Exige autenticação. Despacha para svc_ops.py (sem shell arbitrário).
===============================================================================
"""

from fastapi import APIRouter, Depends, HTTPException, status

from setup_agent import autenticacao
from setup_agent.services.svc_ops import Operacao, executar

roteador = APIRouter(
    prefix="/infra",
    tags=["Infraestrutura"],
    dependencies=[Depends(autenticacao.obter_admin_autenticado)],
)


@roteador.get("/servicos")
def listar_servicos():
    """Estado atual de todos os serviços systemd do SGI."""
    resultado = executar(Operacao.STATUS_SERVICOS)
    return {"servicos": resultado.dados}


@roteador.post("/servicos/{nome_servico}/reiniciar")
def reiniciar_servico(nome_servico: str):
    """Reinicia o serviço informado (apenas serviços gerenciados)."""
    resultado = executar(Operacao.REINICIAR_SERVICO, {"nome_servico": nome_servico})
    if not resultado.sucesso:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=resultado.mensagem)
    return {"mensagem": resultado.mensagem}


@roteador.post("/servicos/{nome_servico}/parar")
def parar_servico(nome_servico: str):
    """Para o serviço informado (apenas sgi-spi-api e sgi-spi-atualizar)."""
    resultado = executar(Operacao.PARAR_SERVICO, {"nome_servico": nome_servico})
    if not resultado.sucesso:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=resultado.mensagem)
    return {"mensagem": resultado.mensagem}


@roteador.post("/servicos/{nome_servico}/iniciar")
def iniciar_servico(nome_servico: str):
    """Inicia o serviço informado."""
    resultado = executar(Operacao.INICIAR_SERVICO, {"nome_servico": nome_servico})
    if not resultado.sucesso:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=resultado.mensagem)
    return {"mensagem": resultado.mensagem}


@roteador.post("/nginx/validar")
def validar_nginx():
    """Executa nginx -t para verificar se a configuração atual é válida."""
    resultado = executar(Operacao.VALIDAR_CONFIG_NGINX)
    return {"valido": resultado.sucesso, "saida": resultado.dados}


@roteador.post("/nginx/recarregar")
def recarregar_nginx():
    """Recarrega a configuração do nginx (reload sem interrupção do serviço)."""
    resultado = executar(Operacao.RECARREGAR_NGINX)
    if not resultado.sucesso:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=resultado.mensagem)
    return {"mensagem": resultado.mensagem}


@roteador.get("/git/status")
def status_git():
    """Status git dos repositórios /projeto e /vault."""
    resultado = executar(Operacao.STATUS_GIT)
    return resultado.dados


@roteador.get("/backups")
def listar_backups():
    """Lista backups de banco disponíveis em dados/setup/backups/."""
    resultado = executar(Operacao.LISTAR_BACKUPS)
    return {"dados": resultado.dados or []}
