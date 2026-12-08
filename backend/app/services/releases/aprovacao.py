"""
===============================================================================
ARQUIVO: aprovacao.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Aprovação da release pelos aprovadores escolhidos no envio para a homologação.

RESUMO TÉCNICO:
- `enviar_para_homologacao`: abre uma rodada nova (aprovadores, o que testar
  em HTML limpo, prazo em data e hora) e encerra as respostas pendentes da
  rodada anterior;
- `holog_concluida`: chamada pelo executor quando a atualização da holog
  termina. Com sucesso, manda o convite por e-mail a cada aprovador (link da
  homologação, o que validar, prazo e o link da tela de aprovação no dev);
  com falha, só registra no histórico;
- `aprovar` / `reprovar`: resposta do aprovador. Todos aprovados → release
  aprovada; uma reprovação (com justificativa) reprova a rodada na hora;
- `cobrar`, `trocar_aprovador`, `aprovar_em_nome`: ações do root (a última,
  só com o prazo vencido e com justificativa);
- `enviar_lembretes`: véspera (24 h antes) e no prazo, a quem está pendente.
- `marcar_producao_direta`: exceção do root (decisão de 2026-12-08): sobe direto
  para a produção, sem homologação, aprovação nem testes; encerra a rodada sem aviso.
Tudo vai para ReleaseHistorico e para a auditoria.

FINALIDADE DE NEGÓCIO:
Decisão de 2026-12-07: quem valida a release são os usuários escolhidos pelo
dev, cada um com o roteiro do que testar e um prazo; a release só segue para
a produção quando todos aprovam, e cada volta (reprovação, correção, novo
envio) fica no histórico.

CONTEXTO NO SISTEMA:
Rotas em app/api/routes/releases.py (root) e app/api/routes/aprovacoes_release.py
(aprovadores); o executor chama `holog_concluida`; o lembrete roda no
AgendadorAprovacaoRelease. Os e-mails saem de verdade mesmo com o dev em modo
homologação (`Mensagem.envio_real`).
===============================================================================
"""

import logging
import uuid
from datetime import datetime, timedelta
from html import escape

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.banco import FUSO_SAO_PAULO, agora_utc
from app.core.configuracao import obter_configuracao
from app.models.release import (
    APROVADOR_APROVADO,
    APROVADOR_ENCERRADO,
    APROVADOR_PENDENTE,
    APROVADOR_REPROVADO,
    APROVADOR_SUBSTITUIDO,
    ESTADO_APROVADA,
    ESTADO_CONCLUIDA,
    ESTADO_EM_HOLOG,
    ESTADO_EM_PRODUCAO,
    ESTADO_REPROVADA,
    Release,
    ReleaseAprovador,
    ReleaseHistorico,
)
from app.models.usuario import Usuario
from app.services import modelo_email, servico_smtp
from app.services.cliente_smtp import Mensagem
from app.services.noticias.sanitizacao import limpar_html, texto_puro
from app.services.releases import servico_releases
from app.services.releases.servico_releases import ErroRelease
from app.services.servico_auditoria import auditar

registro_log = logging.getLogger(__name__)

ID_TRAVA_LEMBRETES = 7_300_010  # advisory lock dos lembretes (vários workers não mandam o mesmo lembrete)
ANTECEDENCIA_VESPERA = timedelta(hours=24)


# ------------------------------------------------------------------ apoio
def _nome(usuario: Usuario | None) -> str:
    """Nome de exibição (ou o login)."""
    if usuario is None:
        return ""
    return (usuario.nome_completo or "").strip() or usuario.login


def _quando(momento: datetime | None) -> str:
    """Data e hora no horário de São Paulo (ex.: 10/12/2026 às 18:00)."""
    return momento.astimezone(FUSO_SAO_PAULO).strftime("%d/%m/%Y às %H:%M") if momento else "—"


def _registrar(sessao: Session, release: Release, evento: str, autor: Usuario | None, texto: str | None = None, **dados) -> None:
    """Grava o evento no histórico da release e na auditoria."""
    # Pela relação, para `release.rodada_liberada` já enxergar o evento na mesma transação
    release.historico.append(ReleaseHistorico(rodada=release.rodada, evento=evento, autor_id=autor.id if autor else None,
                                              autor_nome=_nome(autor) or "Sistema", texto=texto, dados=dados))
    auditar(sessao, autor.login if autor else "sistema", f"release.aprovacao.{evento}", f"Release {release.nome}",
            autor_id=autor.id if autor else None, alvo_tipo="release", alvo_id=str(release.id),
            dados={"rodada": release.rodada, **({"texto": texto} if texto else {}), **dados})


