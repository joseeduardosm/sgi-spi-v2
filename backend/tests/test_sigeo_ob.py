# Criado por José Eduardo Santana Martins
# Este arquivo serve para testar a conferência das ordens bancárias no SIGEO: leitura da competência no texto livre, casamento e conclusão da etapa.
"""SIGEO: competência lida do texto da OB, casamento por processo + mês + líquido, conclusão automática e integração (só SuperRoot)."""

import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.banco import FabricaSessao, agora_utc
from app.models.contratos import Competencia, Contrato, NotaEmpenho
from app.models.contratos.execucao import NotaFiscalCompetencia, SelecaoNotaEmpenho
from app.services.contratos import servico_ob_sigeo as so
from tests.conftest import cabecalho, criar_usuario
from tests.test_contratos_execucao import _preparar_execucao, _url, equipe  # noqa: F401 - fixture reaproveitada


@pytest.mark.parametrize("texto, lancamento, esperado", [
    ("- 2A AMB. NF 91873 - 01/12/25 REF NOV/25", date(2026, 1, 2), date(2025, 11, 1)),
    ("VALE REFEICAO NF 08709949 REF. SET26", date(2026, 10, 1), date(2026, 9, 1)),
    ("NF 24548 DE 05/03/26 - REF. FEV/2026", date(2026, 3, 10), date(2026, 2, 1)),
    ("MANUT. PREDIAL NF. 1543 DE 14/08/26 JUL", date(2026, 8, 20), date(2026, 7, 1)),
    ("SERV.LIMPEZA NF 713 REF AGO/16", date(2026, 9, 10), date(2026, 8, 1)),  # ano digitado errado: vale o do lançamento
    ("NF 1093 DE 10SET26 (11 DIAS AGO/26)", date(2026, 9, 15), date(2026, 8, 1)),  # "10SET26" é a data da NF
    ("REF. 09/2026", date(2026, 10, 5), date(2026, 9, 1)),
    ("SETEMBRO DE 2026", date(2026, 10, 5), date(2026, 9, 1)),
    ("REF DEZ", date(2027, 1, 10), date(2026, 12, 1)),
    ("SER.MANUT. ELEVADOR NF 1114498 DE 16/12", date(2026, 1, 5), None),  # só a data da NF: sem competência
    ("NF 1 JUL/26 E AGO/26", date(2026, 9, 1), None),  # dois meses: ambíguo
])
def test_competencia_do_texto(texto, lancamento, esperado):
    assert so.competencia_do_texto(texto, lancamento) == esperado


@pytest.mark.parametrize("texto, esperado", [
    ("NF 1101 DE 06/10/26", {"1101"}),
    ("LOC.PURIF. NF:4947 05/01/26 REF-DEZ/25", {"4947"}),
    ("SERV IMPRES NF40887 20/08/26 JUN/26 COMP", {"40887"}),
    ("E-MAIL NF- 2.175.970 18/05/2026 -ABR/26", {"2175970"}),  # pontos de milhar
    ("NOTA FISCAL: 1914 DE 03/02/26 REF.JAN/26", {"1914"}),
    ("INTRAGOV ABRIL26 N\u00b0 NFCOM 189717", {"189717"}),
    ("VIG. ELETRONICA NF.011875 04/12/25 NOV25", {"11875"}),  # zeros à esquerda saem
    ("CONF 12 TESTE", set()),  # "NF" colado em outra palavra não é nota
    ("RESSARC. ND-218122 26FEV26", set()),
])
def test_notas_do_texto(texto, esperado):
    assert so.notas_do_texto(texto) == esperado


def _linha(processo, codigo, valor, descricao, lancamento="2026-10-05"):
    return {"COD_PROCESSO": processo, "COD_DOCUMENTO": f"390001000012026OB{codigo:05d}", "TIPO_DOCUMENTO": "OB", "DATA_LANCAMENTO": lancamento,
            "VALOR_DOCUMENTO": str(valor), "DESCRICAO_DOCUMENTO": descricao, "CGC_CPF": "11222333000181"}


