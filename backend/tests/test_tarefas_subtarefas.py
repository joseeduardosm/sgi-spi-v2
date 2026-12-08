"""
===============================================================================
ARQUIVO: test_tarefas_subtarefas.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Testar subtarefas (`POST /{numero}/subtarefas`), a esteira própria delas e o
memorial da tarefa em PDF e XLSX.

RESUMO TÉCNICO:
Pela API de `/api/tarefas`, cria tarefas mãe e subtarefas e confere herança
(equipe, marcadores, prazo, responsáveis), registros na linha do tempo,
quadro próprio de subtarefas, a esteira da subtarefa (sem RDM nem validação),
a principal que só vai para validação com as subtarefas concluídas, exclusão
em cascata e conclusão das filhas quando a liderança conclui a mãe direto. O
memorial XLSX é aberto com openpyxl para conferir o conteúdo.

FINALIDADE DE NEGÓCIO:
Garante que o trabalho dividido em partes fica coerente com a tarefa
principal (decisão de 2026-12-08: só a principal passa por RDM e validação, e
ela só é entregue com todas as subtarefas concluídas) e que o histórico
completo pode ser emitido como documento. As dependências entre tarefas foram
removidas (8befeeb; confirmado em 2026-12-08).

CONTEXTO NO SISTEMA:
Reaproveita `URL`, `_nova`, `_prazo` e a fixture `equipe` de
`tests/test_tarefas.py`; exercita `app/api/routes/tarefas.py` e
`app/services/tarefas/servico_tarefas.py`, além da busca global
(`/api/busca`).

===============================================================================
"""

from datetime import datetime, timedelta

from tests.apoio_tarefas import concluir_subtarefas, formulario_rdm, iniciar
from tests.test_tarefas import URL, _nova, equipe  # noqa: F401  (fixture da equipe)


def _mover(cliente, h, numero, acao, **extra):
    """Atalho para `POST /{numero}/mover` (iniciar, entregar, validar, concluir, reabrir...)."""
    return cliente.post(f"{URL}/{numero}/mover", json={"acao": acao, **extra}, headers=h)


def _mae_em_andamento(cliente, h, equipe_id, **extra):
    """Tarefa principal da equipe já em andamento (RDM enviada pela Ana e aprovada pela Lia, que cria 2 subtarefas)."""
    mae = _nova(cliente, h["lia"], equipe_id, **extra)
    assert iniciar(cliente, h["ana"], h["lia"], mae["numero"]).status_code == 200
    return cliente.get(f"{URL}/{mae['numero']}", headers=h["lia"]).json()


