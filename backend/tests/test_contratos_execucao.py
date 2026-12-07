# Criado por José Eduardo Santana Martins
# Este arquivo serve para testar previsão, Notas de Empenho, checklists e as etapas da execução.
"""MVPs 2 a 4: previsão, Notas de Empenho, checklists, competências (etapas 1 a 7), avaliação e reabertura."""

import json
import re
from datetime import date
from decimal import Decimal
from io import BytesIO

import pytest
from pypdf import PdfReader

from app.services.contratos import calculos
from tests.apoio_contratos import corpo_conclusao, definir_parametros, PDF, conferir_retencao, criar_contrato, juntar_nf, restringir_contratos
from tests.conftest import cabecalho, criar_usuario

# Data "de hoje" fixa nos testes: janeiro e fevereiro de 2026 já acabaram; março está em curso
HOJE = date(2026, 3, 15)


@pytest.fixture(autouse=True)
def _hoje(monkeypatch):
    """Congela a data de hoje nos serviços (os resultados não dependem do dia em que o teste roda)."""
    monkeypatch.setattr("app.services.contratos.servico_contratos.hoje", lambda: HOJE)
    monkeypatch.setattr("app.services.contratos.servico_competencias.hoje", lambda: HOJE)


@pytest.fixture
def equipe(cliente, admin):
    """Contrato com gestora e fiscal (ACL MODIFICACAO) e os cabeçalhos de cada um."""
    gestora, fiscal, externo = criar_usuario("gestora"), criar_usuario("fiscal"), criar_usuario("externo")
    restringir_contratos(cliente, admin, {gestora: "MODIFICACAO", fiscal: "MODIFICACAO", externo: "MODIFICACAO"})
    contrato = criar_contrato(cliente, admin, equipe={"gestor": gestora, "fiscal_tecnico": fiscal})
    return contrato, cabecalho(cliente, "gestora"), cabecalho(cliente, "fiscal")


def _url(contrato: dict, caminho: str = "") -> str:
    """URL da API do contrato, com um caminho opcional no fim."""
    return f"/api/contratos/{contrato['id']}{caminho}"


def _preparar_execucao(cliente, contrato, h, apontamentos=None):
    """Cumpre os pré-requisitos da execução: previsão salva, duas NEs e checklist ativo."""
    sob_demanda = contrato["itens"][1]["id"]
    grade = apontamentos if apontamentos is not None else [{"item_id": sob_demanda, "competencia": "2026-01-01", "quantidade": "10"}]
    assert cliente.put(_url(contrato, "/previsao/1"), json={"apontamentos": grade}, headers=h).status_code == 200
    for numero, valor in (("2026NE00001", "1000.00"), ("2026NE00002", "50000.00")):
        assert cliente.post(_url(contrato, "/notas-empenho"), json={"numero": numero, "valor_original": valor}, headers=h).status_code == 201
    r = cliente.post(_url(contrato, "/checklists"), json={"nome": "Mensal", "itens": [{"nome": "Folha de pagamento"}, {"nome": "FGTS"}]}, headers=h)
    checklist_id = r.json()[0]["id"]
    assert cliente.post(_url(contrato, f"/checklists/{checklist_id}/ativar"), headers=h).status_code == 200


# --- Cálculos ------------------------------------------------------------------------------------

def test_pro_rata_30_360_e_periodos_por_mes_civil():
    """30/360 (15/01 a 31/01 = 16 dias), meses parciais e períodos bimestrais por mês civil."""
    assert calculos.dias_comerciais(date(2026, 1, 15), date(2026, 1, 31)) == 16
    assert calculos.dias_comerciais(date(2026, 2, 1), date(2026, 2, 28)) == 30
    vigencia = calculos.Vigencia(1, date(2026, 1, 15), date(2027, 1, 14))
    meses = calculos.meses_da_vigencia(vigencia)
    assert len(meses) == 13 and meses[0].fator == Decimal("0.53333333") and meses[-1].fator == Decimal("0.46666667")
    bimestral = calculos.periodos_de_execucao([vigencia], 2)
    assert [(p.inicio, p.fim) for p in bimestral[:2]] == [(date(2026, 1, 15), date(2026, 2, 28)), (date(2026, 3, 1), date(2026, 4, 30))]
    quantidade, fator = calculos.quantidade_prevista_continua(Decimal(2), True, bimestral[0].meses)
    assert fator == Decimal("1.53333333") and quantidade == Decimal("3.0667")
    assert calculos.quantidade_prevista_continua(Decimal(2), False, bimestral[0].meses)[0] == Decimal(4)


# --- MVP 2: previsão e NEs -------------------------------------------------------------------

def test_previsao_sob_demanda_com_saldo_e_selo(cliente, admin, equipe):
    """Previsão sob demanda: saldo negativo recusado, selo após salvar e só o SuperRoot altera depois."""
    contrato, gestora, _ = equipe
    sob_demanda = contrato["itens"][1]["id"]
    previsao = cliente.get(_url(contrato, "/previsao"), headers=gestora).json()
    assert len(previsao["meses"]) == 12 and previsao["total_previsto"] == "24000.00"
    assert previsao["vigencias"][0]["itens_sob_demanda"][0]["saldo"] == "100.0000"

    excesso = [{"item_id": sob_demanda, "competencia": "2026-01-01", "quantidade": "60"}, {"item_id": sob_demanda, "competencia": "2026-02-20", "quantidade": "41"}]
    r = cliente.put(_url(contrato, "/previsao/1"), json={"apontamentos": excesso}, headers=gestora)
    assert r.status_code == 400 and "saldo negativo" in r.json()["detalhe"]

    grade = [{"item_id": sob_demanda, "competencia": "2026-01-01", "quantidade": "10"}, {"item_id": sob_demanda, "competencia": "2026-02-01", "quantidade": "5"}]
    salva = cliente.put(_url(contrato, "/previsao/1"), json={"apontamentos": grade}, headers=gestora).json()
    vigencia = salva["vigencias"][0]
    assert vigencia["salva"] and vigencia["itens_sob_demanda"][0]["saldo"] == "85.0000" and vigencia["pode_editar"]
    assert salva["meses"][0]["valor"] == "2105.00" and salva["total_previsto"] == "24157.50"

    # Selada: equipe, criador e SuperRoot têm os mesmos poderes e podem alterá-la
    assert cliente.put(_url(contrato, "/previsao/1"), json={"apontamentos": grade[:1]}, headers=gestora).status_code == 200
    assert cliente.put(_url(contrato, "/previsao/1"), json={"apontamentos": grade}, headers=admin).status_code == 200
    assert cliente.put(_url(contrato, "/previsao/1"), json={"apontamentos": grade[:1]}, headers=admin).status_code == 200
    planilha = cliente.get(_url(contrato, "/previsao/1/xlsx"), headers=gestora)
    assert planilha.status_code == 200 and planilha.content[:2] == b"PK"


def test_notas_de_empenho(cliente, admin, equipe):
    """NEs: número único (sem diferenciar maiúsculas), valor > 0, alteração, exclusão e relatório do SuperRoot."""
    contrato, gestora, _ = equipe
    r = cliente.post(_url(contrato, "/notas-empenho"), json={"numero": "2026NE1", "valor_original": "100.00"}, headers=gestora)
    assert r.status_code == 201 and r.json()[0]["saldo"] == "100.00" and r.json()[0]["faixa"] == "verde"
    assert cliente.post(_url(contrato, "/notas-empenho"), json={"numero": "2026ne1", "valor_original": "5"}, headers=gestora).status_code == 409
    assert cliente.post(_url(contrato, "/notas-empenho"), json={"numero": "X", "valor_original": "0"}, headers=gestora).status_code == 422
    nota_id = r.json()[0]["id"]
    assert cliente.put(_url(contrato, f"/notas-empenho/{nota_id}"), json={"numero": "2026NE1", "valor_original": "200"}, headers=gestora).status_code == 200
    assert cliente.delete(_url(contrato, f"/notas-empenho/{nota_id}"), headers=gestora).status_code == 204
    relatorio = cliente.get("/api/contratos/relatorios/notas-empenho", params={"formato": "pdf"}, headers=admin)
    assert relatorio.status_code == 200 and relatorio.content[:5] == b"%PDF-"
    assert cliente.get("/api/contratos/relatorios/notas-empenho", headers=gestora).status_code == 403


def test_ne_de_cancelamento_abate_saldo_e_medicao_sem_saldo_pede_ciencia(cliente, admin, equipe):
    """Cancelamento: número próprio e único, até o saldo, parcial ou total; sem saldo em nenhuma NE, a ciência da medição pede para assumir a falta (decisão de 2026-12-07)."""
    contrato, gestora, _ = equipe
    _preparar_execucao(cliente, contrato, gestora)
    cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora)
    notas = cliente.get(_url(contrato, "/notas-empenho"), headers=gestora).json()
    nota = notas[0]
    url = _url(contrato, f"/notas-empenho/{nota['id']}/cancelamentos")
    saldo = nota["saldo"]
    # Parcial: abate o saldo, aparece na lista e a faixa sobe
    r = cliente.post(url, json={"numero": "2026NC1", "valor": "10.00", "justificativa": "Redução"}, headers=gestora)
    assert r.status_code == 201
    atual = next(n for n in r.json() if n["id"] == nota["id"])
    assert atual["cancelado"] == "10.00" and atual["cancelamentos"][0]["numero"] == "2026NC1"
    assert Decimal(atual["saldo"]) == Decimal(saldo) - 10
    # Número repetido (inclusive o de uma NE), valor acima do saldo e valor zero
    assert cliente.post(url, json={"numero": "2026nc1", "valor": "1"}, headers=gestora).status_code == 409
    assert cliente.post(url, json={"numero": nota["numero"], "valor": "1"}, headers=gestora).status_code == 409
    assert cliente.post(url, json={"numero": "NC2", "valor": str(Decimal(atual["saldo"]) + 1)}, headers=gestora).status_code == 400
    assert cliente.post(url, json={"numero": "NC3", "valor": "0"}, headers=gestora).status_code == 422
    # NE com cancelamento não pode ser excluída
    assert cliente.delete(_url(contrato, f"/notas-empenho/{nota['id']}"), headers=gestora).status_code == 400
    # Cancelando todo o saldo de todas as NEs, medir segue; a ciência pede para assumir a falta de saldo
    for n in cliente.get(_url(contrato, "/notas-empenho"), headers=gestora).json():
        if Decimal(n["saldo"]) > 0:
            u = _url(contrato, f"/notas-empenho/{n['id']}/cancelamentos")
            assert cliente.post(u, json={"numero": f"NC-{n['numero']}", "valor": n["saldo"]}, headers=gestora).status_code == 201
    competencia = cliente.get(_url(contrato, "/competencias/identificador/2026-01"), headers=gestora).json()
    medicao = {"itens": [{"id": i["id"], "quantidade_medida": i["quantidade_prevista"]} for i in competencia["itens"]], "notas_empenho_ids": [nota["id"]]}
    r = cliente.put(_url(contrato, f"/competencias/{competencia['id']}/medicao"), json=medicao, headers=gestora)
    assert r.status_code == 200, r.text
    r = cliente.post(_url(contrato, f"/competencias/{competencia['id']}/medicao/ciencia"), headers=gestora)
    assert r.status_code == 409 and r.json()["codigo"] == "saldo_ne_insuficiente" and r.json()["disponivel"] == "0.00"


# --- MVP 3: execução ponta a ponta -------------------------------------------------------------

