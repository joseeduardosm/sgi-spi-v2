# Criado por José Eduardo Santana Martins
# Este arquivo serve para testar empresas, prepostos, cadastro, carteira e documentos do contrato.
"""MVP 1: empresas, prepostos, cadastro, carteira, detalhe, documentos e histórico do contrato."""

from datetime import date
from decimal import Decimal

from tests.apoio_contratos import PDF, criar_contrato, criar_empresa, dados_contrato, gerar_cnpj, gerar_cpf, item, restringir_contratos, trocar_equipe_pela_portaria
from tests.conftest import cabecalho, criar_usuario

from app.schemas.contratos.validadores import cnpj_valido, cpf_valido
from app.services.contratos import calculos


# --- Cálculos --------------------------------------------------------------------------------

def test_datas_de_vigencia():
    """Fim da vigência, contagem de meses e montagem das vigências com prorrogação."""
    # 31/01 + 1 mês = 28/02 (fevereiro mais curto) − 1 dia = 27/02
    assert calculos.calcular_data_fim(date(2026, 1, 1), 12) == date(2026, 12, 31)
    assert calculos.calcular_data_fim(date(2026, 1, 31), 1) == date(2026, 2, 27)
    assert calculos.meses_em(date(2026, 1, 1), date(2026, 12, 31)) == 12
    assert calculos.meses_em(date(2026, 1, 15), date(2026, 1, 20)) == 1
    vigencias = calculos.montar_vigencias(date(2026, 1, 1), date(2027, 12, 31), 12, [(date(2027, 1, 1), date(2027, 12, 31))])
    assert [(v.sequencia, v.inicio, v.fim) for v in vigencias] == [
        (1, date(2026, 1, 1), date(2026, 12, 31)),
        (2, date(2027, 1, 1), date(2027, 12, 31)),
    ]


def test_situacao_do_contrato():
    """Ativo, a vencer (≤ 90 dias), encerrado e situação forçada."""
    fim = date(2026, 12, 31)
    assert calculos.calcular_situacao(fim, None, date(2026, 6, 1)) == "ativo"
    assert calculos.calcular_situacao(fim, None, date(2026, 10, 2)) == "a_vencer"
    assert calculos.calcular_situacao(fim, None, date(2027, 1, 1)) == "encerrado"
    assert calculos.calcular_situacao(fim, "suspenso", date(2026, 6, 1)) == "suspenso"


def test_valor_global_da_vigencia_atual():
    """Base mensal e valor global (12 meses do contínuo + limite do sob demanda)."""
    itens = [
        calculos.ItemValor("continuo", Decimal(2), Decimal(0), Decimal("1000")),
        calculos.ItemValor("sob_demanda", Decimal(0), Decimal(100), Decimal("10.50")),
    ]
    assert calculos.base_mensal(itens) == Decimal("2000.00")
    assert calculos.valor_global(itens, 12) == Decimal("25050.00")
    # Limite da vigência (prorrogação) substitui a quantidade original do item sob demanda
    assert calculos.valor_global(itens, 12, [None, Decimal(50)]) == Decimal("24525.00")
    assert calculos.valor_global(itens, 12, valor_reajustado=Decimal("30000")) == Decimal("30000.00")


def test_validadores_de_documentos():
    """CNPJ e CPF válidos (gerados) e inválidos."""
    assert cnpj_valido(gerar_cnpj("112223330001")) and not cnpj_valido("11222333000100")
    assert cpf_valido(gerar_cpf("123456789")) and not cpf_valido("11111111111")


# --- Empresas e prepostos ---------------------------------------------------------------------

def test_empresa_cnpj_unico_e_validado(cliente, admin):
    """CNPJ duplicado dá 409; dígito verificador errado dá 422."""
    empresa = criar_empresa(cliente, admin)
    assert len(empresa["cnpj"]) == 14
    repetida = {"cnpj": empresa["cnpj"], "razao_social": "Outra"}
    assert cliente.post("/api/contratos/empresas", json=repetida, headers=admin).status_code == 409
    r = cliente.post("/api/contratos/empresas", json={"cnpj": "11.222.333/0001-00", "razao_social": "X"}, headers=admin)
    assert r.status_code == 422 and "CNPJ inválido" in r.json()["detalhe"]