def test_subtarefa_herda_da_mae_e_a_mae_so_e_entregue_com_as_subtarefas_concluidas(cliente, equipe):
    """A subtarefa herda equipe, marcadores, responsáveis e prazo; só há um nível; a mãe só vai para validação sem subtarefa aberta."""
    ids, h, equipe_id = equipe
    marcador = cliente.post(f"{URL}/equipes/{equipe_id}/marcadores", json={"nome": "Urgente"}, headers=h["lia"]).json()
    mae = _mae_em_andamento(cliente, h, equipe_id, responsaveis_ids=[ids["ana"], ids["beto"]], marcadores_ids=[marcador["id"]])
    da_rdm = [x["numero"] for x in mae["subtarefas"]]
    assert len(da_rdm) == 2  # execução e rollback da RDM
    r = cliente.post(f"{URL}/{mae['numero']}/subtarefas", json={"titulo": "Levantar dados"}, headers=h["lia"])
    assert r.status_code == 201, r.text
    sub = r.json()
    assert sub["tarefa_pai"]["numero"] == mae["numero"] and sub["equipe"]["id"] == equipe_id and [m["id"] for m in sub["marcadores"]] == [marcador["id"]]
    assert sub["responsavel"]["id"] == ids["ana"] and len(sub["responsaveis"]) == 2 and sub["prazo"] == mae["prazo"]
    assert sub["pode_criar_subtarefa"] is False  # subtarefa não tem subtarefa
    assert cliente.post(f"{URL}/{sub['numero']}/subtarefas", json={"titulo": "Neto"}, headers=h["lia"]).status_code == 400
    # Prazo da subtarefa não passa do da mãe
    depois = (datetime.fromisoformat(mae["prazo"]) + timedelta(days=1)).isoformat()
    assert cliente.post(f"{URL}/{mae['numero']}/subtarefas", json={"titulo": "Tarde", "prazo": depois}, headers=h["lia"]).status_code == 400
    # Quem não edita a mãe não cria
    assert cliente.post(f"{URL}/{mae['numero']}/subtarefas", json={"titulo": "X"}, headers=h["caio"]).status_code in (403, 404)

    detalhe = cliente.get(f"{URL}/{mae['numero']}", headers=h["lia"]).json()
    assert sorted(s["numero"] for s in detalhe["subtarefas"]) == sorted([*da_rdm, sub["numero"]])
    assert detalhe["subtarefas_total"] == 3 and detalhe["subtarefas_concluidas"] == 0
    # Com subtarefa aberta, a mãe não vai para validação; a recusa diz quais estão abertas
    r = _mover(cliente, h["ana"], mae["numero"], "entregar")
    assert r.status_code == 409 and r.json()["codigo"] == "subtarefas_abertas" and f"#{sub['numero']}" in r.json()["detalhe"]
    # Concluídas todas, vai; a subtarefa ganha só um registro do movimento da mãe, sem sair do lugar
    concluir_subtarefas(cliente, h["ana"], mae["numero"])
    antes = cliente.get(f"{URL}/{sub['numero']}", headers=h["lia"]).json()
    assert _mover(cliente, h["ana"], mae["numero"], "entregar").json()["status"] == "em_validacao"
    agora = cliente.get(f"{URL}/{sub['numero']}", headers=h["lia"]).json()
    assert (agora["status"], agora["estagio_id"], agora["versao"]) == (antes["status"], antes["estagio_id"], antes["versao"]) == ("concluida", antes["estagio_id"], antes["versao"])
    linha = cliente.get(f"{URL}/{sub['numero']}/linha-do-tempo", headers=h["lia"]).json()["itens"]
    registros = [e["titulo"] for e in linha if f"Tarefa mãe #{mae['numero']} movida" in e["titulo"]]
    assert "Em andamento → Em validação" in " ".join(registros)
    # Com a mãe em validação, a subtarefa não é reaberta (reabra a mãe antes)
    assert _mover(cliente, h["lia"], sub["numero"], "reabrir", texto="faltou algo").status_code == 409
    assert _mover(cliente, h["lia"], mae["numero"], "validar").json()["status"] == "concluida"


def test_subtarefa_so_nasce_com_a_mae_em_andamento(cliente, equipe):
    """Subtarefa só a partir de Em andamento: com a mãe em Não iniciado ou em Em aprovação (RDM pendente), a criação é recusada."""
    ids, h, equipe_id = equipe
    mae = _nova(cliente, h["lia"], equipe_id, responsavel_id=ids["ana"])
    url = f"{URL}/{mae['numero']}/subtarefas"
    assert cliente.post(url, json={"titulo": "Cedo"}, headers=h["lia"]).status_code == 409
    assert cliente.post(f"{URL}/{mae['numero']}/rdm/enviar", json=formulario_rdm(), headers=h["ana"]).status_code == 200
    assert cliente.get(f"{URL}/{mae['numero']}", headers=h["lia"]).json()["status"] == "em_aprovacao"
    assert cliente.post(url, json={"titulo": "Ainda cedo"}, headers=h["lia"]).status_code == 409
    assert cliente.post(f"{URL}/{mae['numero']}/rdm/aprovar", headers=h["lia"]).status_code == 200
    assert cliente.post(url, json={"titulo": "Agora"}, headers=h["lia"]).status_code == 201


