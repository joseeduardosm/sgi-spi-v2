"""
===============================================================================
ARQUIVO: servico_releases.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Regras de negócio do módulo de releases: criar, listar, transições de estado.

RESUMO TÉCNICO:
Funções puras que recebem a sessão do banco e operam sobre o modelo Release.
As transições de estado seguem a máquina:
  desenvolvimento → em_holog → aprovada → em_producao → concluida
                            ↘ reprovada → desenvolvimento

NEGÓCIO:
Uma release só pode avançar para o próximo estado quando o anterior é válido.
Aprovar/reprovar exige que a release esteja em_holog.
Deploy exige estado aprovada.

CONTEXTO NO SISTEMA:
Chamado por app/api/routes/releases.py.
===============================================================================
"""

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.banco import agora_utc
from app.models.release import (
    Release,
    ESTADO_APROVADA,
    ESTADO_CONCLUIDA,
    ESTADO_DESENVOLVIMENTO,
    ESTADO_EM_HOLOG,
    ESTADO_EM_PRODUCAO,
    ESTADO_FALHA_HOLOG,
    ESTADO_FALHA_PRODUCAO,
    ESTADO_REPROVADA,
    TESTES_APROVADOS,
    TESTES_EM_EXECUCAO,
    TESTES_FALHARAM,
    TESTES_NAO_EXECUTADOS,
)
from app.models.usuario import Usuario


class ErroRelease(Exception):
    """Erro de negócio do módulo releases."""
    def __init__(self, mensagem: str, codigo: str, status_http: int = 400) -> None:
        super().__init__(mensagem)
        self.codigo = codigo
        self.status_http = status_http


def _carregar(sessao: Session, release_id: uuid.UUID) -> Release:
    """Busca uma release pelo id; lança 404 se não encontrar."""
    release = sessao.get(
        Release, release_id,
        options=[selectinload(Release.criador), selectinload(Release.aprovador)],
    )
    if not release:
        raise ErroRelease("Release não encontrada.", "nao_encontrada", 404)
    return release


def listar(sessao: Session) -> list[Release]:
    """Retorna todas as releases ordenadas pela mais recente."""
    stmt = (
        select(Release)
        .options(selectinload(Release.criador), selectinload(Release.aprovador))
        .order_by(Release.criado_em.desc())
    )
    return list(sessao.execute(stmt).scalars())


def criar(
    sessao: Session,
    nome: str,
    ramo: str,
    descricao: str | None,
    usuario: Usuario,
) -> Release:
    """Cria uma nova release no banco (o branch no GitHub é criado separadamente na rota)."""
    # Verifica se já existe uma release com esse ramo
    existente = sessao.execute(select(Release).where(Release.ramo == ramo)).scalar_one_or_none()
    if existente:
        raise ErroRelease(f"Já existe uma release para o ramo '{ramo}'.", "ramo_duplicado", 409)

    release = Release(
        nome=nome,
        ramo=ramo,
        descricao=descricao,
        estado=ESTADO_DESENVOLVIMENTO,
        criado_por=usuario.id,
        criado_em=agora_utc(),
    )
    sessao.add(release)
    sessao.flush()  # gera o id sem commit
    return release


def marcar_em_holog(sessao: Session, release_id: uuid.UUID) -> Release:
    """Registra que a release foi enviada para homologação."""
    release = _carregar(sessao, release_id)
    # Permite re-provisionar se já estava em holog, se foi reprovada ou se a última tentativa falhou
    estados_permitidos = {ESTADO_DESENVOLVIMENTO, ESTADO_EM_HOLOG, ESTADO_REPROVADA, ESTADO_FALHA_HOLOG}
    if release.estado not in estados_permitidos:
        raise ErroRelease(
            f"Não é possível provisionar holog no estado '{release.estado}'.",
            "estado_invalido",
        )
    release.estado = ESTADO_EM_HOLOG
    release.holog_em = agora_utc()
    # Nova homologação: o resultado dos testes anteriores deixa de valer
    release.testes_situacao = release.testes_resumo = release.testes_commit = release.testes_em = None
    return release


