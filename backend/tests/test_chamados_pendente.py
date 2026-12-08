# Criado por José Eduardo Santana Martins
# Este arquivo serve para testar a volta do chamado pendente ao status que ele tinha antes da pausa (decisão de 2026-12-08).
"""Pendente (`POST /api/chamados/{numero}/pendente`) e as três formas de voltar: resposta do solicitante (aguardando resposta),
retorno agendado (rotina diária) e o botão Retomar. Em todas, o chamado volta ao status de antes do pendente; "Novo" com alguém
assumido durante a pausa vira "Em atendimento"; "Em aprovação" só volta se ainda houver aprovação aguardando. O e-mail ao
solicitante sai quando o chamado é posto em pendente. Usa o cenário de `test_chamados.py`."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.core.banco import FabricaSessao
from app.models.chamados import Chamado
from app.models.notificacao import EntregaNotificacao, Notificacao
from tests.test_chamados import BASE, _abrir, _preparar, _responder
from tests.test_chamados_m2 import _detalhe


def _pendente(cliente, c, numero, tipo="aguardar_resposta", **extra):
    r = cliente.post(f"{BASE}/{numero}/pendente", json={"motivo": "Aguardando o número de série", "tipo": tipo, **extra}, headers=c["cab"]["tecnico"])
    assert r.status_code == 200 and r.json()["status_base"] == "pendente", r.text
    return r.json()


def test_novo_volta_para_novo_na_resposta_do_usuario_e_o_email_sai_ao_por_em_pendente(cliente, admin):
    c = _preparar(cliente, admin)
    numero = _abrir(cliente, c["cab"]["solicitante"], c["ids"]["categoria"]).json()["numero"]
    _pendente(cliente, c, numero)
    with FabricaSessao() as s:
        destinatarios = s.scalars(select(EntregaNotificacao.destinatario_id).join(Notificacao)
                                  .where(Notificacao.evento == "chamados.pendente")).all()
        assert destinatarios == [c["ids"]["solicitante"]]
    assert _responder(cliente, c["cab"]["solicitante"], numero, "<p>Série 12345.</p>").status_code == 201
    assert _detalhe(cliente, c["cab"]["tecnico"], numero)["status_base"] == "novo"


def test_em_atendimento_volta_para_em_atendimento(cliente, admin):
    c = _preparar(cliente, admin)
    numero = _abrir(cliente, c["cab"]["solicitante"], c["ids"]["categoria"]).json()["numero"]
    versao = _detalhe(cliente, c["cab"]["tecnico"], numero)["versao"]
    assert cliente.post(f"{BASE}/{numero}/assumir", json={"versao": versao}, headers=c["cab"]["tecnico"]).json()["status_base"] == "em_atendimento"
    _pendente(cliente, c, numero)
    assert _responder(cliente, c["cab"]["solicitante"], numero, "<p>Série 12345.</p>").status_code == 201
    assert _detalhe(cliente, c["cab"]["tecnico"], numero)["status_base"] == "em_atendimento"


def test_em_aprovacao_volta_para_em_aprovacao_pelo_retomar_e_pelo_agendado(cliente, admin):
    from app.tarefas.notificacoes import gerar_lembretes

    c = _preparar(cliente, admin)
    numeros = [_abrir(cliente, c["cab"]["solicitante"], c["ids"]["categoria"], titulo=t).json()["numero"] for t in ("Retomar", "Agendado")]
    for numero in numeros:
        r = cliente.post(f"{BASE}/{numero}/aprovacoes", json={"alvo_usuario_id": c["ids"]["outro"], "pedido": "Aprova a compra do toner?"}, headers=c["cab"]["tecnico"])
        assert r.status_code == 201 and r.json()["status_base"] == "em_aprovacao"
    _pendente(cliente, c, numeros[0], tipo="retorno_manual")
    assert cliente.post(f"{BASE}/{numeros[0]}/retomar", headers=c["cab"]["tecnico"]).json()["status_base"] == "em_aprovacao"
    _pendente(cliente, c, numeros[1], tipo="retorno_agendado", retorno_em=(datetime.now(UTC) + timedelta(hours=1)).isoformat())
    with FabricaSessao() as s:
        chamado = s.scalar(select(Chamado).where(Chamado.numero == numeros[1]))
        chamado.retorno_agendado_em = datetime.now(UTC) - timedelta(minutes=1)
        s.commit()
        assert gerar_lembretes(s)["chamados_retorno_agendado"] == 1
    with FabricaSessao() as s:
        chamado = s.scalar(select(Chamado).where(Chamado.numero == numeros[1]))
        assert (chamado.status_base, chamado.status_antes_pendente) == ("em_aprovacao", None)


def test_em_aprovacao_ja_respondida_nao_volta_para_aprovacao(cliente, admin):
    c = _preparar(cliente, admin)
    numero = _abrir(cliente, c["cab"]["solicitante"], c["ids"]["categoria"]).json()["numero"]
    cliente.post(f"{BASE}/{numero}/aprovacoes", json={"alvo_usuario_id": c["ids"]["outro"], "pedido": "Aprova?"}, headers=c["cab"]["tecnico"])
    _pendente(cliente, c, numero, tipo="retorno_manual")
    # A aprovação foi respondida por fora durante a pausa: ao retomar, não há o que aprovar
    with FabricaSessao() as s:
        chamado = s.scalar(select(Chamado).where(Chamado.numero == numero))
        for v in chamado.validacoes:
            v.status = "aprovada"
        chamado.status_base = "pendente"
        s.commit()
    assert cliente.post(f"{BASE}/{numero}/retomar", headers=c["cab"]["tecnico"]).json()["status_base"] == "novo"