def _da_rodada(release: Release, usuario_id: int) -> ReleaseAprovador | None:
    """Linha do usuário na rodada atual (sem os substituídos)."""
    return next((a for a in release.aprovadores_da_rodada() if a.usuario_id == usuario_id), None)


def _exigir_respondivel(release: Release) -> None:
    """Só se responde com a release em homologação e a rodada já liberada (holog no ar e convites enviados)."""
    if not release.rodada_liberada:
        raise ErroRelease("Esta release não está aguardando aprovação.", "estado_invalido", 409)


def link_aprovacao(release: Release) -> str:
    """Tela de aprovação desta release no dev."""
    return f"{obter_configuracao().url_publica.rstrip('/')}/aprovacoes/{release.id}"


def link_homologacao() -> str:
    """Endereço da homologação."""
    return obter_configuracao().url_homologacao.rstrip("/")


def _enviar(sessao: Session, usuario: Usuario | None, assunto: str, textos: list[str], release: Release,
            com_instrucoes: bool = True) -> tuple[bool, str | None]:
    """E-mail no layout oficial (sai de verdade mesmo em modo homologação). Devolve se o servidor aceitou e, se não, o motivo."""
    email = (usuario.email or "").strip() if usuario else ""
    if not email:
        return False, "usuário sem e-mail cadastrado"
    instrucoes = release.instrucoes_teste or ""
    bloco = (
        '<p style="margin:16px 0 8px;font-size:14px;font-weight:bold;color:#2b3137">O que validar</p>'
        f'<div style="font-size:14px;line-height:1.55;color:#2b3137;border-left:3px solid #dfe2e6;padding-left:12px">{instrucoes}</div>'
        if com_instrucoes and instrucoes else ""
    )
    homolog = (f'<p style="margin:16px 0 0;font-size:14px;color:#2b3137">Homologação: '
               f'<a href="{escape(link_homologacao())}">{escape(link_homologacao())}</a></p>')
    html = modelo_email.pagina(assunto, modelo_email.paragrafos(textos) + bloco + homolog, link_url=link_aprovacao(release),
                               rotulo_link="Aprovar ou reprovar", sobretitulo="Aprovação de release")
    texto = "\n\n".join([*textos, *(["O que validar:", texto_puro(instrucoes)] if com_instrucoes and instrucoes else []),
                         f"Homologação: {link_homologacao()}", f"Aprovar ou reprovar: {link_aprovacao(release)}"])
    try:
        resultado = servico_smtp.enviar_email(sessao, Mensagem(para=[email], assunto=assunto, texto=texto, html=html, envio_real=True))
    except servico_smtp.SemServidorAtivo as erro:
        registro_log.warning("Aprovação de release sem servidor SMTP: %s", erro)
        return False, str(erro)
    if not resultado.sucesso:
        registro_log.warning("E-mail de aprovação da release %s não saiu: %s", release.nome, resultado.mensagem)
    return resultado.sucesso, None if resultado.sucesso else resultado.mensagem


def _convite(sessao: Session, release: Release, aprovador: ReleaseAprovador) -> tuple[bool, str | None]:
    """Convite ao aprovador: link da homologação, o que validar, prazo e a tela de aprovação."""
    resultado = _enviar(sessao, aprovador.usuario, f"Aprovação da release {release.nome}", [
        f"Olá, {_nome(aprovador.usuario)}. Você foi escolhido para validar a release \"{release.nome}\", já disponível na homologação.",
        f"Prazo para testar: {_quando(release.prazo_teste)}.",
        "Teste na homologação e, depois, registre sua resposta: \"Aprovado\" ou \"Reprovar\" (com justificativa). "
        "A release só segue para a produção quando todos os aprovadores aprovarem.",
    ], release)
    ok, erro = resultado
    if ok:
        aprovador.email_enviado_em = agora_utc()
    return ok, erro


