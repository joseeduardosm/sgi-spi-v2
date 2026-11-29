"""
===============================================================================
ARQUIVO: wiki.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Schemas Pydantic do módulo Wiki para serialização e validação de entrada/saída
das rotas da API.

RESUMO TÉCNICO:
- GravacaoLivro: criação/edição de livro (admin)
- LivroResumo: listagem de livros (card na home)
- LivroLeitura: detalhe do livro + artigos
- GravacaoArtigo: criação/edição de artigo
- ArtigoResumo: listagem e sugestões em chamados (sem corpo); inclui eh_novo
- ArtigoLeitura: artigo completo com metadados
- RevisaoLeitura: snapshot de revisão para o histórico
- PainelWiki: estatísticas do dashboard

FINALIDADE DE NEGÓCIO:
Suporta a Wiki interna que substitui o BookStack externo.

CONTEXTO NO SISTEMA:
Usados em app/api/routes/wiki.py. Os modelos ORM correspondentes estão em
app/models/wiki.py.
===============================================================================
"""

import re
import uuid
from datetime import date, datetime, timedelta, timezone

from pydantic import BaseModel, ConfigDict, Field


def _strip_html(html: str) -> str:
    """Remove tags HTML para gerar um trecho de texto puro (snippet de busca)."""
    return re.sub(r"<[^>]+>", " ", html or "").strip()


def _eh_novo(criado_em: datetime, atualizado_em: datetime) -> bool:
    """Artigo é 'novo' se nunca foi editado (criado_em ≈ atualizado_em, diff < 5 min)."""
    if criado_em.tzinfo is None:
        criado_em = criado_em.replace(tzinfo=timezone.utc)
    if atualizado_em.tzinfo is None:
        atualizado_em = atualizado_em.replace(tzinfo=timezone.utc)
    return abs((atualizado_em - criado_em).total_seconds()) < 300


# ─── Painel ──────────────────────────────────────────────────────────────────

class PainelWiki(BaseModel):
    """Estatísticas do dashboard da Wiki."""
    total_livros: int
    total_artigos: int
    atualizados_30d: int
    pode_administrar: bool


# ─── Livro ───────────────────────────────────────────────────────────────────

class GravacaoLivro(BaseModel):
    """Payload para criar ou editar um livro (apenas admins)."""
    titulo: str = Field(..., max_length=200)
    descricao: str | None = None
    setor_id: int | None = None
    visibilidade_padrao: str = Field("setor", pattern="^(publica|setor|interna)$")
    icone: str = Field("📖", max_length=10)
    ordem: int = 0


class LivroResumo(BaseModel):
    """Dados mínimos de um livro para exibição nos cards da home."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    titulo: str
    descricao: str | None
    setor_id: int | None
    visibilidade_padrao: str
    icone: str
    ordem: int
    total_artigos: int = 0
    setor_nome: str | None = None

    @classmethod
    def from_model(cls, livro, total_artigos: int = 0) -> "LivroResumo":
        return cls(
            id=livro.id,
            titulo=livro.titulo,
            descricao=livro.descricao,
            setor_id=livro.setor_id,
            visibilidade_padrao=livro.visibilidade_padrao,
            icone=livro.icone,
            ordem=livro.ordem,
            total_artigos=total_artigos,
            setor_nome=livro.setor.nome if livro.setor else None,
        )


class LivroLeitura(LivroResumo):
    """Detalhe de um livro com lista resumida dos seus artigos."""
    artigos: list["ArtigoResumo"] = []


# ─── Artigo ──────────────────────────────────────────────────────────────────

class GravacaoArtigo(BaseModel):
    """Payload para criar ou editar um artigo."""
    livro_id: uuid.UUID | None = None
    titulo: str = Field(..., max_length=300)
    corpo: str
    visibilidade: str = Field("publica", pattern="^(publica|setor|interna)$")
    status: str = Field("publicado", pattern="^(rascunho|publicado|desatualizado)$")
    tags: list[str] = []
    proprietario_id: int | None = None
    revisar_ate: date | None = None
    chamado_origem_numero: int | None = None
    # Autores adicionais (só para artigos avulsos; ignorado quando há livro com setor)
    autores_ids: list[int] = []


class ArtigoResumo(BaseModel):
    """Artigo resumido para listagens e sugestões em chamados (sem corpo completo)."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    titulo: str
    snippet: str = ""
    visibilidade: str
    status: str
    tags: list[str] = []
    livro_id: uuid.UUID | None
    livro_titulo: str | None = None
    visualizacoes: int
    eh_novo: bool = True
    criado_em: datetime
    atualizado_em: datetime

    @classmethod
    def from_model(cls, artigo) -> "ArtigoResumo":
        return cls(
            id=artigo.id,
            titulo=artigo.titulo,
            snippet=_strip_html(artigo.corpo)[:200],
            visibilidade=artigo.visibilidade,
            status=artigo.status,
            tags=artigo.tags or [],
            livro_id=artigo.livro_id,
            livro_titulo=artigo.livro.titulo if artigo.livro else None,
            visualizacoes=artigo.visualizacoes,
            eh_novo=_eh_novo(artigo.criado_em, artigo.atualizado_em),
            criado_em=artigo.criado_em,
            atualizado_em=artigo.atualizado_em,
        )