def test_requisitos_e_geracao_das_competencias(cliente, admin, equipe):
    """Pré-requisitos, geração idempotente das competências e bloqueio dos itens depois da geração."""
    # Sem previsão, NEs e checklist, faltam três pré-requisitos
    contrato, gestora, _ = equipe
    painel = cliente.get(_url(contrato, "/execucao"), headers=gestora).json()
    assert not painel["requisitos"]["prontos"] and len(painel["requisitos"]["pendencias"]) == 3
    r = cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora)
    assert r.status_code == 400 and "Complete a base do contrato" in r.json()["detalhe"]

    _preparar_execucao(cliente, contrato, gestora)
    painel = cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora).json()
    competencias = painel["grupos"][0]["competencias"]
    assert len(competencias) == 12
    assert [c["situacao"] for c in competencias[:4]] == ["disponivel", "disponivel", "pendente", "pendente"]
    # Idempotente
    assert len(cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora).json()["grupos"][0]["competencias"]) == 12

    # Itens bloqueados para quem não é SuperRoot
    # Tenta alterar o preço de um item depois da geração: só o SuperRoot pode
    detalhe = cliente.get(_url(contrato), headers=gestora).json()
    dados = {k: detalhe[k] for k in ("apelido", "objeto", "data_inicio", "vigencia_inicial_meses", "vigencia_maxima_meses", "periodicidade_meses",
                                     "mes_reajuste", "sei_gestao_numero", "sei_gestao_link", "sei_execucao_numero", "sei_execucao_link", "versao")}
    dados |= {"numero": detalhe["numero"], "empresa_id": detalhe["empresa"]["id"], "equipe": {"gestor": detalhe["equipe"][0]["usuario_id"],
              "fiscal_tecnico": detalhe["equipe"][1]["usuario_id"]}}
    dados["itens"] = [{k: i[k] for k in ("id", "descricao", "tipo", "calcula_pro_rata", "codigo_classe", "codigo_natureza_despesa", "codigo_siafisico",
                                         "codigo_catmat_catser", "quantidade_mensal", "valor_unitario")} for i in detalhe["itens"]]
    dados["itens"][1]["quantidade_total"] = "100"
    dados["itens"][0]["valor_unitario"] = "999.00"
    r = cliente.put(_url(contrato), json=dados, headers=gestora)
    assert r.status_code == 200, r.text  # equipe tem os mesmos poderes do SuperRoot, inclusive com a execução gerada


def test_competencia_da_medicao_ate_a_ordem_bancaria(cliente, admin, equipe):
    """Fluxo completo de uma competência (etapas 1, 3, 4, 5, 6 e 7) e a reabertura com estorno."""
    contrato, gestora, fiscal = equipe
    _preparar_execucao(cliente, contrato, gestora)
    cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora)
    notas = {n["numero"]: n["id"] for n in cliente.get(_url(contrato, "/notas-empenho"), headers=gestora).json()}
    ordem_notas = [notas["2026NE00001"], notas["2026NE00002"]]
    competencia = cliente.get(_url(contrato, "/competencias/identificador/2026-01"), headers=gestora).json()
    base = _url(contrato, f"/competencias/{competencia['id']}")
    assert competencia["etapas"] == ["medicao", "nota_fiscal", "retencao", "checklist", "cadin", "consolidado", "ordem_bancaria", "concluida"]
    assert [i["quantidade_prevista"] for i in competencia["itens"]] == ["2.0000", "10.0000"]

    # 1 Medição
    medicao = {"itens": [{"id": i["id"], "quantidade_medida": i["quantidade_prevista"]} for i in competencia["itens"]], "notas_empenho_ids": ordem_notas}
    r = cliente.put(f"{base}/medicao", json=medicao, headers=gestora)
    assert r.status_code == 200 and r.json()["total_medido"] == "2105.00" and r.json()["situacao"] == "em_andamento"
    # Sem nenhuma ciência, a conclusão é recusada; uma ciência já basta para avançar
    r = cliente.post(f"{base}/medicao/concluir", json=corpo_conclusao(f"{base}", ordem_notas), headers=gestora)
    assert r.status_code == 400 and "uma ciência" in r.json()["detalhe"]
    assert cliente.post(f"{base}/medicao/ciencia", headers=cabecalho(cliente, "externo")).status_code == 400  # usuário fora da equipe
    assert len(cliente.post(f"{base}/medicao/ciencia", headers=gestora).json()["ciencias"]) == 1
    r = cliente.post(f"{base}/medicao/concluir", json=corpo_conclusao(f"{base}", ordem_notas), headers=fiscal)
    assert r.status_code == 200, r.text
    detalhe = r.json()
    assert detalhe["etapa_atual"] == "nota_fiscal" and detalhe["memorias"][0]["versao"] == 1
    memoria = cliente.get(f"{base}/arquivos/{detalhe['memorias'][0]['arquivo']['anexo_id']}", headers=gestora)
    assert memoria.content[:5] == b"%PDF-"
    assert cliente.get(_url(contrato), headers=gestora).json()["itens"][1]["quantidade_executada"] == "10.0000"

    # 3 Nota fiscal: PDF + XML; número e valor vêm do XML
    sem_xml = cliente.post(f"{base}/nota-fiscal", data={"recebida_em": "2026-02-05", "prazo_pagamento_dias": "30", "notas": '[{"arquivo": 0}]'},
                           files=[("arquivos", ("nf.pdf", PDF, "application/pdf"))], headers=gestora)
    assert sem_xml.status_code == 400 and "XML" in sem_xml.json()["detalhe"]
    r = juntar_nf(cliente, base, gestora, "2105.00", "123")
    assert r.status_code == 200, r.text
    detalhe = r.json()
    assert detalhe["notas_fiscais"][0]["numero"] == "123" and detalhe["notas_fiscais"][0]["valor_bruto"] == "2105.00"
    assert detalhe["vencimento_pagamento"] == "2026-03-07" and detalhe["etapa_atual"] == "retencao"

    # 4 Retenção de tributos: soma acima do bruto e discriminação não conferida são recusadas
    assert conferir_retencao(cliente, base, gestora, {"ir": "3000"}).status_code == 400
    assert conferir_retencao(cliente, base, gestora, {"ir": "31.58"}, discriminacao=False).status_code == 400
    r = conferir_retencao(cliente, base, gestora, {"ir": "31.58"})
    assert r.status_code == 200, r.text
    detalhe = r.json()
    assert detalhe["notas_fiscais"][0]["valor_liquido"] == "2073.42" and detalhe["etapa_atual"] == "checklist"
    assert detalhe["retencao"]["por_nome"] and detalhe["retencao"]["pdf"]

    # 4 Checklist (o CADIN só abre depois dele)
    assert cliente.post(f"{base}/cadin", data={"possui_pendencia": "false"}, files={"certidao": ("c.pdf", PDF)}, headers=gestora).status_code == 400
    for documento in detalhe["documentos"]:
        r = cliente.post(f"{base}/checklist/{documento['id']}", files={"arquivo": ("d.pdf", PDF)}, headers=gestora)
    assert r.json()["etapa_atual"] == "cadin"

    # 5 CADIN: com pendência continua aberta; sem pendência conclui
    r = cliente.post(f"{base}/cadin", data={"possui_pendencia": "true"}, files={"certidao": ("c.pdf", PDF)}, headers=gestora)
    assert r.status_code == 400
    r = cliente.post(f"{base}/cadin", data={"possui_pendencia": "true", "pendencia": "Débito", "texto_notificacao": "Prezados"},
                     files={"certidao": ("c.pdf", PDF), "email": ("e.pdf", PDF)}, headers=gestora)
    assert r.json()["etapa_atual"] == "cadin"
    r = cliente.post(f"{base}/cadin", data={"possui_pendencia": "false"}, files={"certidao": ("c2.pdf", PDF)}, headers=gestora)
    assert r.json()["etapa_atual"] == "consolidado" and len(r.json()["consultas_cadin"]) == 2

    # 6 Consolidado e 7 OB
    r = cliente.post(f"{base}/consolidado", headers=gestora)
    assert r.status_code == 200, r.text
    assert r.json()["etapa_atual"] == "ordem_bancaria"
    consolidado = cliente.get(f"{base}/arquivos/{r.json()['consolidado']['anexo_id']}", headers=gestora)
    assert consolidado.content[:5] == b"%PDF-"
    # Ordem de execução, contracapas antes dos enviados, resumo por último e páginas numeradas em sequência
    paginas = PdfReader(BytesIO(consolidado.content)).pages
    textos = [" ".join(pg.extract_text().split()) for pg in paginas]
    assert all(f"Página {i} de {len(paginas)}" in texto for i, texto in enumerate(textos, start=1))
    # O índice é a primeira página, com um documento por linha, e a memória de cálculo vem logo depois dele
    assert "Índice do documento consolidado" in textos[0] and "Memória de cálculo" in textos[0]
    assert "Memória de cálculo" in textos[1] and "Resumo executivo" in textos[-1]
    # A Folha de autenticação vem antes do resumo executivo: código, hash da composição, o SHA-256 de cada documento incluído e como conferir
    folha = next(i for i, t in enumerate(textos) if "Folha de autenticação" in t and "Código de verificação" in t)
    assert folha < len(textos) - 1 and re.search(r"[0-9a-f]{64}", textos[folha])
    assert "Folha de autenticação" in textos[0]  # entra no índice
    # O consolidado enviado para verificação é reconhecido como o original
    verificacao = cliente.post("/api/contratos/verificar-documento", files={"arquivo": ("c.pdf", consolidado.content, "application/pdf")}, headers=gestora).json()
    assert verificacao["valido"] is True and verificacao["documento"]["tipo"] == "Documento consolidado da competência"
    ligacoes = [a.get_object() for a in paginas[0].get("/Annots", [])]
    assert len(ligacoes) >= 2 * 7 and all(a["/Subtype"] == "/Link" for a in ligacoes)
    # Contracapas ("Documento 2 de 8 · Nota fiscal"): a retenção é gerada pelo sistema e não tem contracapa
    etapas = [m.group(1) for texto in textos if (m := re.search(r"Documento \d+ de \d+ · (Nota fiscal|CADIN|Checklist)", texto))]
    assert etapas[0] == "Nota fiscal" and etapas.index("CADIN") < etapas.index("Checklist")
    # A contracapa diz quando e por quem o arquivo foi enviado
    assert any(re.search(r"Enviado em \d{2}/\d{2}/\d{4} \d{2}:\d{2} por \S+", texto) for texto in textos)
    # A memória de cálculo vai com a Folha de autenticação (código de verificação e quem deu ciência)
    assert any("Folha de autenticação" in texto and "Código de verificação" in texto for texto in textos)
    # Documentos gerados pelo sistema em paisagem
    assert float(paginas[0].mediabox.width) > float(paginas[0].mediabox.height)
    # Gerar novamente: todos que podem editar o contrato têm o mesmo direito (gestor e fiscal), não só o gestor
    assert cliente.get(base, headers=fiscal).json()["pode_gerar_consolidado_novamente"] is True
    assert cliente.post(f"{base}/consolidado", headers=fiscal).status_code == 200
    assert cliente.get(base, headers=gestora).json()["pode_gerar_consolidado_novamente"] is True
    assert cliente.post(f"{base}/consolidado", headers=gestora).status_code == 200
    r = cliente.post(f"{base}/ordem-bancaria", files={"arquivo": ("ob.pdf", PDF)}, headers=gestora)
    assert r.status_code == 200 and r.json()["situacao"] == "concluida"
    # Painel: o pagamento entra no mês da competência paga (01/2026), e não no mês em que a OB foi lançada
    meses = cliente.get("/api/contratos/painel", params={"exercicio": 2026}, headers=gestora).json()["execucao"]["meses"]
    pagos = {m["competencia"][:7]: m["pago"] for m in meses if Decimal(m["pago"])}
    assert list(pagos) == ["2026-01"]
    # Documentos Importantes: um "Pagamento MM/AAAA" com a OB/PD e o consolidado juntos, na data da juntada da OB
    pagamentos = cliente.get(_url(contrato, "/pagamentos"), headers=gestora).json()
    assert [p["titulo"] for p in pagamentos] == ["Pagamento 01/2026"]
    assert pagamentos[0]["ob"]["nome"] == "ob.pdf" and pagamentos[0]["consolidado"]["nome"].startswith("consolidado-") and pagamentos[0]["juntado_em"]
    baixado = cliente.get(f"{_url(contrato, '/competencias')}/{pagamentos[0]['competencia_id']}/arquivos/{pagamentos[0]['consolidado']['anexo_id']}", headers=gestora)
    assert baixado.status_code == 200 and baixado.content.startswith(b"%PDF")
    # Depois da OB, o SuperRoot ainda pode gerar novamente (a competência continua concluída)
    r = cliente.post(f"{base}/consolidado", headers=admin)
    assert r.status_code == 200 and r.json()["etapa_atual"] == "concluida"
    saldos = {n["numero"]: (n["saldo"], len(n["movimentos"])) for n in cliente.get(_url(contrato, "/notas-empenho"), headers=gestora).json()}
    assert saldos == {"2026NE00001": ("0.00", 1), "2026NE00002": ("48895.00", 1)}

    # Reabertura: qualquer integrante da equipe (como o SuperRoot); o débito vira estorno no extrato
    r = cliente.post(f"{base}/reabrir", json={"etapa": "consolidado", "justificativa": "OB errada"}, headers=gestora)
    assert r.status_code == 200 and r.json()["etapa_atual"] == "consolidado"
    notas_depois = cliente.get(_url(contrato, "/notas-empenho"), headers=gestora).json()
    assert all(n["saldo"] == n["valor_original"] for n in notas_depois)
    extrato = [m["tipo"] for n in notas_depois for m in n["movimentos"]]
    assert extrato.count("pagamento") == 2 and extrato.count("estorno") == 2