def test_prepostos_e_busca_em_qualquer_dado(cliente, admin):
    """Preposto com CPF único na empresa; a busca da empresa encontra pelo nome do preposto."""
    empresa = criar_empresa(cliente, admin)
    criar_empresa(cliente, admin, base="99888777", razao="Outra Empresa SA")
    preposto = {"cpf": gerar_cpf("123456789"), "nome": "Maria Preposta", "email": "maria@acme.com", "cargo": "Gerente"}
    r = cliente.post(f"/api/contratos/empresas/{empresa['id']}/prepostos", json=preposto, headers=admin)
    assert r.status_code == 201 and r.json()["prepostos"][0]["nome"] == "Maria Preposta"
    assert cliente.post(f"/api/contratos/empresas/{empresa['id']}/prepostos", json=preposto, headers=admin).status_code == 409

    lista = cliente.get("/api/contratos/empresas", params={"busca": "maria"}, headers=admin).json()
    assert lista["total"] == 1 and lista["itens"][0]["prepostos"] == ["Maria Preposta"]
    ordenada = cliente.get("/api/contratos/empresas", params={"ordenar": "razao_social", "direcao": "desc"}, headers=admin).json()
    assert [e["razao_social"] for e in ordenada["itens"]] == ["Outra Empresa SA", "ACME Serviços Ltda"]

    preposto_id = r.json()["prepostos"][0]["id"]
    alterado = {**preposto, "nome": "Maria Souza", "ativo": False}
    r = cliente.put(f"/api/contratos/empresas/{empresa['id']}/prepostos/{preposto_id}", json=alterado, headers=admin)
    assert r.json()["prepostos"][0] == {**r.json()["prepostos"][0], "nome": "Maria Souza", "ativo": False}
    assert cliente.delete(f"/api/contratos/empresas/{empresa['id']}/prepostos/{preposto_id}", headers=admin).status_code == 204


def test_preposto_sem_cpf_e_aceito_e_cpf_informado_continua_validado(cliente, admin):
    """O CPF do preposto é opcional (vários sem CPF na mesma empresa); se informado, continua válido e único."""
    empresa = criar_empresa(cliente, admin)
    base = f"/api/contratos/empresas/{empresa['id']}/prepostos"
    for corpo in ({"nome": "Sem CPF Um"}, {"nome": "Sem CPF Dois", "cpf": ""}, {"nome": "Sem CPF Três", "cpf": "   "}):
        assert cliente.post(base, json=corpo, headers=admin).status_code == 201
    prepostos = cliente.get(f"/api/contratos/empresas/{empresa['id']}", headers=admin).json()["prepostos"]
    assert len(prepostos) == 3 and all(p["cpf"] is None for p in prepostos)
    # Informado: precisa ser válido e continua único na empresa
    assert cliente.post(base, json={"nome": "Cpf Ruim", "cpf": "111.111.111-11"}, headers=admin).status_code == 422
    valido = {"nome": "Com CPF", "cpf": gerar_cpf("123456789")}
    assert cliente.post(base, json=valido, headers=admin).status_code == 201
    assert cliente.post(base, json={**valido, "nome": "Repetido"}, headers=admin).status_code == 409


def test_empresa_com_contrato_nao_e_excluida_e_inativa_nao_e_opcao(cliente, admin):
    """Empresa com contrato não é excluída (409); inativa sai das opções e não pode ser usada."""
    contrato = criar_contrato(cliente, admin)
    empresa_id = contrato["empresa"]["id"]
    assert cliente.delete(f"/api/contratos/empresas/{empresa_id}", headers=admin).status_code == 409
    dados = {"cnpj": contrato["empresa"]["cnpj"], "razao_social": "ACME Serviços Ltda", "ativa": False}
    assert cliente.put(f"/api/contratos/empresas/{empresa_id}", json=dados, headers=admin).status_code == 200
    assert cliente.get("/api/contratos/empresas/opcoes", headers=admin).json() == []
    r = cliente.post("/api/contratos", json=dados_contrato(empresa_id, "002/2026"), headers=admin)
    assert r.status_code == 400 and "empresa ativa" in r.json()["detalhe"]


# --- Contrato -------------------------------------------------------------------------------