# ------------------------------------------------------------------ envio para a homologação
def enviar_para_homologacao(sessao: Session, release_id: uuid.UUID, autor: Usuario, aprovadores_ids: list[int], instrucoes: str,
                            prazo: datetime) -> Release:
    """Abre uma rodada nova de aprovação e marca a release em homologação (a atualização da holog é disparada pela rota)."""
    ids = list(dict.fromkeys(aprovadores_ids))
    if not ids:
        raise ErroRelease("Escolha ao menos um aprovador.", "aprovadores_obrigatorios")
    usuarios = {u.id: u for u in sessao.scalars(select(Usuario).where(Usuario.id.in_(ids)))}
    invalidos = [i for i in ids if i not in usuarios or not usuarios[i].ativo]
    if invalidos:
        raise ErroRelease("Há aprovador inexistente ou inativo.", "aprovador_invalido")
    limpo = limpar_html(instrucoes)
    if not texto_puro(limpo):
        raise ErroRelease("Descreva o que os aprovadores devem testar.", "instrucoes_obrigatorias")
    if prazo.tzinfo is None:
        prazo = prazo.replace(tzinfo=FUSO_SAO_PAULO)
    if prazo <= agora_utc():
        raise ErroRelease("O prazo para testar precisa ser uma data e hora futura.", "prazo_invalido")
    release = servico_releases.marcar_em_holog(sessao, release_id)
    # A rodada anterior termina aqui: quem não respondeu fica encerrado
    for anterior in release.aprovadores_da_rodada():
        if anterior.situacao == APROVADOR_PENDENTE:
            anterior.situacao = APROVADOR_ENCERRADO
    release.rodada += 1
    release.instrucoes_teste, release.prazo_teste = limpo, prazo
    release.aprovado_por = release.aprovado_em = release.comentario = None
    for usuario_id in ids:
        release.aprovadores.append(ReleaseAprovador(rodada=release.rodada, usuario_id=usuario_id, situacao=APROVADOR_PENDENTE))
    _registrar(sessao, release, "enviada", autor, limpo, aprovadores=[_nome(usuarios[i]) for i in ids], prazo=prazo.isoformat())
    return release


def holog_concluida(sessao: Session, release_id: uuid.UUID, sucesso: bool) -> None:
    """Fim da atualização da holog: com sucesso, convida os aprovadores pendentes da rodada; com falha, só registra."""
    release = servico_releases.obter(sessao, release_id)
    if release.rodada == 0:
        return
    if not sucesso:
        _registrar(sessao, release, "holog_falhou", None, "A atualização da homologação falhou; nenhum aprovador foi avisado.")
        return
    # O evento `convites_enviados` libera a rodada para resposta, mesmo que algum convite falhe (o root reenvia em "Cobrar")
    enviados, falharam, erros = [], [], []
    for aprovador in release.aprovadores_da_rodada():
        if aprovador.situacao == APROVADOR_PENDENTE and aprovador.email_enviado_em is None:
            ok, erro = _convite(sessao, release, aprovador)
            (enviados if ok else falharam).append(_nome(aprovador.usuario))
            if erro and erro not in erros:
                erros.append(erro)
    _registrar(sessao, release, "convites_enviados", None, None, enviados=enviados, falharam=falharam, erros=erros)


# ------------------------------------------------------------------ respostas
def aprovar(sessao: Session, release_id: uuid.UUID, usuario: Usuario) -> Release:
    """O aprovador aprova; com todos aprovados, a release fica aprovada."""
    release = servico_releases.obter(sessao, release_id)
    _exigir_respondivel(release)
    aprovador = _responder(release, usuario)
    aprovador.situacao, aprovador.respondido_em = APROVADOR_APROVADO, agora_utc()
    _registrar(sessao, release, "aprovado", usuario)
    _concluir_se_todos(sessao, release)
    return release


def reprovar(sessao: Session, release_id: uuid.UUID, usuario: Usuario, justificativa: str) -> Release:
    """O aprovador reprova (justificativa obrigatória): a rodada termina na hora e a release volta ao dev."""
    justificativa = (justificativa or "").strip()
    if len(justificativa) < 5:
        raise ErroRelease("Justifique a reprovação.", "justificativa_obrigatoria")
    release = servico_releases.obter(sessao, release_id)
    _exigir_respondivel(release)
    aprovador = _responder(release, usuario)
    aprovador.situacao, aprovador.respondido_em, aprovador.justificativa = APROVADOR_REPROVADO, agora_utc(), justificativa
    for outro in release.aprovadores_da_rodada():
        if outro.situacao == APROVADOR_PENDENTE:
            outro.situacao = APROVADOR_ENCERRADO
    release.estado = ESTADO_REPROVADA
    release.aprovado_por, release.aprovado_em, release.comentario = usuario.id, agora_utc(), justificativa
    _registrar(sessao, release, "reprovado", usuario, justificativa)
    _avisar_criador(sessao, release, f"Release {release.nome} reprovada",
                    [f"{_nome(usuario)} reprovou a release \"{release.nome}\" (rodada {release.rodada}).", f"Justificativa: {justificativa}",
                     "Corrija e envie para a homologação de novo para uma nova rodada de aprovação."])
    return release


