"""
===============================================================================
ARQUIVO: test_contratos_regras.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Testar as regras decididas na revisão do módulo de contratos (24/09/2026).

RESUMO TÉCNICO:
Mistura testes de unidade (calculos, servico_competencias, com objetos
falsos via SimpleNamespace ou modelos sem banco) e testes pela API (rotas
de execução, notas de empenho, reajustes). Regras cobertas:
- contagem 30/360 (mês comercial) com início no último dia do mês;
- nota da avaliação = soma dos grupos (planilha oficial) e faixas limitadas
  pela quantidade de notas zero;
- competência na virada da vigência (cheia sem interrupção, dividida com
  intervalo) e realinhamento ao calendário;
- OB debita NF + NF adicional nas NEs apontadas; saldo comprometido por
  medições ainda não pagas; várias NFs na mesma medição;
- item sob demanda não pode ser medido acima do saldo da vigência;
- reajuste retroativo gera competência complementar de diferença;
- competências migradas do SGI antigo não são sobrepostas na geração.

FINALIDADE DE NEGÓCIO:
Protege o dinheiro do contrato: quanto se libera pela avaliação, quanto
cada NE (nota de empenho, a reserva do orçamento) ainda tem livre, o que a
OB (ordem bancária, o pagamento) debita e a cobrança da diferença de
reajuste. Erro aqui vira pagamento a mais ou a menos à empresa.

CONTEXTO NO SISTEMA:
backend/app/services/contratos/calculos.py e servico_competencias.py,
modelos de app/models/contratos e rotas de execução do contrato. Usa as
fixtures de test_contratos_execucao.py e os apoios de apoio_contratos.py.

===============================================================================
"""

from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from app.models.contratos import Competencia, Contrato, ItemMedicao, VigenciaRetroativa
from app.services.contratos import calculos
from app.services.contratos.servico_competencias import maximo_de_notas_minimas_por_grupo, nota_final, percentual_da_nota
from tests.apoio_contratos import corpo_conclusao, PDF, conferir_retencao, juntar_nf, escolher_calculo
# Fixtures de outro arquivo: o pytest injeta pelo nome (equipe devolve contrato,
# gestora e fiscal); _hoje fixa a data. Por isso os noqa F811 nos testes.
from tests.test_contratos_execucao import _hoje, _preparar_execucao, _url, equipe  # noqa: F401 (fixtures)

# --- 30/360 -----------------------------------------------------------------------------------------


def test_30_360_com_inicio_no_ultimo_dia_do_mes():
    """No mês comercial (30/360), um dia isolado no fim do mês conta 1 dia e fevereiro inteiro conta 30."""
    assert calculos.dias_comerciais(date(2027, 2, 28), date(2027, 2, 28)) == 1
    assert calculos.dias_comerciais(date(2028, 2, 29), date(2028, 2, 29)) == 1
    assert calculos.dias_comerciais(date(2026, 1, 31), date(2026, 1, 31)) == 1
    assert calculos.dias_comerciais(date(2026, 2, 1), date(2026, 2, 28)) == 30


# --- Avaliação: planilha oficial ---------------------------------------------------------------------

# Formulário igual ao da planilha oficial de avaliação: escala 0/1/3, três faixas e três grupos
PLANILHA = {
    "escala": [{"valor": 0, "legenda": "Péssimo"}, {"valor": 1, "legenda": "Regular"}, {"valor": 3, "legenda": "Bom"}],
    "faixas": [
        {"minimo": 6.75, "maximo": None, "percentual": 100},
        {"minimo": 5, "maximo": 6.74, "percentual": 90, "notas_zero": 1},
        {"minimo": 0, "maximo": 4.99, "percentual": 75, "notas_zero": 2},
    ],
    "grupos": [
        {"id": "g1", "nome": "Desempenho Profissional",
         "itens": [{"id": "a", "peso": 50}, {"id": "b", "peso": 30}, {"id": "c", "peso": 20}]},
        {"id": "g2", "nome": "Desempenho das Atividades",
         "itens": [{"id": "d", "peso": 40}, {"id": "e", "peso": 30}, {"id": "f", "peso": 30}]},
        {"id": "g3", "nome": "Gerenciamento",
         "itens": [{"id": "g", "peso": 20}, {"id": "h", "peso": 30}, {"id": "i", "peso": 25}, {"id": "j", "peso": 25}]},
    ],
}


