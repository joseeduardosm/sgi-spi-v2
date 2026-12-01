"""
===============================================================================
ARQUIVO: routes/ambiente.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
API REST de gestão de ambientes: configuração do backend/.env (campos seguros),
servidores parceiros e teste de conectividade SSH.

RESUMO TÉCNICO:
GET  /ambiente/configuracao            — lê campos seguros do .env
PATCH /ambiente/configuracao           — altera um campo e reinicia o SGI
GET  /ambiente/servidores              — lista servidores parceiros
POST /ambiente/servidores              — registra novo servidor
DELETE /ambiente/servidores/{id}       — desativa servidor
POST /ambiente/servidores/{id}/verificar-ssh — testa conectividade SSH

CONTEXTO NO SISTEMA:
Exige autenticação de admin do Setup Agent. Nunca expõe senhas ou chaves criptográficas.
===============================================================================
"""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from setup_agent import autenticacao
from setup_agent.services.svc_ambiente import (
    ler_configuracao_sgi,
    listar_servidores,
    registrar_servidor,
    remover_servidor,
    salvar_campo_env,
    verificar_ssh,
)

roteador = APIRouter(
    prefix="/ambiente",
    tags=["Ambiente"],
    dependencies=[Depends(autenticacao.obter_admin_autenticado)],
)


class AlteracaoEnv(BaseModel):
    chave: str
    valor: str


class DadosServidor(BaseModel):
    nome: str
    ip: str
    usuario_ssh: str
    path_projeto: str = "/home/administrador/projeto"
    path_vault: str = "/home/administrador/vault"
    modo: str = "homologacao"


@roteador.get("/configuracao")
def ler_configuracao():
    """Lê os campos seguros do backend/.env (sem senhas ou chaves)."""
    return {"campos": ler_configuracao_sgi()}


@roteador.patch("/configuracao")
def alterar_configuracao(corpo: AlteracaoEnv):
    """Altera um campo no backend/.env e reinicia o SGI automaticamente.

    Campos permitidos: MODO_HOMOLOGACAO, ATUALIZACAO_RAMO, URL_PUBLICA, AMBIENTE.
    """
    try:
        salvar_campo_env(corpo.chave, corpo.valor)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {"mensagem": f"{corpo.chave} atualizado. SGI reiniciado."}


@roteador.get("/servidores")
def listar():
    """Lista os servidores parceiros registrados."""
    return {"servidores": listar_servidores()}


@roteador.post("/servidores", status_code=status.HTTP_201_CREATED)
def criar_servidor(dados: DadosServidor):
    """Registra um novo servidor parceiro em setup.db."""
    return registrar_servidor(dados.model_dump())


@roteador.delete("/servidores/{id}", status_code=status.HTTP_204_NO_CONTENT)
def deletar_servidor(id: int):
    """Desativa um servidor parceiro (não exclui do banco)."""
    try:
        remover_servidor(id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@roteador.post("/servidores/{id}/verificar-ssh")
def checar_ssh(id: int):
    """Testa a conectividade SSH com o servidor parceiro.

    Requer que a chave SSH pública do usuário do Setup Agent já esteja
    no authorized_keys do parceiro. Nunca envia senha.
    """
    try:
        return verificar_ssh(id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro SSH: {e}")
