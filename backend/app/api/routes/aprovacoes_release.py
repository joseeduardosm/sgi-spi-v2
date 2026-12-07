"""
===============================================================================
ARQUIVO: aprovacoes_release.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Rotas da tela dedicada dos aprovadores de release (no dev, 0.252).

RESUMO TÉCNICO:
Lista e detalhe das releases em que o usuário logado é aprovador na rodada
atual, e as respostas "Aprovado" e "Reprovar" (com justificativa). Usam
`obter_usuario_autenticado` (sem a revisão de perfil): no dev o aprovador só
tem esta tela. Os demais detalhes ficam em app/services/releases/aprovacao.py.

NEGÓCIO:
Decisão de 2026-12-07: quem valida a release são os aprovadores escolhidos no
envio para a homologação; todos precisam aprovar, e uma reprovação volta a
release ao dev com a justificativa.

CONTEXTO NO SISTEMA:
Registrado em app/api/rotas.py. No dev, quem não é root só alcança estas rotas
e as de sessão (`restringir_ao_aprovador` em app/api/dependencias.py).
===============================================================================
"""

import uuid

from fastapi import APIRouter, Depends

from app.api.dependencias import obter_sessao, obter_usuario_autenticado
from app.api.respostas import RESPOSTAS_AUTENTICADAS, resposta_nao_encontrado
from app.core.erros import ErroApi
from app.models.usuario import Usuario
from app.schemas.releases import EntradaJustificativa, SaidaAprovacao
from app.services.releases import aprovacao, executor
from app.services.releases.servico_releases import ErroRelease

roteador = APIRouter(prefix="/aprovacoes/releases", tags=["Aprovação de releases"], responses=RESPOSTAS_AUTENTICADAS)


def _responder(sessao, release_id: uuid.UUID, usuario: Usuario, acao) -> SaidaAprovacao:
    """Executa a resposta (sem atualização da holog em andamento) e devolve a visão atualizada."""
    try:
        andamento = executor.operacao_em_andamento()
        if andamento and andamento["release_id"] == str(release_id):
            raise ErroRelease("A homologação desta release está sendo atualizada. Aguarde e tente de novo.", "operacao_em_andamento", 409)
        acao()
        sessao.commit()
        return SaidaAprovacao(**aprovacao.aprovacao_do_usuario(sessao, release_id, usuario))
    except ErroRelease as erro:
        raise ErroApi(erro.status_http, str(erro), erro.codigo) from erro


@roteador.get("", response_model=list[SaidaAprovacao], summary="Minhas aprovações",
              description="Releases em que o usuário logado é aprovador na rodada atual (as que aguardam resposta primeiro).")
def listar(sessao=Depends(obter_sessao), usuario: Usuario = Depends(obter_usuario_autenticado)) -> list[SaidaAprovacao]:
    return [SaidaAprovacao(**v) for v in aprovacao.minhas_aprovacoes(sessao, usuario)]


@roteador.get("/{release_id}", response_model=SaidaAprovacao, summary="Uma aprovação", responses=resposta_nao_encontrado("aprovação"))
def obter(release_id: uuid.UUID, sessao=Depends(obter_sessao), usuario: Usuario = Depends(obter_usuario_autenticado)) -> SaidaAprovacao:
    try:
        return SaidaAprovacao(**aprovacao.aprovacao_do_usuario(sessao, release_id, usuario))
    except ErroRelease as erro:
        raise ErroApi(erro.status_http, str(erro), erro.codigo) from erro


@roteador.post("/{release_id}/aprovar", response_model=SaidaAprovacao, summary="Aprovado",
               description="Registra a aprovação do usuário logado. Com todos aprovados, a release fica `aprovada`. "
                           "`403` se não é aprovador; `409` se já respondeu ou se a rodada não está aguardando resposta.")
def aprovar(release_id: uuid.UUID, sessao=Depends(obter_sessao), usuario: Usuario = Depends(obter_usuario_autenticado)) -> SaidaAprovacao:
    return _responder(sessao, release_id, usuario, lambda: aprovacao.aprovar(sessao, release_id, usuario))


@roteador.post("/{release_id}/reprovar", response_model=SaidaAprovacao, summary="Reprovar",
               description="Reprova com justificativa (obrigatória): a rodada termina na hora, as respostas pendentes são encerradas "
                           "e a release volta ao dev (`reprovada`) até um novo envio para a homologação.")
def reprovar(release_id: uuid.UUID, entrada: EntradaJustificativa, sessao=Depends(obter_sessao),
             usuario: Usuario = Depends(obter_usuario_autenticado)) -> SaidaAprovacao:
    return _responder(sessao, release_id, usuario, lambda: aprovacao.reprovar(sessao, release_id, usuario, entrada.justificativa))
