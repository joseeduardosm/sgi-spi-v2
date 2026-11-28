"""
===============================================================================
ARQUIVO: problemas.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Gestão de Problemas ITIL (itsm-2): entidade que agrupa incidentes recorrentes
com causa-raiz documentada e workaround para os analistas.

RESUMO TÉCNICO:
CRUD de Problemas (PRB-NNN). Rota de vínculo chamado→Problema está em chamados.py
(campo Alteracao.problema_id via PATCH /{numero}).

FINALIDADE DE NEGÓCIO:
Permite que o setor de TI documente a causa-raiz de incidentes em massa e
disponibilize um workaround imediato para os analistas enquanto a solução
definitiva não chega. Ao resolver o Problema, os chamados filhos fecham em
cascata.

CONTEXTO NO SISTEMA:
Integra com chamados.py: chamado.problema_id FK → problemas.id.
Veja ~/vault/Projetos/SGI/Ideias/itsm-2-problem-management.md.
===============================================================================
"""

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.respostas import INVALIDO, VALIDACAO, resposta_nao_encontrado
from app.core.banco import agora_utc, obter_sessao
from app.core.erros import ErroApi
from app.models.chamados import Chamado, Problema, STATUS_SOLUCIONADO, AcompanhamentoChamado
from app.models.usuario import Usuario
from app.schemas.chamados import ProblemaResumo
from app.services.chamados import acesso
from app.services.chamados.acesso import Papeis
from app.services.chamados.servico import _avisar

# Reusa a dependência de papéis do módulo chamados
from app.api.routes.chamados import papeis_do_usuario

roteador = APIRouter(prefix="/problemas", tags=["Problemas ITIL"])

NAO_ENCONTRADO = resposta_nao_encontrado("Problema não encontrado.")
_ERROS = {**NAO_ENCONTRADO, **INVALIDO, **VALIDACAO}


# ── Schemas ──────────────────────────────────────────────────────────────────

StatusProblema = Literal["investigando", "contornado", "resolvido"]


class ProblemaDetalhe(ProblemaResumo):
    causa_raiz: str | None
    responsavel_id: int | None
    setor_id: int | None
    criado_em: datetime
    resolvido_em: datetime | None
    # Chamados vinculados (apenas os abertos)
    chamados_abertos: int = 0
    chamados_total: int = 0


class NovoProblema(BaseModel):
    titulo: str = Field(min_length=3, max_length=300)
    causa_raiz: str | None = None
    workaround: str | None = None
    responsavel_id: int | None = None
    setor_id: int | None = None


class AtualizacaoProblema(BaseModel):
    titulo: str | None = Field(None, min_length=3, max_length=300)
    causa_raiz: str | None = None
    workaround: str | None = None
    responsavel_id: int | None = None
    setor_id: int | None = None
    status: StatusProblema | None = None


def _proximo_codigo(sessao: Session) -> str:
    """Gera o próximo código PRB-NNN sequencial."""
    ultimo = sessao.scalar(
        select(Problema.codigo).where(Problema.codigo.like("PRB-%")).order_by(Problema.codigo.desc()).limit(1)
    )
    if ultimo:
        try:
            n = int(ultimo.split("-")[1]) + 1
        except (IndexError, ValueError):
            n = 1
    else:
        n = 1
    return f"PRB-{n:03d}"


def _montar(p: Problema, sessao: Session) -> ProblemaDetalhe:
    abertos = sessao.scalar(
        select(func.count()).where(Chamado.problema_id == p.id, Chamado.status_base != STATUS_SOLUCIONADO, Chamado.excluido_em.is_(None))
    ) or 0
    total = sessao.scalar(
        select(func.count()).where(Chamado.problema_id == p.id, Chamado.excluido_em.is_(None))
    ) or 0
    return ProblemaDetalhe(
        id=p.id, codigo=p.codigo, titulo=p.titulo, causa_raiz=p.causa_raiz,
        workaround=p.workaround, status=p.status, responsavel_id=p.responsavel_id,
        setor_id=p.setor_id, criado_em=p.criado_em, resolvido_em=p.resolvido_em,
        chamados_abertos=abertos, chamados_total=total,
    )


# ── Rotas ─────────────────────────────────────────────────────────────────────