def test_falta_de_saldo_na_ne_so_pede_ciencia_ao_registrar_a_ciencia_da_medicao(cliente, admin, equipe):
    """Falta de saldo nas NEs (decisão de 2026-12-07): salvar e concluir seguem; cada ciência precisa assumir a falta;
    alguém da equipe pode preferir corrigir antes, o que cancela todas as ciências.

    Também: a competência futura fica pendente até "Liberar todas as competências"."""
    from tests.apoio_contratos import cientes_de_falta_de_saldo

    contrato, gestora, fiscal = equipe
    _preparar_execucao(cliente, contrato, gestora)
    cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora)
    notas = {n["numero"]: n["id"] for n in cliente.get(_url(contrato, "/notas-empenho"), headers=gestora).json()}
    competencia = cliente.get(_url(contrato, "/competencias/identificador/2026-01"), headers=gestora).json()
    base = _url(contrato, f"/competencias/{competencia['id']}")
    medicao = {"itens": [{"id": i["id"], "quantidade_medida": i["quantidade_prevista"]} for i in competencia["itens"]],
               "notas_empenho_ids": [notas["2026NE00001"]]}
    # Salvar não pergunta nada, mesmo com a NE de R$ 1.000,00 para R$ 2.105,00
    assert cliente.put(f"{base}/medicao", json=medicao, headers=gestora).status_code == 200
    # A ciência sem assumir a falta: 409 com os números do alerta, e nada é registrado
    r = cliente.post(f"{base}/medicao/ciencia", headers=gestora)
    assert r.status_code == 409, r.text
    alerta = r.json()
    assert alerta["codigo"] == "saldo_ne_insuficiente" and alerta["notas"] == ["2026NE00001"] and alerta["contrato"] == contrato["numero"]
    assert (alerta["necessario"], alerta["disponivel"], alerta["falta"], alerta["etapa"]) == ("2105.00", "1000.00", "1105.00", "ciência da medição")
    assert cliente.get(base, headers=gestora).json()["ciencias"] == []
    # Cada pessoa assume a falta na própria ciência
    assert cliente.post(f"{base}/medicao/ciencia", json={"ciente_falta_saldo": True}, headers=gestora).status_code == 200
    assert cliente.post(f"{base}/medicao/ciencia", headers=fiscal).status_code == 409
    assert cliente.post(f"{base}/medicao/ciencia", json={"ciente_falta_saldo": True}, headers=fiscal).status_code == 200
    assert len(cliente.get(base, headers=gestora).json()["ciencias"]) == 2
    assert [c["etapa"] for c in cientes_de_falta_de_saldo(contrato["id"])] == ["ciência da medição", "ciência da medição"]
    # Corrigir antes: quem não é da equipe não pode; da equipe, cancela todas as ciências
    assert cliente.post(f"{base}/medicao/ciencias/cancelar", headers=cabecalho(cliente, "externo")).status_code == 403
    r = cliente.post(f"{base}/medicao/ciencias/cancelar", headers=fiscal)
    assert r.status_code == 200 and r.json()["ciencias"] == []
    # Corrigido (NE com saldo): a ciência volta a ser registrada sem alerta, e concluir segue
    medicao["notas_empenho_ids"] = [notas["2026NE00002"]]
    assert cliente.put(f"{base}/medicao", json=medicao, headers=gestora).status_code == 200
    assert cliente.post(f"{base}/medicao/ciencia", headers=gestora).status_code == 200
    r = cliente.post(f"{base}/medicao/concluir", json=corpo_conclusao(base, [notas["2026NE00002"]]), headers=gestora)
    assert r.status_code == 200, r.text
    assert len(cientes_de_falta_de_saldo(contrato["id"])) == 2  # nenhuma ciência nova de falta
    futura = cliente.get(_url(contrato, "/competencias/identificador/2026-04"), headers=gestora).json()
    assert futura["situacao"] == "pendente" and not futura["liberada"]
    # "Liberar todas as competências" tira a trava do fim do período
    import uuid

    from app.core.banco import FabricaSessao
    from app.models.contratos import Contrato

    with FabricaSessao() as sessao:
        sessao.get(Contrato, uuid.UUID(contrato["id"])).liberar_todas_competencias = True
        sessao.commit()
    assert cliente.get(_url(contrato, "/competencias/identificador/2026-04"), headers=gestora).json()["liberada"] is True


# --- MVP 4: avaliação ---------------------------------------------------------------------------

# Formulário de avaliação usado nos testes: escala 0/5/10 e três faixas de liberação
FORMULARIO = {
    "nome": "Qualidade",
    "definicao": {
        "escala": [{"valor": "0", "legenda": "Ruim"}, {"valor": "5", "legenda": "Regular"}, {"valor": "10", "legenda": "Ótimo"}],
        "faixas": [{"minimo": "0", "maximo": "6.99", "percentual": "70"}, {"minimo": "7", "maximo": "9.99", "percentual": "90"},
                   {"minimo": "10", "percentual": "100"}],
        "grupos": [{"nome": "Execução", "itens": [{"nome": "Pontualidade", "peso": "50"}, {"nome": "Limpeza", "peso": "50"}]}],
    },
}


def test_avaliacao_libera_pagamento_pela_faixa(cliente, admin, equipe):
    """Etapa 2: justificativas, nota final, % liberado, ateste, PDF e uma única reconsideração."""
    # Formulário com pesos que não somam 100% é recusado
    contrato, gestora, fiscal = equipe
    _preparar_execucao(cliente, contrato, gestora)
    ruim = {**FORMULARIO, "definicao": {**FORMULARIO["definicao"], "grupos": [{"nome": "G", "itens": [{"nome": "A", "peso": "60"}]}]}}
    assert cliente.post(_url(contrato, "/formularios"), json=ruim, headers=gestora).status_code == 422
    formularios = cliente.post(_url(contrato, "/formularios"), json=FORMULARIO, headers=gestora).json()
    cliente.post(_url(contrato, f"/formularios/{formularios[0]['id']}/ativar"), headers=gestora)
    cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora)
    notas = [n["id"] for n in cliente.get(_url(contrato, "/notas-empenho"), headers=gestora).json()]
    competencia = cliente.get(_url(contrato, "/competencias/identificador/2026-01"), headers=gestora).json()
    assert "avaliacao" in competencia["etapas"]
    base = _url(contrato, f"/competencias/{competencia['id']}")
    medicao = {"itens": [{"id": i["id"], "quantidade_medida": i["quantidade_prevista"]} for i in competencia["itens"]], "notas_empenho_ids": notas}
    cliente.put(f"{base}/medicao", json=medicao, headers=gestora)
    cliente.post(f"{base}/medicao/ciencia", headers=gestora)
    cliente.post(f"{base}/medicao/ciencia", headers=fiscal)
    assert cliente.post(f"{base}/medicao/concluir", json=corpo_conclusao(f"{base}", notas), headers=gestora).json()["etapa_atual"] == "avaliacao"

    itens = [i["id"] for g in cliente.get(base, headers=gestora).json()["avaliacao"]["definicao"]["grupos"] for i in g["itens"]]
    sem_justificativa = {"respostas": [{"item_id": itens[0], "nota": "5"}, {"item_id": itens[1], "nota": "10"}]}
    assert cliente.put(f"{base}/avaliacao/inicial", json=sem_justificativa, headers=fiscal).status_code == 400
    inicial = {"respostas": [{"item_id": itens[0], "nota": "5", "justificativa": "Atrasos"}, {"item_id": itens[1], "nota": "10"}]}
    r = cliente.put(f"{base}/avaliacao/inicial", json=inicial, headers=fiscal)
    assert r.status_code == 200 and r.json()["avaliacao"]["precisa_avaliacao_gestor"] is True
    # Com nota abaixo da máxima, a ciência no ateste espera a avaliação do gestor
    assert cliente.post(f"{base}/avaliacao/ciencia", headers=gestora).status_code == 400
    gestor = {"respostas": [{"item_id": itens[0], "nota": "5", "justificativa": "Confirmo"}, {"item_id": itens[1], "nota": "10"}], "complemento": "Ok"}
    r = cliente.put(f"{base}/avaliacao/gestor", json=gestor, headers=gestora).json()
    assert r["avaliacao"]["nota_final"] == "7.50" and r["percentual_autorizado"] == "90.00" and r["valor_autorizado"] == "1894.50"

    # Ateste: ciências da equipe, como na medição (sem indicar assinantes); uma já libera o PDF
    assert cliente.post(f"{base}/avaliacao/pdf", headers=gestora).status_code == 400
    assert cliente.post(f"{base}/avaliacao/ciencia", headers=cabecalho(cliente, "externo")).status_code == 400  # usuário fora da equipe
    ciencias = cliente.post(f"{base}/avaliacao/ciencia", headers=gestora).json()["avaliacao"]["ciencias"]
    assert [(c["nome"], c["papel"]) for c in ciencias] == [(ciencias[0]["nome"], "gestor")]
    # Repetir a ciência não duplica
    assert len(cliente.post(f"{base}/avaliacao/ciencia", headers=gestora).json()["avaliacao"]["ciencias"]) == 1
    assert cliente.post(f"{base}/avaliacao/pdf", headers=gestora).json()["avaliacao"]["pdf_gerado"] is not None
    r = cliente.post(f"{base}/avaliacao/assinada", files={"arquivo": ("assinada.pdf", PDF)}, headers=gestora)
    assert r.json()["etapa_atual"] == "nota_fiscal"

    # Reconsideração: uma única vez
    r = cliente.post(f"{base}/avaliacao/reconsideracao", files={"arquivo": ("j.pdf", PDF)}, headers=gestora)
    assert r.status_code == 200 and r.json()["etapa_atual"] == "avaliacao"
    cliente.post(f"{base}/avaliacao/ciencia", headers=gestora)
    cliente.post(f"{base}/avaliacao/ciencia", headers=fiscal)
    cliente.post(f"{base}/avaliacao/pdf", headers=gestora)
    cliente.post(f"{base}/avaliacao/assinada", files={"arquivo": ("assinada.pdf", PDF)}, headers=gestora)
    r = cliente.post(f"{base}/avaliacao/reconsideracao", files={"arquivo": ("j.pdf", PDF)}, headers=gestora)
    assert r.status_code == 400 and "já foi utilizada" in r.json()["detalhe"]