def _avaliacao(notas: dict[str, int]):
    """Avaliação falsa (sem banco) só com as notas iniciais informadas."""
    return SimpleNamespace(
        definicao=PLANILHA,
        respostas_iniciais=[{"item_id": k, "nota": str(v)} for k, v in notas.items()],
        respostas_gestor=[],
    )


def _liberacao(notas: dict[str, int]) -> tuple[Decimal, Decimal]:
    """(nota final, % liberado) para um conjunto de notas."""
    avaliacao = _avaliacao(notas)
    nota = nota_final(avaliacao)
    return nota, percentual_da_nota(PLANILHA, nota, maximo_de_notas_minimas_por_grupo(avaliacao))


def test_nota_final_e_a_soma_dos_grupos():
    """Todas as notas "Bom" (3): nota final 9,00 e 100% liberado."""
    todas_bom = {k: 3 for k in "abcdefghij"}
    assert _liberacao(todas_bom) == (Decimal("9.00"), Decimal(100))


def test_faixa_pela_nota():
    """A faixa é escolhida pela nota final."""
    # g1 = 3, g2 = 3, g3 = 1 → 7,00 (≥ 6,75: libera tudo)
    assert _liberacao({**{k: 3 for k in "abcdef"}, **{k: 1 for k in "ghij"}}) == (Decimal("7.00"), Decimal(100))
    # g1 = 3, g2 = 1, g3 = 1 → 5,00 (90%)
    assert _liberacao({**{k: 3 for k in "abc"}, **{k: 1 for k in "defghij"}}) == (Decimal("5.00"), Decimal(90))
    # todas regulares → 3,00 (75%)
    assert _liberacao({k: 1 for k in "abcdefghij"}) == (Decimal("3.00"), Decimal(75))


def test_notas_zero_limitam_a_liberacao_mesmo_com_nota_alta():
    """Notas mínimas (zero) em um grupo limitam o percentual, mesmo com nota final alta."""
    # Uma nota 0 num grupo: nota 8,40 (faixa de 100%), mas a regra da nota zero limita a 90%
    nota, percentual = _liberacao({**{k: 3 for k in "abcdefghij"}, "c": 0})
    assert nota == Decimal("8.40") and percentual == Decimal(90)
    # Duas notas 0 no mesmo grupo: 75%
    assert _liberacao({**{k: 3 for k in "abcdefghij"}, "b": 0, "c": 0})[1] == Decimal(75)
    # Uma nota 0 em cada um de dois grupos (máximo 1 por grupo): 90%
    assert _liberacao({**{k: 3 for k in "abcdefghij"}, "c": 0, "g": 0})[1] == Decimal(90)


# --- Competência dividida na virada da vigência -----------------------------------------------------


def test_mes_com_virada_de_vigencia_sem_interrupcao_e_cheio_na_vigencia_nova():
    """Janeiro de 2027, virada da prorrogação sem interrupção: uma competência com o mês cheio (01 a 31/01) na vigência nova."""
    vigencias = calculos.montar_vigencias(date(2026, 1, 15), date(2027, 1, 14), 12, [(date(2027, 1, 15), date(2028, 1, 14))])
    periodos = calculos.periodos_de_execucao(vigencias, 1)
    janeiro = [p for p in periodos if p.competencia == date(2027, 1, 1)]
    assert len(janeiro) == 1
    periodo = janeiro[0]
    assert (periodo.inicio, periodo.fim, periodo.sequencia_vigencia) == (date(2027, 1, 1), date(2027, 1, 31), 2)
    # Uma parte só, cheia (fator 1): a operação não parou, então não há divisão pelos dias de cada vigência
    assert [(p.inicio, p.fim, p.sequencia_vigencia, p.fator) for p in periodo.meses] == [(date(2027, 1, 1), date(2027, 1, 31), 2, Decimal(1))]
    # O início e o fim de fato do contrato continuam parciais
    assert (periodos[0].inicio, periodos[0].fim) == (date(2026, 1, 15), date(2026, 1, 31))
    assert (periodos[-1].inicio, periodos[-1].fim) == (date(2028, 1, 1), date(2028, 1, 14))
    # Qualquer periodicidade: trimestral, jan–mar/2027 é uma competência só, toda na vigência nova
    trimestral = [p for p in calculos.periodos_de_execucao(vigencias, 3) if p.competencia == date(2027, 1, 1)]
    assert len(trimestral) == 1 and (trimestral[0].inicio, trimestral[0].fim, trimestral[0].sequencia_vigencia) == (date(2027, 1, 1), date(2027, 3, 31), 2)
    assert {p.sequencia_vigencia for p in trimestral[0].meses} == {2}


