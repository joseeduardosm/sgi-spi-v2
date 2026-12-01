"""
===============================================================================
ARQUIVO: test_contratos_painel_fluxo.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Testar os blocos de fluxo do Painel de contratos: onde estão as competências,
gargalos por etapa, competências que exigem atenção e indicadores.

RESUMO TÉCNICO:
Usa o contrato de teste com a competência 09/2026 esperando a OB (fixture
`esperando_ob` de test_sigeo_ob), ajusta as datas de conclusão das etapas e
confere a resposta de GET /api/contratos/painel. Também testa o início de cada
etapa (retenção e checklist em paralelo, CADIN depois dos dois).

FINALIDADE DE NEGÓCIO:
Protege a leitura que a gestão faz do painel: em que etapa cada pagamento
está, quanto tempo as etapas levam e o que está atrasado.

CONTEXTO NO SISTEMA:
Testa app/services/contratos/painel_fluxo.py e o servico_painel.montar_painel.

===============================================================================
"""
import uuid
from datetime import UTC, datetime, time, timedelta
from types import SimpleNamespace

from sqlalchemy import select

from app.core.banco import FabricaSessao
from app.models.contratos import Competencia
from app.services.contratos import painel_fluxo
from app.services.contratos.servico_contratos import hoje
from tests.test_contratos_execucao import equipe  # noqa: F401 - fixture reaproveitada
from tests.test_sigeo_ob import esperando_ob  # noqa: F401 - fixture reaproveitada


def _momento(dias_atras: int) -> datetime:
    """Meio-dia (UTC) de N dias atrás: cai no mesmo dia civil em São Paulo."""
    return datetime.combine(hoje() - timedelta(days=dias_atras), time(15, 0), tzinfo=UTC)


def test_inicio_das_etapas_paralelas_e_do_cadin():
    """Retenção e checklist correm desde a NF; o CADIN só começa quando os dois terminam."""
    c = SimpleNamespace(avaliacao=None, medicao_concluida_em=_momento(20), nf_concluida_em=_momento(15), retencao_concluida_em=_momento(12),
                        checklist_concluido_em=None, cadin_concluido_em=None, consolidado_em=None, ob_enviada_em=None)
    assert painel_fluxo.inicio(c, "nota_fiscal") == hoje() - timedelta(days=20)  # sem avaliação: desde a medição
    assert painel_fluxo.inicio(c, "retencao") == painel_fluxo.inicio(c, "checklist") == hoje() - timedelta(days=15)
    assert painel_fluxo.inicio(c, "cadin") is None
    c.checklist_concluido_em = _momento(10)
    assert painel_fluxo.inicio(c, "cadin") == hoje() - timedelta(days=10)
    # OB no caminho curto (sem consolidado nem CADIN): corre desde a nota fiscal
    assert painel_fluxo.inicio(SimpleNamespace(consolidado_em=None, cadin_concluido_em=None, nf_concluida_em=_momento(3)), "ordem_bancaria") == hoje() - timedelta(days=3)


def test_painel_mostra_etapa_gargalo_e_atencao(cliente, esperando_ob, admin):
    """Competência na OB há 70 dias (prazo 30): aparece atrasada na etapa, na tabela de atenção (alta) e nos indicadores; as etapas concluídas entram nos gargalos."""
    contrato, competencia_id, gestora = esperando_ob
    with FabricaSessao() as s:
        c = s.get(Competencia, competencia_id)
        c.medicao_concluida_em, c.nf_concluida_em, c.retencao_concluida_em = _momento(90), _momento(84), _momento(80)
        c.checklist_concluido_em, c.cadin_concluido_em, c.consolidado_em = _momento(82), _momento(76), _momento(70)
        c.nf_recebida_em, c.prazo_pagamento_dias = None, None
        s.commit()
    p = cliente.get("/api/contratos/painel", params={"exercicio": hoje().year}, headers=gestora).json()
    ob = next(e for e in p["etapas"] if e["etapa"] == "ordem_bancaria")
    assert ob["atrasadas"] == 1 and ob["no_prazo"] == 0
    linha = next(a for a in p["atencao"] if a["contrato_id"] == contrato["id"] and a["competencia"] == "09/2026")
    assert (linha["etapa"], linha["dias_na_etapa"], linha["referencia"], linha["excesso"], linha["gravidade"]) == ("ordem_bancaria", 70, 30, 40, "alta")
    assert linha["rota"].endswith("/execucao/2026-09")
    gargalos = {g["etapa"]: g for g in p["gargalos"]}
    if (hoje() - timedelta(days=84)).year == hoje().year:
        assert gargalos["nota_fiscal"]["quantidade"] >= 1
    assert p["indicadores"]["competencias_atrasadas"] >= 1 and p["indicadores"]["atrasadas_criticas"] >= 1
    assert p["atualizado_em"]


def test_painel_so_mostra_os_contratos_da_pessoa(cliente, esperando_ob):
    """Quem não integra a equipe nem criou o contrato não vê a competência dele na atenção nem nas etapas."""
    from tests.conftest import cabecalho

    contrato, competencia_id, _ = esperando_ob
    with FabricaSessao() as s:
        s.get(Competencia, competencia_id).consolidado_em = _momento(70)
        s.commit()
    p = cliente.get("/api/contratos/painel", headers=cabecalho(cliente, "externo")).json()
    assert all(a["contrato_id"] != contrato["id"] for a in p["atencao"])
    assert sum(e["no_prazo"] + e["atrasadas"] for e in p["etapas"]) == 0
    with FabricaSessao() as s:
        assert s.scalar(select(Competencia.id).where(Competencia.id == uuid.UUID(str(competencia_id)))) is not None


def test_lista_por_tras_de_cada_elemento(cliente, esperando_ob):
    """A tabela de cada elemento traz as mesmas competências do painel (etapa, atrasadas, gargalo) e os contratos (execução); etapa é obrigatória no recorte de etapa."""
    contrato, competencia_id, gestora = esperando_ob
    with FabricaSessao() as s:
        c = s.get(Competencia, competencia_id)
        c.medicao_concluida_em, c.nf_concluida_em, c.consolidado_em = _momento(20), _momento(15), _momento(70)
        s.commit()
    url = "/api/contratos/painel/lista"
    na_ob = cliente.get(url, params={"recorte": "etapa", "etapa": "ordem_bancaria"}, headers=gestora).json()
    assert na_ob["tipo"] == "competencias" and [(l["competencia"], l["gravidade"]) for l in na_ob["competencias"]] == [("09/2026", "alta")]
    atrasadas = cliente.get(url, params={"recorte": "atrasadas"}, headers=gestora).json()["competencias"]
    assert any(l["competencia"] == "09/2026" for l in atrasadas) and all(l["excesso"] > 0 for l in atrasadas)
    execucao = cliente.get(url, params={"recorte": "execucao", "exercicio": hoje().year}, headers=gestora).json()
    assert execucao["tipo"] == "contratos" and all(l["rota"] == f"/contratos/{l['contrato_id']}" for l in execucao["contratos"])
    assert cliente.get(url, params={"recorte": "etapa"}, headers=gestora).status_code == 400