def test_cadastro_calcula_data_final_e_valor_global(cliente, admin):
    """O cadastro calcula data final, base mensal e valor global, e sugere o próximo número."""
    usuario_id = criar_usuario("gestora")
    contrato = criar_contrato(cliente, admin, equipe={"gestor": usuario_id})
    assert contrato["numero"] == "001/2026" and contrato["data_fim"] == "2026-12-31"
    assert contrato["base_mensal"] == "2000.00" and contrato["valor_global"] == "25050.00"
    assert [i["ordem"] for i in contrato["itens"]] == [1, 2]
    assert contrato["itens"][0]["unidade_fornecimento"] == "posto"
    assert contrato["itens"][0]["quantidade_total"] == "24.0000" and contrato["itens"][1]["quantidade_total"] == "100.0000"
    assert contrato["equipe"] == [{**contrato["equipe"][0], "papel": "gestor", "usuario_id": usuario_id, "login": "gestora"}]
    assert contrato["permissoes"] == {"pode_editar": True, "pode_excluir": True, "pode_administrar": True, "pode_gerir_autoridades": True, "pode_editar_processo_financeiro": True}
    assert contrato["data_limite_maxima"] == "2030-12-31"
    assert cliente.get("/api/contratos/proximo-numero", params={"ano": 2026}, headers=admin).json()["numero"] == "002/2026"


def test_numero_unico_e_regras_de_itens(cliente, admin):
    """Número repetido (mesmo sem zeros à esquerda) dá 409; itens e vigências inválidos dão 422."""
    contrato = criar_contrato(cliente, admin)
    r = cliente.post("/api/contratos", json=dados_contrato(contrato["empresa"]["id"], "1/2026"), headers=admin)
    assert r.status_code == 409
    r = cliente.post("/api/contratos", json=dados_contrato(contrato["empresa"]["id"], "002/2026", itens=[item(quantidade_mensal="0")]), headers=admin)
    assert r.status_code == 422
    r = cliente.post("/api/contratos", json=dados_contrato(contrato["empresa"]["id"], "002/2026", vigencia_maxima_meses=6), headers=admin)
    assert r.status_code == 422


def test_numero_em_formato_livre(cliente, admin):
    """O número aceita qualquer formato (até 60 caracteres), é único sem diferenciar maiúsculas e dá nome aos arquivos."""
    contrato = criar_contrato(cliente, admin, numero="  CT-45/2025 SPI  ")
    assert contrato["numero"] == "CT-45/2025 SPI" and contrato["sequencial"] is None and contrato["ano"] is None
    empresa = contrato["empresa"]["id"]
    assert cliente.post("/api/contratos", json=dados_contrato(empresa, "ct-45/2025 spi"), headers=admin).status_code == 409
    assert cliente.post("/api/contratos", json=dados_contrato(empresa, "x" * 61), headers=admin).status_code == 422
    assert cliente.post("/api/contratos", json=dados_contrato(empresa, "   "), headers=admin).status_code == 422
    so_digitos = criar_contrato(cliente, admin, empresa_id=empresa, numero="20214514")
    assert (so_digitos["numero"], so_digitos["sequencial"]) == ("20214514", None)
    assert [c["numero"] for c in cliente.get("/api/contratos", params={"busca": "20214514"}, headers=admin).json()["itens"]] == ["20214514"]
    # NNN/AAAA continua separado em sequencial e ano (ordenação e próximo número)
    outro = criar_contrato(cliente, admin, empresa_id=empresa, numero="7/2026")
    assert (outro["numero"], outro["sequencial"], outro["ano"]) == ("7/2026", 7, 2026)
    assert cliente.get("/api/contratos/proximo-numero", params={"ano": 2026}, headers=admin).json()["numero"] == "008/2026"
    # Busca por trecho do número livre; arquivos com o número saneado
    assert [c["numero"] for c in cliente.get("/api/contratos", params={"busca": "ct-45"}, headers=admin).json()["itens"]] == ["CT-45/2025 SPI"]
    r = cliente.get(f"/api/contratos/{contrato['id']}/itens/pdf", headers=admin)
    assert 'filename="ITENS_SPI_CT_45_2025_SPI.pdf"' in r.headers["content-disposition"]
    # Edição: pode manter o próprio número e trocar por outro livre
    corpo = dados_contrato(empresa, "Contrato 99", versao=outro["versao"])
    r = cliente.put(f"/api/contratos/{outro['id']}", json=corpo, headers=admin)
    assert r.status_code == 200, r.text
    assert (r.json()["numero"], r.json()["sequencial"]) == ("Contrato 99", None)