def test_mes_com_intervalo_entre_vigencias_continua_dividido():
    """Com dias sem contrato entre as vigências (14/01 a 19/01), o mês continua com duas partes, cada uma pelos seus dias."""
    vigencias = [calculos.Vigencia(1, date(2026, 1, 15), date(2027, 1, 13)), calculos.Vigencia(2, date(2027, 1, 20), date(2028, 1, 19))]
    janeiro = next(p for p in calculos.periodos_de_execucao(vigencias, 1) if p.competencia == date(2027, 1, 1))
    assert [(p.inicio, p.fim, p.sequencia_vigencia) for p in janeiro.meses] == [
        (date(2027, 1, 1), date(2027, 1, 13), 1), (date(2027, 1, 20), date(2027, 1, 31), 2),
    ]


def test_realinha_competencia_sem_medicao_ao_calendario_e_preserva_a_medida():
    """Vigência retroativa antes de um contrato que começava em 06/08: a 08/2026 sem medição vira "01/08 a 31/08"; a medida fica."""
    from app.services.contratos.servico_competencias import realinhar_ao_calendario

    contrato = Contrato(data_inicio=date(2025, 8, 6), data_fim=date(2027, 8, 5), vigencia_inicial_meses=12, periodicidade_meses=1, versao_cadastro=3)
    contrato.vigencias_retroativas.append(VigenciaRetroativa(meses=12, data_inicio=date(2025, 8, 6), data_fim=date(2026, 8, 5)))
    # Nasceu quando o contrato começava em 06/08/2026, com itens copiados e nada medido
    aberta = Competencia(tipo="regular", competencia=date(2026, 8, 1), periodo_inicio=date(2026, 8, 6), periodo_fim=date(2026, 8, 31),
                         sequencia_vigencia=1, etapa_atual="medicao", carga_historica_em=None)
    aberta.itens.append(ItemMedicao(quantidade_medida=Decimal(0)))
    # Mesmo desalinhada, a que já tem quantidade medida não é tocada
    medida = Competencia(tipo="regular", competencia=date(2025, 9, 1), periodo_inicio=date(2025, 9, 3), periodo_fim=date(2025, 9, 30),
                         sequencia_vigencia=1, etapa_atual="medicao", carga_historica_em=None)
    medida.itens.append(ItemMedicao(quantidade_medida=Decimal(2)))
    contrato.competencias.extend([aberta, medida])
    assert realinhar_ao_calendario(contrato) == [aberta]
    assert (aberta.periodo_inicio, aberta.periodo_fim, aberta.sequencia_vigencia) == (date(2026, 8, 1), date(2026, 8, 31), 2)
    # Os itens copiados pelo período antigo saem: a medição os copia de novo pelo período certo
    assert aberta.itens == [] and aberta.versao_cadastro_sincronizada == 3
    assert (medida.periodo_inicio, len(medida.itens)) == (date(2025, 9, 3), 1)


