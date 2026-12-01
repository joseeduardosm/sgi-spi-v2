"""
===============================================================================
ARQUIVO: servico.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Lógica de negócio do módulo Wiki: busca full-text, criação de revisões,
estatísticas do painel e artigos recentes.

RESUMO TÉCNICO:
- buscar(): FTS em português com plainto_tsquery, filtrando por visibilidade e
  status 'publicado'. Retorna ArtigoResumo[].
- criar_revisao(): snapshot do artigo antes de cada edição, incrementando
  versao_atual.
- painel(): contagens agregadas para o dashboard (total livros, artigos, 30d).
- artigos_recentes(): últimos N artigos publicados visíveis ao usuário.

FINALIDADE DE NEGÓCIO:
Artigos são descobertos via busca ao abrir chamados (sugestão) e via navegação
direta na Wiki. Cada edição cria uma revisão para auditoria.

CONTEXTO NO SISTEMA:
Chamado por routes/wiki.py. Usa acesso.filtro_visibilidade() para garantir
que nenhum artigo privado vaze.
===============================================================================
"""

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.usuario import Usuario
from app.models.wiki import WikiArtigo, WikiLivro, WikiRevisao
from app.services.wiki.acesso import Papeis, filtro_visibilidade, setores_do_usuario


def buscar(
    sessao: Session,
    usuario: Usuario,
    p: Papeis,
    q: str,
    livro_id: uuid.UUID | None = None,
    limite: int = 10,
) -> list[WikiArtigo]:
    """Busca full-text nos artigos visíveis ao usuário.

    Usa plainto_tsquery para aceitar frases naturais sem operadores SQL.
    Ordena por relevância (ts_rank) e retorna até `limite` resultados.
    """
    setores = setores_do_usuario(sessao, usuario)
    visivel = filtro_visibilidade(p, setores)

    # vetor FTS do artigo (calculado em tempo de busca, o índice GIN acelera)
    vetor = func.to_tsvector("portuguese", WikiArtigo.titulo + " " + WikiArtigo.corpo)
    consulta = func.plainto_tsquery("portuguese", q)

    query = (
        sessao.query(WikiArtigo)
        .outerjoin(WikiLivro, WikiLivro.id == WikiArtigo.livro_id)
        .filter(
            WikiArtigo.ativo.is_(True),
            WikiArtigo.status == "publicado",
            visivel,
            vetor.op("@@")(consulta),
        )
        .order_by(func.ts_rank(vetor, consulta).desc())
        .limit(limite)
    )

    if livro_id:
        query = query.filter(WikiArtigo.livro_id == livro_id)

    return query.all()


def criar_revisao(sessao: Session, artigo: WikiArtigo, autor: Usuario) -> WikiRevisao:
    """Registra um snapshot do estado atual do artigo antes de salvar a nova versão."""
    revisao = WikiRevisao(
        id=uuid.uuid4(),
        artigo_id=artigo.id,
        titulo=artigo.titulo,
        corpo=artigo.corpo,
        numero=artigo.versao_atual,
        autor_id=autor.id,
    )
    sessao.add(revisao)
    artigo.versao_atual += 1
    return revisao


def painel(sessao: Session, p: Papeis, setores: set[int] | None = None) -> dict:
    """Contagens para o dashboard: livros ativos, artigos visíveis ao usuário, atualizados em 30 dias."""
    total_livros = sessao.scalar(
        select(func.count(WikiLivro.id)).where(WikiLivro.ativo.is_(True))
    ) or 0

    # Conta apenas artigos que o usuário consegue ver (mesmo filtro da listagem)
    fil = filtro_visibilidade(p, setores or set())
    base = (
        select(func.count(WikiArtigo.id))
        .outerjoin(WikiLivro, WikiLivro.id == WikiArtigo.livro_id)
        .where(WikiArtigo.ativo.is_(True), WikiArtigo.status == "publicado", fil)
    )
    total_artigos = sessao.scalar(base) or 0

    corte = datetime.now(tz=timezone.utc) - timedelta(days=30)
    atualizados_30d = sessao.scalar(
        base.where(WikiArtigo.atualizado_em >= corte)
    ) or 0

    return dict(
        total_livros=total_livros,
        total_artigos=total_artigos,
        atualizados_30d=atualizados_30d,
    )


def artigos_recentes(
    sessao: Session,
    usuario: Usuario,
    p: Papeis,
    setores: set[int],
    limite: int = 8,
) -> list[WikiArtigo]:
    """Últimos N artigos publicados visíveis ao usuário, ordenados por atualizado_em."""
    fil = filtro_visibilidade(p, setores)
    return sessao.scalars(
        select(WikiArtigo)
        .outerjoin(WikiLivro, WikiLivro.id == WikiArtigo.livro_id)
        .where(
            WikiArtigo.ativo.is_(True),
            WikiArtigo.status == "publicado",
            fil,
        )
        .order_by(WikiArtigo.atualizado_em.desc())
        .limit(limite)
    ).all()