def test_modelos_globais(cliente, admin, equipe):
    """Só o SuperRoot cria modelos globais; qualquer um com leitura os lista."""
    _, gestora, _ = equipe
    modelo = {"tipo": "checklist", "nome": "Padrão SPI", "itens": [{"nome": "Folha"}, {"nome": "FGTS", "observacao": "Guia"}]}
    assert cliente.post("/api/contratos/modelos", json=modelo, headers=gestora).status_code == 403
    r = cliente.post("/api/contratos/modelos", json=modelo, headers=admin)
    assert r.status_code == 201 and r.json()["conteudo"]["itens"][1]["observacao"] == "Guia"
    assert cliente.post("/api/contratos/modelos", json={**FORMULARIO, "tipo": "formulario"}, headers=admin).status_code == 201
    assert [m["tipo"] for m in cliente.get("/api/contratos/modelos", headers=gestora).json()] == ["checklist", "formulario"]


def test_checklist_com_documentos_obrigatorios_e_opcionais(cliente, admin, equipe):
    """Documentos obrigatórios bloqueiam a conclusão do checklist; os opcionais não."""
    contrato, gestora, fiscal = equipe
    _preparar_execucao(cliente, contrato, gestora)
    itens = [{"nome": "Folha de pagamento", "obrigatorio": True}, {"nome": "Relatório fotográfico", "obrigatorio": False}]
    checklists = cliente.post(_url(contrato, "/checklists"), json={"nome": "Com opcionais", "itens": itens}, headers=gestora).json()
    novo = next(c for c in checklists if c["nome"] == "Com opcionais")
    assert [i["obrigatorio"] for i in novo["itens"]] == [True, False]
    # Versões antigas (sem a opção) continuam com todos os documentos obrigatórios
    assert all(i["obrigatorio"] for c in checklists if c["nome"] == "Mensal" for i in c["itens"])
    duplicado = cliente.post(_url(contrato, f"/checklists/{novo['id']}/duplicar"), headers=gestora).json()[0]
    assert [i["obrigatorio"] for i in duplicado["itens"]] == [True, False]
    cliente.post(_url(contrato, f"/checklists/{novo['id']}/ativar"), headers=gestora)
    cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora)

    notas = [n["id"] for n in cliente.get(_url(contrato, "/notas-empenho"), headers=gestora).json()]
    competencia = cliente.get(_url(contrato, "/competencias/identificador/2026-01"), headers=gestora).json()
    base = _url(contrato, f"/competencias/{competencia['id']}")
    medicao = {"itens": [{"id": i["id"], "quantidade_medida": i["quantidade_prevista"]} for i in competencia["itens"]], "notas_empenho_ids": notas}
    cliente.put(f"{base}/medicao", json=medicao, headers=gestora)
    cliente.post(f"{base}/medicao/ciencia", headers=gestora)
    cliente.post(f"{base}/medicao/ciencia", headers=fiscal)
    cliente.post(f"{base}/medicao/concluir", json=corpo_conclusao(f"{base}", notas), headers=gestora)
    assert juntar_nf(cliente, base, gestora, "2105.00").status_code == 200
    assert conferir_retencao(cliente, base, gestora).status_code == 200
    detalhe = cliente.get(base, headers=gestora).json()
    assert detalhe["etapa_atual"] == "checklist"
    assert [(d["nome"], d["obrigatorio"]) for d in detalhe["documentos"]] == [("Folha de pagamento", True), ("Relatório fotográfico", False)]

    r = cliente.post(f"{base}/checklist/concluir", headers=gestora)
    assert r.status_code == 400 and "Folha de pagamento" in r.json()["detalhe"]
    obrigatorio = detalhe["documentos"][0]["id"]
    detalhe = cliente.post(f"{base}/checklist/{obrigatorio}", files={"arquivo": ("f.pdf", PDF)}, headers=gestora).json()
    # O opcional ainda está sem anexo: a etapa espera a conclusão manual
    assert detalhe["etapa_atual"] == "checklist"
    r = cliente.post(f"{base}/checklist/concluir", headers=gestora)
    assert r.status_code == 200 and r.json()["etapa_atual"] == "cadin"
    assert cliente.post(f"{base}/cadin", data={"possui_pendencia": "false"}, files={"certidao": ("c.pdf", PDF)}, headers=gestora).json()["etapa_atual"] == "consolidado"
    consolidado = cliente.post(f"{base}/consolidado", headers=gestora)
    assert consolidado.status_code == 200
    # Opcional sem anexo não é citado no consolidado (nem no índice, nem como "Não anexado" no resumo); o anexado é
    pdf = cliente.get(f"{base}/arquivos/{consolidado.json()['consolidado']['anexo_id']}", headers=gestora).content
    texto = " ".join(p.extract_text() for p in PdfReader(BytesIO(pdf)).pages)
    assert "Folha de pagamento" in texto and "Relatório fotográfico" not in texto and "Não anexado" not in texto


def test_formulario_inativo_pode_ser_excluido_e_o_ativo_nao(cliente, admin, equipe):
    """Versões inativas do formulário e do checklist saem da lista (exclusão lógica); a ativa não pode ser excluída."""
    contrato, gestora, _ = equipe
    _preparar_execucao(cliente, contrato, gestora)
    v1 = cliente.post(_url(contrato, "/formularios"), json=FORMULARIO, headers=gestora).json()[0]
    cliente.post(_url(contrato, f"/formularios/{v1['id']}/ativar"), headers=gestora)
    v2 = next(f for f in cliente.post(_url(contrato, f"/formularios/{v1['id']}/duplicar"), headers=gestora).json() if not f["ativo"])
    r = cliente.delete(_url(contrato, f"/formularios/{v1['id']}"), headers=gestora)
    assert r.status_code == 400 and "ativo" in r.json()["detalhe"]
    r = cliente.delete(_url(contrato, f"/formularios/{v2['id']}"), headers=gestora)
    assert r.status_code == 200 and [f["id"] for f in r.json()] == [v1["id"]]
    assert cliente.delete(_url(contrato, f"/formularios/{v2['id']}"), headers=gestora).status_code == 404
    # A numeração das versões continua crescendo (não reaproveita a excluída)
    v3 = cliente.post(_url(contrato, f"/formularios/{v1['id']}/duplicar"), headers=gestora).json()[0]
    assert v3["versao"] == v2["versao"] + 1
    # Checklist: a mesma regra (inativo sai, ativo não)
    checklists = cliente.get(_url(contrato, "/checklists"), headers=gestora).json()
    ativo = next(c for c in checklists if c["ativo"])
    assert cliente.delete(_url(contrato, f"/checklists/{ativo['id']}"), headers=gestora).status_code == 400
    novo = next(c for c in cliente.post(_url(contrato, f"/checklists/{ativo['id']}/duplicar"), headers=gestora).json() if not c["ativo"])
    assert cliente.delete(_url(contrato, f"/checklists/{novo['id']}"), headers=gestora).status_code == 200


def test_correcao_de_itens_aprovada_pela_equipe_sincroniza_so_as_competencias_abertas(cliente, admin, equipe):
    """Gestora propõe e o resto da equipe vota (decisão de 2026-11-30, votação coletiva); aplicada, as abertas seguem o
    cadastro (preservando o medido) e as ciências são invalidadas. Uma reprovação cancela na hora."""
    contrato, gestora, fiscal = equipe
    _preparar_execucao(cliente, contrato, gestora)
    cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora)
    item = next(i for i in contrato["itens"] if i["tipo"] == "continuo")
    assert cliente.get(_url(contrato, "/itens/correcoes"), headers=gestora).json()["pode_propor"] is True
    assert cliente.get(_url(contrato, "/itens/correcoes"), headers=fiscal).json()["pode_propor"] is True

    # Competência aberta com medição salva e ciências
    notas = [n["id"] for n in cliente.get(_url(contrato, "/notas-empenho"), headers=gestora).json()]
    competencia = cliente.get(_url(contrato, "/competencias/identificador/2026-01"), headers=gestora).json()
    base = _url(contrato, f"/competencias/{competencia['id']}")
    medicao = {"itens": [{"id": i["id"], "quantidade_medida": i["quantidade_prevista"]} for i in competencia["itens"]], "notas_empenho_ids": notas}
    assert cliente.put(f"{base}/medicao", json=medicao, headers=gestora).status_code == 200
    cliente.post(f"{base}/medicao/ciencia", headers=gestora)
    cliente.post(f"{base}/medicao/ciencia", headers=fiscal)
    antes = cliente.get(base, headers=gestora).json()
    assert len(antes["ciencias"]) == 2
    medido = {i["descricao"]: i["quantidade_medida"] for i in antes["itens"]}

    novo_preco = str(Decimal(item["valor_unitario"]) + Decimal("1.0000"))
    corpo = {"justificativa": "Preço digitado errado no cadastro do contrato.", "itens": [{"id": item["id"], "valor_unitario": novo_preco}]}
    # Fiscal não propõe; justificativa curta e valor sem mudança são recusados
    assert cliente.post(_url(contrato, "/itens/correcoes"), json={**corpo, "justificativa": "curta"}, headers=gestora).status_code == 422
    assert cliente.post(_url(contrato, "/itens/correcoes"), json={**corpo, "itens": [{"id": item["id"], "valor_unitario": item["valor_unitario"]}]}, headers=gestora).status_code == 400
    # A prévia não grava nada
    previa = cliente.post(_url(contrato, "/itens/correcoes/previa"), json=corpo, headers=gestora)
    assert previa.status_code == 200 and previa.json()["competencias_abertas"] and Decimal(previa.json()["variacao_total"]) > 0
    assert cliente.get(_url(contrato), headers=gestora).json()["itens"][0]["valor_unitario"] == contrato["itens"][0]["valor_unitario"]

    proposta = cliente.post(_url(contrato, "/itens/correcoes"), json=corpo, headers=gestora)
    assert proposta.status_code == 201, proposta.text
    cid = proposta.json()["id"]
    assert proposta.json()["situacao"] == "pendente" and proposta.json()["pode_votar"] is False
    aprovo = {"decisao": "aprovado", "justificativa": "Conferi o preço no contrato assinado."}
    # O autor não vota na própria proposta; o fiscal (o resto da equipe) vê que pode votar
    assert cliente.post(_url(contrato, f"/itens/correcoes/{cid}/votar"), json=aprovo, headers=gestora).status_code == 403
    assert next(c for c in cliente.get(_url(contrato, "/itens/correcoes"), headers=fiscal).json()["itens"] if c["id"] == cid)["pode_votar"] is True
    # Voto exige justificativa
    assert cliente.post(_url(contrato, f"/itens/correcoes/{cid}/votar"), json={**aprovo, "justificativa": "ok"}, headers=fiscal).status_code == 422
    # Equipe = gestora (autora) + fiscal: o voto do fiscal completa o quórum e aplica
    r = cliente.post(_url(contrato, f"/itens/correcoes/{cid}/votar"), json=aprovo, headers=fiscal)
    assert r.status_code == 200 and r.json()["situacao"] == "aplicada" and r.json()["decidido_por_nome"]
    assert cliente.post(_url(contrato, f"/itens/correcoes/{cid}/votar"), json=aprovo, headers=fiscal).status_code == 409  # já decidida

    # Cadastro mudou; a competência aberta seguiu o cadastro, preservou o medido e perdeu as ciências
    assert next(i for i in cliente.get(_url(contrato), headers=gestora).json()["itens"] if i["id"] == item["id"])["valor_unitario"] == novo_preco
    depois = cliente.get(base, headers=gestora).json()
    linha = next(i for i in depois["itens"] if i["descricao"] == item["descricao"])
    assert linha["valor_unitario"] == novo_preco and {i["descricao"]: i["quantidade_medida"] for i in depois["itens"]} == medido
    assert depois["ciencias"] == []
    historico = cliente.get(_url(contrato, "/itens/historico"), headers=gestora).json()
    assert historico[0]["campos"]["valor_unitario"]["para"] and historico[0]["versao_cadastro"] == 2

    # Reprovar e cancelar
    outra = cliente.post(_url(contrato, "/itens/correcoes"), json={"justificativa": "Outro ajuste de preço, só para testar a recusa.", "itens": [{"id": item["id"], "valor_unitario": "99.0000"}]}, headers=gestora).json()
    reprovo = {"decisao": "reprovado", "justificativa": "Não procede: o preço do cadastro está certo."}
    assert cliente.post(_url(contrato, f"/itens/correcoes/{outra['id']}/votar"), json=reprovo, headers=gestora).status_code == 403
    r = cliente.post(_url(contrato, f"/itens/correcoes/{outra['id']}/votar"), json=reprovo, headers=fiscal)
    assert r.status_code == 200 and r.json()["situacao"] == "cancelada" and r.json()["motivo_decisao"] == reprovo["justificativa"]
    ultima = cliente.post(_url(contrato, "/itens/correcoes"), json={"justificativa": "Mais um ajuste de preço apenas para cancelar.", "itens": [{"id": item["id"], "valor_unitario": "98.0000"}]}, headers=gestora).json()
    # Equipe, criador e SuperRoot têm os mesmos poderes: qualquer um deles cancela a proposta
    assert cliente.post(_url(contrato, f"/itens/correcoes/{ultima['id']}/cancelar"), headers=fiscal).json()["situacao"] == "cancelada"