def test_busca_por_numero_empresa_apelido_e_objeto(cliente, admin):
    """A carteira encontra por número, apelido, empresa e objeto."""
    contrato = criar_contrato(cliente, admin)
    criar_contrato(cliente, admin, empresa_id=contrato["empresa"]["id"], numero="002/2025", apelido="Vigilância", objeto="Vigilância patrimonial")
    for busca, esperado in [("001/2026", ["001/2026"]), ("vigil", ["002/2025"]), ("acme", ["001/2026", "002/2025"]), ("predial", ["001/2026"])]:
        r = cliente.get("/api/contratos", params={"busca": busca}, headers=admin).json()
        assert [c["numero"] for c in r["itens"]] == esperado, busca


def test_alteracao_com_versao_itens_e_historico(cliente, admin):
    """Alteração com versão correta; versão antiga dá 409; item salvo não muda nome; histórico registra a mudança."""
    contrato = criar_contrato(cliente, admin)
    # Reordena os itens (o sob demanda primeiro) e altera o preço do contínuo
    itens = [{**item(), "id": contrato["itens"][1]["id"], **_campos_item(contrato["itens"][1])}, {**item(), "id": contrato["itens"][0]["id"], "valor_unitario": "1100.00"}]
    dados = dados_contrato(contrato["empresa"]["id"], apelido="Limpeza anexo", itens=itens, versao=contrato["versao"])
    r = cliente.put(f"/api/contratos/{contrato['id']}", json=dados, headers=admin)
    assert r.status_code == 200, r.text
    alterado = r.json()
    assert [i["descricao"] for i in alterado["itens"]] == ["Material", "Limpeza"] and alterado["versao"] == 2
    assert alterado["base_mensal"] == "2200.00"

    # Versão antiga → 409
    assert cliente.put(f"/api/contratos/{contrato['id']}", json=dados, headers=admin).status_code == 409

    # Item salvo pode mudar de nome direto (regra 10, decisão de 2026-11-30); tipo e pró-rata só pela correção de itens
    pro_rata_antes = itens[1]["calcula_pro_rata"]
    itens[1].update(calcula_pro_rata=not pro_rata_antes)
    dados.update(itens=itens, versao=2)
    r = cliente.put(f"/api/contratos/{contrato['id']}", json=dados, headers=admin)
    assert r.status_code == 400 and "Correções de itens" in r.json()["detalhe"]
    itens[1].update(calcula_pro_rata=pro_rata_antes, descricao="Limpeza pesada")
    r = cliente.put(f"/api/contratos/{contrato['id']}", json=dados, headers=admin)
    assert r.status_code == 200, r.text
    assert [i["descricao"] for i in r.json()["itens"]] == ["Material", "Limpeza pesada"]

    historico = cliente.get(f"/api/contratos/{contrato['id']}/historico", headers=admin).json()
    assert {"campo": "apelido", "de": "Limpeza sede", "para": "Limpeza anexo"}.items() <= historico[0].items()


def _campos_item(lido: dict) -> dict:
    """Campos que o PUT não muda (descrição, tipo, pró-rata) do item lido + valores do sob demanda, para reenviar o item sem mudanças."""
    return {c: lido[c] for c in ("descricao", "tipo", "calcula_pro_rata")} | {"quantidade_mensal": "0", "quantidade_total": "100", "valor_unitario": "10.50"}


