"""
===============================================================================
ARQUIVO: routes/releases.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
API REST de gerenciamento de releases e execução do pipeline CI.

RESUMO TÉCNICO:
GET    /releases                           — lista releases
POST   /releases                           — cria nova release
GET    /releases/{id}                      — detalhe com revisões e aprovadores
DELETE /releases/{id}                      — cancela release
POST   /releases/{id}/submeter             — avança para em_preparacao, cria revisão
POST   /releases/{id}/aprovadores          — define lista de aprovadores
POST   /releases/{id}/pipeline             — inicia pipeline CI em background
GET    /releases/pipeline/{pid}/log        — polling do log do pipeline
POST   /releases/revisoes/{rid}/manifestar — aprova ou reprova

CONTEXTO NO SISTEMA:
Exige autenticação. As regras de negócio (justificativa obrigatória, aprovação
unânime, hash imutável) ficam em svc_releases.py.
===============================================================================
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator

from setup_agent import autenticacao
from setup_agent.services.svc_pipeline import iniciar_pipeline, obter_pipeline
from setup_agent.services.svc_releases import (
    cancelar_release,
    criar_release,
    designar_aprovadores,
    listar_releases,
    manifestar,
    obter_release,
    submeter_para_ci,
)

roteador = APIRouter(
    prefix="/releases",
    tags=["Releases"],
    dependencies=[Depends(autenticacao.obter_admin_autenticado)],
)


# ---------------------------------------------------------------------------
# Schemas de entrada
# ---------------------------------------------------------------------------

class CriarReleaseIn(BaseModel):
    titulo: str
    descricao_objetivo: str = ""
    responsavel_id: str = "admin"

    @field_validator("titulo")
    @classmethod
    def titulo_nao_vazio(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Título não pode ser vazio")
        return v.strip()


class SubmeterIn(BaseModel):
    providencias: str = ""


class AprovadoresIn(BaseModel):
    aprovadores: list[dict]  # [{usuario_id, usuario_nome, papel}]

    @field_validator("aprovadores")
    @classmethod
    def pelo_menos_um(cls, v: list) -> list:
        if not v:
            raise ValueError("É necessário designar pelo menos um aprovador")
        for item in v:
            if "usuario_id" not in item:
                raise ValueError("Cada aprovador precisa de 'usuario_id'")
        return v


class ManifestacaoIn(BaseModel):
    usuario_id: str
    decisao: str             # "aprovado" ou "reprovado"
    justificativa: str = ""

    @field_validator("decisao")
    @classmethod
    def decisao_valida(cls, v: str) -> str:
        if v not in ("aprovado", "reprovado"):
            raise ValueError("decisao deve ser 'aprovado' ou 'reprovado'")
        return v


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@roteador.get("")
def listar():
    """Lista as releases mais recentes."""
    return {"releases": listar_releases()}


@roteador.post("", status_code=201)
def criar(dados: CriarReleaseIn):
    """Cria uma nova release em estado 'rascunho' com os commits atuais."""
    return criar_release(dados.titulo, dados.descricao_objetivo, dados.responsavel_id)


@roteador.get("/{release_id}")
def detalhe(release_id: int):
    """Retorna os detalhes de uma release com revisões, aprovadores e manifestações."""
    try:
        return obter_release(release_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@roteador.delete("/{release_id}", status_code=204)
def cancelar(release_id: int):
    """Cancela uma release (qualquer estado exceto implantada/obsoleta)."""
    try:
        cancelar_release(release_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@roteador.post("/{release_id}/submeter")
def submeter(release_id: int, dados: SubmeterIn):
    """Avança a release para 'em_preparacao' e cria uma nova RevisaoRelease.

    Captura os commits atuais como candidatos desta revisão.
    """
    try:
        return submeter_para_ci(release_id, dados.providencias)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@roteador.post("/{release_id}/aprovadores")
def definir_aprovadores(release_id: int, dados: AprovadoresIn):
    """Define a lista de aprovadores da release (substitui os anteriores)."""
    try:
        return designar_aprovadores(release_id, dados.aprovadores)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@roteador.post("/{release_id}/pipeline")
def iniciar_ci(release_id: int):
    """Inicia o pipeline CI em background. A release deve estar em 'em_preparacao'.

    Retorna o id da execução para polling em GET /releases/pipeline/{id}/log.
    """
    try:
        release = obter_release(release_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))

    if release["estado"] != "em_preparacao":
        raise HTTPException(
            status_code=400,
            detail=f"Release deve estar em 'em_preparacao' para iniciar o pipeline (atual: {release['estado']})"
        )

    if not release["revisoes"]:
        raise HTTPException(status_code=400, detail="Submeta a release antes de iniciar o pipeline")

    revisao_id = release["revisoes"][0]["id"]  # revisão mais recente (ordenada desc)

    try:
        pipeline_id = iniciar_pipeline(release_id, revisao_id)
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e))

    return {"pipeline_id": pipeline_id, "revisao_id": revisao_id}


@roteador.get("/pipeline/{pipeline_id}/log")
def log_pipeline(pipeline_id: int):
    """Retorna o estado e o log acumulado de uma execução de pipeline.

    Use polling a cada 2s enquanto estado == 'em_andamento'.
    """
    p = obter_pipeline(pipeline_id)
    if not p:
        raise HTTPException(status_code=404, detail=f"Pipeline {pipeline_id} não encontrado")
    return p


@roteador.post("/revisoes/{revisao_id}/manifestar")
def manifestar_revisao(revisao_id: int, dados: ManifestacaoIn):
    """Registra aprovação ou reprovação de um aprovador.

    Regras:
    - Reprovação sem justificativa é rejeitada (HTTP 422)
    - Apenas aprovadores designados podem manifestar-se
    - Uma manifestação por aprovador por revisão
    - Todos aprovaram → release vai para 'autorizada'
    - Qualquer reprovação → release vai para 'reprovada' imediatamente
    """
    try:
        return manifestar(revisao_id, dados.usuario_id, dados.decisao, dados.justificativa)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
