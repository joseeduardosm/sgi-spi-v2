"""
===============================================================================
ARQUIVO: services/svc_releases.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Lógica de negócio do ciclo de releases: criação, máquina de estados, revisões,
designação de aprovadores e registro de manifestações (aprovar/reprovar).

RESUMO TÉCNICO:
Implementa a máquina de estados da Release:
  rascunho → em_preparacao → em_validacao_ci
    → falha_ci → em_correcao → em_preparacao (nova revisão)
    → aguardando_aprovacao → reprovada → em_correcao
    → aguardando_aprovacao → autorizada → (Fase 6: deploy)
  cancelada e obsoleta são estados finais alternativos

Regras de aprovação:
  - Aprovação unânime: todos os aprovadores designados devem manifestar-se
  - Reprovação exige justificativa (validado aqui, não só na rota)
  - Nova revisão invalida manifestações anteriores (ficam em banco mas são ignoradas)
  - Hash do pacote é imutável após CI concluir com sucesso

CONTEXTO NO SISTEMA:
Chamado por routes/releases.py. Não importa código do backend do SGI.
===============================================================================
"""

from datetime import datetime

from setup_agent.banco import obter_sessao_sincrona
from setup_agent.models.release import (
    AprovadorRelease,
    ManifestacaoRelease,
    Release,
    RevisaoRelease,
)
from setup_agent.services.svc_git import status_local
from setup_agent.configuracao import obter_configuracao

# ---------------------------------------------------------------------------
# Transições permitidas na máquina de estados
# ---------------------------------------------------------------------------
_TRANSICOES: dict[str, list[str]] = {
    "rascunho":             ["em_preparacao", "cancelada"],
    "em_preparacao":        ["em_validacao_ci", "cancelada"],
    "em_validacao_ci":      ["falha_ci", "aguardando_aprovacao"],  # gerenciado pelo pipeline
    "falha_ci":             ["em_correcao", "cancelada"],
    "em_correcao":          ["em_preparacao", "cancelada"],
    "aguardando_aprovacao": ["reprovada", "autorizada"],  # gerenciado pelas manifestações
    "reprovada":            ["em_correcao", "cancelada"],
    "autorizada":           ["agendada", "cancelada"],    # Fase 6: agendamento do deploy
    # Estados finais:
    "cancelada":            [],
    "obsoleta":             [],
    "implantada":           [],
}


def _serializar(r: Release) -> dict:
    """Converte Release para dict (sem lazy loading)."""
    return {
        "id": r.id,
        "titulo": r.titulo,
        "descricao_objetivo": r.descricao_objetivo,
        "estado": r.estado,
        "commit_projeto": r.commit_projeto,
        "commit_vault": r.commit_vault,
        "revisao_atual": r.revisao_atual,
        "hash_pacote": r.hash_pacote,
        "responsavel_id": r.responsavel_id,
        "criado_em": r.criado_em.isoformat() if r.criado_em else None,
        "atualizado_em": r.atualizado_em.isoformat() if r.atualizado_em else None,
    }


# ---------------------------------------------------------------------------
# CRUD de releases
# ---------------------------------------------------------------------------

def listar_releases(limite: int = 50) -> list[dict]:
    """Lista as releases mais recentes, da mais nova para a mais antiga."""
    with obter_sessao_sincrona() as s:
        releases = s.query(Release).order_by(Release.id.desc()).limit(limite).all()
        return [_serializar(r) for r in releases]


def obter_release(release_id: int) -> dict:
    """Retorna uma release com suas revisões e aprovadores."""
    with obter_sessao_sincrona() as s:
        r = s.get(Release, release_id)
        if not r:
            raise ValueError(f"Release {release_id} não encontrada")

        revisoes = []
        for rev in sorted(r.revisoes, key=lambda x: x.numero, reverse=True):
            manifestacoes = [
                {
                    "usuario_id": m.usuario_id,
                    "decisao": m.decisao,
                    "justificativa": m.justificativa,
                    "em": m.em.isoformat() if m.em else None,
                }
                for m in rev.manifestacoes
            ]
            revisoes.append({
                "id": rev.id,
                "numero": rev.numero,
                "commit_hash_projeto": rev.commit_hash_projeto,
                "commit_hash_vault": rev.commit_hash_vault,
                "hash_pacote_sha256": rev.hash_pacote_sha256,
                "providencias_sobre_reprovacao": rev.providencias_sobre_reprovacao,
                "criado_em": rev.criado_em.isoformat() if rev.criado_em else None,
                "manifestacoes": manifestacoes,
            })

        aprovadores = [
            {"id": a.id, "usuario_id": a.usuario_id, "usuario_nome": a.usuario_nome, "papel": a.papel}
            for a in r.aprovadores
        ]

        return {**_serializar(r), "revisoes": revisoes, "aprovadores": aprovadores}