def test_equipe_troca_encerra_designacao_anterior(cliente, admin):
    """Trocar o fiscal (pela portaria) encerra a designação anterior e aparece no histórico; o PUT do contrato não troca a equipe."""
    a, b = criar_usuario("fiscal-a"), criar_usuario("fiscal-b")
    contrato = criar_contrato(cliente, admin, equipe={"fiscal_tecnico": a})
    dados = dados_contrato(contrato["empresa"]["id"], equipe={"fiscal_tecnico": b}, versao=1,
                           itens=[{**item(), "id": contrato["itens"][0]["id"]}])
    dados["itens"].append({**_campos_item(contrato["itens"][1]), **{k: v for k, v in item().items() if k.startswith("codigo")}, "id": contrato["itens"][1]["id"]})
    # Nem o SuperRoot troca a equipe pelo Editar
    r = cliente.put(f"/api/contratos/{contrato['id']}", json=dados, headers=admin)
    assert r.status_code == 400 and "portaria" in r.json()["detalhe"]
    trocar_equipe_pela_portaria(contrato["id"], {"fiscal_tecnico": b})
    assert [m["login"] for m in cliente.get(f"/api/contratos/{contrato['id']}", headers=admin).json()["equipe"]] == ["fiscal-b"]
    historico = cliente.get(f"/api/contratos/{contrato['id']}/historico", headers=admin).json()
    assert any(h["campo"] == "equipe.fiscal_tecnico" and h["para"] == "Pessoa Teste" for h in historico)


def test_poderes_iguais_da_equipe_e_bloqueio_de_estranhos(cliente, admin):
    """Os papéis da equipe têm poderes iguais; estranhos (mesmo com ACL) e leitores não alteram."""
    membro, estranho, leitor = criar_usuario("suplente"), criar_usuario("estranho"), criar_usuario("leitor")
    chefe = criar_usuario("chefe")
    restringir_contratos(cliente, admin, {membro: "MODIFICACAO", estranho: "MODIFICACAO", leitor: "LEITURA", chefe: "CONTROLE_TOTAL"})
    contrato = criar_contrato(cliente, admin, equipe={"fiscal_tecnico_suplente": membro})
    # A equipe só muda por portaria: o corpo repete a equipe vigente, senão a edição é recusada
    dados = {**dados_contrato(contrato["empresa"]["id"], apelido="Novo", equipe={"fiscal_tecnico_suplente": membro}), "versao": 1}
    dados["itens"] = [{**item(), "id": contrato["itens"][0]["id"]}]
    dados["itens"].append({**item(), **_campos_item(contrato["itens"][1]), "id": contrato["itens"][1]["id"]})

    r = cliente.put(f"/api/contratos/{contrato['id']}", json=dados, headers=cabecalho(cliente, "estranho"))
    assert r.status_code == 403 and r.json()["codigo"] == "acesso_negado"
    assert cliente.get(f"/api/contratos/{contrato['id']}", headers=cabecalho(cliente, "estranho")).json()["permissoes"]["pode_editar"] is False
    assert cliente.put(f"/api/contratos/{contrato['id']}", json=dados, headers=cabecalho(cliente, "leitor")).status_code == 403
    r = cliente.put(f"/api/contratos/{contrato['id']}", json=dados, headers=cabecalho(cliente, "suplente"))
    assert r.status_code == 200, r.text
    # Quem tem CONTROLE_TOTAL também edita qualquer contrato, mesmo sem ser da equipe nem o criador
    assert cliente.get(f"/api/contratos/{contrato['id']}", headers=cabecalho(cliente, "chefe")).json()["permissoes"]["pode_editar"] is True
    dados["versao"] = 2
    assert cliente.put(f"/api/contratos/{contrato['id']}", json=dados, headers=cabecalho(cliente, "chefe")).status_code == 200
    # Exclusão: CONTROLE_TOTAL, criador ou integrante da equipe (com MODIFICACAO); estranho e leitor não
    # (usa-se outro contrato com o "suplente" na equipe)
    outro = criar_contrato(cliente, admin, numero="014/2024", empresa_id=contrato["empresa"]["id"], equipe={"fiscal_tecnico_suplente": membro})
    assert cliente.get(f"/api/contratos/{outro['id']}", headers=cabecalho(cliente, "suplente")).json()["permissoes"]["pode_excluir"] is True
    assert cliente.get(f"/api/contratos/{outro['id']}", headers=cabecalho(cliente, "estranho")).json()["permissoes"]["pode_excluir"] is False
    assert cliente.delete(f"/api/contratos/{outro['id']}", headers=cabecalho(cliente, "estranho")).status_code == 403
    assert cliente.delete(f"/api/contratos/{outro['id']}", headers=cabecalho(cliente, "leitor")).status_code == 403
    assert cliente.delete(f"/api/contratos/{outro['id']}", headers=cabecalho(cliente, "suplente")).status_code == 204
    assert cliente.delete(f"/api/contratos/{contrato['id']}", headers=admin).status_code == 204