def test_subtarefa_inicia_sem_rdm_e_conclui_sem_validacao(cliente, equipe):
    """A subtarefa de equipe não passa por RDM nem validação: Não iniciado → Em andamento → Concluída, pelo responsável."""
    ids, h, equipe_id = equipe
    mae = _mae_em_andamento(cliente, h, equipe_id, responsavel_id=ids["ana"])
    sub = cliente.post(f"{URL}/{mae['numero']}/subtarefas", json={"titulo": "Conferir"}, headers=h["lia"]).json()
    detalhe = cliente.get(f"{URL}/{sub['numero']}", headers=h["ana"]).json()
    acoes = detalhe["acoes"]
    assert "iniciar" in acoes and "solicitar_aprovacao" not in acoes
    # A linha de etapas da subtarefa só tem as etapas dela; a da mãe continua completa
    assert [e["status"] for e in detalhe["etapas"]] == ["a_fazer", "em_andamento", "atrasado", "concluida"]
    assert len(cliente.get(f"{URL}/{mae['numero']}", headers=h["lia"]).json()["etapas"]) == 6
    assert _mover(cliente, h["ana"], sub["numero"], "solicitar_aprovacao").status_code == 403
    assert _mover(cliente, h["ana"], sub["numero"], "iniciar").json()["status"] == "em_andamento"
    acoes = cliente.get(f"{URL}/{sub['numero']}", headers=h["ana"]).json()["acoes"]
    assert {"pausar", "concluir_subtarefa"} <= set(acoes) and not {"entregar", "validar", "devolver"} & set(acoes)
    assert _mover(cliente, h["ana"], sub["numero"], "entregar").status_code == 403
    assert _mover(cliente, h["ana"], sub["numero"], "concluir_subtarefa").json()["status"] == "concluida"
    # A mãe não muda, e não há subtarefa em validação nos indicadores
    assert cliente.get(f"{URL}/{mae['numero']}", headers=h["lia"]).json()["status"] == "em_andamento"
    lista = cliente.get(URL, params={"escopo": "equipe", "equipe_id": equipe_id}, headers=h["lia"]).json()
    assert lista["indicadores"]["subtarefas_em_validacao"] == 0
    # Reabrir (liderança, com a mãe aberta) volta para Em andamento
    assert _mover(cliente, h["lia"], sub["numero"], "reabrir", texto="faltou algo").json()["status"] == "em_andamento"


def test_subtarefas_ficam_fora_das_listas_e_tem_quadro_proprio(cliente, equipe):
    """Listas e busca global mostram só a mãe; as subtarefas têm o escopo próprio "subtarefas"."""
    ids, h, equipe_id = equipe
    mae = _mae_em_andamento(cliente, h, equipe_id, responsavel_id=ids["ana"])
    sub = cliente.post(f"{URL}/{mae['numero']}/subtarefas", json={"titulo": "Parte 1"}, headers=h["lia"]).json()
    todas = sorted([*(x["numero"] for x in mae["subtarefas"]), sub["numero"]])
    # Equipe, minhas e pessoa só têm a mãe
    for params, quem in (({"escopo": "equipe", "equipe_id": equipe_id}, "lia"), ({"escopo": "minhas"}, "ana"), ({"escopo": "pessoa", "login": "ana"}, "lia")):
        numeros = [i["numero"] for i in cliente.get(URL, params=params, headers=h[quem]).json()["itens"]]
        assert mae["numero"] in numeros and not set(todas) & set(numeros), params
    # Quadro próprio das subtarefas
    r = cliente.get(URL, params={"escopo": "subtarefas", "tarefa": mae["numero"]}, headers=h["lia"])
    assert r.status_code == 200, r.text
    corpo = r.json()
    assert sorted(i["numero"] for i in corpo["itens"]) == todas
    assert corpo["contexto"]["tipo"] == "subtarefas" and corpo["contexto"]["titulo"].endswith(f"Tarefa {mae['titulo']} - Subtarefas")
    assert corpo["contexto"]["equipe_id"] == equipe_id and corpo["contexto"]["tarefa_numero"] == mae["numero"]
    assert cliente.get(URL, params={"escopo": "subtarefas"}, headers=h["lia"]).status_code == 400
    # Quem não vê a mãe não vê o quadro; busca global também não traz a subtarefa
    assert cliente.get(URL, params={"escopo": "subtarefas", "tarefa": mae["numero"]}, headers=h["caio"]).status_code == 404
    achados = cliente.get("/api/busca", params={"q": "Parte 1"}, headers=h["ana"]).json()
    assert all(x.get("id") != str(sub["numero"]) for x in (achados if isinstance(achados, list) else achados.get("resultados", [])))


