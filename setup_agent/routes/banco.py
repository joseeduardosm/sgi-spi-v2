"""
===============================================================================
ARQUIVO: routes/banco.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
API de sincronização do banco prod → homolog e consulta de backups.

RESUMO TÉCNICO:
GET  /banco/backups                  — lista backups em dados/setup/backups/
GET  /banco/sincronizacoes           — histórico de sincronizações
GET  /banco/sincronizacoes/{id}      — log completo para polling
POST /banco/sincronizar              — inicia sync (somente MODO_HOMOLOGACAO=true)
GET  /banco/ambiente                 — informa se é homologação (exibe toggle na UI)

CONTEXTO NO SISTEMA:
Exige autenticação. A rota POST /banco/sincronizar rejeita produção explicitamente.
===============================================================================
"""

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from setup_agent import autenticacao
from setup_agent.configuracao import obter_configuracao
from setup_agent.services.svc_banco import (
    ambiente_e_homologacao,
    iniciar_sincronizacao,
    listar_sincronizacoes,
    obter_sincronizacao,
)

roteador = APIRouter(
    prefix="/banco",
    tags=["Banco"],
    dependencies=[Depends(autenticacao.obter_admin_autenticado)],
)


class IniciarSyncIn(BaseModel):
    parceiro_id: int
    confirmado: bool = False  # deve ser True para executar


@roteador.get("/ambiente")
def info_ambiente():
    """Informa se esta instância está em modo homologação (habilita botão de sync na UI)."""
    return {"homologacao": ambiente_e_homologacao()}


@roteador.get("/backups")
def listar_backups():
    """Lista backups de banco disponíveis em dados/setup/backups/ (do maior ao menor)."""
    config = obter_configuracao()
    backups_dir = config.data_path / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)
    arquivos = sorted(backups_dir.glob("*.dump"), key=lambda p: p.stat().st_mtime, reverse=True)
    return {
        "backups": [
            {"nome": p.name, "tamanho_mb": round(p.stat().st_size / 1024 / 1024, 2)}
            for p in arquivos
        ]
    }


@roteador.get("/sincronizacoes")
def historico():
    """Histórico das últimas 20 sincronizações, da mais recente."""
    return {"sincronizacoes": listar_sincronizacoes()}


@roteador.get("/sincronizacoes/{sync_id}")
def detalhe(sync_id: int):
    """Log completo de uma sincronização para polling (a cada 2s enquanto em_andamento)."""
    r = obter_sincronizacao(sync_id)
    if not r:
        raise HTTPException(status_code=404, detail="Sincronização não encontrada")
    return r


@roteador.post("/sincronizar")
def sincronizar(dados: IniciarSyncIn):
    """Inicia a sincronização DB prod → homolog.

    Requer `confirmado: true` para executar — a UI deve exibir confirmação antes.
    Bloqueado em produção (PermissionError → HTTP 403).
    HTTP 409 se já houver sync em andamento.
    """
    if not dados.confirmado:
        raise HTTPException(
            status_code=400,
            detail=(
                "Envie confirmado=true para executar. "
                "Esta operação SOBRESCREVE o banco do homolog com dados de produção."
            ),
        )
    try:
        sync_id = iniciar_sincronizacao(dados.parceiro_id, "admin")
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except (ValueError, RuntimeError) as e:
        status = 409 if "andamento" in str(e) else 400
        raise HTTPException(status_code=status, detail=str(e))
    return {"sync_id": sync_id, "mensagem": "Sincronização iniciada. Faça polling em /banco/sincronizacoes/{sync_id}"}