def _responder(release: Release, usuario: Usuario) -> ReleaseAprovador:
    """Linha pendente do usuário na rodada atual (403 se não é aprovador; 409 se já respondeu)."""
    aprovador = _da_rodada(release, usuario.id)
    if aprovador is None:
        raise ErroRelease("Você não é aprovador desta release.", "acesso_negado", 403)
    if aprovador.situacao != APROVADOR_PENDENTE:
        raise ErroRelease("Sua resposta nesta rodada já foi registrada.", "ja_respondido", 409)
    return aprovador


def _concluir_se_todos(sessao: Session, release: Release) -> None:
    """Todos os aprovadores da rodada aprovaram: a release fica aprovada."""
    rodada = release.aprovadores_da_rodada()
    if rodada and all(a.situacao == APROVADOR_APROVADO for a in rodada):
        release.estado, release.aprovado_em = ESTADO_APROVADA, agora_utc()
        _registrar(sessao, release, "release_aprovada", None, None, aprovadores=[_nome(a.usuario) for a in rodada])
        _avisar_criador(sessao, release, f"Release {release.nome} aprovada",
                        [f"Todos os aprovadores aprovaram a release \"{release.nome}\" (rodada {release.rodada}). Ela já pode ir para a produção."])


def _avisar_criador(sessao: Session, release: Release, assunto: str, textos: list[str]) -> None:
    """Avisa quem criou a release (se tiver e-mail)."""
    criador = sessao.get(Usuario, release.criado_por) if release.criado_por else None
    _enviar(sessao, criador, assunto, textos, release, com_instrucoes=False)


# ------------------------------------------------------------------ ações do root
def _aprovador(release: Release, aprovador_id: uuid.UUID) -> ReleaseAprovador:
    """Aprovador pendente da rodada atual, pelo id da linha."""
    aprovador = next((a for a in release.aprovadores_da_rodada() if a.id == aprovador_id), None)
    if aprovador is None:
        raise ErroRelease("Aprovador não encontrado nesta rodada.", "nao_encontrado", 404)
    if aprovador.situacao != APROVADOR_PENDENTE:
        raise ErroRelease("Este aprovador já respondeu.", "ja_respondido", 409)
    return aprovador


def cobrar(sessao: Session, release_id: uuid.UUID, aprovador_id: uuid.UUID, autor: Usuario) -> bool:
    """Reenvia o convite ao aprovador pendente. Devolve se o e-mail saiu."""
    release = servico_releases.obter(sessao, release_id)
    _exigir_respondivel(release)
    aprovador = _aprovador(release, aprovador_id)
    if aprovador.email_enviado_em is None:
        # O convite não tinha saído (ex.: falha do SMTP): a cobrança manda o convite completo
        ok, erro = _convite(sessao, release, aprovador)
    else:
        ok, erro = _enviar(sessao, aprovador.usuario, f"Lembrete: aprovação da release {release.nome}", [
            f"Olá, {_nome(aprovador.usuario)}. Sua resposta sobre a release \"{release.nome}\" ainda está pendente.",
            f"Prazo para testar: {_quando(release.prazo_teste)}.",
        ], release)
    _registrar(sessao, release, "cobranca", autor, None, aprovador=_nome(aprovador.usuario), enviado=ok, **({"erro": erro} if erro else {}))
    return ok


def trocar_aprovador(sessao: Session, release_id: uuid.UUID, aprovador_id: uuid.UUID, novo_usuario_id: int, autor: Usuario) -> Release:
    """Troca um aprovador pendente por outro usuário (convidado na hora, se a holog já está no ar)."""
    release = servico_releases.obter(sessao, release_id)
    if release.estado != ESTADO_EM_HOLOG:
        raise ErroRelease("Esta release não está aguardando aprovação.", "estado_invalido", 409)
    aprovador = _aprovador(release, aprovador_id)
    novo = sessao.get(Usuario, novo_usuario_id)
    if novo is None or not novo.ativo:
        raise ErroRelease("Usuário inexistente ou inativo.", "aprovador_invalido")
    if _da_rodada(release, novo.id):
        raise ErroRelease("Este usuário já é aprovador nesta rodada.", "aprovador_repetido", 409)
    liberada = release.rodada_liberada
    aprovador.situacao = APROVADOR_SUBSTITUIDO
    substituto = ReleaseAprovador(rodada=release.rodada, usuario_id=novo.id, situacao=APROVADOR_PENDENTE)
    substituto.usuario = novo
    release.aprovadores.append(substituto)
    sessao.flush()
    # Sem e-mail, ele ainda pode responder pela tela (a rodada já está liberada); o root reenvia em "Cobrar"
    enviado, erro = _convite(sessao, release, substituto) if liberada else (None, None)
    _registrar(sessao, release, "aprovador_trocado", autor, None, saiu=_nome(aprovador.usuario), entrou=_nome(novo),
               **({"convite_enviado": enviado} if liberada else {}), **({"erro": erro} if erro else {}))
    return release


