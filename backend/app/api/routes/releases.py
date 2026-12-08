"""
===============================================================================
ARQUIVO: releases.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Rotas do módulo Releases: esteira de CI/CD (dev → holog → produção) operada
pelo frontend do SGI.

RESUMO TÉCNICO:
CRUD de releases + endpoints SSE para transmitir o log dos provisionamentos
em tempo real. Cada operação longa (provisionar, deploy) retorna um
StreamingResponse com text/event-stream.

NEGÓCIO:
Permite criar branches, provisionar ambientes e fazer deploy em produção sem
usar o terminal. Acesso restrito a SuperRoot.

CONTEXTO NO SISTEMA:
Registrado em app/api/rotas.py. Usa servico_releases, github e executor.
===============================================================================
"""

import re
import uuid
from contextlib import contextmanager

from fastapi import APIRouter, Depends, status
from fastapi.responses import StreamingResponse

from app.api.dependencias import exigir_conta_root, obter_sessao
from app.api.respostas import INVALIDO, RESPOSTAS_AUTENTICADAS, resposta_nao_encontrado
from app.core.erros import ErroApi
from app.models.usuario import Usuario
from app.schemas.releases import (
    EntradaCommitPush,
    EntradaCriarRelease,
    EntradaEnvioHolog,
    EntradaJustificativa,
    EntradaProducaoDireta,
    EntradaTrocarAprovador,
    SaidaEventoHistorico,
    SaidaRelease,
)
from app.services.releases import aprovacao, executor, github, servico_releases
from app.services.releases.servico_releases import ErroRelease

roteador = APIRouter(prefix="/releases", tags=["Releases"], responses=RESPOSTAS_AUTENTICADAS)

# Todas as rotas exigem SuperRoot
_root = exigir_conta_root


@contextmanager
def _traduzir():
    """Converte ErroRelease em ErroApi (HTTP 400/404/409)."""
    try:
        yield
    except ErroRelease as erro:
        raise ErroApi(erro.status_http, str(erro), erro.codigo) from erro


# ---------------------------------------------------------------------------
# CRUD
def _exigir_sem_operacao(release_id: uuid.UUID) -> None:
    """Não aprova/reprova enquanto a homologação desta release ainda está sendo atualizada."""
    andamento = executor.operacao_em_andamento()
    if andamento and andamento["release_id"] == str(release_id):
        raise ErroRelease("Aguarde o provisionamento terminar.", "operacao_em_andamento", 409)


# ---------------------------------------------------------------------------

@roteador.get(
    "",
    response_model=list[SaidaRelease],
    summary="Lista todas as releases",
)
def listar(
    sessao=Depends(obter_sessao),
    _: Usuario = Depends(_root),
) -> list[SaidaRelease]:
    """Retorna todas as releases ordenadas pela mais recente."""
    return servico_releases.listar(sessao)  # type: ignore[return-value]


@roteador.post(
    "",
    response_model=SaidaRelease,
    status_code=status.HTTP_201_CREATED,
    summary="Cria uma nova release",
    responses={409: {"description": "Ramo duplicado"}},
)
async def criar(
    entrada: EntradaCriarRelease,
    sessao=Depends(obter_sessao),
    usuario: Usuario = Depends(_root),
) -> SaidaRelease:
    """Cria a release no banco e cria o branch correspondente no GitHub."""
    with _traduzir():
        # Cria o branch no GitHub primeiro (falha rápida se token inválido)
        await github.criar_branch(entrada.ramo)
        release = servico_releases.criar(
            sessao=sessao,
            nome=entrada.nome,
            ramo=entrada.ramo,
            descricao=entrada.descricao,
            usuario=usuario,
        )
        sessao.commit()
        return servico_releases.obter(sessao, release.id)  # type: ignore[return-value]


@roteador.get(
    "/operacao-em-andamento",
    summary="Provisionamento ou deploy rodando agora",
    description="Devolve {release_id, operacao, inicio} ou null. Só uma operação de holog/prod roda por vez.",
)
def operacao_em_andamento(_: Usuario = Depends(_root)) -> dict | None:
    return executor.operacao_em_andamento()


@roteador.get(
    "/{release_id}",
    response_model=SaidaRelease,
    summary="Detalhe de uma release",
    responses=resposta_nao_encontrado("release"),
)
def obter(
    release_id: uuid.UUID,
    sessao=Depends(obter_sessao),
    _: Usuario = Depends(_root),
) -> SaidaRelease:
    with _traduzir():
        return servico_releases.obter(sessao, release_id)  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Aprovação (os aprovadores respondem em app/api/routes/aprovacoes_release.py)