def test_competencia_identificadores():
    """Identificador da competência regular e da complementar de diferença."""
    vigencias = calculos.montar_vigencias(date(2026, 1, 15), date(2027, 1, 14), 12, [(date(2027, 1, 15), date(2028, 1, 14))])
    trimestral = [p for p in calculos.periodos_de_execucao(vigencias, 3) if p.competencia == date(2027, 1, 1)]
    # Competência complementar mantém o identificador "-dif"
    contrato = Contrato()
    unica = Competencia(tipo="regular", competencia=date(2026, 12, 1), periodo_inicio=date(2026, 12, 1), periodo_fim=date(2026, 12, 31))
    diferenca = Competencia(tipo="diferenca_reajuste", competencia=date(2026, 1, 1), periodo_inicio=date(2026, 1, 15), periodo_fim=date(2026, 4, 30))
    contrato.competencias.extend([unica, diferenca])
    assert (unica.parte, unica.identificador, unica.numero_competencia) == (None, "2026-12", "12/2026")
    assert diferenca.identificador == "2026-01-dif" and diferenca.numero_competencia == "Diferença de reajuste 01/2026 a 04/2026"


# --- Pagamento: NF + NF adicional, saldo comprometido -----------------------------------------------


def _medir_e_concluir(cliente, contrato, gestora, fiscal, identificador, notas, quantidades=None):
    """Salva a medição, registra duas ciências e conclui; devolve (url base da competência, resposta da conclusão)."""
    competencia = cliente.get(_url(contrato, f"/competencias/identificador/{identificador}"), headers=gestora).json()
    base = _url(contrato, f"/competencias/{competencia['id']}")
    itens = [{"id": i["id"], "quantidade_medida": (quantidades or {}).get(i["descricao"], i["quantidade_prevista"])} for i in competencia["itens"]]
    r = cliente.put(f"{base}/medicao", json={"itens": itens, "notas_empenho_ids": notas}, headers=gestora)
    assert r.status_code == 200, r.text
    cliente.post(f"{base}/medicao/ciencia", headers=gestora)
    cliente.post(f"{base}/medicao/ciencia", headers=fiscal)
    return base, cliente.post(f"{base}/medicao/concluir", json=corpo_conclusao(f"{base}", notas), headers=gestora)