class AutorArtigo(BaseModel):
    """Autor adicional de um artigo avulso (para pré-popular o seletor no editor)."""
    id: int
    login: str
    nome_completo: str
    cargo: str = ""
    ativo: bool = True


class ArtigoLeitura(ArtigoResumo):
    """Artigo completo para a tela de leitura."""
    corpo: str
    versao_atual: int
    revisar_ate: date | None
    chamado_origem_numero: int | None
    proprietario_id: int | None
    proprietario_nome: str | None = None
    criado_por_id: int | None
    criado_por_nome: str | None = None
    autores_ids: list[int] = []
    autores: list[AutorArtigo] = []
    # Calculado pela rota com base na sessão/usuário — não vem do modelo diretamente
    pode_editar: bool = False

    @classmethod
    def from_model(cls, artigo, pode_editar: bool = False) -> "ArtigoLeitura":
        autores = [
            AutorArtigo(
                id=a.usuario_id,
                login=a.usuario.login if a.usuario else "",
                nome_completo=a.usuario.nome_completo if a.usuario else f"ID {a.usuario_id}",
                cargo=a.usuario.cargo or "" if a.usuario else "",
                ativo=a.usuario.ativo if a.usuario else True,
            )
            for a in artigo.autores
        ]
        return cls(
            id=artigo.id,
            titulo=artigo.titulo,
            corpo=artigo.corpo,
            snippet=_strip_html(artigo.corpo)[:200],
            visibilidade=artigo.visibilidade,
            status=artigo.status,
            tags=artigo.tags or [],
            livro_id=artigo.livro_id,
            livro_titulo=artigo.livro.titulo if artigo.livro else None,
            visualizacoes=artigo.visualizacoes,
            eh_novo=_eh_novo(artigo.criado_em, artigo.atualizado_em),
            versao_atual=artigo.versao_atual,
            revisar_ate=artigo.revisar_ate,
            chamado_origem_numero=artigo.chamado_origem_numero,
            proprietario_id=artigo.proprietario_id,
            proprietario_nome=artigo.proprietario.nome_completo if artigo.proprietario else None,
            criado_por_id=artigo.criado_por_id,
            criado_por_nome=artigo.criado_por.nome_completo if artigo.criado_por else None,
            autores_ids=[a.usuario_id for a in artigo.autores],
            autores=autores,
            pode_editar=pode_editar,
            criado_em=artigo.criado_em,
            atualizado_em=artigo.atualizado_em,
        )


# ─── Revisão ─────────────────────────────────────────────────────────────────

class RevisaoLeitura(BaseModel):
    """Snapshot de uma revisão para o histórico de um artigo."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    artigo_id: uuid.UUID
    titulo: str
    corpo: str
    numero: int
    autor_id: int | None
    autor_nome: str | None = None
    criado_em: datetime

    @classmethod
    def from_model(cls, revisao) -> "RevisaoLeitura":
        return cls(
            id=revisao.id,
            artigo_id=revisao.artigo_id,
            titulo=revisao.titulo,
            corpo=revisao.corpo,
            numero=revisao.numero,
            autor_id=revisao.autor_id,
            autor_nome=revisao.autor.nome_completo if revisao.autor else None,
            criado_em=revisao.criado_em,
        )


# Referência circular resolvida após definir as duas classes
LivroLeitura.model_rebuild()