@roteador.get("", response_model=list[ProblemaDetalhe], summary="Listar Problemas ITIL")
def listar(
    status: StatusProblema | None = None,
    ctx: tuple[Usuario, Papeis] = Depends(papeis_do_usuario),
    sessao: Session = Depends(obter_sessao),
) -> list[ProblemaDetalhe]:
    """Retorna todos os Problemas (ativos primeiro). Filtrável por status."""
    usuario, p = ctx
    if not p.atender:
        raise ErroApi("Apenas quem atende chamados pode ver os Problemas.", 403, "acesso_negado")
    q = select(Problema)
    if status:
        q = q.where(Problema.status == status)
    q = q.order_by(Problema.status == 'resolvido', Problema.criado_em.desc())
    return [_montar(pr, sessao) for pr in sessao.scalars(q)]


@roteador.post("", response_model=ProblemaDetalhe, status_code=201, summary="Criar Problema ITIL")
def criar(
    corpo: NovoProblema,
    ctx: tuple[Usuario, Papeis] = Depends(papeis_do_usuario),
    sessao: Session = Depends(obter_sessao),
) -> ProblemaDetalhe:
    usuario, p = ctx
    if not p.atender:
        raise ErroApi("Apenas quem atende chamados pode criar Problemas.", 403, "acesso_negado")
    prob = Problema(
        id=uuid.uuid4(), codigo=_proximo_codigo(sessao),
        titulo=corpo.titulo, causa_raiz=corpo.causa_raiz, workaround=corpo.workaround,
        responsavel_id=corpo.responsavel_id, setor_id=corpo.setor_id,
        status='investigando', criado_em=agora_utc(),
    )
    sessao.add(prob)
    sessao.commit()
    return _montar(prob, sessao)


@roteador.get("/{problema_id}", response_model=ProblemaDetalhe, summary="Detalhe do Problema ITIL", responses=NAO_ENCONTRADO)
def detalhe(
    problema_id: uuid.UUID,
    ctx: tuple[Usuario, Papeis] = Depends(papeis_do_usuario),
    sessao: Session = Depends(obter_sessao),
) -> ProblemaDetalhe:
    usuario, p = ctx
    if not p.atender:
        raise ErroApi("Apenas quem atende chamados pode ver os Problemas.", 403, "acesso_negado")
    prob = sessao.get(Problema, problema_id)
    if prob is None:
        raise ErroApi("Problema não encontrado.", 404, "nao_encontrado")
    return _montar(prob, sessao)


@roteador.patch("/{problema_id}", response_model=ProblemaDetalhe, summary="Atualizar Problema ITIL", responses=_ERROS)
def atualizar(
    problema_id: uuid.UUID,
    corpo: AtualizacaoProblema,
    ctx: tuple[Usuario, Papeis] = Depends(papeis_do_usuario),
    sessao: Session = Depends(obter_sessao),
) -> ProblemaDetalhe:
    usuario, p = ctx
    if not p.atender:
        raise ErroApi("Apenas quem atende chamados pode editar Problemas.", 403, "acesso_negado")
    prob = sessao.get(Problema, problema_id)
    if prob is None:
        raise ErroApi("Problema não encontrado.", 404, "nao_encontrado")

    agora = agora_utc()
    dados = corpo.model_dump(exclude_unset=True)
    resolvendo = dados.get("status") == "resolvido" and prob.status != "resolvido"

    for campo, valor in dados.items():
        setattr(prob, campo, valor)

    if resolvendo:
        prob.resolvido_em = agora
        # Cascata: fecha todos os chamados vinculados ainda abertos
        filhos = sessao.scalars(
            select(Chamado).where(
                Chamado.problema_id == prob.id,
                Chamado.status_base != STATUS_SOLUCIONADO,
                Chamado.excluido_em.is_(None),
            )
        ).all()
        for filho in filhos:
            filho.status_base = STATUS_SOLUCIONADO
            filho.solucionado_em = agora
            filho.fcr = None
            filho.versao += 1
            sessao.add(AcompanhamentoChamado(
                chamado_id=filho.id, autor_id=None, automatico=True,
                texto=f"O Problema {prob.codigo} foi resolvido. {prob.titulo}.",
            ))
            if filho.solicitante_id:
                _avisar(sessao, [filho.solicitante_id], f"Chamado #{filho.numero} resolvido",
                        f"O problema que afetava o seu chamado foi resolvido ({prob.codigo} — {prob.titulo}). "
                        f"Acesse o chamado para ver os detalhes.",
                        filho, f"problema-resolvido:{prob.id}:{filho.id}", "chamados.solucionado", usuario)

    sessao.commit()
    return _montar(prob, sessao)