# ---------------------------------------------------------------------------
@roteador.get(
    "/{release_id}/historico",
    response_model=list[SaidaEventoHistorico],
    summary="Histórico da aprovação",
    description="Todas as rodadas: envio (aprovadores, o que testar, prazo), convites, respostas, lembretes e ações do root.",
)
def historico(release_id: uuid.UUID, sessao=Depends(obter_sessao), _: Usuario = Depends(_root)) -> list[SaidaEventoHistorico]:
    with _traduzir():
        return servico_releases.obter(sessao, release_id).historico  # type: ignore[return-value]


@roteador.post(
    "/{release_id}/aprovadores/{aprovador_id}/cobrar",
    response_model=SaidaRelease,
    summary="Cobra o aprovador pendente",
    description="Reenvia o convite por e-mail (fica no histórico, com o resultado do envio).",
)
def cobrar(release_id: uuid.UUID, aprovador_id: uuid.UUID, sessao=Depends(obter_sessao), usuario: Usuario = Depends(_root)) -> SaidaRelease:
    with _traduzir():
        aprovacao.cobrar(sessao, release_id, aprovador_id, usuario)
        sessao.commit()
        return servico_releases.obter(sessao, release_id)  # type: ignore[return-value]


@roteador.post(
    "/{release_id}/aprovadores/{aprovador_id}/trocar",
    response_model=SaidaRelease,
    summary="Troca o aprovador pendente",
    description="O novo aprovador entra na rodada atual e recebe o convite na hora, se a homologação já está no ar.",
)
def trocar_aprovador(release_id: uuid.UUID, aprovador_id: uuid.UUID, entrada: EntradaTrocarAprovador, sessao=Depends(obter_sessao),
                     usuario: Usuario = Depends(_root)) -> SaidaRelease:
    with _traduzir():
        aprovacao.trocar_aprovador(sessao, release_id, aprovador_id, entrada.usuario_id, usuario)
        sessao.commit()
        return servico_releases.obter(sessao, release_id)  # type: ignore[return-value]


@roteador.post(
    "/{release_id}/aprovadores/{aprovador_id}/aprovar-em-nome",
    response_model=SaidaRelease,
    summary="Aprova no lugar do aprovador (prazo vencido)",
    description="Só depois do prazo para testar e com justificativa (`409 prazo_em_curso` antes do prazo).",
)
def aprovar_em_nome(release_id: uuid.UUID, aprovador_id: uuid.UUID, entrada: EntradaJustificativa, sessao=Depends(obter_sessao),
                    usuario: Usuario = Depends(_root)) -> SaidaRelease:
    with _traduzir():
        _exigir_sem_operacao(release_id)
        aprovacao.aprovar_em_nome(sessao, release_id, aprovador_id, usuario, entrada.justificativa)
        sessao.commit()
        return servico_releases.obter(sessao, release_id)  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Operações de provisionamento e deploy (rodam em segundo plano; SSE acompanha o log)
# ---------------------------------------------------------------------------

def _sse_response(generator) -> StreamingResponse:
    """Envolve um AsyncGenerator em StreamingResponse text/event-stream."""
    async def _stream():
        async for linha in generator:
            # Remove sequências ANSI de cor (vêm do provisionador)
            limpa = re.sub(r'\x1b\[[0-9;]*[A-Za-z]', '', linha)
            yield f"data: {limpa}\n\n"
        yield "data: __fim__\n\n"

    return StreamingResponse(_stream(), media_type="text/event-stream")


def _iniciar(sessao, release_id: uuid.UUID, operacao: str, marcar) -> StreamingResponse:
    """Grava o estado inicial, dispara a operação em segundo plano e devolve o acompanhamento."""
    with _traduzir():
        release = marcar(sessao, release_id)
        ramo = release.ramo
        # Produção instala exatamente o commit aprovado nos testes da homologação (na subida direta, o topo do branch,
        # gravado no mesmo campo por marcar_producao_direta)
        commit = release.testes_commit if operacao in ("prod", "prod_direta") else None
        try:
            executor.iniciar_operacao(release_id, operacao, ramo, commit)
        except executor.OperacaoEmAndamento as erro:
            sessao.rollback()
            raise ErroRelease(str(erro), "operacao_em_andamento", 409) from erro
        sessao.commit()
    return _sse_response(executor.acompanhar_log(release_id, operacao))


@roteador.post(
    "/{release_id}/provisionar-holog",
    summary="Envia para a homologação, com os aprovadores",
    description="Abre uma rodada de aprovação (`aprovadores_ids`, `instrucoes` em HTML, `prazo` em data e hora) e atualiza o "
                "servidor 10.23.0.253: manutenção, código do branch, cópia do banco de produção, build e restart; depois, com o "
                "sistema no ar, os testes automáticos. Se a atualização der certo, cada aprovador recebe o e-mail com o link da "
                "homologação, o que validar e o link da tela de aprovação; se falhar, ninguém é avisado. "
                "Roda em segundo plano; a resposta é SSE com o log em tempo real.",
)
async def provisionar_holog(
    release_id: uuid.UUID,
    entrada: EntradaEnvioHolog,
    sessao=Depends(obter_sessao),
    usuario: Usuario = Depends(_root),
) -> StreamingResponse:
    def marcar(sessao, rid):
        return aprovacao.enviar_para_homologacao(sessao, rid, usuario, entrada.aprovadores_ids, entrada.instrucoes, entrada.prazo)
    return _iniciar(sessao, release_id, "holog", marcar)