def aprovar_em_nome(sessao: Session, release_id: uuid.UUID, aprovador_id: uuid.UUID, autor: Usuario, justificativa: str) -> Release:
    """Com o prazo vencido, o root aprova no lugar do aprovador pendente (justificativa obrigatória)."""
    justificativa = (justificativa or "").strip()
    if len(justificativa) < 5:
        raise ErroRelease("Justifique a aprovação no lugar do aprovador.", "justificativa_obrigatoria")
    release = servico_releases.obter(sessao, release_id)
    _exigir_respondivel(release)
    if release.prazo_teste is None or release.prazo_teste > agora_utc():
        raise ErroRelease("Só dá para aprovar no lugar do aprovador depois do prazo para testar.", "prazo_em_curso", 409)
    aprovador = _aprovador(release, aprovador_id)
    aprovador.situacao, aprovador.respondido_em, aprovador.respondido_por, aprovador.justificativa = APROVADOR_APROVADO, agora_utc(), autor.id, justificativa
    _registrar(sessao, release, "aprovado_em_nome", autor, justificativa, aprovador=_nome(aprovador.usuario))
    _concluir_se_todos(sessao, release)
    return release


# ------------------------------------------------------------------ lembretes
def enviar_lembretes(sessao: Session, agora: datetime | None = None) -> int:
    """Véspera (24 h antes do prazo) e no prazo: lembrete a cada aprovador pendente, uma vez cada. Devolve quantos saíram."""
    agora = agora or agora_utc()
    # Vários workers: só um envia por vez (o carimbo de cada lembrete impede repetir depois)
    if not sessao.scalar(text("select pg_try_advisory_xact_lock(:id)"), {"id": ID_TRAVA_LEMBRETES}):
        return 0
    enviados = 0
    releases = sessao.scalars(select(Release).where(Release.estado == ESTADO_EM_HOLOG, Release.prazo_teste.is_not(None)))
    for release in releases:
        for aprovador in release.aprovadores_da_rodada():
            # Pendente, com a rodada liberada (mesmo sem o convite ter saído: o lembrete leva os links e o que validar)
            if aprovador.situacao != APROVADOR_PENDENTE or not release.rodada_liberada:
                continue
            if agora >= release.prazo_teste and aprovador.lembrete_prazo_em is None:
                tipo, campo = "venceu", "lembrete_prazo_em"
                frase = f"O prazo para testar a release \"{release.nome}\" venceu em {_quando(release.prazo_teste)} e sua resposta ainda está pendente."
            elif agora >= release.prazo_teste - ANTECEDENCIA_VESPERA and aprovador.lembrete_vespera_em is None and agora < release.prazo_teste:
                tipo, campo = "vespera", "lembrete_vespera_em"
                frase = f"O prazo para testar a release \"{release.nome}\" termina em {_quando(release.prazo_teste)}."
            else:
                continue
            ok, erro = _enviar(sessao, aprovador.usuario, f"Lembrete: aprovação da release {release.nome}", [f"Olá, {_nome(aprovador.usuario)}.", frase], release)
            setattr(aprovador, campo, agora)
            # Na véspera já passada sem lembrete, o do prazo cobre os dois
            if tipo == "venceu" and aprovador.lembrete_vespera_em is None:
                aprovador.lembrete_vespera_em = agora
            _registrar(sessao, release, "lembrete", None, None, aprovador=_nome(aprovador.usuario), tipo=tipo, enviado=ok, **({"erro": erro} if erro else {}))
            enviados += ok
    sessao.commit()
    return enviados