def test_documentos_importantes(cliente, admin):
    """Catálogo de 23 documentos, envio, download com nome padronizado e recusas."""
    contrato = criar_contrato(cliente, admin, numero="012/2026")
    documentos = cliente.get(f"/api/contratos/{contrato['id']}/documentos", headers=admin).json()
    assert len(documentos) == 23 and not any(d["anexado"] for d in documentos)
    url = f"/api/contratos/{contrato['id']}/documentos/12"
    r = cliente.post(url, files={"arquivo": ("contrato.pdf", PDF, "application/pdf")}, headers=admin)
    assert r.status_code == 200, r.text
    assinado = next(d for d in r.json() if d["codigo"] == 12)
    assert assinado["anexado"] and assinado["tamanho"] == len(PDF) and assinado["nome_arquivo"] == "CONTRATO_ASSINADO_SPI_012_2026.pdf"
    download = cliente.get(f"{url}/arquivo", headers=admin)
    assert download.content == PDF and "CONTRATO_ASSINADO_SPI_012_2026.pdf" in download.headers["content-disposition"]
    r = cliente.post(url, files={"arquivo": ("x.pdf", b"nao e pdf", "application/pdf")}, headers=admin)
    assert r.status_code == 400
    assert cliente.post(f"/api/contratos/{contrato['id']}/documentos/24", files={"arquivo": ("x.pdf", PDF)}, headers=admin).status_code == 400
    assert cliente.get(f"/api/contratos/{contrato['id']}/documentos/1/arquivo", headers=admin).status_code == 404
    # Limpar: o documento volta a "Não anexado"; limpar de novo ou um termo aditivo não é possível
    r = cliente.delete(url, headers=admin)
    assert r.status_code == 200 and not next(d for d in r.json() if d["codigo"] == 12)["anexado"]
    assert cliente.get(f"{url}/arquivo", headers=admin).status_code == 404
    assert cliente.delete(url, headers=admin).status_code == 404
    assert cliente.delete(f"/api/contratos/{contrato['id']}/documentos/24", headers=admin).status_code == 400


def test_relatorio_dos_itens_em_pdf(cliente, admin):
    """Aba Itens: o PDF traz os itens, os códigos, as quantidades e os totais da vigência atual."""
    from io import BytesIO

    from pypdf import PdfReader

    contrato = criar_contrato(cliente, admin, itens=[item(unidade_fornecimento="posto"),
                                                      item("Material", "sob_demanda", quantidade_mensal="0", quantidade_total="100", valor_unitario="10.50")])
    r = cliente.get(f"/api/contratos/{contrato['id']}/itens/pdf", headers=admin)
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert 'filename="ITENS_SPI_001_2026.pdf"' in r.headers["content-disposition"]
    texto = " ".join(p.extract_text() for p in PdfReader(BytesIO(r.content)).pages)
    for trecho in ("Itens financeiros do contrato", "001/2026", "Material", "posto", "demanda", "Base mensal", "R$ 25.050,00", "R$ 1.000,00"):
        assert trecho in texto, trecho
    # Sem ACL de leitura em contratos: 403; contrato inexistente: 404
    restringir_contratos(cliente, admin, {criar_usuario("leitor"): "LEITURA"})
    criar_usuario("sem_acesso")
    assert cliente.get(f"/api/contratos/{contrato['id']}/itens/pdf", headers=cabecalho(cliente, "leitor")).status_code == 200
    assert cliente.get(f"/api/contratos/{contrato['id']}/itens/pdf", headers=cabecalho(cliente, "sem_acesso")).status_code == 403
    assert cliente.get("/api/contratos/00000000-0000-0000-0000-000000000000/itens/pdf", headers=admin).status_code == 404