def test_ob_debita_nf_e_nf_adicional_e_saldo_fica_comprometido(cliente, admin, equipe):  # noqa: F811
    """A OB debita NF + NF adicional nas NEs em ordem, e o saldo fica comprometido até o pagamento."""
    contrato, gestora, fiscal = equipe
    _preparar_execucao(cliente, contrato, gestora)
    cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora)
    notas = {n["numero"]: n["id"] for n in cliente.get(_url(contrato, "/notas-empenho"), headers=gestora).json()}
    # A ordem da lista define em que NE o valor é debitado primeiro.
    ordem = [notas["2026NE00001"], notas["2026NE00002"]]

    base, r = _medir_e_concluir(cliente, contrato, gestora, fiscal, "2026-01", ordem)
    assert r.status_code == 200 and r.json()["valor_a_pagar"] == "2105.00"

    # Janeiro medido e não pago: reserva 1.000 na NE1 e 1.105 na NE2
    lidas = {n["numero"]: n for n in cliente.get(_url(contrato, "/notas-empenho"), headers=gestora).json()}
    assert (lidas["2026NE00001"]["comprometido"], lidas["2026NE00001"]["saldo_livre"]) == ("1000.00", "0.00")
    assert (lidas["2026NE00002"]["comprometido"], lidas["2026NE00002"]["saldo_livre"]) == ("1105.00", "48895.00")

    # Fevereiro só com a NE1: o saldo dela está comprometido com janeiro; salvar segue e a ciência pede para assumir a falta (decisão de 2026-12-07)
    fevereiro = cliente.get(_url(contrato, "/competencias/identificador/2026-02"), headers=gestora).json()
    assert notas["2026NE00001"] in [n["id"] for n in fevereiro["notas_disponiveis"]]  # a NE sem saldo livre continua na lista
    itens = [{"id": i["id"], "quantidade_medida": i["quantidade_prevista"]} for i in fevereiro["itens"]]
    r = cliente.put(_url(contrato, f"/competencias/{fevereiro['id']}/medicao"), json={"itens": itens, "notas_empenho_ids": [notas["2026NE00001"]]}, headers=gestora)
    assert r.status_code == 200, r.text
    r = cliente.post(_url(contrato, f"/competencias/{fevereiro['id']}/medicao/ciencia"), headers=gestora)
    assert r.status_code == 409 and r.json()["codigo"] == "saldo_ne_insuficiente" and r.json()["disponivel"] == "0.00"

    # NF principal (valor da medição) + NF adicional de 500: a OB debita 2.605 nas mesmas NEs, em ordem
    r = juntar_nf(cliente, base, gestora, "2105.00", "10", adicional=("500.00", "11"))
    assert r.status_code == 200, r.text
    assert r.json()["valor_a_pagar"] == "2605.00"
    assert conferir_retencao(cliente, base, gestora).status_code == 400  # falta a retenção da adicional
    assert conferir_retencao(cliente, base, gestora, adicional={}).status_code == 200
    for documento in cliente.get(base, headers=gestora).json()["documentos"]:
        cliente.post(f"{base}/checklist/{documento['id']}", files={"arquivo": ("d.pdf", PDF)}, headers=gestora)
    cliente.post(f"{base}/cadin", data={"possui_pendencia": "false"}, files={"certidao": ("c.pdf", PDF)}, headers=gestora)
    consolidado = cliente.post(f"{base}/consolidado", headers=gestora)
    # Com duas notas, o "Total das notas" (retenção e resumo executivo) soma os brutos e diz em que páginas do consolidado cada nota está
    from io import BytesIO
    from pypdf import PdfReader
    pdf = cliente.get(f"{base}/arquivos/{consolidado.json()['consolidado']['anexo_id']}", headers=gestora).content
    texto = " ".join(p.extract_text() for p in PdfReader(BytesIO(pdf)).pages)
    assert texto.count("Total das notas") == 2 and "2.605,00" in texto and "Páginas" in texto
    assert cliente.post(f"{base}/ordem-bancaria", files={"arquivo": ("ob.pdf", PDF)}, headers=gestora).json()["situacao"] == "concluida"
    lidas = {n["numero"]: n for n in cliente.get(_url(contrato, "/notas-empenho"), headers=gestora).json()}
    assert lidas["2026NE00001"]["saldo"] == "0.00" and lidas["2026NE00002"]["saldo"] == "48395.00"
    assert lidas["2026NE00002"]["comprometido"] == "0.00"


def test_varias_notas_fiscais_na_mesma_medicao(cliente, admin, equipe):  # noqa: F811
    """Uma medição aceita três notas (PDF + XML cada); a retenção é conferida por nota e o total é a soma dos brutos."""
    contrato, gestora, fiscal = equipe
    _preparar_execucao(cliente, contrato, gestora)
    cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora)
    notas = {n["numero"]: n["id"] for n in cliente.get(_url(contrato, "/notas-empenho"), headers=gestora).json()}
    base, r = _medir_e_concluir(cliente, contrato, gestora, fiscal, "2026-01", [notas["2026NE00001"], notas["2026NE00002"]])
    assert r.status_code == 200
    # A mesma nota (mesma chave) não entra duas vezes na medição
    repetida = juntar_nf(cliente, base, gestora, "2105.00", "10", adicional=("2105.00", "10"))
    assert repetida.status_code == 400 and "mesma" in repetida.json()["detalhe"]
    r = juntar_nf(cliente, base, gestora, "2105.00", "10", adicional=("500.00", "11"), extras=(("300.00", "12"),))
    assert r.status_code == 200, r.text
    registradas = r.json()["notas_fiscais"]
    assert [n["numero"] for n in registradas] == ["10", "11", "12"] and [n["ordem"] for n in registradas] == [1, 2, 3]
    assert r.json()["valor_a_pagar"] == "2905.00"
    # Retenção: precisa informar todas as notas
    assert conferir_retencao(cliente, base, gestora, adicional={}).status_code == 400
    # Reabre a nota fiscal e corrige mantendo a 2ª nota pelo id (sem reenviar arquivos) e removendo as demais
    import json

    assert cliente.post(f"{base}/reabrir", json={"etapa": "nota_fiscal", "justificativa": "Notas lançadas a mais"}, headers=gestora).status_code == 200
    corpo = {"recebida_em": "2026-02-05", "prazo_pagamento_dias": "30", "notas": json.dumps([{"id": registradas[1]["id"]}])}
    r = cliente.post(f"{base}/nota-fiscal", data=corpo, headers=gestora)
    assert r.status_code == 200, r.text
    assert [n["numero"] for n in r.json()["notas_fiscais"]] == ["11"] and r.json()["valor_a_pagar"] == "500.00"
    assert conferir_retencao(cliente, base, gestora).status_code == 200