def test_mudar_estagio_da_mae_registra_nas_subtarefas(cliente, equipe):
    """Trocar a coluna da mãe gera um registro na linha do tempo da filha, mas a filha fica onde está."""
    ids, h, equipe_id = equipe
    base = f"{URL}/equipes/{equipe_id}/estagios"
    a, b, v, c = [e["id"] for e in cliente.get(base, headers=h["lia"]).json()]
    novo = [{"id": a, "nome": "A fazer", "categoria": "a_fazer", "cor_indice": 0},
            {"id": b, "nome": "Em andamento", "categoria": "em_andamento", "cor_indice": 4}, {"nome": "Em execução", "categoria": "em_andamento", "cor_indice": 3},
            {"id": v, "nome": "Em validação", "categoria": "em_validacao", "cor_indice": 5}, {"id": c, "nome": "Concluída", "categoria": "concluida", "cor_indice": 10}]
    r = cliente.put(base, json={"estagios": novo}, headers=h["lia"])
    assert r.status_code == 200, r.text
    execucao = next(e["id"] for e in r.json() if e["nome"] == "Em execução")
    mae = _mae_em_andamento(cliente, h, equipe_id, responsavel_id=ids["ana"])
    sub = cliente.post(f"{URL}/{mae['numero']}/subtarefas", json={"titulo": "Parte 1"}, headers=h["lia"]).json()
    assert cliente.post(f"{URL}/{mae['numero']}/estagio", json={"estagio_id": execucao}, headers=h["lia"]).status_code == 200
    linha = cliente.get(f"{URL}/{sub['numero']}/linha-do-tempo", headers=h["lia"]).json()["itens"]
    assert any("estágio" in e["titulo"] and "movida" in e["titulo"] for e in linha)
    assert cliente.get(f"{URL}/{sub['numero']}", headers=h["lia"]).json()["estagio_id"] == a


def test_excluir_a_mae_leva_as_subtarefas(cliente, equipe):
    """Excluir a tarefa mãe exclui junto as subtarefas."""
    ids, h, equipe_id = equipe
    mae = _mae_em_andamento(cliente, h, equipe_id, responsavel_id=ids["ana"])
    sub = cliente.post(f"{URL}/{mae['numero']}/subtarefas", json={"titulo": "Parte 1"}, headers=h["lia"]).json()
    assert cliente.delete(f"{URL}/{mae['numero']}", headers=h["lia"]).status_code == 204
    assert cliente.get(f"{URL}/{sub['numero']}", headers=h["lia"]).status_code == 404


def test_memorial_da_tarefa_pdf_e_xlsx_com_todos_os_acontecimentos(cliente, equipe):
    """O memorial (PDF ou planilha com abas Resumo e Acontecimentos) traz todo o histórico da tarefa."""
    import io

    from openpyxl import load_workbook

    ids, h, equipe_id = equipe
    mae = _nova(cliente, h["lia"], equipe_id, responsavel_id=ids["ana"])
    cliente.post(f"{URL}/{mae['numero']}/comentarios", data={"texto": "Primeiro comentário"}, headers=h["lia"])
    assert iniciar(cliente, h["ana"], h["lia"], mae["numero"]).status_code == 200
    detalhe = cliente.get(f"{URL}/{mae['numero']}", headers=h["lia"]).json()
    assert detalhe["dias_em_aberto"] == 0
    pdf = cliente.get(f"{URL}/{mae['numero']}/memorial", params={"formato": "pdf"}, headers=h["lia"])
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF") and "memorial-tarefa" in pdf.headers["content-disposition"]
    xlsx = cliente.get(f"{URL}/{mae['numero']}/memorial", params={"formato": "xlsx"}, headers=h["lia"])
    assert xlsx.status_code == 200
    planilha = load_workbook(io.BytesIO(xlsx.content))
    assert planilha.sheetnames == ["Resumo", "Acontecimentos"]
    texto = " ".join(str(c.value) for linha in planilha["Acontecimentos"].iter_rows() for c in linha if c.value)
    assert "Primeiro comentário" in texto and "enviada para aprovação" in texto and "aprovada" in texto
    resumo = " ".join(str(c.value) for linha in planilha["Resumo"].iter_rows() for c in linha if c.value)
    assert "dia(s) em aberto" in resumo
    # Quem não vê a tarefa não emite o memorial
    assert cliente.get(f"{URL}/{mae['numero']}/memorial", headers=h["caio"]).status_code == 404