def test_valor_unitario_com_9_casas(cliente, admin):
    """Preço unitário aceita até 9 casas e volta sem arredondar; 10 casas → 422 (decisão de 2026-12-07)."""
    empresa = criar_empresa(cliente, admin)
    r = cliente.post("/api/contratos", json=dados_contrato(empresa["id"], itens=[item("Impressão", quantidade_mensal="10000", valor_unitario="0.075")]),
                     headers=admin)
    assert r.status_code == 201, r.text
    i = r.json()["itens"][0]
    assert Decimal(i["valor_unitario"]) == Decimal("0.075") and i["valor_unitario"] == "0.075000000"
    r = cliente.post("/api/contratos", json=dados_contrato(empresa["id"], "002/2026", itens=[item(valor_unitario="0.000075001")]), headers=admin)
    assert r.status_code == 201 and r.json()["itens"][0]["valor_unitario"] == "0.000075001", r.text
    assert cliente.post("/api/contratos", json=dados_contrato(empresa["id"], "003/2026", itens=[item(valor_unitario="0.0000750001")]),
                        headers=admin).status_code == 422
    # A planilha de itens mostra o preço com as casas do valor (R$ 0,075)
    from app.services.contratos.documentos_execucao import moeda_unitaria
    assert moeda_unitaria(Decimal(i["valor_unitario"])) == "R$ 0,075"


def test_carteira_meus_contratos_so_da_equipe_vigente(cliente, admin):
    """`meus=true` lista só os contratos em que o usuário integra a equipe vigente."""
    from tests.apoio_contratos import restringir_contratos
    from tests.conftest import cabecalho, criar_usuario

    ana, bia = criar_usuario("ana_meus"), criar_usuario("bia_meus")
    restringir_contratos(cliente, admin, {ana: "MODIFICACAO", bia: "MODIFICACAO"})
    c1 = criar_contrato(cliente, admin, equipe={"gestor": ana})
    c2 = criar_contrato(cliente, admin, equipe={"gestor": bia}, numero="002/2026", empresa_id=c1["empresa"]["id"])
    h = cabecalho(cliente, "ana_meus")
    # Quem não é administrador de Contratos só vê os contratos que criou ou em que integra a equipe; o SuperRoot vê todos
    da_ana = cliente.get("/api/contratos", headers=h).json()
    assert [i["id"] for i in da_ana["itens"]] == [c1["id"]] and da_ana["total"] == 1
    assert {i["id"] for i in cliente.get("/api/contratos", headers=admin).json()["itens"]} >= {c1["id"], c2["id"]}
    meus = cliente.get("/api/contratos", params={"meus": "true"}, headers=h).json()
    assert [i["id"] for i in meus["itens"]] == [c1["id"]] and meus["total"] == 1
    # O vizinho também respeita o escopo
    assert cliente.get(f"/api/contratos/{c1['id']}/vizinhos", headers=h).json()["total"] == 1


def test_exclusao_do_proprio_contrato_com_modificacao_e_qualquer_um_com_controle_total(cliente, admin):
    """ACL Modificação exclui o que criou (ou em que está na equipe); controle total exclui qualquer contrato."""
    ana, bia, chefe = criar_usuario("ana-c"), criar_usuario("bia-c"), criar_usuario("chefe-c")
    restringir_contratos(cliente, admin, {ana: "MODIFICACAO", bia: "MODIFICACAO", chefe: "CONTROLE_TOTAL"})
    h_ana, h_bia, h_chefe = cabecalho(cliente, "ana-c"), cabecalho(cliente, "bia-c"), cabecalho(cliente, "chefe-c")
    dela = criar_contrato(cliente, h_ana, numero="010/2026")
    da_bia = criar_contrato(cliente, h_bia, numero="011/2026", empresa_id=dela["empresa"]["id"])
    assert cliente.get(f"/api/contratos/{dela['id']}", headers=h_ana).json()["permissoes"] == {"pode_editar": True, "pode_excluir": True, "pode_administrar": False, "pode_gerir_autoridades": False, "pode_editar_processo_financeiro": True}
    assert cliente.delete(f"/api/contratos/{da_bia['id']}", headers=h_ana).status_code == 403
    assert cliente.delete(f"/api/contratos/{dela['id']}", headers=h_ana).status_code == 204
    assert cliente.get(f"/api/contratos/{da_bia['id']}", headers=h_chefe).json()["permissoes"]["pode_administrar"] is True
    assert cliente.delete(f"/api/contratos/{da_bia['id']}", headers=h_chefe).status_code == 204


