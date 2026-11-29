"""
===============================================================================
ARQUIVO: servico.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Lógica de negócio do módulo Wiki: busca full-text, criação de revisões e
helpers de visibilidade.

RESUMO TÉCNICO:
- buscar(): FTS em português com plainto_tsquery, filtrando por visibilidade e
  status 'publicado'. Retorna ArtigoResumo[].
- criar_revisao(): snapshot do artigo antes de cada edição, incrementando
  versao_atual.

FINALIDADE DE NEGÓCIO:
Artigos são descobertos via busca ao abrir chamados (sugestão) e via navegação
direta na Wiki. Cada edição cria uma revisão para auditoria.

CONTEXTO NO SISTEMA:
Chamado por routes/wiki.py. Usa acesso.filtro_visibilidade() para garantir
que nenhum artigo privado vaze.
===============================================================================
"""

import uuid
from datetime import datetime

from sqlalchemy import func, or_, text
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
    """Registra um snapshot do estado atual do artigo antes de salvar a nova versão.

    O número da revisão é incrementado em `artigo.versao_atual` ao mesmo tempo.
    """
    revisao = WikiRevisao(
        id=uuid.uuid4(),
        artigo_id=artigo.id,
        titulo=artigo.titulo,
        corpo=artigo.corpo,
        numero=artigo.versao_atual,
        autor_id=autor.id,
    )
    sessao.add(revisao)
    # Incrementa o contador de versão no próprio artigo
    artigo.versao_atual += 1
    return revisao
