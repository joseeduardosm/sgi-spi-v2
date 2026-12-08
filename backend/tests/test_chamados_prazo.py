# Criado por José Eduardo Santana Martins
# Este arquivo serve para testar a alteração do prazo de solução do chamado, com justificativa (decisão de 2026-12-08).
"""Prazo de solução alterado à mão (`POST /api/chamados/{numero}/prazo-solucao`).

Regras: só o responsável e a gestão da fila (líder do setor que atende, ou acima, e administradores); justificativa obrigatória;
prazo no futuro; o solicitante vê e é avisado; prazo estourado sai do selo, a prioridade volta, mas o estouro conta nos indicadores;
o prazo alterado é mantido na troca de serviço, na reabertura (se ainda no futuro) e na retomada do pendente.
Usa o cenário de `test_chamados.py` (Suporte TI com o técnico João; solicitante Maria; Pedro sem atendimento).
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.core.banco import FabricaSessao
from app.models.chamados import Chamado
from app.models.setor import MembroSetor, Setor
from app.services.chamados import qualidade, tarefas_agendadas
from tests.conftest import cabecalho, criar_usuario
from tests.test_chamados import BASE, _abrir, _preparar, _regra
from tests.test_chamados_m2 import _detalhe, _resolver


def _futuro(dias=3) -> str:
    return (datetime.now(UTC) + timedelta(days=dias)).replace(microsecond=0).isoformat()


def _alterar(cliente, cab, numero, prazo, justificativa="Aguardando peça do fornecedor."):
    return cliente.post(f"{BASE}/{numero}/prazo-solucao", json={"prazo": prazo, "justificativa": justificativa}, headers=cab)


def _assumido(cliente, c) -> int:
    numero = _abrir(cliente, c["cab"]["solicitante"], c["ids"]["categoria"]).json()["numero"]
    versao = _detalhe(cliente, c["cab"]["tecnico"], numero)["versao"]
    assert cliente.post(f"{BASE}/{numero}/assumir", json={"versao": versao}, headers=c["cab"]["tecnico"]).status_code == 200
    return numero


def _utc(v):
    return v if v.tzinfo else v.replace(tzinfo=UTC)


def test_responsavel_altera_com_justificativa_e_o_solicitante_ve(cliente, admin):
    c = _preparar(cliente, admin)
    numero = _assumido(cliente, c)
    assert _detalhe(cliente, c["cab"]["tecnico"], numero)["acoes"]["alterar_prazo"] is True
    assert _detalhe(cliente, c["cab"]["solicitante"], numero)["acoes"]["alterar_prazo"] is False
    # Validações: justificativa curta, prazo no passado
    assert _alterar(cliente, c["cab"]["tecnico"], numero, _futuro(), "curta").status_code == 422
    assert _alterar(cliente, c["cab"]["tecnico"], numero, (datetime.now(UTC) - timedelta(hours=1)).isoformat()).status_code == 422
    # Quem não é responsável nem gestão não altera
    assert _alterar(cliente, c["cab"]["solicitante"], numero, _futuro()).status_code in (403, 404)
    novo = _futuro()
    r = _alterar(cliente, c["cab"]["tecnico"], numero, novo)
    assert r.status_code == 200, r.text
    assert r.json()["solucao"]["alterado"] is True and _utc(datetime.fromisoformat(r.json()["solucao"]["vence_em"])) == datetime.fromisoformat(novo)
    # O solicitante vê a alteração e a justificativa
    linha = _detalhe(cliente, c["cab"]["solicitante"], numero)["linha_do_tempo"]
    assert any("Prazo de solução alterado" in i.get("texto", "") and "Aguardando peça" in i.get("texto", "") for i in linha)
    with FabricaSessao() as sessao:
        chamado = sessao.scalar(select(Chamado).where(Chamado.numero == numero))
        assert len(chamado.prazos_alterados) == 1 and chamado.prazos_alterados[0].estava_estourado is False


def test_gestao_da_fila_altera_e_outro_tecnico_nao(cliente, admin):
    c = _preparar(cliente, admin)
    numero = _assumido(cliente, c)
    # Outro técnico do mesmo setor (atende, mas não é responsável nem líder)
    colega = criar_usuario("carla")
    lider = criar_usuario("lucia")
    with FabricaSessao() as sessao:
        sessao.add(MembroSetor(setor_id=c["ids"]["setor_ti"], usuario_id=colega))
        sessao.get(Setor, c["ids"]["setor_ti"]).lider_id = lider
        sessao.commit()
    recurso = next(x["id"] for x in cliente.get("/api/acl/recursos", headers=admin).json() if x["slug"] == "chamados")
    _regra(cliente, admin, recurso, "MODIFICACAO", usuarios=[colega, lider])
    carla = cabecalho(cliente, "carla")
    assert _detalhe(cliente, carla, numero)["acoes"]["alterar_prazo"] is False
    assert _alterar(cliente, carla, numero, _futuro()).status_code == 403
    # Líder do setor que atende altera, sem ser o responsável
    assert _alterar(cliente, cabecalho(cliente, "lucia"), numero, _futuro()).status_code == 200
    # Administrador altera
    assert _alterar(cliente, admin, numero, _futuro(5)).status_code == 200


def test_prazo_estourado_sai_do_selo_volta_a_prioridade_mas_conta_nos_indicadores(cliente, admin):
    c = _preparar(cliente, admin)
    numero = _assumido(cliente, c)
    with FabricaSessao() as sessao:
        chamado = sessao.scalar(select(Chamado).where(Chamado.numero == numero))
        prioridade_antes = chamado.prioridade
        chamado.prazo_ttr = datetime.now(UTC) - timedelta(minutes=5)
        sessao.commit()
        tarefas_agendadas.verificar_prazos(sessao)
        sessao.commit()
    antes = _detalhe(cliente, c["cab"]["tecnico"], numero)
    assert antes["prioridade"] == "urgente" and antes["solucao"]["estourado"]
    r = _alterar(cliente, c["cab"]["tecnico"], numero, _futuro())
    assert r.status_code == 200, r.text
    assert r.json()["prioridade"] == prioridade_antes and r.json()["solucao"]["estourado"] is False
    # Resolvido dentro do prazo novo, mas o estouro anterior continua contando como fora do prazo
    _resolver(cliente, c["cab"]["tecnico"], numero)
    with FabricaSessao() as sessao:
        chamado = sessao.scalar(select(Chamado).where(Chamado.numero == numero))
        assert chamado.ttr_estouro_registrado_em is not None and chamado.prazos_alterados[0].estava_estourado
        assert qualidade._no_prazo(chamado) is False


def test_indicador_usa_o_prazo_alterado(cliente, admin):
    c = _preparar(cliente, admin)
    numero = _assumido(cliente, c)
    assert _alterar(cliente, c["cab"]["tecnico"], numero, _futuro()).status_code == 200
    _resolver(cliente, c["cab"]["tecnico"], numero)
    with FabricaSessao() as sessao:
        chamado = sessao.scalar(select(Chamado).where(Chamado.numero == numero))
        # O SLA original (4 horas) teria vencido antes; vale o prazo alterado
        chamado.solucionado_em = _utc(chamado.prazo_ttr) - timedelta(hours=1)
        assert qualidade._no_prazo(chamado) is True


def test_pendente_nao_empurra_o_prazo_alterado(cliente, admin):
    c = _preparar(cliente, admin)
    numero = _assumido(cliente, c)
    assert cliente.post(f"{BASE}/{numero}/pendente", json={"motivo": "Aguardando o usuário"}, headers=c["cab"]["tecnico"]).status_code == 200
    with FabricaSessao() as sessao:
        chamado = sessao.scalar(select(Chamado).where(Chamado.numero == numero))
        chamado.espera_desde = datetime.now(UTC) - timedelta(days=2)
        sessao.commit()
    novo = _futuro()
    assert _alterar(cliente, c["cab"]["tecnico"], numero, novo).status_code == 200
    assert cliente.post(f"{BASE}/{numero}/retomar", headers=c["cab"]["tecnico"]).status_code == 200
    with FabricaSessao() as sessao:
        chamado = sessao.scalar(select(Chamado).where(Chamado.numero == numero))
        assert _utc(chamado.prazo_ttr) == datetime.fromisoformat(novo) and chamado.espera_minutos_uteis > 0


def test_troca_de_servico_e_reabertura_mantem_o_prazo_alterado(cliente, admin):
    c = _preparar(cliente, admin)
    numero = _assumido(cliente, c)
    novo = _futuro(10)
    assert _alterar(cliente, c["cab"]["tecnico"], numero, novo).status_code == 200
    # Troca de serviço: mantém
    versao = _detalhe(cliente, c["cab"]["tecnico"], numero)["versao"]
    r = cliente.patch(f"{BASE}/{numero}", json={"versao": versao, "servico_id": c["ids"]["raiz"]}, headers=c["cab"]["tecnico"])
    assert r.status_code == 200, r.text
    assert _utc(datetime.fromisoformat(r.json()["solucao"]["vence_em"])) == datetime.fromisoformat(novo)
    # Reabertura com o prazo ainda no futuro: mantém
    _resolver(cliente, c["cab"]["tecnico"], numero)
    r = cliente.post(f"{BASE}/{numero}/nao-resolveu", json={"motivo": "Continua sem imprimir"}, headers=c["cab"]["solicitante"])
    assert r.status_code == 200, r.text
    assert _utc(datetime.fromisoformat(r.json()["solucao"]["vence_em"])) == datetime.fromisoformat(novo)


def test_estouro_antigo_sem_prioridade_guardada_volta_a_do_servico(cliente, admin):
    """Estouro de antes da regra (sem a prioridade anterior guardada): ao alterar o prazo, volta a prioridade padrão do serviço."""
    c = _preparar(cliente, admin)
    numero = _assumido(cliente, c)
    with FabricaSessao() as sessao:
        chamado = sessao.scalar(select(Chamado).where(Chamado.numero == numero))
        padrao = chamado.prioridade
        chamado.prazo_ttr = datetime.now(UTC) - timedelta(hours=1)
        chamado.ttr_estourado_em = datetime.now(UTC) - timedelta(minutes=30)
        chamado.prioridade, chamado.prioridade_origem = "urgente", "sla"
        sessao.commit()
    r = _alterar(cliente, c["cab"]["tecnico"], numero, _futuro())
    assert r.status_code == 200, r.text
    assert (r.json()["prioridade"], r.json()["prioridade_origem"]) == (padrao, "categoria")


def test_painel_usa_so_o_prazo_de_solucao(cliente, admin):
    """O atendimento estourado (ninguém assumiu) não pinta o painel: a coluna Prazo final, a cor e a ordem seguem o prazo de solução."""
    c = _preparar(cliente, admin)
    numero = _abrir(cliente, c["cab"]["solicitante"], c["ids"]["categoria"]).json()["numero"]
    with FabricaSessao() as sessao:
        chamado = sessao.scalar(select(Chamado).where(Chamado.numero == numero))
        chamado.prazo_tto = datetime.now(UTC) - timedelta(days=2)
        chamado.tto_estourado_em = datetime.now(UTC) - timedelta(days=2)
        chamado.prazo_ttr = datetime.now(UTC) + timedelta(days=5)
        sessao.commit()
    item = next(i for i in cliente.get(f"{BASE}/painel", headers=c["cab"]["tecnico"]).json()["itens"] if i["numero"] == numero)
    assert item["estourado"] is False and item["nivel"] != "perigo"