def test_nf_que_passa_do_saldo_livre_das_nes_segue_sem_alerta(cliente, admin, equipe):  # noqa: F811
    """NF maior que o saldo livre das NEs escolhidas segue: o alerta de saldo é só na ciência da medição (decisão de 2026-12-07)."""
    contrato, gestora, fiscal = equipe
    _preparar_execucao(cliente, contrato, gestora)
    cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora)
    notas = {n["numero"]: n["id"] for n in cliente.get(_url(contrato, "/notas-empenho"), headers=gestora).json()}
    base, r = _medir_e_concluir(cliente, contrato, gestora, fiscal, "2026-01", [notas["2026NE00002"]])
    assert r.status_code == 200
    r = juntar_nf(cliente, base, gestora, "60000.00", "10")
    assert r.status_code == 200, r.text


def test_ob_sem_saldo_segue_e_a_ultima_ne_fica_negativa_ate_o_reforco(cliente, admin, equipe):  # noqa: F811
    """A falta de saldo é assumida só na ciência da medição; NF e OB seguem, a NE fica negativa e o reforço (Alterar NE) acerta o saldo."""
    from tests.apoio_contratos import cientes_de_falta_de_saldo

    contrato, gestora, fiscal = equipe
    _preparar_execucao(cliente, contrato, gestora)
    cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora)
    notas = {n["numero"]: n["id"] for n in cliente.get(_url(contrato, "/notas-empenho"), headers=gestora).json()}
    ne1 = notas["2026NE00001"]  # R$ 1.000,00 para uma competência de R$ 2.105,00
    competencia = cliente.get(_url(contrato, "/competencias/identificador/2026-01"), headers=gestora).json()
    base = _url(contrato, f"/competencias/{competencia['id']}")
    itens = [{"id": i["id"], "quantidade_medida": i["quantidade_prevista"]} for i in competencia["itens"]]
    assert cliente.put(f"{base}/medicao", json={"itens": itens, "notas_empenho_ids": [ne1]}, headers=gestora).status_code == 200
    assert cliente.post(f"{base}/medicao/ciencia", json={"ciente_falta_saldo": True}, headers=gestora).status_code == 200
    r = cliente.post(f"{base}/medicao/concluir", json=corpo_conclusao(base, [ne1]), headers=gestora)
    assert r.status_code == 200, r.text
    assert juntar_nf(cliente, base, gestora, "2105.00", "10").status_code == 200
    assert conferir_retencao(cliente, base, gestora).status_code == 200
    for documento in cliente.get(base, headers=gestora).json()["documentos"]:
        cliente.post(f"{base}/checklist/{documento['id']}", files={"arquivo": ("d.pdf", PDF)}, headers=gestora)
    cliente.post(f"{base}/cadin", data={"possui_pendencia": "false"}, files={"certidao": ("c.pdf", PDF)}, headers=gestora)
    cliente.post(f"{base}/consolidado", headers=gestora)
    r = cliente.post(f"{base}/ordem-bancaria", files={"arquivo": ("ob.pdf", PDF)}, headers=gestora)
    assert r.status_code == 200 and r.json()["situacao"] == "concluida", r.text
    lida = next(n for n in cliente.get(_url(contrato, "/notas-empenho"), headers=gestora).json() if n["id"] == ne1)
    assert (lida["consumido"], lida["saldo"]) == ("2105.00", "-1105.00")
    assert [c["etapa"] for c in cientes_de_falta_de_saldo(contrato["id"])] == ["ciência da medição"]
    # Reforço do empenho cadastrado depois: o saldo volta a zero
    r = cliente.put(_url(contrato, f"/notas-empenho/{ne1}"), json={"numero": "2026NE00001", "valor_original": "2105.00"}, headers=gestora)
    assert r.status_code in (200, 204), r.text
    lida = next(n for n in cliente.get(_url(contrato, "/notas-empenho"), headers=gestora).json() if n["id"] == ne1)
    assert lida["saldo"] == "0.00"