def test_checklist_lista_obrigatorios_primeiro_e_opcionais_por_ultimo(cliente, admin, equipe):
    """Mesmo cadastrados fora de ordem, os obrigatórios vêm primeiro (no checklist e na competência); a ordem original vale dentro de cada grupo."""
    contrato, gestora, _ = equipe
    _preparar_execucao(cliente, contrato, gestora)
    itens = [{"nome": "Opcional 1", "obrigatorio": False}, {"nome": "Obrigatório 1"}, {"nome": "Opcional 2", "obrigatorio": False}, {"nome": "Obrigatório 2"}]
    checklists = cliente.post(_url(contrato, "/checklists"), json={"nome": "Misto", "itens": itens}, headers=gestora).json()
    novo = next(c for c in checklists if c["nome"] == "Misto")
    assert [i["nome"] for i in novo["itens"]] == ["Obrigatório 1", "Obrigatório 2", "Opcional 1", "Opcional 2"]
    cliente.post(_url(contrato, f"/checklists/{novo['id']}/ativar"), headers=gestora)
    cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora)
    # A competência só copia o checklist ao iniciar a etapa (ao concluir a nota fiscal): ao gerar, nada é copiado
    competencia = cliente.get(_url(contrato, "/competencias/identificador/2026-01"), headers=gestora).json()
    assert competencia["documentos"] == []
    outro = cliente.post(_url(contrato, "/checklists"), json={"nome": "Outro", "itens": [{"nome": "Obrigatório 1"}, {"nome": "Novo", "obrigatorio": False}]}, headers=gestora).json()
    outro = next(c for c in outro if c["nome"] == "Outro")
    r = cliente.post(_url(contrato, f"/checklists/{outro['id']}/ativar"), headers=gestora)
    assert r.status_code == 200, r.text
    # Trocar o checklist ativo não toca nas competências que ainda não iniciaram a etapa
    competencia = cliente.get(_url(contrato, "/competencias/identificador/2026-01"), headers=gestora).json()
    assert competencia["documentos"] == []


def test_documento_com_validade_e_reaproveitado_na_competencia_seguinte(cliente, admin, equipe):
    """Documento com validade exige a data no envio e, ao concluir o checklist, passa para a competência seguinte se ainda valer no fim do período dela."""
    contrato, gestora, fiscal = equipe
    _preparar_execucao(cliente, contrato, gestora)
    itens = [{"nome": "Certidão A", "com_validade": True}, {"nome": "Certidão B", "com_validade": True}, {"nome": "Folha"}]
    checklists = cliente.post(_url(contrato, "/checklists"), json={"nome": "Com validade", "itens": itens}, headers=gestora).json()
    novo = next(c for c in checklists if c["nome"] == "Com validade")
    assert [i["com_validade"] for i in novo["itens"]] == [True, True, False]
    assert [i["com_validade"] for i in cliente.post(_url(contrato, f"/checklists/{novo['id']}/duplicar"), headers=gestora).json()[0]["itens"]] == [True, True, False]
    cliente.post(_url(contrato, f"/checklists/{novo['id']}/ativar"), headers=gestora)
    cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora)

    notas = [n["id"] for n in cliente.get(_url(contrato, "/notas-empenho"), headers=gestora).json()]
    competencia = cliente.get(_url(contrato, "/competencias/identificador/2026-01"), headers=gestora).json()
    base = _url(contrato, f"/competencias/{competencia['id']}")
    medicao = {"itens": [{"id": i["id"], "quantidade_medida": i["quantidade_prevista"]} for i in competencia["itens"]], "notas_empenho_ids": notas}
    cliente.put(f"{base}/medicao", json=medicao, headers=gestora)
    cliente.post(f"{base}/medicao/ciencia", headers=gestora)
    cliente.post(f"{base}/medicao/ciencia", headers=fiscal)
    cliente.post(f"{base}/medicao/concluir", json=corpo_conclusao(f"{base}", notas), headers=gestora)
    assert juntar_nf(cliente, base, gestora, "2105.00").status_code == 200
    assert conferir_retencao(cliente, base, gestora).status_code == 200
    detalhe = cliente.get(base, headers=gestora).json()
    docs = {d["nome"]: d for d in detalhe["documentos"]}
    assert docs["Certidão A"]["com_validade"] and not docs["Folha"]["com_validade"]

    # A validade é obrigatória no documento com validade
    r = cliente.post(f"{base}/checklist/{docs['Certidão A']['id']}", files={"arquivo": ("a.pdf", PDF)}, headers=gestora)
    assert r.status_code == 400 and "válido" in r.json()["detalhe"]
    # A fecha o último dia de fevereiro (cobre o período da competência seguinte); B vence um dia antes
    for nome, validade in (("Certidão A", "2026-02-28"), ("Certidão B", "2026-02-27")):
        r = cliente.post(f"{base}/checklist/{docs[nome]['id']}", files={"arquivo": ("x.pdf", PDF)}, data={"validade": validade}, headers=gestora)
        assert r.status_code == 200, r.text
    detalhe = cliente.post(f"{base}/checklist/{docs['Folha']['id']}", files={"arquivo": ("f.pdf", PDF)}, headers=gestora).json()
    assert detalhe["etapa_atual"] == "cadin"  # todos anexados: conclui sozinha e libera o CADIN
    assert cliente.post(f"{base}/cadin", data={"possui_pendencia": "false"}, files={"certidao": ("c.pdf", PDF)}, headers=gestora).json()["etapa_atual"] == "consolidado"

    # A seguinte ainda não copiou o checklist (a etapa dela não começou): nada a reaproveitar até lá
    seguinte = cliente.get(_url(contrato, "/competencias/identificador/2026-02"), headers=gestora).json()
    assert seguinte["documentos"] == []
    # Ao concluir a nota fiscal da seguinte, ela copia o checklist ativo e traz os documentos ainda válidos da anterior
    base2 = _url(contrato, f"/competencias/{seguinte['id']}")
    medicao2 = {"itens": [{"id": i["id"], "quantidade_medida": i["quantidade_prevista"]} for i in seguinte["itens"]], "notas_empenho_ids": notas}
    cliente.put(f"{base2}/medicao", json=medicao2, headers=gestora)
    cliente.post(f"{base2}/medicao/ciencia", headers=gestora)
    cliente.post(f"{base2}/medicao/concluir", json=corpo_conclusao(f"{base2}", notas), headers=gestora)
    r = juntar_nf(cliente, base2, gestora, "2105.00", numero="2")
    assert r.status_code == 200, r.text
    seguinte = cliente.get(base2, headers=gestora).json()
    por_nome = {d["nome"]: d for d in seguinte["documentos"]}
    assert por_nome["Certidão A"]["arquivo"] is not None and por_nome["Certidão A"]["validade_ate"] == "2026-02-28" and por_nome["Certidão A"]["reaproveitado_de"] == "2026-01-01"
    assert por_nome["Certidão B"]["arquivo"] is None and por_nome["Folha"]["arquivo"] is None
    assert seguinte["etapa_atual"] != "consolidado"  # reaproveitar não conclui o checklist da seguinte
    # A terceira competência ainda não começou a etapa: sem documentos
    assert cliente.get(_url(contrato, "/competencias/identificador/2026-03"), headers=gestora).json()["documentos"] == []


