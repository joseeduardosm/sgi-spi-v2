"""
===============================================================================
ARQUIVO: routes/deploy.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
API REST para acionar e monitorar deployments e controlar o modo de manutenção.

RESUMO TÉCNICO:
POST /deploy/{release_id}            — inicia deploy (somente release 'autorizada')
GET  /deploy/implantacoes/{id}       — estado + log completo de uma implantação
POST /deploy/implantacoes/{id}/rollback — rollback manual de implantação com falha
GET  /deploy/manutencao              — estado atual do modo de manutenção
POST /deploy/manutencao/ativar       — ativa manutenção manualmente
POST /deploy/manutencao/desativar    — desativa manutenção manualmente
GET  /deploy/release/{release_id}/implantacoes — histórico de implantações

CONTEXTO NO SISTEMA:
Exige autenticação. A lógica fica em svc_deploy.py.
===============================================================================
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from setup_agent import autenticacao
from setup_agent.services.svc_deploy import (
    ativar_manutencao,
    desativar_manutencao,
    estado_manutencao,
    iniciar_deploy,
    listar_implantacoes_da_release,
    obter_implantacao,
)

roteador = APIRouter(
    prefix="/deploy",
    tags=["Deploy"],
    dependencies=[Depends(autenticacao.obter_admin_autenticado)],
)


class IniciarDeployIn(BaseModel):
    modalidade: str = "local"  # local | push_ssh | pull_github
    acionado_por: str = "admin"


class AtivarManutencaoIn(BaseModel):
    mensagem: str = "Sistema em manutenção para atualização"
    progresso: int = 0


class RollbackIn(BaseModel):
    motivo: str = "Rollback manual solicitado"


@roteador.post("/{release_id}")
def iniciar(release_id: int, dados: IniciarDeployIn):
    """Inicia o Release Engine para uma release 'autorizada'.

    Bloqueia se já houver um deploy em andamento (HTTP 409).
    Retorna o `implantacao_id` para polling.
    """
    try:
        implantacao_id = iniciar_deploy(release_id, dados.modalidade, dados.acionado_por)
    except (ValueError, RuntimeError) as e:
        status = 409 if "andamento" in str(e) else 400
        raise HTTPException(status_code=status, detail=str(e))
    return {"implantacao_id": implantacao_id, "release_id": release_id, "modalidade": dados.modalidade}


@roteador.get("/implantacoes/{implantacao_id}")
def detalhe_implantacao(implantacao_id: int):
    """Estado atual + log completo de uma implantação.

    Faça polling a cada 2s enquanto `estado == 'em_andamento'`.
    """
    impl = obter_implantacao(implantacao_id)
    if not impl:
        raise HTTPException(status_code=404, detail=f"Implantação {implantacao_id} não encontrada")
    return impl


@roteador.get("/release/{release_id}/implantacoes")
def historico_implantacoes(release_id: int):
    """Lista o histórico de implantações de uma release (da mais recente)."""
    return {"implantacoes": listar_implantacoes_da_release(release_id)}


@roteador.post("/implantacoes/{implantacao_id}/rollback")
def rollback_manual(implantacao_id: int, dados: RollbackIn):
    """Aciona rollback manual para uma implantação com falha.

    Usar quando o rollback automático não foi suficiente ou
    quando a implantação está em estado 'falhou' sem rollback.
    """
    impl = obter_implantacao(implantacao_id)
    if not impl:
        raise HTTPException(status_code=404, detail="Implantação não encontrada")
    if impl["estado"] not in ("falhou", "revertida"):
        raise HTTPException(
            status_code=400,
            detail=f"Rollback manual só disponível para estado 'falhou' (atual: {impl['estado']})"
        )
    # Para rollback manual, apenas retorna instruções (a engine já fez o que pode)
    # Um rollback completo requer nova tentativa de deploy com a versão anterior
    return {
        "mensagem": (
            "Rollback automático já foi tentado durante o deploy. "
            "Para um rollback completo manual: restaure o banco a partir do backup "
            f"'pre-deploy-{implantacao_id}.dump' em dados/setup/backups/ "
            "e reverter o código a partir do git."
        ),
        "implantacao_id": implantacao_id,
    }


@roteador.get("/manutencao")
def status_manutencao():
    """Estado atual do modo de manutenção (ativo/inativo e motivo)."""
    return estado_manutencao()


@roteador.post("/manutencao/ativar")
def ativar(dados: AtivarManutencaoIn):
    """Ativa o modo de manutenção manualmente (sem iniciar deploy)."""
    ativar_manutencao(dados.mensagem, dados.progresso)
    return {"mensagem": "Modo de manutenção ativado"}


@roteador.post("/manutencao/desativar")
def desativar():
    """Desativa o modo de manutenção manualmente."""
    desativar_manutencao()
    return {"mensagem": "Modo de manutenção desativado"}