# --- Sob demanda acima do saldo da vigência ----------------------------------------------------------


def test_medicao_acima_do_objeto_exige_justificativa_e_ciencia_de_cada_um(cliente, admin, equipe):  # noqa: F811
    """Pode-se medir qualquer quantidade (decisão de 2026-12-07). Acima da base, justificativa em duas partes ao salvar;
    acima do total do objeto (aqui, o limite do sob demanda na vigência), cada ciência precisa assumir."""
    contrato, gestora, fiscal = equipe
    _preparar_execucao(cliente, contrato, gestora)
    cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora)
    notas = [n["id"] for n in cliente.get(_url(contrato, "/notas-empenho"), headers=gestora).json()]
    competencia = cliente.get(_url(contrato, "/competencias/identificador/2026-01"), headers=gestora).json()
    base = _url(contrato, f"/competencias/{competencia['id']}")
    itens = [{"id": i["id"], "quantidade_medida": "150" if i["descricao"] == "Material" else i["quantidade_prevista"]} for i in competencia["itens"]]
    r = cliente.put(f"{base}/medicao", json={"itens": itens, "notas_empenho_ids": notas}, headers=gestora)
    assert r.status_code == 400 and "acima da base do mês" in r.json()["detalhe"]
    corpo = {"itens": itens, "notas_empenho_ids": notas, "justificativa_excedente": "Demanda extra da obra", "impacto_excedente": "Aditar 50 unidades"}
    r = cliente.put(f"{base}/medicao", json=corpo, headers=gestora)
    assert r.status_code == 200, r.text
    material = next(i for i in r.json()["itens"] if i["descricao"] == "Material")
    assert (material["saldo"], material["glosas"], material["saldo_liquido"]) == ("100.0000", "0.0000", "100.0000")
    assert material["impacto"] == {"total": "100.0000", "executado": "0.0000", "medicao": "150.0000", "previsto_restante": "0.0000",
                                        "falta_estimada": "50.0000", "acima_da_base": True, "acima_do_objeto": True}
    assert any("passa do total do objeto" in a for a in r.json()["avisos"])
    # Cada pessoa que dá ciência assume (a falta de saldo nas NEs, se houver, é assumida antes)
    for quem in (gestora, fiscal):
        r = cliente.post(f"{base}/medicao/ciencia", json={"ciente_falta_saldo": True}, headers=quem)
        assert r.status_code == 409 and r.json()["codigo"] == "medicao_acima_do_objeto", r.text
        assert r.json()["itens"] == [{"item": "Material", "total": "100.0000", "executado": "0.0000", "medicao": "150.0000", "excesso": "50.0000"}]
        r = cliente.post(f"{base}/medicao/ciencia", json={"ciente_falta_saldo": True, "ciente_acima_do_objeto": True}, headers=quem)
        assert r.status_code == 200, r.text
    assert len(cliente.get(base, headers=gestora).json()["ciencias"]) == 2
    r = cliente.post(f"{base}/medicao/concluir", json=corpo_conclusao(base, notas), headers=gestora)
    assert r.status_code == 200, r.text
    from app.core.banco import FabricaSessao
    from app.models.auditoria import RegistroAuditoria
    with FabricaSessao() as s:
        assert s.query(RegistroAuditoria).filter(RegistroAuditoria.acao == "contrato.execucao.medicao.acima_do_objeto.ciente",
                                                 RegistroAuditoria.alvo_id == str(contrato["id"])).count() == 2


# --- Reajuste retroativo ------------------------------------------------------------------------------