def test_avaliacao_toda_na_maxima_dispensa_o_gestor(cliente, admin, equipe):
    """Notas iniciais todas na máxima: sem avaliação do gestor, a nota inicial vale e a ciência já pode ser dada."""
    contrato, gestora, fiscal = equipe
    _preparar_execucao(cliente, contrato, gestora)
    formularios = cliente.post(_url(contrato, "/formularios"), json=FORMULARIO, headers=gestora).json()
    cliente.post(_url(contrato, f"/formularios/{formularios[0]['id']}/ativar"), headers=gestora)
    cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora)
    notas = [n["id"] for n in cliente.get(_url(contrato, "/notas-empenho"), headers=gestora).json()]
    competencia = cliente.get(_url(contrato, "/competencias/identificador/2026-01"), headers=gestora).json()
    base = _url(contrato, f"/competencias/{competencia['id']}")
    medicao = {"itens": [{"id": i["id"], "quantidade_medida": i["quantidade_prevista"]} for i in competencia["itens"]], "notas_empenho_ids": notas}
    cliente.put(f"{base}/medicao", json=medicao, headers=gestora)
    cliente.post(f"{base}/medicao/ciencia", headers=gestora)
    assert cliente.post(f"{base}/medicao/concluir", json=corpo_conclusao(f"{base}", notas), headers=gestora).json()["etapa_atual"] == "avaliacao"

    itens = [i["id"] for g in cliente.get(base, headers=gestora).json()["avaliacao"]["definicao"]["grupos"] for i in g["itens"]]
    maxima = {"respostas": [{"item_id": i, "nota": "10"} for i in itens]}
    r = cliente.put(f"{base}/avaliacao/inicial", json=maxima, headers=fiscal).json()
    assert r["avaliacao"]["precisa_avaliacao_gestor"] is False and r["avaliacao"]["nota_final"] == "10.00"
    gestor = {"respostas": [{"item_id": i, "nota": "10"} for i in itens], "complemento": ""}
    r = cliente.put(f"{base}/avaliacao/gestor", json=gestor, headers=gestora)
    assert r.status_code == 400 and "não é necessária" in r.json()["detalhe"]
    # A ciência vem direto depois da avaliação inicial
    r = cliente.post(f"{base}/avaliacao/ciencia", headers=fiscal)
    assert r.status_code == 200 and len(r.json()["avaliacao"]["ciencias"]) == 1
    # Mudar as notas apaga as ciências e, com nota abaixo da máxima, volta a exigir o gestor
    inicial = {"respostas": [{"item_id": itens[0], "nota": "5", "justificativa": "Atrasos"}, {"item_id": itens[1], "nota": "10"}]}
    r = cliente.put(f"{base}/avaliacao/inicial", json=inicial, headers=fiscal).json()
    assert r["avaliacao"]["precisa_avaliacao_gestor"] is True and r["avaliacao"]["ciencias"] == []
    assert cliente.post(f"{base}/avaliacao/ciencia", headers=fiscal).status_code == 400


def _medir_ate_concluir(cliente, contrato, gestora, fiscal, concluir=True):
    """Mede e (se pedido) conclui a medição de 2026-01; devolve (url base, notas de empenho)."""
    notas = [n["id"] for n in cliente.get(_url(contrato, "/notas-empenho"), headers=gestora).json()]
    competencia = cliente.get(_url(contrato, "/competencias/identificador/2026-01"), headers=gestora).json()
    base = _url(contrato, f"/competencias/{competencia['id']}")
    medicao = {"itens": [{"id": i["id"], "quantidade_medida": i["quantidade_prevista"]} for i in competencia["itens"]], "notas_empenho_ids": notas}
    cliente.put(f"{base}/medicao", json=medicao, headers=gestora)
    cliente.post(f"{base}/medicao/ciencia", headers=gestora)
    if concluir:
        assert cliente.post(f"{base}/medicao/concluir", json=corpo_conclusao(f"{base}", notas), headers=gestora).status_code == 200
    return base, notas


def _formulario_com_faixa(percentual: str) -> dict:
    return {**FORMULARIO, "definicao": {**FORMULARIO["definicao"], "faixas": [{"minimo": "0", "percentual": percentual}]}}


def test_avaliacao_copia_o_formulario_ativo_ao_concluir_a_medicao(cliente, admin, equipe):
    """Gerar não copia o formulário: a avaliação nasce ao concluir a medição, com a versão ativa naquele momento, e fica congelada."""
    contrato, gestora, fiscal = equipe
    _preparar_execucao(cliente, contrato, gestora)
    v1 = cliente.post(_url(contrato, "/formularios"), json=FORMULARIO, headers=gestora).json()[0]
    cliente.post(_url(contrato, f"/formularios/{v1['id']}/ativar"), headers=gestora)
    cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora)
    base, notas = _medir_ate_concluir(cliente, contrato, gestora, fiscal, concluir=False)
    antes = cliente.get(base, headers=gestora).json()
    assert antes["avaliacao"] is None and "avaliacao" in antes["etapas"]

    # Versão nova ativada antes de concluir a medição: é ela que a avaliação copia
    v2 = cliente.post(_url(contrato, "/formularios"), json=_formulario_com_faixa("50"), headers=gestora).json()[0]
    assert cliente.post(_url(contrato, f"/formularios/{v2['id']}/ativar"), headers=gestora).status_code == 200
    assert cliente.post(f"{base}/medicao/concluir", json=corpo_conclusao(f"{base}", notas), headers=gestora).status_code == 200
    depois = cliente.get(base, headers=gestora).json()
    assert depois["etapa_atual"] == "avaliacao" and depois["avaliacao"]["definicao"]["faixas"] == v2["definicao"]["faixas"]

    # Ativar outra versão depois não altera a avaliação já copiada
    cliente.post(_url(contrato, f"/formularios/{v1['id']}/ativar"), headers=gestora)
    assert cliente.get(base, headers=gestora).json()["avaliacao"]["definicao"]["faixas"] == v2["definicao"]["faixas"]


def test_reabrir_medicao_descarta_a_avaliacao_e_copia_o_ativo_ao_concluir_de_novo(cliente, admin, equipe):
    """Reabrir a medição mantém a medição e apaga a avaliação; ao concluir de novo, ela copia o formulário ativo da hora."""
    contrato, gestora, fiscal = equipe
    _preparar_execucao(cliente, contrato, gestora)
    v1 = cliente.post(_url(contrato, "/formularios"), json=FORMULARIO, headers=gestora).json()[0]
    cliente.post(_url(contrato, f"/formularios/{v1['id']}/ativar"), headers=gestora)
    cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora)
    base, notas = _medir_ate_concluir(cliente, contrato, gestora, fiscal)
    itens = [i["id"] for g in cliente.get(base, headers=gestora).json()["avaliacao"]["definicao"]["grupos"] for i in g["itens"]]
    inicial = {"respostas": [{"item_id": itens[0], "nota": "5", "justificativa": "Atrasos"}, {"item_id": itens[1], "nota": "10"}]}
    assert cliente.put(f"{base}/avaliacao/inicial", json=inicial, headers=fiscal).status_code == 200

    v2 = cliente.post(_url(contrato, "/formularios"), json=_formulario_com_faixa("50"), headers=gestora).json()[0]
    cliente.post(_url(contrato, f"/formularios/{v2['id']}/ativar"), headers=gestora)
    r = cliente.post(f"{base}/reabrir", json={"etapa": "medicao", "justificativa": "Teste"}, headers=gestora)
    assert r.status_code == 200, r.text
    reaberta = cliente.get(base, headers=gestora).json()
    assert reaberta["etapa_atual"] == "medicao" and reaberta["itens"] and reaberta["avaliacao"] is None
    cliente.post(f"{base}/medicao/ciencia", headers=gestora)
    assert cliente.post(f"{base}/medicao/concluir", json=corpo_conclusao(f"{base}", notas), headers=gestora).status_code == 200
    nova = cliente.get(base, headers=gestora).json()["avaliacao"]
    assert nova["respostas_iniciais"] == [] and nova["definicao"]["faixas"] == v2["definicao"]["faixas"]


def test_superroot_registra_ciencia_sem_integrar_a_equipe(cliente, admin, equipe):
    """Para efeito de teste, o SuperRoot dá ciência na medição mesmo fora da equipe, com o papel "administrador"."""
    contrato, gestora, fiscal = equipe
    _preparar_execucao(cliente, contrato, gestora)
    v1 = cliente.post(_url(contrato, "/formularios"), json=FORMULARIO, headers=gestora).json()[0]
    cliente.post(_url(contrato, f"/formularios/{v1['id']}/ativar"), headers=gestora)
    cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora)
    notas = [n["id"] for n in cliente.get(_url(contrato, "/notas-empenho"), headers=gestora).json()]
    competencia = cliente.get(_url(contrato, "/competencias/identificador/2026-01"), headers=gestora).json()
    base = _url(contrato, f"/competencias/{competencia['id']}")
    medicao = {"itens": [{"id": i["id"], "quantidade_medida": i["quantidade_prevista"]} for i in competencia["itens"]], "notas_empenho_ids": notas}
    cliente.put(f"{base}/medicao", json=medicao, headers=gestora)
    assert cliente.get(base, headers=admin).json()["integra_equipe"] is True
    assert cliente.post(f"{base}/medicao/ciencia", headers=admin).status_code == 200
    assert [c["papel"] for c in cliente.get(base, headers=admin).json()["ciencias"]] == ["administrador"]
    # Também avalia os serviços (inicial e do gestor), o que um usuário comum fora da equipe não faz
    cliente.post(f"{base}/medicao/concluir", json=corpo_conclusao(f"{base}", notas), headers=admin)
    competencia = cliente.get(base, headers=admin).json()
    itens = [i["id"] for g in cliente.get(base, headers=gestora).json()["avaliacao"]["definicao"]["grupos"] for i in g["itens"]]
    inicial = {"respostas": [{"item_id": itens[0], "nota": "5", "justificativa": "Atrasos"}, {"item_id": itens[1], "nota": "10"}]}
    assert cliente.put(f"{base}/avaliacao/inicial", json=inicial, headers=cabecalho(cliente, "externo")).status_code == 403
    assert cliente.put(f"{base}/avaliacao/inicial", json=inicial, headers=admin).status_code == 200
    gestor = {"respostas": inicial["respostas"], "complemento": "Ok"}
    assert cliente.put(f"{base}/avaliacao/gestor", json=gestor, headers=admin).status_code == 200


def test_zerar_competencia_apaga_a_medicao_e_as_etapas(cliente, admin, equipe):
    """Zerar volta tudo ao início (quantidades medidas, ciências, NEs); só SuperRoot ou gestor."""
    contrato, gestora, fiscal = equipe
    _preparar_execucao(cliente, contrato, gestora)
    cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora)
    notas = [n["id"] for n in cliente.get(_url(contrato, "/notas-empenho"), headers=gestora).json()]
    competencia = cliente.get(_url(contrato, "/competencias/identificador/2026-01"), headers=gestora).json()
    base = _url(contrato, f"/competencias/{competencia['id']}")
    medicao = {"itens": [{"id": i["id"], "quantidade_medida": i["quantidade_prevista"]} for i in competencia["itens"]], "notas_empenho_ids": notas}
    cliente.put(f"{base}/medicao", json=medicao, headers=gestora)
    cliente.post(f"{base}/medicao/ciencia", headers=gestora)
    cliente.post(f"{base}/medicao/concluir", json=corpo_conclusao(f"{base}", notas), headers=gestora)
    r = cliente.post(f"{base}/zerar", headers=fiscal)  # equipe, criador e SuperRoot têm os mesmos poderes
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["etapa_atual"] == "medicao" and d["ciencias"] == [] and d["notas_selecionadas"] == []
    assert all(i["quantidade_medida"] in ("0", "0.0000") or float(i["quantidade_medida"]) == 0 for i in d["itens"])
    # Os arquivos das etapas descartadas (memória de cálculo) também são excluídos; o arquivo continua em disco para a auditoria
    from sqlalchemy import select

    from app.core.banco import FabricaSessao
    from app.models.anexo import Anexo

    with FabricaSessao() as sessao:
        memorias = list(sessao.scalars(select(Anexo).where(Anexo.categoria == "contrato-execucao-memoria")))
        assert memorias and all(m.excluido_em is not None for m in memorias)