def criar_release(titulo: str, descricao: str, responsavel_id: str) -> dict:
    """Cria uma nova release em estado 'rascunho' com os commits atuais."""
    config = obter_configuracao()
    st_projeto = status_local(str(config.projeto_path))
    st_vault = status_local(str(config.vault_path))

    with obter_sessao_sincrona() as s:
        release = Release(
            titulo=titulo,
            descricao_objetivo=descricao,
            estado="rascunho",
            commit_projeto=st_projeto.get("commit", ""),
            commit_vault=st_vault.get("commit", ""),
            responsavel_id=responsavel_id,
        )
        s.add(release)
        s.commit()
        return _serializar(release)


def cancelar_release(release_id: int) -> dict:
    """Cancela uma release (qualquer estado exceto implantada/obsoleta)."""
    with obter_sessao_sincrona() as s:
        r = s.get(Release, release_id)
        if not r:
            raise ValueError(f"Release {release_id} não encontrada")
        if r.estado in ("implantada", "obsoleta"):
            raise ValueError(f"Não é possível cancelar release em estado '{r.estado}'")
        r.estado = "cancelada"
        s.commit()
        return _serializar(r)


# ---------------------------------------------------------------------------
# Submissão e revisões
# ---------------------------------------------------------------------------

def submeter_para_ci(release_id: int, providencias: str = "") -> dict:
    """Avança a release para 'em_preparacao' e cria uma nova RevisaoRelease.

    Captura os commits atuais como candidatos desta revisão.
    Retorna o id da revisão criada (usado pelo pipeline).
    """
    config = obter_configuracao()
    st_projeto = status_local(str(config.projeto_path))
    st_vault = status_local(str(config.vault_path))

    with obter_sessao_sincrona() as s:
        r = s.get(Release, release_id)
        if not r:
            raise ValueError(f"Release {release_id} não encontrada")

        estados_permitidos = ("rascunho", "em_preparacao", "em_correcao", "falha_ci", "reprovada")
        if r.estado not in estados_permitidos:
            raise ValueError(f"Não é possível submeter release em estado '{r.estado}'")

        r.revisao_atual += 1
        r.estado = "em_preparacao"
        # Atualiza os commits da release para os atuais
        r.commit_projeto = st_projeto.get("commit", r.commit_projeto)
        r.commit_vault = st_vault.get("commit", r.commit_vault)
        r.hash_pacote = None  # hash será preenchido pelo pipeline

        revisao = RevisaoRelease(
            release_id=r.id,
            numero=r.revisao_atual,
            commit_hash_projeto=r.commit_projeto,
            commit_hash_vault=r.commit_vault,
            providencias_sobre_reprovacao=providencias,
        )
        s.add(revisao)
        s.commit()

        return {"release": _serializar(r), "revisao_id": revisao.id, "revisao_numero": revisao.numero}


# ---------------------------------------------------------------------------
# Aprovadores e manifestações
# ---------------------------------------------------------------------------

def designar_aprovadores(release_id: int, aprovadores: list[dict]) -> dict:
    """Define (substitui) a lista de aprovadores de uma release.

    Cada item de `aprovadores`: {"usuario_id": str, "usuario_nome": str, "papel": str}
    Só pode ser chamado enquanto a release não está em im_validacao_ci ou posterior.
    """
    with obter_sessao_sincrona() as s:
        r = s.get(Release, release_id)
        if not r:
            raise ValueError(f"Release {release_id} não encontrada")

        estados_bloqueados = ("em_validacao_ci", "aguardando_aprovacao", "autorizada", "implantada")
        if r.estado in estados_bloqueados:
            raise ValueError(f"Não é possível alterar aprovadores em estado '{r.estado}'")

        # Remove aprovadores existentes
        for ap in list(r.aprovadores):
            s.delete(ap)
        s.flush()

        # Adiciona os novos
        for dado in aprovadores:
            ap = AprovadorRelease(
                release_id=r.id,
                usuario_id=dado["usuario_id"],
                usuario_nome=dado.get("usuario_nome", dado["usuario_id"]),
                papel=dado.get("papel", "aprovador"),
            )
            s.add(ap)

        s.commit()
        return obter_release(release_id)