@pytest.fixture
def esperando_ob(cliente, equipe):  # noqa: F811
    """Competência 09/2026 do contrato na etapa da OB: NF de R$ 1.000,00 com R$ 100,00 retidos (líquido R$ 900,00) e uma NE selecionada."""
    contrato, gestora, _ = equipe
    _preparar_execucao(cliente, contrato, gestora)
    assert cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora).status_code == 200
    with FabricaSessao() as s:
        c = s.scalar(select(Competencia).where(Competencia.contrato_id == uuid.UUID(contrato["id"]), Competencia.competencia == date(2026, 9, 1), Competencia.tipo == "regular"))
        agora = agora_utc()
        c.medicao_concluida_em = c.nf_concluida_em = agora
        c.etapa_atual = "ordem_bancaria"
        s.add(NotaFiscalCompetencia(competencia_id=c.id, ordem=1, numero="1", valor_bruto=Decimal("1000.00"), retencao_ir=Decimal("100.00")))
        nota = s.scalar(select(NotaEmpenho).where(NotaEmpenho.contrato_id == c.contrato_id, NotaEmpenho.numero == "2026NE00002"))
        s.add(SelecaoNotaEmpenho(competencia_id=c.id, nota_id=nota.id, ordem=1))
        s.get(Contrato, c.contrato_id).processo_financeiro = "2024.0605.988"
        s.commit()
        return contrato, c.id, gestora


def test_conclui_quando_processo_mes_e_liquido_batem_em_partes(cliente, esperando_ob, monkeypatch):
    contrato, competencia_id, gestora = esperando_ob
    enviados = []
    monkeypatch.setattr("app.services.contratos.servico_notificacoes.notificar_ob", lambda a, b, **k: enviados.append(b))
    linhas = [
        _linha("20240605988", 10, "800.00", "SERV. NF 1 REF SET/26 PARCIAL"),
        _linha("20240605988", 11, "100.00", "SERV. NF 1 SET/26 COMPLEMENTO"),
        _linha("20240605988", 12, "900.00", "SERV. NF 0 REF AGO/26"),  # outro mês: não entra
        _linha("99999999999", 13, "900.00", "OUTRO PROCESSO SET/26"),
    ]
    with FabricaSessao() as s:
        ensaio = so.conferir(s, linhas, ensaio=True)
    assert [c["ob"] for c in ensaio.concluidas] == ["2026OB00010, 2026OB00011"]
    with FabricaSessao() as s:
        assert s.get(Competencia, competencia_id).etapa_atual == "ordem_bancaria"  # o ensaio não grava
        r = so.conferir(s, linhas)
    assert len(r.concluidas) == 1 and enviados == [competencia_id]
    detalhe = cliente.get(_url(contrato, f"/competencias/{competencia_id}"), headers=gestora).json()
    assert detalhe["etapa_atual"] == "concluida" and detalhe["ob_origem"] == "sigeo" and detalhe["ob_numero"] == "2026OB00010, 2026OB00011"
    assert Decimal(detalhe["ob_valor"]) == Decimal("900.00") and detalhe["ordem_bancaria"]["nome"].startswith("comprovante-sigeo")
    # A NE foi debitada pelo valor a pagar (bruto), como no lançamento manual; rodar de novo não faz nada
    with FabricaSessao() as s:
        assert so.conferir(s, linhas).verificadas == 0


