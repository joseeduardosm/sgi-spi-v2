"""
===============================================================================
ARQUIVO: acesso.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Papéis e filtro de visibilidade do módulo Wiki.

RESUMO TÉCNICO:
Módulo aberto (sem regras ACL cadastradas, qualquer autenticado lê). Quem tem
MODIFICACAO cria e edita artigos. CONTROLE_TOTAL gerencia livros e arquiva.
O filtro de visibilidade aplica as três camadas: pública, setor (usuário é
membro do setor dono do livro) e interna (só analistas/admin).

FINALIDADE DE NEGÓCIO:
Manuais e procedimentos acessíveis a todos os servidores; conteúdo restrito
ao setor só aparece para quem pertence a ele.

CONTEXTO NO SISTEMA:
Tabelas: wiki_artigos, wiki_livros, membros_setor.
Recurso ACL: "wiki". Sem regras cadastradas → aberto (diferente de Chamados
que fecha tudo). SuperRoot sempre passa.
===============================================================================
"""

from dataclasses import dataclass

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.models.acl import NivelAcl
from app.models.setor import MembroSetor, Setor
from app.models.usuario import Usuario
from app.models.wiki import WikiArtigo, WikiArtigoAutor, WikiLivro
from app.services import servico_acl

RECURSO_ACL = "wiki"


@dataclass(frozen=True)
class Papeis:
    """O que a pessoa pode fazer na Wiki."""
    ler: bool
    editar: bool
    administrar: bool


def papeis(sessao: Session, usuario: Usuario) -> Papeis:
    """Calcula os papéis do usuário no wiki pela ACL.

    Módulo aberto: sem regras cadastradas qualquer autenticado lê; para editar
    ou administrar, precisa de regra explícita (ou ser superusuário).
    """
    if usuario.superusuario:
        return Papeis(True, True, True)
    administrar = servico_acl.pode_porta(sessao, usuario, RECURSO_ACL, NivelAcl.CONTROLE_TOTAL)
    editar_explicito = administrar or servico_acl.pode_porta(sessao, usuario, RECURSO_ACL, NivelAcl.MODIFICACAO)
    # Sem regras cadastradas: qualquer autenticado lê e edita (padrão wiki aberta, igual ao BookStack)
    # Com regras: só quem tiver MODIFICACAO ou CONTROLE_TOTAL edita
    sem_regras = not servico_acl.possui_regras(sessao, RECURSO_ACL)
    ler = sem_regras or editar_explicito or servico_acl.pode_porta(sessao, usuario, RECURSO_ACL, NivelAcl.LEITURA)
    editar = sem_regras or editar_explicito
    return Papeis(ler, editar, administrar)


def setores_do_usuario(sessao: Session, usuario: Usuario) -> set[int]:
    """IDs dos setores ativos de que o usuário é membro."""
    from sqlalchemy import select
    return set(sessao.scalars(
        select(MembroSetor.setor_id)
        .join(Setor, Setor.id == MembroSetor.setor_id)
        .where(MembroSetor.usuario_id == usuario.id, Setor.ativo.is_(True))
    ))


def pode_editar_artigo(sessao: Session, usuario: Usuario, artigo: WikiArtigo, p: Papeis) -> bool:
    """Verifica se o usuário pode editar este artigo específico.

    - Superusuário ou admin wiki → sempre sim
    - Artigo com livro + setor → usuário deve ser membro do setor do livro
    - Artigo avulso (sem livro) → usuário é proprietario OU está em wiki_artigo_autores
    """
    if usuario.superusuario or p.administrar:
        return True
    if artigo.livro_id and artigo.livro and artigo.livro.setor_id:
        setores = setores_do_usuario(sessao, usuario)
        return artigo.livro.setor_id in setores
    # Avulso: proprietário ou autor adicional
    if artigo.proprietario_id == usuario.id:
        return True
    autores_ids = {a.usuario_id for a in artigo.autores}
    return usuario.id in autores_ids


def filtro_visibilidade(p: Papeis, setores_usuario: set[int]):
    """Condição SQLAlchemy para artigos que o usuário pode ver.

    Regras:
    - publica: todos veem
    - setor: só quem pertence ao setor do livro
    - interna: só quem pode editar (analistas/admin)
    """
    condicoes = [WikiArtigo.visibilidade == "publica"]
    if setores_usuario:
        condicoes.append(and_(
            WikiArtigo.visibilidade == "setor",
            WikiLivro.setor_id.in_(setores_usuario),
        ))
    if p.editar:
        condicoes.append(WikiArtigo.visibilidade == "interna")
    return or_(*condicoes)