def manifestar(revisao_id: int, usuario_id: str, decisao: str, justificativa: str = "") -> dict:
    """Registra a aprovação ou reprovação de um aprovador.

    Regras:
    - Reprovação sem justificativa é rejeitada
    - Só aprovadores designados na release podem manifestar-se
    - Um aprovador não pode manifestar-se duas vezes na mesma revisão
    - Após todos aprovarem → release vai para 'autorizada'
    - Qualquer reprovação → release vai para 'reprovada' imediatamente
    """
    if decisao not in ("aprovado", "reprovado"):
        raise ValueError("Decisão deve ser 'aprovado' ou 'reprovado'")
    if decisao == "reprovado" and not justificativa.strip():
        raise ValueError("Reprovação exige justificativa")

    with obter_sessao_sincrona() as s:
        revisao = s.get(RevisaoRelease, revisao_id)
        if not revisao:
            raise ValueError(f"Revisão {revisao_id} não encontrada")

        release = s.get(Release, revisao.release_id)
        if not release:
            raise ValueError("Release da revisão não encontrada")

        # Verifica se a revisão é a atual (manifestablable)
        if revisao.numero != release.revisao_atual:
            raise ValueError(
                f"Esta é a revisão {revisao.numero}, mas a atual é {release.revisao_atual}. "
                "Manifestações de revisões anteriores não são aceitas."
            )

        if release.estado != "aguardando_aprovacao":
            raise ValueError(f"Release não está em aprovação (estado: {release.estado})")

        # Verifica se o usuário é aprovador desta release
        aprovador = (
            s.query(AprovadorRelease)
            .filter_by(release_id=release.id, usuario_id=usuario_id)
            .first()
        )
        if not aprovador:
            raise ValueError(f"Usuário '{usuario_id}' não é aprovador desta release")

        # Impede manifestação duplicada na mesma revisão
        existente = (
            s.query(ManifestacaoRelease)
            .filter_by(revisao_id=revisao_id, usuario_id=usuario_id)
            .first()
        )
        if existente:
            raise ValueError("Você já se manifestou nesta revisão. Para mudar, contate o responsável.")

        manifestacao = ManifestacaoRelease(
            revisao_id=revisao_id,
            usuario_id=usuario_id,
            decisao=decisao,
            justificativa=justificativa,
        )
        s.add(manifestacao)
        s.flush()  # garante que a manifestação está no banco antes de verificar o estado

        # Reprovação → bloqueia imediatamente
        if decisao == "reprovado":
            release.estado = "reprovada"
        else:
            # Verifica se todos os aprovadores já se manifestaram e aprovaram
            aprovadores_ids = {a.usuario_id for a in release.aprovadores}
            # Recarrega as manifestações já com o flush acima
            manifestacoes = (
                s.query(ManifestacaoRelease)
                .filter_by(revisao_id=revisao_id)
                .all()
            )
            aprovados_ids = {m.usuario_id for m in manifestacoes if m.decisao == "aprovado"}
            if aprovadores_ids and aprovadores_ids == aprovados_ids:
                release.estado = "autorizada"

        s.commit()
        return obter_release(release.id)


# ---------------------------------------------------------------------------
# Atualização de estado pelo pipeline
# ---------------------------------------------------------------------------

def _atualizar_estado_por_pipeline(release_id: int, novo_estado: str, hash_pacote: str | None = None) -> None:
    """Chamado por svc_pipeline ao concluir ou falhar. Uso interno."""
    with obter_sessao_sincrona() as s:
        r = s.get(Release, release_id)
        if r:
            r.estado = novo_estado
            if hash_pacote:
                r.hash_pacote = hash_pacote
                # Atualiza também na RevisaoRelease atual
                revisao = (
                    s.query(RevisaoRelease)
                    .filter_by(release_id=release_id, numero=r.revisao_atual)
                    .first()
                )
                if revisao:
                    revisao.hash_pacote_sha256 = hash_pacote
            s.commit()