@roteador.post(
    "/{release_id}/deploy-prod",
    summary="Faz deploy em produção",
    description="No servidor 10.23.0.254: manutenção, backup, o commit aprovado nos testes da homologação, "
                "build e restart, com rollback automático se a API não subir. Só para releases aprovadas e com os "
                "testes aprovados (`409 testes_pendentes` caso contrário). "
                "Roda em segundo plano; a resposta é SSE com o log em tempo real.",
)
async def deploy_producao(
    release_id: uuid.UUID,
    sessao=Depends(obter_sessao),
    _: Usuario = Depends(_root),
) -> StreamingResponse:
    return _iniciar(sessao, release_id, "prod", servico_releases.marcar_em_producao)


@roteador.post(
    "/{release_id}/producao-direta",
    summary="Sobe direto para a produção (exceção)",
    description="Exceção do root (decisão de 2026-12-08): instala na produção o **topo do branch** no GitHub agora, sem homologação, "
                "aprovação nem testes, com o mesmo script do deploy normal (manutenção, backup, rollback). Exige `justificativa` (10+ "
                "caracteres) e `nome_confirmado` igual ao nome da release (`400 confirmacao_invalida`). Vale em qualquer etapa, menos "
                "em produção ou concluída (`409`). A rodada de aprovação aberta é encerrada sem aviso. Sucesso: concluída e a branch "
                "base avança. Roda em segundo plano; a resposta é SSE com o log em tempo real.",
)
async def producao_direta(
    release_id: uuid.UUID,
    entrada: EntradaProducaoDireta,
    sessao=Depends(obter_sessao),
    usuario: Usuario = Depends(_root),
) -> StreamingResponse:
    with _traduzir():
        _exigir_sem_operacao(release_id)
        release = servico_releases.obter(sessao, release_id)
        aprovacao.conferir_producao_direta(release, entrada.justificativa, entrada.nome_confirmado)
    try:
        commit = await github.obter_sha_ramo(release.ramo)
    except Exception as erro:  # noqa: BLE001 — GitHub fora do ar ou branch inexistente
        raise ErroApi(502, f"Não consegui ler o branch {release.ramo} no GitHub: {erro}", "github_indisponivel") from erro

    def marcar(sessao, rid):
        return aprovacao.marcar_producao_direta(sessao, rid, usuario, entrada.justificativa, entrada.nome_confirmado, commit)
    return _iniciar(sessao, release_id, "prod_direta", marcar)


@roteador.get(
    "/{release_id}/acompanhar/{operacao}",
    summary="Acompanha o log de uma operação (SSE)",
    description="Reabre o acompanhamento em tempo real de uma operação em andamento ou já concluída.",
)
async def acompanhar(
    release_id: uuid.UUID,
    operacao: str,
    _: Usuario = Depends(_root),
) -> StreamingResponse:
    if operacao not in executor.OPERACOES:
        raise ErroApi(400, "Operação inválida.", "operacao_invalida")
    return _sse_response(executor.acompanhar_log(release_id, operacao))


@roteador.post(
    "/{release_id}/commit-push",
    summary="Faz git add + commit + push no srvdev",
    description="Executa git add -A, git commit e git push no servidor de desenvolvimento (10.23.0.252). Retorna SSE com o log em tempo real.",
)
async def commit_push(
    release_id: uuid.UUID,
    entrada: EntradaCommitPush,
    sessao=Depends(obter_sessao),
    _: Usuario = Depends(_root),
) -> StreamingResponse:
    with _traduzir():
        release = servico_releases.obter(sessao, release_id)
    executor.iniciar_commit_push(release_id, release.ramo, entrada.mensagem)
    return _sse_response(executor.acompanhar_log(release_id, "commit"))


@roteador.get(
    "/{release_id}/log/{operacao}",
    summary="Lê o log salvo de uma operação",
    description="Linhas do log e código de saída (null enquanto roda). `operacao`: holog, prod ou commit.",
)
def log(
    release_id: uuid.UUID,
    operacao: str,
    _: Usuario = Depends(_root),
) -> dict:
    if operacao not in executor.OPERACOES:
        raise ErroApi(400, "Operação inválida.", "operacao_invalida")
    return executor.ler_log(release_id, operacao)