def test_reajuste_retroativo_gera_competencia_de_diferenca(cliente, admin, equipe):  # noqa: F811
    """Reajuste com mês de referência já medido gera a competência complementar de diferença."""
    contrato, gestora, fiscal = equipe
    _preparar_execucao(cliente, contrato, gestora)
    cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora)
    notas = [n["id"] for n in cliente.get(_url(contrato, "/notas-empenho"), headers=gestora).json()]
    _, r = _medir_e_concluir(cliente, contrato, gestora, fiscal, "2026-01", notas)
    assert r.status_code == 200

    reajuste = cliente.post(_url(contrato, "/reajustes"), json={"sequencia_vigencia": 1, "mes_referencia": "2026-01-01"}, headers=gestora).json()["em_andamento"]
    assert reajuste["competencias_com_diferenca"] == 1
    url = _url(contrato, f"/reajustes/{reajuste['id']}")
    escolher_calculo(cliente, url, gestora)
    cliente.put(f"{url}/memoria", json={"itens": [{"item_id": i["item_id"], "indice_percentual": "10"} for i in reajuste["itens"]]}, headers=gestora)
    cliente.post(f"{url}/evidencia", files={"arquivo": ("e.pdf", PDF)}, headers=gestora)
    cliente.post(f"{url}/memoria/arquivos", headers=gestora)
    assert cliente.post(f"{url}/concluir", files={"arquivo": ("a.pdf", PDF)}, headers=gestora).status_code == 200

    diferenca = cliente.get(_url(contrato, "/competencias/identificador/2026-01-dif"), headers=gestora).json()
    assert diferenca["tipo"] == "diferenca_reajuste" and diferenca["rotulo"] == "Diferença de reajuste 01/2026 a 01/2026"
    # 2 × (1.100 − 1.000) + 10 × (11,55 − 10,50) = 210,50
    assert diferenca["total_medido"] == "210.50" and diferenca["etapa_atual"] == "medicao"
    # As quantidades são as já medidas: não podem ser alteradas
    base = _url(contrato, f"/competencias/{diferenca['id']}")
    alteradas = [{"id": i["id"], "quantidade_medida": "1"} for i in diferenca["itens"]]
    r = cliente.put(f"{base}/medicao", json={"itens": alteradas, "notas_empenho_ids": notas}, headers=gestora)
    assert r.status_code == 400
    # A diferença não conta como execução do item sob demanda
    assert cliente.get(_url(contrato), headers=gestora).json()["itens"][1]["quantidade_executada"] == "10.0000"
    # Lista da execução mostra a complementar junto das demais
    rotulos = [c["rotulo"] for g in cliente.get(_url(contrato, "/execucao"), headers=gestora).json()["grupos"] for c in g["competencias"]]
    assert "Diferença de reajuste 01/2026 a 01/2026" in rotulos


# --- Competências migradas do SGI (períodos pelo aniversário) ------------------------------------


def test_geracao_nao_sobrepoe_competencias_migradas(cliente, admin, equipe):  # noqa: F811
    """Uma competência de 15/01 a 14/02 (aniversário) impede gerar a de fevereiro civil, que se sobrepõe a ela."""
    from app.core.banco import FabricaSessao
    import uuid

    from app.models.contratos import Competencia as ModeloCompetencia

    contrato, gestora, _ = equipe
    _preparar_execucao(cliente, contrato, gestora)
    # Grava direto no banco uma competência "migrada" (período pelo aniversário,
    # 15/01 a 14/02), como as que vieram do sistema antigo.
    with FabricaSessao() as sessao:
        sessao.add(ModeloCompetencia(contrato_id=uuid.UUID(contrato["id"]), competencia=date(2026, 1, 1), periodo_inicio=date(2026, 1, 15),
                                     periodo_fim=date(2026, 2, 14), etapa_atual="medicao"))
        sessao.commit()
    painel = cliente.post(_url(contrato, "/execucao/gerar"), headers=gestora).json()
    periodos = sorted((c["periodo_inicio"], c["periodo_fim"]) for g in painel["grupos"] for c in g["competencias"])
    assert ("2026-01-15", "2026-02-14") in periodos
    assert not any(inicio in ("2026-01-01", "2026-02-01") for inicio, _ in periodos)
    assert ("2026-03-01", "2026-03-31") in periodos