def test_execucao_retroativa_nao_envia_email_de_pagamento(cliente, esperando_ob):
    """Competência anterior a "Desconsiderar alertas a partir de" é conferida e concluída, mas o e-mail de pagamento não sai."""
    contrato, competencia_id, _ = esperando_ob
    with FabricaSessao() as s:
        s.get(Contrato, s.get(Competencia, competencia_id).contrato_id).alertas_a_partir_de = date(2026, 10, 15)
        s.commit()
    with FabricaSessao() as s:
        r = so.conferir(s, [_linha("20240605988", 10, "900.00", "SERV. NF 1 REF SET/26")])
    assert len(r.concluidas) == 1
    with FabricaSessao() as s:
        c = s.get(Competencia, competencia_id)
        assert c.etapa_atual == "concluida" and c.email_ob_enviado_em is None and c.email_ob_ok is False
        assert "anterior à data de corte" in c.email_ob_erro


def test_nao_conclui_parcial_nem_sem_mes(cliente, esperando_ob, monkeypatch):
    contrato, competencia_id, gestora = esperando_ob
    monkeypatch.setattr("app.services.contratos.servico_notificacoes.notificar_ob", lambda a, b, **k: None)
    with FabricaSessao() as s:
        r = so.conferir(s, [_linha("20240605988", 20, "800.00", "SERV. NF 1 REF SET/26 PARCIAL")])
    assert r.concluidas == [] and "faltam R$ 100,00" in r.pendencias[0]["motivo"]
    with FabricaSessao() as s:
        r = so.conferir(s, [_linha("20240605988", 21, "900.00", "SERV. PAGTO DE 03/10/26")])
    assert r.concluidas == [] and "sem mês legível" in r.pendencias[0]["motivo"]
    detalhe = cliente.get(_url(contrato, f"/competencias/{competencia_id}"), headers=gestora).json()
    assert detalhe["etapa_atual"] == "ordem_bancaria" and "sem mês legível" in detalhe["ob_sigeo_pendencia"]
    # Sem nenhuma OB do processo: só aguarda (não é pendência)
    with FabricaSessao() as s:
        r = so.conferir(s, [])
    assert r.aguardando == 1 and r.pendencias == []


def test_integracao_sigeo_so_superroot_e_senha_nunca_volta(cliente, admin):
    criar_usuario("comum-sigeo")
    assert cliente.get("/api/integracao-sigeo", headers=cabecalho(cliente, "comum-sigeo")).status_code == 403
    corpo = {"ativo": True, "url_base": "https://sigeo.exemplo/analytics/saw.dll", "caminho_analise": "/users/x/analise", "usuario": "u1", "senha": "segredo", "hora_conferencia": 9}
    r = cliente.put("/api/integracao-sigeo", json=corpo, headers=admin)
    assert r.status_code == 200 and r.json()["possui_senha"] is True and "segredo" not in r.text and r.json()["hora_conferencia"] == 9
    # Senha vazia preserva a gravada
    assert cliente.put("/api/integracao-sigeo", json={**corpo, "senha": ""}, headers=admin).json()["possui_senha"] is True


def test_contrato_com_dois_processos_e_hora_da_conferencia():
    from datetime import datetime, timezone
    from types import SimpleNamespace

    from app.services import servico_integracao_sigeo as si

    assert so.processos_do_contrato("20250139231, 20260315789") == {"20250139231", "20260315789"}
    assert so.processos_do_contrato("2025.0139.231; 2026.0315.789") == {"20250139231", "20260315789"}
    assert so.processos_do_contrato("") == set()
    config = SimpleNamespace(hora_conferencia=8, ultima_execucao_em=None)
    as_7 = datetime(2026, 10, 27, 10, 0, tzinfo=timezone.utc)  # 07:00 em Brasília
    as_9 = datetime(2026, 10, 27, 12, 0, tzinfo=timezone.utc)  # 09:00 em Brasília
    assert not si.hora_de_conferir(config, as_7) and si.hora_de_conferir(config, as_9)
    config.ultima_execucao_em = datetime(2026, 10, 27, 11, 5, tzinfo=timezone.utc)  # já conferiu hoje às 08:05
    assert not si.hora_de_conferir(config, as_9)