def test_itens_so_sao_copiados_no_primeiro_acesso_da_medicao(cliente, admin, equipe):
    """Gerar não copia os itens; o primeiro acesso à competência liberada copia uma vez, e depois ficam congelados."""
    contrato, gestora, _ = equipe
    _preparar_execucao(cliente, contrato, gestora)
    cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora)
    competencia = cliente.get(_url(contrato, "/competencias/identificador/2026-01"), headers=gestora).json()
    base = _url(contrato, f"/competencias/{competencia['id']}")
    assert len(competencia["itens"]) == len(contrato["itens"])
    # Acessos repetidos não duplicam
    assert len(cliente.get(base, headers=gestora).json()["itens"]) == len(contrato["itens"])
    # Zerar descarta os itens; o próximo acesso copia de novo
    assert cliente.post(f"{base}/zerar", headers=gestora).status_code == 200
    assert len(cliente.get(base, headers=gestora).json()["itens"]) == len(contrato["itens"])


def test_nota_fiscal_sem_xml_com_valor_informado(cliente, admin, equipe):
    """O XML é opcional: sem ele a nota exige o valor bruto, não guarda dados do XML e a etapa avança."""
    contrato, gestora, fiscal = equipe
    _preparar_execucao(cliente, contrato, gestora)
    cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora)
    base, notas = _medir_ate_concluir(cliente, contrato, gestora, fiscal)
    dados = {"recebida_em": "2026-02-05", "prazo_pagamento_dias": "30", "notas": json.dumps([{"arquivo": 0}])}
    arquivos = [("arquivos", ("nf.pdf", PDF, "application/pdf"))]
    # Sem XML e sem valor: recusa
    r = cliente.post(f"{base}/nota-fiscal", data=dados, files=arquivos, headers=gestora)
    assert r.status_code == 400 and "valor bruto" in r.json()["detalhe"]
    dados["notas"] = json.dumps([{"arquivo": 0, "valor_bruto": "2105.00", "numero": "99"}])
    r = cliente.post(f"{base}/nota-fiscal", data=dados, files=arquivos, headers=gestora)
    assert r.status_code == 200, r.text
    nota = r.json()["notas_fiscais"][0]
    assert r.json()["etapa_atual"] == "retencao" and nota["valor_bruto"] == "2105.00" and nota["numero"] == "99"
    assert nota["dados_xml"] is None and nota["xml"] is None


# --- Medição adicional (outra medição e outro pagamento no mesmo mês) ------------------------------

@pytest.fixture
def equipe_adicional(cliente, admin):
    """Contrato que permite medição adicional, com gestora e fiscal."""
    gestora, fiscal = criar_usuario("gestora"), criar_usuario("fiscal")
    restringir_contratos(cliente, admin, {gestora: "MODIFICACAO", fiscal: "MODIFICACAO"})
    contrato = criar_contrato(cliente, admin, equipe={"gestor": gestora, "fiscal_tecnico": fiscal}, permite_medicao_adicional=True)
    return contrato, cabecalho(cliente, "gestora"), cabecalho(cliente, "fiscal")


def _medir_e_concluir(cliente, base, gestora, fiscal, ordem_notas, quantidades=None):
    """Salva a medição (quantidade prevista ou a informada por descrição), registra ciência e conclui."""
    detalhe = cliente.get(base, headers=gestora).json()
    linhas = [{"id": i["id"], "quantidade_medida": (quantidades or {}).get(i["descricao"], i["quantidade_prevista"])} for i in detalhe["itens"]]
    assert cliente.put(f"{base}/medicao", json={"itens": linhas, "notas_empenho_ids": ordem_notas}, headers=gestora).status_code == 200
    assert cliente.post(f"{base}/medicao/ciencia", headers=gestora).status_code == 200
    return cliente.post(f"{base}/medicao/concluir", json=corpo_conclusao(f"{base}", ordem_notas), headers=fiscal)


def test_medicao_adicional_roda_o_rito_independente_da_competencia(cliente, admin, equipe_adicional):
    contrato, gestora, fiscal = equipe_adicional
    assert contrato["permite_medicao_adicional"] is True
    _preparar_execucao(cliente, contrato, gestora)
    cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora)
    notas = {n["numero"]: n["id"] for n in cliente.get(_url(contrato, "/notas-empenho"), headers=gestora).json()}
    ordem = [notas["2026NE00001"], notas["2026NE00002"]]
    regular = cliente.get(_url(contrato, "/competencias/identificador/2026-01"), headers=gestora).json()
    base_regular = _url(contrato, f"/competencias/{regular['id']}")
    assert regular["pode_incluir_adicional"] is True
    assert _medir_e_concluir(cliente, base_regular, gestora, fiscal, ordem).status_code == 200

    # Justificativa é obrigatória; o anexo é opcional
    url = f"{base_regular}/adicional"
    assert cliente.post(url, data={"justificativa": "  "}, headers=gestora).status_code == 400
    r = cliente.post(url, data={"justificativa": "Dois novos funcionários"}, files={"arquivo": ("j.pdf", PDF, "application/pdf")}, headers=gestora)
    assert r.status_code == 201, r.text
    adicional = r.json()
    assert adicional["tipo"] == "adicional" and adicional["numero_adicional"] == 1 and adicional["identificador"] == "2026-01-adicional-1"
    assert adicional["rotulo"] == "01/2026 · Medição adicional 1" and adicional["adicional_justificativa"] == "Dois novos funcionários"
    assert adicional["adicional_anexo"] and adicional["etapa_atual"] == "medicao" and adicional["liberada"] is True
    assert all(Decimal(i["quantidade_medida"]) == 0 and Decimal(i["quantidade_prevista"]) == 0 for i in adicional["itens"])
    # A segunda recebe o número 2 e aparece logo depois da competência no painel
    segunda = cliente.post(url, data={"justificativa": "Mais um"}, headers=gestora).json()
    assert segunda["numero_adicional"] == 2
    lista = cliente.get(_url(contrato, "/execucao"), headers=gestora).json()["grupos"][0]["competencias"]
    assert [c["identificador"] for c in lista[:3]] == ["2026-01", "2026-01-adicional-1", "2026-01-adicional-2"]
    # Resolve pela rota de identificador
    assert cliente.get(_url(contrato, "/competencias/identificador/2026-01-adicional-1"), headers=gestora).json()["id"] == adicional["id"]

    # Medição adicional: sem nenhuma quantidade não conclui; contínuo passa do previsto (livre) com aviso
    base = _url(contrato, f"/competencias/{adicional['id']}")
    r = _medir_e_concluir(cliente, base, gestora, fiscal, ordem)
    assert r.status_code == 400 and "ao menos um item" in r.json()["detalhe"]
    continuo = next(i for i in adicional["itens"] if i["tipo"] == "continuo")
    r = _medir_e_concluir(cliente, base, gestora, fiscal, ordem, {continuo["descricao"]: "2", **{i["descricao"]: "0" for i in adicional["itens"] if i["tipo"] != "continuo"}})
    assert r.status_code == 200, r.text
    concluida = r.json()
    assert concluida["etapa_atual"] == "nota_fiscal" and concluida["total_medido"] == "2000.00"
    # Competência original intacta
    assert cliente.get(base_regular, headers=gestora).json()["total_medido"] == "2105.00"
    # Segue o rito: nota fiscal própria e retenção
    r = juntar_nf(cliente, base, gestora, "2000.00", "321")
    assert r.status_code == 200, r.text
    assert r.json()["etapa_atual"] == "retencao"
    assert cliente.get(base_regular, headers=gestora).json()["etapa_atual"] == "nota_fiscal"


def test_zerar_medicao_adicional_devolve_os_itens_zerados(cliente, admin, equipe_adicional):
    contrato, gestora, fiscal = equipe_adicional
    _preparar_execucao(cliente, contrato, gestora)
    cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora)
    notas = {n["numero"]: n["id"] for n in cliente.get(_url(contrato, "/notas-empenho"), headers=gestora).json()}
    ordem = [notas["2026NE00001"], notas["2026NE00002"]]
    regular = cliente.get(_url(contrato, "/competencias/identificador/2026-01"), headers=gestora).json()
    base_regular = _url(contrato, f"/competencias/{regular['id']}")
    assert _medir_e_concluir(cliente, base_regular, gestora, fiscal, ordem).status_code == 200
    adicional = cliente.post(f"{base_regular}/adicional", data={"justificativa": "Extra"}, headers=gestora).json()
    base = _url(contrato, f"/competencias/{adicional['id']}")
    continuo = next(i for i in adicional["itens"] if i["tipo"] == "continuo")
    quantidades = {continuo["descricao"]: "2", **{i["descricao"]: "0" for i in adicional["itens"] if i["tipo"] != "continuo"}}
    assert _medir_e_concluir(cliente, base, gestora, fiscal, ordem, quantidades).status_code == 200

    # Zerar não pode deixar a adicional sem itens: eles voltam zerados e a medição pode ser refeita
    assert cliente.post(f"{base}/zerar", headers=gestora).status_code == 200
    detalhe = cliente.get(base, headers=gestora).json()
    assert detalhe["etapa_atual"] == "medicao" and len(detalhe["itens"]) == len(adicional["itens"])
    assert all(Decimal(i["quantidade_medida"]) == 0 for i in detalhe["itens"])
    assert _medir_e_concluir(cliente, base, gestora, fiscal, ordem, quantidades).status_code == 200


def test_excluir_medicao_adicional(cliente, admin, equipe_adicional):
    contrato, gestora, fiscal = equipe_adicional
    _preparar_execucao(cliente, contrato, gestora)
    cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora)
    regular = cliente.get(_url(contrato, "/competencias/identificador/2026-01"), headers=gestora).json()
    base_regular = _url(contrato, f"/competencias/{regular['id']}")
    # A competência regular não se exclui
    assert cliente.delete(base_regular, headers=gestora).status_code == 409
    adicional = cliente.post(f"{base_regular}/adicional", data={"justificativa": "Extra"}, headers=gestora).json()
    base = _url(contrato, f"/competencias/{adicional['id']}")
    assert adicional["pode_excluir_adicional"] is True and regular["pode_excluir_adicional"] is False
    criar_usuario("externo")  # fora da ACL do módulo
    assert cliente.delete(base, headers=cabecalho(cliente, "externo")).status_code == 403
    # A equipe (fiscal) exclui; a numeração recomeça e a original fica intacta
    assert cliente.delete(base, headers=fiscal).status_code == 204
    assert cliente.get(base, headers=gestora).status_code == 404
    nova = cliente.post(f"{base_regular}/adicional", data={"justificativa": "De novo"}, headers=gestora).json()
    assert nova["numero_adicional"] == 1
    assert cliente.get(base_regular, headers=gestora).status_code == 200


def test_medicao_adicional_exige_contrato_que_permita_e_edicao(cliente, admin, equipe):
    contrato, gestora, _ = equipe
    _preparar_execucao(cliente, contrato, gestora)
    cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora)
    competencia = cliente.get(_url(contrato, "/competencias/identificador/2026-01"), headers=gestora).json()
    assert competencia["pode_incluir_adicional"] is False
    r = cliente.post(_url(contrato, f"/competencias/{competencia['id']}/adicional"), data={"justificativa": "x"}, headers=gestora)
    assert r.status_code == 409 and "não permite medição adicional" in r.json()["detalhe"]
    # Quem não edita o contrato também não inclui
    r = cliente.post(_url(contrato, f"/competencias/{competencia['id']}/adicional"), data={"justificativa": "x"}, headers=cabecalho(cliente, "externo"))
    assert r.status_code == 403