def test_integrante_da_equipe_tem_os_poderes_mesmo_so_com_leitura(cliente, admin):
    """Estar na equipe (ou criar o contrato) basta: o nível da ACL não precisa ser Modificação. Quem não é da equipe e só lê continua sem poder."""
    membro, leitor = criar_usuario("membro-leitura"), criar_usuario("so-leitor")
    restringir_contratos(cliente, admin, {membro: "LEITURA", leitor: "LEITURA"})
    h_membro, h_leitor = cabecalho(cliente, "membro-leitura"), cabecalho(cliente, "so-leitor")
    contrato = criar_contrato(cliente, admin, equipe={"fiscal_tecnico_suplente": membro})
    permissoes = cliente.get(f"/api/contratos/{contrato['id']}", headers=h_membro).json()["permissoes"]
    # pode_administrar (aba Eventos) é só de SuperRoot ou controle total: estar na equipe não basta
    assert permissoes["pode_editar"] is True and permissoes["pode_excluir"] is True and permissoes["pode_administrar"] is False
    assert cliente.get(f"/api/contratos/{contrato['id']}", headers=h_leitor).json()["permissoes"]["pode_editar"] is False
    assert cliente.delete(f"/api/contratos/{contrato['id']}", headers=h_leitor).status_code == 403
    assert cliente.delete(f"/api/contratos/{contrato['id']}", headers=h_membro).status_code == 204


def test_autoridade_do_despacho_e_um_usuario_ativo_escolhido_no_contrato(cliente, admin):
    """O contrato guarda a autoridade do despacho: usuário ativo (nome, cargo e setor vêm do cadastro); inexistente é recusado."""
    from tests.conftest import criar_usuario

    contrato = criar_contrato(cliente, admin)
    assert contrato["autoridade_despacho"] is None
    autoridade = criar_usuario("autoridade", nome_completo="Ana Autoridade", email="aut@sp.gov.br", cargo="Subsecretária de Gestão Corporativa")
    dados = dados_contrato(contrato["empresa"]["id"], versao=contrato["versao"], autoridade_despacho_id=999999)
    r = cliente.put(f"/api/contratos/{contrato['id']}", json=dados, headers=admin)
    assert r.status_code == 400 and "autoridade" in r.json()["detalhe"], r.text
    dados["autoridade_despacho_id"] = autoridade
    r = cliente.put(f"/api/contratos/{contrato['id']}", json=dados, headers=admin)
    assert r.status_code == 200, r.text
    assert r.json()["autoridade_despacho"] == {"id": autoridade, "nome": "Ana Autoridade", "cargo": "Subsecretária de Gestão Corporativa", "departamento": "Contratos"}


def test_exportar_carteira_pdf_e_xlsx_com_o_escopo_da_tela(cliente, admin):
    """Relatório da carteira com os dados essenciais; quem não é administrador só exporta os próprios contratos."""
    from io import BytesIO

    from openpyxl import load_workbook

    from tests.apoio_contratos import restringir_contratos
    from tests.conftest import cabecalho, criar_usuario

    ana = criar_usuario("ana_exp")
    restringir_contratos(cliente, admin, {ana: "LEITURA"})
    c1 = criar_contrato(cliente, admin, equipe={"gestor": ana})
    criar_contrato(cliente, admin, numero="002/2026", empresa_id=c1["empresa"]["id"])
    r = cliente.get("/api/contratos/exportar", params={"formato": "xlsx"}, headers=admin)
    assert r.status_code == 200 and "carteira-de-contratos.xlsx" in r.headers["content-disposition"]
    folha = load_workbook(BytesIO(r.content)).active
    valores = [c for linha in folha.iter_rows(values_only=True) for c in linha if c is not None]
    assert "001/2026" in valores and "002/2026" in valores and "Limpeza sede" in valores
    da_ana = load_workbook(BytesIO(cliente.get("/api/contratos/exportar", params={"formato": "xlsx"}, headers=cabecalho(cliente, "ana_exp")).content)).active
    numeros = [c for linha in da_ana.iter_rows(values_only=True) for c in linha if isinstance(c, str) and c.endswith("/2026")]
    assert numeros == ["001/2026"]
    pdf = cliente.get("/api/contratos/exportar", params={"formato": "pdf", "busca": "002"}, headers=admin)
    assert pdf.status_code == 200 and pdf.content[:5] == b"%PDF-"