# ------------------------------------------------------------------ o que o aprovador vê
def visao(release: Release, usuario: Usuario, aprovador: ReleaseAprovador) -> dict:
    """Release do ponto de vista do aprovador (corpo de `SaidaAprovacao`)."""
    liberada = release.rodada_liberada
    return {
        "release_id": release.id, "nome": release.nome, "descricao": release.descricao, "estado": release.estado, "rodada": release.rodada,
        "instrucoes_teste": release.instrucoes_teste, "prazo_teste": release.prazo_teste,
        "prazo_vencido": bool(release.prazo_teste and release.prazo_teste <= agora_utc()), "link_homologacao": link_homologacao(),
        "minha_situacao": aprovador.situacao, "minha_justificativa": aprovador.justificativa,
        "pode_responder": liberada and aprovador.situacao == APROVADOR_PENDENTE and aprovador.rodada == release.rodada,
        "aprovadores": [{"nome": _nome(a.usuario), "situacao": a.situacao} for a in release.aprovadores_da_rodada()],
    }


def minhas_aprovacoes(sessao: Session, usuario: Usuario) -> list[dict]:
    """Releases em que o usuário é aprovador na rodada atual, as pendentes primeiro."""
    linhas = sessao.scalars(select(ReleaseAprovador).where(ReleaseAprovador.usuario_id == usuario.id,
                                                          ReleaseAprovador.situacao != APROVADOR_SUBSTITUIDO))
    visoes = [visao(a.release, usuario, a) for a in linhas if a.rodada == a.release.rodada]
    return sorted(visoes, key=lambda v: (not v["pode_responder"], v["prazo_teste"] is None, v["prazo_teste"] or agora_utc()))


def aprovacao_do_usuario(sessao: Session, release_id: uuid.UUID, usuario: Usuario) -> dict:
    """Uma release que o usuário aprova na rodada atual (404 para quem não é aprovador, sem revelar a release)."""
    try:
        release = servico_releases.obter(sessao, release_id)
    except ErroRelease:
        release = None
    aprovador = _da_rodada(release, usuario.id) if release else None
    if aprovador is None:
        raise ErroRelease("Aprovação não encontrada.", "nao_encontrada", 404)
    return visao(release, usuario, aprovador)


# ---------------------------------------------------------------------------
# Subida direta para a produção (exceção, decisão de 2026-12-08)
# ---------------------------------------------------------------------------

MINIMO_JUSTIFICATIVA_DIRETA = 10


def conferir_producao_direta(release: Release, justificativa: str, nome_confirmado: str) -> str:
    """Regras da subida direta que não dependem do GitHub; devolve a justificativa limpa."""
    if release.estado in (ESTADO_EM_PRODUCAO, ESTADO_CONCLUIDA):
        raise ErroRelease(f"A release já está {'em produção' if release.estado == ESTADO_EM_PRODUCAO else 'concluída'}.", "estado_invalido", 409)
    if (nome_confirmado or "").strip() != release.nome:
        raise ErroRelease("Digite exatamente o nome da release para confirmar.", "confirmacao_invalida")
    texto = (justificativa or "").strip()
    if len(texto) < MINIMO_JUSTIFICATIVA_DIRETA:
        raise ErroRelease(f"Justifique a subida direta (pelo menos {MINIMO_JUSTIFICATIVA_DIRETA} caracteres).", "justificativa_curta")
    return texto


def marcar_producao_direta(sessao: Session, release_id: uuid.UUID, autor: Usuario, justificativa: str, nome_confirmado: str,
                           commit: str) -> Release:
    """Prepara a subida direta: confere a confirmação, encerra a rodada aberta sem avisar ninguém e grava o commit a instalar.

    Sem homologação, aprovação nem testes; a instalação usa o mesmo script da esteira (backup e rollback). O sucesso leva a
    `concluida` e avança a branch base, como o deploy normal.
    """
    release = servico_releases.obter(sessao, release_id)
    texto = conferir_producao_direta(release, justificativa, nome_confirmado)
    encerrados = 0
    for aprovador in release.aprovadores:
        if aprovador.situacao == APROVADOR_PENDENTE:
            aprovador.situacao = APROVADOR_ENCERRADO
            encerrados += 1
    estado_anterior = release.estado
    release.estado = ESTADO_EM_PRODUCAO
    release.prod_em = agora_utc()
    release.testes_commit = commit  # é o commit instalado e o que a branch base alcança
    _registrar(sessao, release, "producao_direta", autor, texto, commit=commit, estado_anterior=estado_anterior,
               aprovadores_encerrados=encerrados, sem="homologação, aprovação e testes")
    return release