def test_acerto_de_centavos_por_item_soma_ao_valor_e_ao_total(cliente, admin, equipe):
    """O acerto (+0,01, -0,02...) corrige dízimas item a item; soma ao subtotal do item e ao total medido, com validações."""
    contrato, gestora, _ = equipe
    _preparar_execucao(cliente, contrato, gestora)
    cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora)
    notas = {n["numero"]: n["id"] for n in cliente.get(_url(contrato, "/notas-empenho"), headers=gestora).json()}
    ordem_notas = [notas["2026NE00001"], notas["2026NE00002"]]
    competencia = cliente.get(_url(contrato, "/competencias/identificador/2026-01"), headers=gestora).json()
    base = _url(contrato, f"/competencias/{competencia['id']}")
    itens = competencia["itens"]
    assert all(i["acerto"] == "0" or float(i["acerto"]) == 0 for i in itens)

    def gravar(acertos):
        corpo = {"itens": [{"id": i["id"], "quantidade_medida": i["quantidade_prevista"], **({"acerto": a} if a is not None else {})} for i, a in zip(itens, acertos)],
                 "notas_empenho_ids": ordem_notas}
        return cliente.put(f"{base}/medicao", json=corpo, headers=gestora)

    sem = gravar([None, None]).json()
    assert sem["total_medido"] == "2105.00"
    r = gravar(["0.01", "-0.02"])
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["total_medido"] == "2104.99"  # 2105,00 + 0,01 - 0,02
    assert [float(i["acerto"]) for i in d["itens"]] == [0.01, -0.02]
    assert float(d["itens"][0]["subtotal"]) == float(sem["itens"][0]["subtotal"]) + 0.01
    # Vazio mantém o acerto atual; zerar volta ao total original
    assert gravar([None, None]).json()["total_medido"] == "2104.99"
    assert gravar(["0", "0"]).json()["total_medido"] == "2105.00"
    # Limite de R$ 1,00, só centavos (duas casas) e nunca negativando o item
    assert gravar(["1.01", None]).status_code == 422
    assert gravar(["0.005", None]).status_code == 422
    corpo = {"itens": [{"id": itens[0]["id"], "quantidade_medida": "0", "acerto": "0.01"}, {"id": itens[1]["id"], "quantidade_medida": itens[1]["quantidade_prevista"]}],
             "notas_empenho_ids": ordem_notas}
    r = cliente.put(f"{base}/medicao", json=corpo, headers=gestora)
    assert r.status_code == 400 and "medido" in r.json()["detalhe"]


def test_total_medido_e_a_soma_dos_subtotais_dos_itens_arredondados():
    """O total bate com as linhas que a tela e o PDF mostram: cada item arredondado em centavos mais o acerto, e a soma disso."""
    from decimal import Decimal
    from types import SimpleNamespace

    from app.services.contratos import servico_competencias as sc

    # 3 itens de R$ 0,005 × 1 (cada um vira 0,01) e um acerto de −0,01: arredondar só a soma daria 0,02 − 0,01 = 0,01; somando as linhas dá 0,02
    itens = [SimpleNamespace(quantidade_medida=Decimal("1"), valor_unitario=Decimal("0.005"), acerto=None, despesa_variavel=v) for v in (False, False, True)]
    itens[0].acerto = Decimal("-0.01")
    competencia = SimpleNamespace(itens=itens)
    assert sc.total_medido(competencia) == Decimal("0.02")
    assert sc.subtotal_medicao(competencia) == Decimal("0.01") and sc.subtotal_despesas_variaveis(competencia) == Decimal("0.01")
    assert sc.total_medido(competencia) == sc.subtotal_medicao(competencia) + sc.subtotal_despesas_variaveis(competencia)


def test_orcamento_executivo_remanescente_cobertura_reforco_e_sobra(cliente, admin, equipe):
    """Remanescente = previsto − NF dos meses concluídos; o saldo livre das NEs do exercício cobre os meses sem medição (a partir do corte de 09/2026)."""
    definir_parametros(corte_alertas_a_partir_de=date(2026, 9, 1))  # estes testes dependem do corte global de 09/2026
    from decimal import Decimal

    from app.core.banco import FabricaSessao, agora_utc
    from app.models.contratos import Competencia
    from app.models.contratos.execucao import NotaFiscalCompetencia

    contrato, gestora, _ = equipe
    _preparar_execucao(cliente, contrato, gestora)
    r = cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora)
    assert r.status_code == 200, r.text
    previsto = {m["competencia"]: Decimal(m["valor"]) for m in cliente.get(_url(contrato, "/previsao"), headers=admin).json()["meses"]}
    o = cliente.get(_url(contrato, "/orcamento-executivo"), params={"exercicio": 2026}, headers=admin).json()
    restantes = ["2026-09-01", "2026-10-01", "2026-11-01", "2026-12-01"]
    necessidade = sum(previsto[m] for m in restantes)
    assert Decimal(o["empenhado"]) == Decimal("51000.00") and Decimal(o["livre"]) == Decimal("51000.00")
    assert o["meses_restantes"] == 4 and Decimal(o["necessidade"]) == necessidade and o["meses_cobertos"] == 4 and o["coberto_ate"] == "2026-12-01"
    assert Decimal(o["reforco"]) == 0 and Decimal(o["disponivel_cancelar"]) == Decimal("51000.00") - necessidade
    assert o["meses_concluidos"] == [] and Decimal(o["remanescente"]) == 0

    # Setembro concluído (todas as etapas) com NF de 100 a menos que o previsto: remanescente de 100 e o mês sai da necessidade
    with FabricaSessao() as s:
        from sqlalchemy import select
        import uuid
        c = s.scalar(select(Competencia).where(Competencia.contrato_id == uuid.UUID(contrato["id"]), Competencia.competencia == date(2026, 9, 1), Competencia.tipo == "regular"))
        c.medicao_concluida_em = c.concluida_em = agora_utc()
        c.etapa_atual = "concluida"
        s.add(NotaFiscalCompetencia(competencia_id=c.id, ordem=1, numero="1", valor_bruto=previsto["2026-09-01"] - 100))
        s.commit()
    o = cliente.get(_url(contrato, "/orcamento-executivo"), params={"exercicio": 2026}, headers=admin).json()
    assert [m["competencia"] for m in o["meses_concluidos"]] == ["2026-09-01"] and Decimal(o["remanescente"]) == Decimal("100.00")
    assert o["meses_restantes"] == 3 and Decimal(o["necessidade"]) == necessidade - previsto["2026-09-01"]
    # O painel soma o mesmo (o contrato é ativo e visível para o SuperRoot)
    painel = cliente.get("/api/contratos/painel", params={"exercicio": 2026}, headers=admin).json()["orcamento"]
    assert Decimal(painel["remanescente"]) == Decimal("100.00") and painel["com_sobra"][0]["contrato_id"] == contrato["id"]


def test_competencia_guarda_o_preco_do_item_com_as_9_casas(cliente, admin, equipe):
    """A fotografia do item na competência não arredonda o preço (antes guardava 4 casas: 0,000075 virava 0,0001)."""
    import uuid

    from app.core.banco import FabricaSessao
    from app.models.contratos import ItemContrato
    contrato, gestora, _ = equipe
    with FabricaSessao() as sessao:
        sessao.get(ItemContrato, uuid.UUID(contrato["itens"][0]["id"])).valor_unitario = Decimal("0.000075123")
        sessao.commit()
    _preparar_execucao(cliente, contrato, gestora)
    cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora)
    # Abrir a competência cria a fotografia dos itens
    assert cliente.get(_url(contrato, "/competencias/identificador/2026-01"), headers=gestora).status_code == 200
    # O valor GRAVADO (é dele que sai o valor a pagar da medição); a leitura da API recalcula em memória
    from sqlalchemy import select
    from app.models.contratos import ItemMedicao
    with FabricaSessao() as sessao:
        gravados = sessao.scalars(select(ItemMedicao.valor_unitario).where(ItemMedicao.item_id == uuid.UUID(contrato["itens"][0]["id"]))).all()
    assert gravados and set(gravados) == {Decimal("0.000075123")}


@pytest.mark.parametrize(("funcao", "indice", "esperado"), [
    ("reajustar_preco", "10", "0.000082500"),    # 0,000075 × 1,10 (com 4 casas virava 0,0001: +33%)
    ("deflacionar_preco", "10", "0.000068182"),  # 0,000075 ÷ 1,10
])
def test_reajuste_de_preco_pequeno_mantem_as_9_casas(funcao, indice, esperado):
    from app.services.contratos import servico_reajuste
    assert str(getattr(servico_reajuste, funcao)(Decimal("0.000075"), Decimal(indice), None)) == esperado


def test_correcao_de_itens_exige_o_voto_de_toda_a_equipe_ou_do_controle_total(cliente, admin):
    """Votação coletiva (decisão de 2026-11-30): todos da equipe vigente, menos o autor, aprovam; controle total aprova
    sozinho; só uma correção pendente por contrato, e enquanto ela existe o contrato não recebe outra proposta."""
    gestora, fiscal, adm = criar_usuario("gestora"), criar_usuario("fiscal"), criar_usuario("fiscal_adm")
    restringir_contratos(cliente, admin, {gestora: "MODIFICACAO", fiscal: "MODIFICACAO", adm: "MODIFICACAO"})
    contrato = criar_contrato(cliente, admin, equipe={"gestor": gestora, "fiscal_tecnico": fiscal, "fiscal_administrativo": adm})
    h = {n: cabecalho(cliente, n) for n in ("gestora", "fiscal", "fiscal_adm")}
    item = next(i for i in contrato["itens"] if i["tipo"] == "continuo")
    aprovo = {"decisao": "aprovado", "justificativa": "Conferi o preço no contrato assinado."}

    def propor(preco):
        r = cliente.post(_url(contrato, "/itens/correcoes"), json={"justificativa": "Preço digitado errado no cadastro.", "itens": [{"id": item["id"], "valor_unitario": preco}]}, headers=h["gestora"])
        assert r.status_code == 201, r.text
        return r.json()["id"]

    cid = propor("1234.5")
    # Só uma pendente por contrato
    assert cliente.post(_url(contrato, "/itens/correcoes"), json={"justificativa": "Outra proposta em paralelo.", "itens": [{"id": item["id"], "valor_unitario": "1"}]}, headers=h["gestora"]).status_code == 409
    lista = cliente.get(_url(contrato, "/itens/correcoes"), headers=h["fiscal"]).json()
    assert lista["ha_pendente"] is True and lista["pode_propor"] is False
    # Um voto de três: continua pendente, e o painel diz quem falta
    r = cliente.post(_url(contrato, f"/itens/correcoes/{cid}/votar"), json=aprovo, headers=h["fiscal"])
    assert r.status_code == 200 and r.json()["situacao"] == "pendente" and r.json()["faltam_votar"] and len(r.json()["votos"]) == 1
    assert cliente.get(_url(contrato), headers=h["gestora"]).json()["itens"][0]["valor_unitario"] == item["valor_unitario"]
    # O último da equipe completa o quórum
    r = cliente.post(_url(contrato, f"/itens/correcoes/{cid}/votar"), json=aprovo, headers=h["fiscal_adm"])
    assert r.json()["situacao"] == "aplicada"
    assert next(i for i in cliente.get(_url(contrato), headers=h["gestora"]).json()["itens"] if i["id"] == item["id"])["valor_unitario"] == "1234.500000000"

    # Controle total aprova sozinho, sem esperar a equipe
    cid = propor("1300")
    r = cliente.post(_url(contrato, f"/itens/correcoes/{cid}/votar"), json=aprovo, headers=admin)
    assert r.status_code == 200 and r.json()["situacao"] == "aplicada"
