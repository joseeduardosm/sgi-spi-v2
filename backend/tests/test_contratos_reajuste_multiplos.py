"""
===============================================================================
ARQUIVO: test_contratos_reajuste_multiplos.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Testar que uma mesma vigência pode ter mais de um reajuste concluído, com
datas de efeito crescentes, e que a diferença retroativa de cada reajuste
considera apenas as competências ainda não cobertas.

RESUMO TÉCNICO:
Congela a data em 15/05/2026, cria um contrato com início em janeiro/2026,
mede janeiro e fevereiro. Aplica reajuste 1 (referência fevereiro) e conclui.
Mede março. Aplica reajuste 2 (referência março, efeito posterior) e verifica:
- O reajuste 2 é aceito (vigência já tinha reajuste 1).
- O painel inclui a vigência 1 nas vigências disponíveis mesmo após o reajuste 1.
- A diferença do reajuste 2 abrange apenas março (fevereiro já foi coberto).
- Não é possível abrir reajuste 2 com data de efeito <= efeito do reajuste 1.

FINALIDADE DE NEGÓCIO:
Permite o registro de dois reajustes em sequência na mesma vigência (ex.: IPCA
semestral em julho e reajuste extraordinário em outubro), sem dupla cobrança.

CONTEXTO NO SISTEMA:
Exercita as rotas de reajuste e os serviços servico_reajuste e
servico_competencias. Usa apoios de tests/apoio_contratos.py e o roteiro de
execução de test_contratos_execucao.py.

===============================================================================
"""

from datetime import date

import pytest

from tests.apoio_contratos import PDF, corpo_conclusao, criar_contrato, escolher_calculo, restringir_contratos
from tests.conftest import cabecalho, criar_usuario
from tests.test_contratos_execucao import _preparar_execucao, _url

HOJE = date(2026, 5, 15)


@pytest.fixture(autouse=True)
def _hoje(monkeypatch):
    monkeypatch.setattr("app.services.contratos.servico_contratos.hoje", lambda: HOJE)
    monkeypatch.setattr("app.services.contratos.servico_competencias.hoje", lambda: HOJE)


@pytest.fixture
def cenario(cliente, admin):
    gestora = criar_usuario("gestora-multi")
    restringir_contratos(cliente, admin, {gestora: "MODIFICACAO"})
    contrato = criar_contrato(cliente, admin, equipe={"gestor": gestora})
    h = cabecalho(cliente, "gestora-multi")
    _preparar_execucao(cliente, contrato, h)
    cliente.post(_url(contrato, "/execucao/gerar"), headers=h)
    notas = [n["id"] for n in cliente.get(_url(contrato, "/notas-empenho"), headers=h).json()]
    return contrato, h, notas


def _medir(cliente, contrato, h, notas, identificador):
    comp = cliente.get(_url(contrato, f"/competencias/identificador/{identificador}"), headers=h).json()
    base = _url(contrato, f"/competencias/{comp['id']}")
    corpo = {"itens": [{"id": i["id"], "quantidade_medida": i["quantidade_prevista"]} for i in comp["itens"]], "notas_empenho_ids": notas}
    assert cliente.put(f"{base}/medicao", json=corpo, headers=h).status_code == 200
    cliente.post(f"{base}/medicao/ciencia", headers=h)
    r = cliente.post(f"{base}/medicao/concluir", json=corpo_conclusao(base, notas), headers=h)
    assert r.status_code == 200, r.text
    return comp["id"]


def _abrir_reajuste(cliente, contrato, h, data_efeito, percentual="5"):
    r = cliente.post(_url(contrato, "/reajustes"), json={"sequencia_vigencia": 1, "data_efeito": data_efeito}, headers=h)
    assert r.status_code in (200, 201), r.text
    em_andamento = r.json()["em_andamento"]
    url = _url(contrato, f"/reajustes/{em_andamento['id']}")
    escolher_calculo(cliente, url, h)
    itens = [{"item_id": i["item_id"], "indice_percentual": percentual} for i in em_andamento["itens"]]
    assert cliente.put(f"{url}/memoria", json={"itens": itens}, headers=h).status_code == 200
    return url, em_andamento["id"]


def _concluir_reajuste(cliente, h, url):
    cliente.post(f"{url}/evidencia", files={"arquivo": ("ev.pdf", PDF)}, headers=h)
    assert cliente.post(f"{url}/memoria/arquivos", headers=h).status_code == 200
    r = cliente.post(f"{url}/concluir", files={"arquivo": ("ap.pdf", PDF)}, headers=h)
    assert r.status_code == 200, r.text


def test_vigencia_aparece_no_painel_apos_primeiro_reajuste(cliente, cenario):
    """Depois de concluir o 1º reajuste, a vigência 1 continua em vigencias_disponiveis."""
    contrato, h, notas = cenario
    _medir(cliente, contrato, h, notas, "2026-02")
    url, _ = _abrir_reajuste(cliente, contrato, h, "2026-02-01")
    _concluir_reajuste(cliente, h, url)

    painel = cliente.get(_url(contrato, "/reajustes"), headers=h).json()
    sequencias = [v["sequencia"] for v in painel["vigencias_disponiveis"]]
    assert 1 in sequencias


def test_segundo_reajuste_e_aceito_e_cobre_so_mes_nao_coberto(cliente, cenario):
    """Reajuste 2 na vigência 1 é aceito; a diferença dele cobre apenas março (fevereiro já foi coberto pelo reajuste 1)."""
    contrato, h, notas = cenario

    # Reajuste 1: referência fevereiro; mede fevereiro para gerar diferença
    _medir(cliente, contrato, h, notas, "2026-02")
    url1, r1_id = _abrir_reajuste(cliente, contrato, h, "2026-02-01", percentual="5")
    _concluir_reajuste(cliente, h, url1)

    # Mede março com o preço pós-reajuste 1
    _medir(cliente, contrato, h, notas, "2026-03")

    # Reajuste 2: referência março (efeito posterior ao de fevereiro)
    url2, _ = _abrir_reajuste(cliente, contrato, h, "2026-03-01", percentual="3")
    em_andamento = cliente.get(_url(contrato, "/reajustes"), headers=h).json()["em_andamento"]

    # Só março entra na diferença (fevereiro já tem diferenca_coberta_por_reajuste_id = r1_id)
    assert em_andamento["competencias_com_diferenca"] == 1
    assert float(em_andamento["diferenca_retroativa"]) > 0

    _concluir_reajuste(cliente, h, url2)
    painel = cliente.get(_url(contrato, "/reajustes"), headers=h).json()
    assert len(painel["historico"]) == 2


def test_reajuste_com_efeito_igual_ou_anterior_e_rejeitado(cliente, cenario):
    """Abertura de reajuste 2 com data de efeito <= efeito do reajuste 1 retorna erro."""
    contrato, h, notas = cenario
    _medir(cliente, contrato, h, notas, "2026-02")
    url1, _ = _abrir_reajuste(cliente, contrato, h, "2026-02-01")
    _concluir_reajuste(cliente, h, url1)

    # Tenta abrir reajuste 2 com a mesma data de efeito do reajuste 1
    r = cliente.post(_url(contrato, "/reajustes"), json={"sequencia_vigencia": 1, "data_efeito": "2026-02-01"}, headers=h)
    assert r.status_code == 400

    # Tenta com data anterior
    r = cliente.post(_url(contrato, "/reajustes"), json={"sequencia_vigencia": 1, "data_efeito": "2026-01-01"}, headers=h)
    assert r.status_code == 400