def test_sem_mes_conclui_pela_nota_fiscal(cliente, esperando_ob, monkeypatch):
    """Caso real (017/2026): "NF 1101 DE 06/10/26" sem mês, mas a nota 1101 é só desta competência e o valor bate com o líquido."""
    contrato, competencia_id, gestora = esperando_ob
    monkeypatch.setattr("app.services.contratos.servico_notificacoes.notificar_ob", lambda a, b, **k: None)
    with FabricaSessao() as s:
        s.get(Competencia, competencia_id).notas_fiscais[0].numero = "00001101"
        s.commit()
    with FabricaSessao() as s:
        r = so.conferir(s, [_linha("20240605988", 30, "900.00", "NF 1101 DE 06/10/26")])
    assert r.pendencias == [] and r.concluidas[0]["ob"] == "2026OB00030" and r.concluidas[0]["criterio"] == "nota"
    detalhe = cliente.get(_url(contrato, f"/competencias/{competencia_id}"), headers=gestora).json()
    assert detalhe["etapa_atual"] == "concluida" and detalhe["ob_sigeo_sugestoes"] == []


def test_nota_em_duas_competencias_nao_conclui_e_sugere(cliente, esperando_ob, monkeypatch):
    """A mesma nota em outra competência do contrato: a nota não identifica o mês; vira pendência com a OB sugerida."""
    contrato, competencia_id, gestora = esperando_ob
    with FabricaSessao() as s:
        c = s.get(Competencia, competencia_id)
        outra = next(o for o in s.get(Contrato, c.contrato_id).competencias if o.id != c.id)
        s.add(NotaFiscalCompetencia(competencia_id=outra.id, ordem=1, numero="1", valor_bruto=Decimal("1000.00")))
        s.commit()
    with FabricaSessao() as s:
        r = so.conferir(s, [_linha("20240605988", 31, "900.00", "NF 1 DE 06/10/26")])
    assert r.concluidas == [] and "sem mês legível" in r.pendencias[0]["motivo"]
    detalhe = cliente.get(_url(contrato, f"/competencias/{competencia_id}"), headers=gestora).json()
    assert [o["numero"] for o in detalhe["ob_sigeo_sugestoes"]] == ["2026OB00031"]


def test_juntar_ob_sugerida(cliente, esperando_ob, monkeypatch):
    """Botão "Juntar esta OB": conclui com a OB sugerida; OB fora das sugeridas e segunda tentativa são recusadas (400)."""
    contrato, competencia_id, gestora = esperando_ob
    enviados = []
    monkeypatch.setattr("app.services.contratos.servico_notificacoes.notificar_ob", lambda a, b, *k, **kw: enviados.append(b))
    with FabricaSessao() as s:
        so.conferir(s, [_linha("20240605988", 32, "900.00", "PAGTO SEM REFERENCIA")])
    url = _url(contrato, f"/competencias/{competencia_id}/ordem-bancaria/sigeo/juntar")
    assert cliente.post(url, json={"codigo": "390001000012026OB99999"}, headers=gestora).status_code == 400
    r = cliente.post(url, json={"codigo": "390001000012026OB00032"}, headers=gestora)
    assert r.status_code == 200, r.text
    corpo = r.json()
    assert corpo["etapa_atual"] == "concluida" and corpo["ob_origem"] == "sigeo" and corpo["ob_numero"] == "2026OB00032" and corpo["ob_sigeo_pendencia"] is None
    assert len(enviados) == 1
    assert cliente.post(url, json={"codigo": "390001000012026OB00032"}, headers=gestora).status_code == 400


def _sem_saldo(competencia_id) -> None:
    """Deixa a NE da competência com R$ 500,00 para os R$ 1.000,00 a pagar."""
    with FabricaSessao() as s:
        c = s.get(Competencia, competencia_id)
        s.get(NotaEmpenho, c.notas[0].nota_id).valor_original = Decimal("500.00")
        s.commit()


