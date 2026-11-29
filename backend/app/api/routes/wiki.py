"""
===============================================================================
ARQUIVO: wiki.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Rotas da API do módulo Wiki (/api/wiki): dashboard, busca full-text, CRUD de
artigos e livros, histórico de revisões.

RESUMO TÉCNICO:
- GET /painel: estatísticas agregadas para o dashboard
- GET /buscar: FTS português filtrado por visibilidade do usuário
- GET /artigos/recentes: últimos artigos publicados visíveis ao usuário
- GET/POST/PUT/DELETE /artigos e /artigos/{id}/revisoes
- GET/POST/PUT/DELETE /livros e /livros/{id}
- Leitura increments visualizacoes do artigo
- Cada PUT /artigos/{id} gera uma WikiRevisao (snapshot antes da edição)

FINALIDADE DE NEGÓCIO:
Manuais, procedimentos e soluções reutilizáveis da SPI; substitui o BookStack
externo. Artigos criados da resolução de chamados têm chamado_origem_numero.

CONTEXTO NO SISTEMA:
Registrado em app/main.py. Visibilidade controlada por
services/wiki/acesso.py. Tabelas: wiki_livros, wiki_artigos, wiki_revisoes.
===============================================================================
"""

import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencias import obter_usuario_atual
from app.api.respostas import CONFLITO, INVALIDO, VALIDACAO, resposta_nao_encontrado
from app.core.banco import obter_sessao
from app.core.erros import ErroApi
from app.models.usuario import Usuario
from app.models.wiki import WikiArtigo, WikiLivro, WikiRevisao
from app.schemas.wiki import (
    ArtigoLeitura,
    ArtigoResumo,
    GravacaoArtigo,
    GravacaoLivro,
    LivroLeitura,
    LivroResumo,
    PainelWiki,
    RevisaoLeitura,
)
from app.services.wiki import acesso as acl
from app.services.wiki import servico

roteador = APIRouter(prefix="/wiki", tags=["Wiki"], responses=VALIDACAO)


# ─── Dependências locais ─────────────────────────────────────────────────────

def ctx_wiki(
    usuario: Usuario = Depends(obter_usuario_atual),
    sessao: Session = Depends(obter_sessao),
) -> tuple[Usuario, acl.Papeis]:
    """Usuário autenticado + papéis na Wiki."""
    return usuario, acl.papeis(sessao, usuario)


def editor_wiki(ctx: tuple[Usuario, acl.Papeis] = Depends(ctx_wiki)) -> tuple[Usuario, acl.Papeis]:
    """Exige pelo menos MODIFICACAO para criar/editar artigos."""
    usuario, p = ctx
    if not p.editar:
        raise ErroApi(status.HTTP_403_FORBIDDEN, "sem_acesso", "Sem permissão para editar a Wiki.")
    return ctx


def admin_wiki(ctx: tuple[Usuario, acl.Papeis] = Depends(ctx_wiki)) -> Usuario:
    """Exige CONTROLE_TOTAL para gerenciar livros e arquivar artigos."""
    usuario, p = ctx
    if not p.administrar:
        raise ErroApi(status.HTTP_403_FORBIDDEN, "sem_acesso", "Sem permissão para administrar a Wiki.")
    return usuario


# ─── Dashboard ───────────────────────────────────────────────────────────────

@roteador.get("/painel", response_model=PainelWiki)
def painel_wiki(
    ctx: tuple[Usuario, acl.Papeis] = Depends(ctx_wiki),
    sessao: Session = Depends(obter_sessao),
) -> PainelWiki:
    """Estatísticas agregadas para o dashboard da Wiki."""
    usuario, p = ctx
    dados = servico.painel(sessao, p)
    return PainelWiki(**dados, pode_administrar=p.administrar)


# ─── Busca ───────────────────────────────────────────────────────────────────