def test_subtarefa_herda_responsaveis_da_mae_e_acompanha_as_mudancas(cliente, equipe):
    """Responsáveis da mãe estão sempre na filha (entram e saem junto); a filha pode ter extras."""
    ids, h, equipe_id = equipe
    mae = _mae_em_andamento(cliente, h, equipe_id, responsaveis_ids=[ids["ana"]])
    # Na criação, os da mãe vêm sempre; o informado entra além deles
    sub = cliente.post(f"{URL}/{mae['numero']}/subtarefas", json={"titulo": "Levantar dados", "responsaveis_ids": [ids["lia"]]}, headers=h["lia"]).json()
    assert [p["id"] for p in sub["responsaveis"]] == [ids["ana"], ids["lia"]] and sub["responsavel"]["id"] == ids["ana"]

    def ler(n):
        """Detalhe atual da tarefa `n` (a `versao` muda a cada edição e é exigida no PUT)."""
        return cliente.get(f"{URL}/{n}", headers=h["lia"]).json()

    def editar_mae(responsaveis):
        """Edita a mãe trocando só os responsáveis, com a versão atual (controle de edição concorrente)."""
        corpo = {"titulo": mae["titulo"], "prioridade": "normal", "responsaveis_ids": responsaveis, "versao": ler(mae["numero"])["versao"]}
        return cliente.put(f"{URL}/{mae['numero']}", json=corpo, headers=h["lia"])

    # Quem entra na mãe entra na subtarefa (que mantém os seus extras)
    assert editar_mae([ids["ana"], ids["beto"]]).status_code == 200
    assert {p["id"] for p in ler(sub["numero"])["responsaveis"]} == {ids["ana"], ids["beto"], ids["lia"]}
    # A subtarefa não perde os da mãe, mas pode ganhar outros
    corpo = {"titulo": sub["titulo"], "prioridade": "normal", "versao": ler(sub["numero"])["versao"]}
    assert cliente.put(f"{URL}/{sub['numero']}", json={**corpo, "responsaveis_ids": [ids["lia"]]}, headers=h["lia"]).status_code == 400
    assert cliente.put(f"{URL}/{sub['numero']}", json={**corpo, "responsaveis_ids": [ids["ana"], ids["beto"]]}, headers=h["lia"]).status_code == 200
    # Quem sai da mãe sai da subtarefa; o principal passa para quem ficou
    assert editar_mae([ids["beto"]]).status_code == 200
    depois = ler(sub["numero"])
    assert [p["id"] for p in depois["responsaveis"]] == [ids["beto"]] and depois["responsavel"]["id"] == ids["beto"]


def test_concluir_direto_pela_lideranca_conclui_as_subtarefas_abertas(cliente, equipe):
    """O atalho da liderança continua (decisão de 2026-12-08): concluir a mãe direto conclui junto as subtarefas abertas, com histórico."""
    ids, h, equipe_id = equipe
    mae = _mae_em_andamento(cliente, h, equipe_id, responsavel_id=ids["ana"])
    subs = [cliente.post(f"{URL}/{mae['numero']}/subtarefas", json={"titulo": t}, headers=h["lia"]).json() for t in ("A fazer", "Em andamento", "Já concluída")]
    assert _mover(cliente, h["ana"], subs[1]["numero"], "iniciar").status_code == 200
    assert _mover(cliente, h["ana"], subs[2]["numero"], "iniciar").status_code == 200
    assert _mover(cliente, h["ana"], subs[2]["numero"], "concluir_subtarefa").json()["status"] == "concluida"
    assert _mover(cliente, h["lia"], mae["numero"], "concluir").json()["status"] == "concluida"
    for numero in [*(x["numero"] for x in mae["subtarefas"]), *(s["numero"] for s in subs)]:
        detalhe = cliente.get(f"{URL}/{numero}", headers=h["lia"]).json()
        assert detalhe["status"] == "concluida", detalhe["titulo"]
    linha = cliente.get(f"{URL}/{subs[0]['numero']}/linha-do-tempo", headers=h["lia"]).json()["itens"]
    assert any(e["tipo"] == "validada" and f"mãe #{mae['numero']}" in e["titulo"] for e in linha)
    # Reabrir a mãe não reabre as filhas
    assert _mover(cliente, h["lia"], mae["numero"], "reabrir", texto="ajuste").json()["status"] == "em_andamento"
    assert cliente.get(f"{URL}/{subs[0]['numero']}", headers=h["lia"]).json()["status"] == "concluida"