def test_rotina_conclui_sem_saldo_na_ne_e_registra_a_falta(cliente, esperando_ob, monkeypatch):
    """O pagamento já saiu no SIGEO: a rotina conclui mesmo sem saldo, a NE fica negativa e a falta vai para a auditoria (decisão de 2026-12-07)."""
    from tests.apoio_contratos import cientes_de_falta_de_saldo

    contrato, competencia_id, gestora = esperando_ob
    monkeypatch.setattr("app.services.contratos.servico_notificacoes.notificar_ob", lambda *a, **k: None)
    _sem_saldo(competencia_id)
    with FabricaSessao() as s:
        r = so.conferir(s, [_linha("20240605988", 40, "900.00", "SERV. NF 1 REF SET/26")])
    assert len(r.concluidas) == 1 and not r.pendencias
    ne = next(n for n in cliente.get(_url(contrato, "/notas-empenho"), headers=gestora).json() if n["numero"] == "2026NE00002")
    assert ne["saldo"] == "-500.00"
    assert [(c["etapa"], c["falta"]) for c in cientes_de_falta_de_saldo(contrato["id"])] == [("ordem bancária (SIGEO)", "500.00")]


def test_juntar_ob_sugerida_sem_saldo_pede_ciencia(cliente, esperando_ob, monkeypatch):
    """"Juntar esta OB" sem saldo na NE: 409 com o alerta; com a ciência, conclui."""
    contrato, competencia_id, gestora = esperando_ob
    monkeypatch.setattr("app.services.contratos.servico_notificacoes.notificar_ob", lambda *a, **k: None)
    with FabricaSessao() as s:
        so.conferir(s, [_linha("20240605988", 41, "900.00", "PAGTO SEM REFERENCIA")])
    _sem_saldo(competencia_id)
    url = _url(contrato, f"/competencias/{competencia_id}/ordem-bancaria/sigeo/juntar")
    r = cliente.post(url, json={"codigo": "390001000012026OB00041"}, headers=gestora)
    assert r.status_code == 409 and r.json()["codigo"] == "saldo_ne_insuficiente"
    r = cliente.post(url, json={"codigo": "390001000012026OB00041", "ciente_falta_saldo": True}, headers=gestora)
    assert r.status_code == 200 and r.json()["etapa_atual"] == "concluida", r.text


def test_ob_ja_usada_nao_serve_a_outra_competencia(cliente, esperando_ob, monkeypatch):
    """A OB gravada (forma curta) numa competência não é oferecida a outra, mesmo vindo com o código longo do SIGEO."""
    _, competencia_id, _ = esperando_ob
    with FabricaSessao() as s:
        c = s.get(Competencia, competencia_id)
        outra = next(o for o in s.get(Contrato, c.contrato_id).competencias if o.id != c.id)
        outra.ob_numero = "2026OB00033"
        s.commit()
    with FabricaSessao() as s:
        r = so.conferir(s, [_linha("20240605988", 33, "900.00", "SERV. NF 1 REF SET/26")])
    assert r.concluidas == [] and r.aguardando == 1


def test_ob_com_nota_de_outra_competencia_nao_e_sugerida(cliente, esperando_ob):
    """OB que cita só a nota de outra competência do contrato (ex.: o pagamento de julho) não aparece como sugestão nesta."""
    _, competencia_id, _ = esperando_ob
    with FabricaSessao() as s:
        c = s.get(Competencia, competencia_id)
        outra = next(o for o in s.get(Contrato, c.contrato_id).competencias if o.id != c.id)
        s.add(NotaFiscalCompetencia(competencia_id=outra.id, ordem=1, numero="2260263", valor_bruto=Decimal("1000.00")))
        s.commit()
    with FabricaSessao() as s:
        r = so.conferir(s, [_linha("20240605988", 34, "900.00", "VALOR OUTSOURCING NF 2260263")])
    assert r.concluidas == [] and r.pendencias == [] and r.aguardando == 1