@roteador.get("/buscar", response_model=list[ArtigoResumo])
def buscar(
    q: str = Query(""),
    livro_id: uuid.UUID | None = None,
    limite: int = Query(10, le=50),
    ctx: tuple[Usuario, acl.Papeis] = Depends(ctx_wiki),
    sessao: Session = Depends(obter_sessao),
) -> list[ArtigoResumo]:
    """Busca full-text nos artigos visíveis ao usuário (português, ranqueado por ts_rank)."""
    if not q.strip():
        return []
    usuario, p = ctx
    artigos = servico.buscar(sessao, usuario, p, q, livro_id=livro_id, limite=limite)
    return [ArtigoResumo.from_model(a) for a in artigos]


# ─── Artigos ─────────────────────────────────────────────────────────────────

@roteador.get("/artigos/novo", response_model=None, include_in_schema=False)
def artigo_novo_placeholder() -> None:
    """Rota estática para evitar conflito com /{artigo_id}."""
    return None


@roteador.get("/artigos/recentes", response_model=list[ArtigoResumo])
def artigos_recentes(
    limite: int = Query(8, le=20),
    ctx: tuple[Usuario, acl.Papeis] = Depends(ctx_wiki),
    sessao: Session = Depends(obter_sessao),
) -> list[ArtigoResumo]:
    """Últimos N artigos publicados visíveis ao usuário, para a seção 'Últimas atualizações'."""
    usuario, p = ctx
    setores = acl.setores_do_usuario(sessao, usuario)
    artigos = servico.artigos_recentes(sessao, usuario, p, setores, limite)
    return [ArtigoResumo.from_model(a) for a in artigos]


@roteador.get("/artigos/{artigo_id}", response_model=ArtigoLeitura)
def artigo_detalhe(
    artigo_id: uuid.UUID,
    ctx: tuple[Usuario, acl.Papeis] = Depends(ctx_wiki),
    sessao: Session = Depends(obter_sessao),
) -> ArtigoLeitura:
    """Retorna um artigo completo e incrementa o contador de visualizações."""
    usuario, p = ctx
    artigo = sessao.get(WikiArtigo, artigo_id)
    if not artigo or not artigo.ativo:
        raise ErroApi(**resposta_nao_encontrado("artigo"))

    # Verifica visibilidade
    setores = acl.setores_do_usuario(sessao, usuario)
    visivel_publica = artigo.visibilidade == "publica"
    visivel_setor = (
        artigo.visibilidade == "setor"
        and artigo.livro is not None
        and artigo.livro.setor_id in setores
    )
    # "setor" sem livro associado: visível a quem pode editar (artigo órfão)
    visivel_setor_sem_livro = artigo.visibilidade == "setor" and artigo.livro_id is None and p.editar
    visivel_interna = artigo.visibilidade == "interna" and p.editar
    # O próprio criador sempre pode ler seu artigo
    visivel_criador = artigo.criado_por_id == usuario.id
    if not (visivel_publica or visivel_setor or visivel_setor_sem_livro or visivel_interna or visivel_criador or usuario.superusuario):
        raise ErroApi(status.HTTP_403_FORBIDDEN, "sem_acesso", "Sem permissão para ver este artigo.")

    artigo.visualizacoes += 1
    sessao.commit()
    sessao.refresh(artigo)
    return ArtigoLeitura.from_model(artigo)


@roteador.post("/artigos", response_model=ArtigoLeitura, status_code=status.HTTP_201_CREATED)
def criar_artigo(
    corpo: GravacaoArtigo,
    ctx: tuple[Usuario, acl.Papeis] = Depends(editor_wiki),
    sessao: Session = Depends(obter_sessao),
) -> ArtigoLeitura:
    """Cria um artigo e registra a revisão 1."""
    usuario, _ = ctx

    if corpo.livro_id:
        livro = sessao.get(WikiLivro, corpo.livro_id)
        if not livro or not livro.ativo:
            raise ErroApi(**resposta_nao_encontrado("livro"))

    artigo = WikiArtigo(
        id=uuid.uuid4(),
        livro_id=corpo.livro_id,
        titulo=corpo.titulo,
        corpo=corpo.corpo,
        visibilidade=corpo.visibilidade,
        status=corpo.status,
        tags=corpo.tags,
        proprietario_id=corpo.proprietario_id,
        revisar_ate=corpo.revisar_ate,
        chamado_origem_numero=corpo.chamado_origem_numero,
        criado_por_id=usuario.id,
        versao_atual=1,
    )
    sessao.add(artigo)
    sessao.flush()

    revisao = WikiRevisao(
        id=uuid.uuid4(),
        artigo_id=artigo.id,
        titulo=artigo.titulo,
        corpo=artigo.corpo,
        numero=1,
        autor_id=usuario.id,
    )
    sessao.add(revisao)
    sessao.commit()
    sessao.refresh(artigo)
    return ArtigoLeitura.from_model(artigo)