def aprovar(
    sessao: Session,
    release_id: uuid.UUID,
    usuario: Usuario,
    comentario: str | None,
) -> Release:
    """Aprova uma release que está em homologação."""
    release = _carregar(sessao, release_id)
    if release.estado != ESTADO_EM_HOLOG:
        raise ErroRelease(
            f"Só é possível aprovar releases que estejam em homologação (estado atual: '{release.estado}').",
            "estado_invalido",
        )
    release.estado = ESTADO_APROVADA
    release.aprovado_por = usuario.id
    release.aprovado_em = agora_utc()
    release.comentario = comentario
    return release


def reprovar(
    sessao: Session,
    release_id: uuid.UUID,
    usuario: Usuario,
    comentario: str,
) -> Release:
    """Reprova uma release que está em homologação."""
    release = _carregar(sessao, release_id)
    if release.estado != ESTADO_EM_HOLOG:
        raise ErroRelease(
            f"Só é possível reprovar releases que estejam em homologação (estado atual: '{release.estado}').",
            "estado_invalido",
        )
    release.estado = ESTADO_REPROVADA
    release.aprovado_por = usuario.id
    release.aprovado_em = agora_utc()
    release.comentario = comentario
    return release


def marcar_em_producao(sessao: Session, release_id: uuid.UUID) -> Release:
    """Registra que o deploy em produção foi iniciado."""
    release = _carregar(sessao, release_id)
    # falha_producao: o deploy anterior falhou (e foi desfeito); a aprovação continua valendo
    if release.estado not in {ESTADO_APROVADA, ESTADO_FALHA_PRODUCAO}:
        raise ErroRelease(
            f"Só é possível fazer deploy de releases aprovadas (estado atual: '{release.estado}').",
            "estado_invalido",
        )
    # Promoção só com todos os testes obrigatórios aprovados, e do mesmo commit que foi testado
    if release.testes_situacao != TESTES_APROVADOS or not release.testes_commit:
        situacao = {None: "não executados", TESTES_FALHARAM: "falharam", TESTES_EM_EXECUCAO: "ainda em execução",
                    TESTES_NAO_EXECUTADOS: "não executados"}.get(release.testes_situacao, release.testes_situacao)
        raise ErroRelease(
            f"O deploy em produção exige os testes automáticos aprovados na homologação (situação atual: {situacao}). "
            "Corrija e provisione a homologação de novo.",
            "testes_pendentes",
            409,
        )
    release.estado = ESTADO_EM_PRODUCAO
    release.prod_em = agora_utc()
    return release


def registrar_testes(sessao: Session, release_id: uuid.UUID, situacao: str, resumo: str | None, commit: str | None) -> Release:
    """Grava o resultado dos testes automáticos da homologação (o commit testado é o que irá para a produção)."""
    release = _carregar(sessao, release_id)
    release.testes_situacao = situacao
    release.testes_resumo = resumo
    release.testes_commit = commit
    release.testes_em = agora_utc()
    return release


def registrar_resultado(sessao: Session, release_id: uuid.UUID, operacao: str, sucesso: bool) -> Release:
    """
    Grava o resultado de um provisionamento de holog ou deploy em produção.
    holog: sucesso mantém em_holog (pronta para aprovar); falha → falha_holog.
    prod: sucesso → concluida; falha → falha_producao (pode tentar de novo).
    """
    release = _carregar(sessao, release_id)
    if operacao == "holog":
        release.estado = ESTADO_EM_HOLOG if sucesso else ESTADO_FALHA_HOLOG
    elif operacao == "prod":
        release.estado = ESTADO_CONCLUIDA if sucesso else ESTADO_FALHA_PRODUCAO
    else:
        raise ValueError(f"Operação desconhecida: {operacao}")
    return release


def obter(sessao: Session, release_id: uuid.UUID) -> Release:
    """Busca uma release pelo id."""
    return _carregar(sessao, release_id)