def _avisos(prefixo: str) -> list:
    """(chave, entregas pendentes) dos avisos cuja chave começa com o prefixo."""
    from app.models.notificacao import EntregaNotificacao, Notificacao

    with FabricaSessao() as s:
        return [(n.chave, sum(1 for e in n.entregas if e.encerrada_em is None and e.ciente_em is None))
                for n in s.scalars(select(Notificacao).where(Notificacao.chave.startswith(prefixo)).order_by(Notificacao.chave))]


def test_aviso_de_ob_para_conferir_uma_vez_por_ob_e_encerra_ao_juntar(cliente, esperando_ob, monkeypatch):
    """A equipe recebe um aviso por OB sugerida (repetir a conferência não repete o aviso; OB nova avisa de novo); ao juntar, os avisos encerram."""
    contrato, competencia_id, gestora = esperando_ob
    monkeypatch.setattr("app.services.contratos.servico_notificacoes.notificar_ob", lambda *a, **k: None)
    with FabricaSessao() as s:
        r = so.conferir(s, [_linha("20240605988", 40, "900.00", "PAGTO SEM REFERENCIA")])
    assert competencia_id in r.avisadas
    with FabricaSessao() as s:
        r = so.conferir(s, [_linha("20240605988", 40, "900.00", "PAGTO SEM REFERENCIA")])
    assert r.avisadas == set()  # mesma OB: não avisa de novo
    with FabricaSessao() as s:
        so.conferir(s, [_linha("20240605988", 40, "900.00", "PAGTO SEM REFERENCIA"), _linha("20240605988", 41, "900.00", "OUTRO PAGTO")])
    avisos = _avisos(f"ob-sigeo:{competencia_id}:")
    assert len(avisos) == 2 and all(pendentes >= 1 for _, pendentes in avisos)
    url = _url(contrato, f"/competencias/{competencia_id}/ordem-bancaria/sigeo/juntar")
    assert cliente.post(url, json={"codigo": "390001000012026OB00040"}, headers=gestora).status_code == 200
    assert all(pendentes == 0 for _, pendentes in _avisos(f"ob-sigeo:{competencia_id}:"))


def test_resumo_diario_pula_quem_acabou_de_ser_avisado(cliente, esperando_ob):
    """O resumo diário só lista competências que já tinham sido avisadas antes (não repete o aviso imediato do mesmo dia)."""
    _, competencia_id, _ = esperando_ob
    with FabricaSessao() as s:
        r = so.conferir(s, [_linha("20240605988", 42, "900.00", "PAGTO SEM REFERENCIA")])
        so._resumo_diario(s, r.avisadas)
        s.commit()
    assert _avisos("ob-sigeo-resumo:") == []
    with FabricaSessao() as s:
        r = so.conferir(s, [_linha("20240605988", 42, "900.00", "PAGTO SEM REFERENCIA")])  # dia seguinte: mesma OB, sem aviso novo
        so._resumo_diario(s, r.avisadas)
        s.commit()
    assert len(_avisos("ob-sigeo-resumo:")) == 1


def test_carteira_marca_e_filtra_ob_para_conferir(cliente, esperando_ob, admin):
    contrato, competencia_id, gestora = esperando_ob
    lista = cliente.get("/api/contratos", headers=gestora).json()["itens"]
    assert lista[0]["obs_para_conferir"] == [] and cliente.get("/api/contratos?ob_para_conferir=true", headers=gestora).json()["total"] == 0
    with FabricaSessao() as s:
        so.conferir(s, [_linha("20240605988", 43, "900.00", "PAGTO SEM REFERENCIA")])
    filtrada = cliente.get("/api/contratos?ob_para_conferir=true", headers=gestora).json()
    assert filtrada["total"] == 1 and filtrada["itens"][0]["id"] == contrato["id"]
    assert filtrada["itens"][0]["obs_para_conferir"] == [{"identificador": "2026-09", "rotulo": "09/2026"}]
    assert cliente.get(f"/api/contratos/{contrato['id']}/vizinhos?ob_para_conferir=true", headers=gestora).json()["total"] == 1