@roteador.put("/artigos/{artigo_id}", response_model=ArtigoLeitura)
def editar_artigo(
    artigo_id: uuid.UUID,
    corpo: GravacaoArtigo,
    ctx: tuple[Usuario, acl.Papeis] = Depends(editor_wiki),
    sessao: Session = Depends(obter_sessao),
) -> ArtigoLeitura:
    """Edita um artigo: registra snapshot da versão atual como revisão antes de salvar."""
    usuario, _ = ctx
    artigo = sessao.get(WikiArtigo, artigo_id)
    if not artigo or not artigo.ativo:
        raise ErroApi(**resposta_nao_encontrado("artigo"))

    if corpo.livro_id and corpo.livro_id != artigo.livro_id:
        livro = sessao.get(WikiLivro, corpo.livro_id)
        if not livro or not livro.ativo:
            raise ErroApi(**resposta_nao_encontrado("livro"))

    servico.criar_revisao(sessao, artigo, usuario)

    artigo.livro_id = corpo.livro_id
    artigo.titulo = corpo.titulo
    artigo.corpo = corpo.corpo
    artigo.visibilidade = corpo.visibilidade
    artigo.status = corpo.status
    artigo.tags = corpo.tags
    artigo.proprietario_id = corpo.proprietario_id
    artigo.revisar_ate = corpo.revisar_ate

    sessao.commit()
    sessao.refresh(artigo)
    return ArtigoLeitura.from_model(artigo)


@roteador.delete("/artigos/{artigo_id}", status_code=status.HTTP_204_NO_CONTENT)
def arquivar_artigo(
    artigo_id: uuid.UUID,
    _: Usuario = Depends(admin_wiki),
    sessao: Session = Depends(obter_sessao),
) -> Response:
    """Arquiva (soft delete) um artigo. Apenas admins."""
    artigo = sessao.get(WikiArtigo, artigo_id)
    if not artigo or not artigo.ativo:
        raise ErroApi(**resposta_nao_encontrado("artigo"))
    artigo.ativo = False
    sessao.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@roteador.get("/artigos/{artigo_id}/revisoes", response_model=list[RevisaoLeitura])
def revisoes_do_artigo(
    artigo_id: uuid.UUID,
    ctx: tuple[Usuario, acl.Papeis] = Depends(ctx_wiki),
    sessao: Session = Depends(obter_sessao),
) -> list[RevisaoLeitura]:
    """Lista todas as revisões do artigo, da mais recente para a mais antiga."""
    artigo = sessao.get(WikiArtigo, artigo_id)
    if not artigo or not artigo.ativo:
        raise ErroApi(**resposta_nao_encontrado("artigo"))
    revisoes = sessao.scalars(
        select(WikiRevisao)
        .where(WikiRevisao.artigo_id == artigo_id)
        .order_by(WikiRevisao.numero.desc())
    ).all()
    return [RevisaoLeitura.from_model(r) for r in revisoes]


# ─── Livros ───────────────────────────────────────────────────────────────────

@roteador.get("/livros", response_model=list[LivroResumo])
def listar_livros(
    _: tuple[Usuario, acl.Papeis] = Depends(ctx_wiki),
    sessao: Session = Depends(obter_sessao),
) -> list[LivroResumo]:
    """Lista todos os livros ativos, ordenados por ordem e título."""
    livros = sessao.scalars(
        select(WikiLivro)
        .where(WikiLivro.ativo.is_(True))
        .order_by(WikiLivro.ordem, WikiLivro.titulo)
    ).all()

    contagens = dict(sessao.execute(
        select(WikiArtigo.livro_id, func.count(WikiArtigo.id))
        .where(WikiArtigo.ativo.is_(True), WikiArtigo.status == "publicado")
        .group_by(WikiArtigo.livro_id)
    ).all())

    return [LivroResumo.from_model(l, total_artigos=contagens.get(l.id, 0)) for l in livros]


@roteador.get("/livros/{livro_id}", response_model=LivroLeitura)
def detalhe_livro(
    livro_id: uuid.UUID,
    ctx: tuple[Usuario, acl.Papeis] = Depends(ctx_wiki),
    sessao: Session = Depends(obter_sessao),
) -> LivroLeitura:
    """Retorna o livro com a lista de artigos publicados visíveis ao usuário."""
    usuario, p = ctx
    livro = sessao.get(WikiLivro, livro_id)
    if not livro or not livro.ativo:
        raise ErroApi(**resposta_nao_encontrado("livro"))

    setores = acl.setores_do_usuario(sessao, usuario)
    fil = acl.filtro_visibilidade(p, setores)

    artigos = sessao.scalars(
        select(WikiArtigo)
        .outerjoin(WikiLivro, WikiLivro.id == WikiArtigo.livro_id)
        .where(WikiArtigo.livro_id == livro_id, WikiArtigo.ativo.is_(True), WikiArtigo.status != "rascunho", fil)
        .order_by(WikiArtigo.titulo)
    ).all()

    contagem = len(artigos)
    return LivroLeitura(
        id=livro.id,
        titulo=livro.titulo,
        descricao=livro.descricao,
        setor_id=livro.setor_id,
        visibilidade_padrao=livro.visibilidade_padrao,
        icone=livro.icone,
        ordem=livro.ordem,
        total_artigos=contagem,
        setor_nome=livro.setor.nome if livro.setor else None,
        artigos=[ArtigoResumo.from_model(a) for a in artigos],
    )


@roteador.post("/livros", response_model=LivroResumo, status_code=status.HTTP_201_CREATED)
def criar_livro(
    corpo: GravacaoLivro,
    _: Usuario = Depends(admin_wiki),
    sessao: Session = Depends(obter_sessao),
) -> LivroResumo:
    """Cria um novo livro. Apenas admins."""
    livro = WikiLivro(
        id=uuid.uuid4(),
        titulo=corpo.titulo,
        descricao=corpo.descricao,
        setor_id=corpo.setor_id,
        visibilidade_padrao=corpo.visibilidade_padrao,
        icone=corpo.icone,
        ordem=corpo.ordem,
    )
    sessao.add(livro)
    sessao.commit()
    sessao.refresh(livro)
    return LivroResumo.from_model(livro, total_artigos=0)


@roteador.put("/livros/{livro_id}", response_model=LivroResumo)
def editar_livro(
    livro_id: uuid.UUID,
    corpo: GravacaoLivro,
    _: Usuario = Depends(admin_wiki),
    sessao: Session = Depends(obter_sessao),
) -> LivroResumo:
    """Edita um livro existente. Apenas admins."""
    livro = sessao.get(WikiLivro, livro_id)
    if not livro or not livro.ativo:
        raise ErroApi(**resposta_nao_encontrado("livro"))

    livro.titulo = corpo.titulo
    livro.descricao = corpo.descricao
    livro.setor_id = corpo.setor_id
    livro.visibilidade_padrao = corpo.visibilidade_padrao
    livro.icone = corpo.icone
    livro.ordem = corpo.ordem

    sessao.commit()
    sessao.refresh(livro)

    contagem = sessao.scalar(
        select(func.count(WikiArtigo.id))
        .where(WikiArtigo.livro_id == livro_id, WikiArtigo.ativo.is_(True))
    ) or 0
    return LivroResumo.from_model(livro, total_artigos=contagem)


@roteador.delete("/livros/{livro_id}", status_code=status.HTTP_204_NO_CONTENT)
def arquivar_livro(
    livro_id: uuid.UUID,
    _: Usuario = Depends(admin_wiki),
    sessao: Session = Depends(obter_sessao),
) -> Response:
    """Arquiva (soft delete) um livro. Apenas admins."""
    livro = sessao.get(WikiLivro, livro_id)
    if not livro or not livro.ativo:
        raise ErroApi(**resposta_nao_encontrado("livro"))
    livro.ativo = False
    sessao.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
