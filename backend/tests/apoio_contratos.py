"""
===============================================================================
ARQUIVO: apoio_contratos.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Oferece dados e funções de apoio aos testes do módulo de contratos:
documentos válidos (CNPJ, CPF, PDF, XML de NF-e), empresa, contrato, ACL e
atalhos para avançar etapas da execução mensal e da prorrogação.

RESUMO TÉCNICO:
Funções puras (gerar_cnpj, gerar_cpf, item, dados_contrato, xml_nfe) montam
dados; outras chamam a API pelo TestClient (criar_empresa, criar_contrato,
restringir_contratos, juntar_nf, conferir_retencao,
preparar_registro_prorrogacao) e outras gravam direto no banco com
FabricaSessao (trocar_equipe_pela_portaria, corpo_conclusao,
definir_parametros), para encurtar cenários longos.

FINALIDADE DE NEGÓCIO:
Deixa os testes curtos e fiéis ao uso real: o contrato padrão é de limpeza
com um item contínuo e um sob demanda, a nota fiscal segue o layout da SEFAZ
e a retenção de tributos usa o mesmo endpoint da tela.

CONTEXTO NO SISTEMA:
Usado pelos test_contratos_*.py e outros testes. Depende de
schemas/contratos/validadores (_digito), services/documentos/pdf
(DocumentoPdf), serviços de contratos, parâmetros e auditoria, e das rotas
/api/contratos e /api/acl.

===============================================================================
"""
import json
from datetime import date

from fastapi.testclient import TestClient

from app.schemas.contratos.validadores import _digito
from app.services.documentos.pdf import DocumentoPdf

# PDF válido de verdade, gerado pelo próprio sistema, para os testes de upload
PDF = DocumentoPdf("Documento de teste").paragrafo("conteúdo").gerar()


def gerar_cnpj(base: str) -> str:
    """CNPJ válido a partir de uma base (completa com zeros e calcula os dígitos verificadores)."""
    base = base.rjust(12, "0")[:12]
    # Pesos oficiais do 1º dígito verificador do CNPJ; o 2º usa os mesmos com 6 na frente.
    pesos = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    primeiro = _digito(base, pesos)
    return base + primeiro + _digito(base + primeiro, [6, *pesos])


def gerar_cpf(base: str) -> str:
    """CPF válido a partir de uma base (completa com zeros e calcula os dígitos verificadores)."""
    # CPF: 9 dígitos de base; os pesos vão de 10 a 2 (1º dígito) e de 11 a 2 (2º dígito).
    base = base.rjust(9, "0")[:9]
    primeiro = _digito(base, list(range(10, 1, -1)))
    return base + primeiro + _digito(base + primeiro, list(range(11, 1, -1)))


def criar_empresa(cliente: TestClient, cabecalho: dict, base: str = "11222333", razao: str = "ACME Serviços Ltda") -> dict:
    """Cadastra uma empresa pela API e devolve o JSON da resposta."""
    r = cliente.post(
        "/api/contratos/empresas",
        json={"cnpj": gerar_cnpj(base + "0001"), "razao_social": razao, "nome_fantasia": "ACME", "endereco": "Rua A, 1"},
        headers=cabecalho,
    )
    assert r.status_code == 201, r.text
    return r.json()


def item(descricao: str = "Limpeza", tipo: str = "continuo", **extras) -> dict:
    """Item de contrato pronto para o cadastro; os argumentos sobrescrevem campos."""
    dados = {
        "descricao": descricao,
        "tipo": tipo,
        "calcula_pro_rata": True,
        "unidade_fornecimento": "posto",
        "codigo_classe": "01",
        "codigo_natureza_despesa": "339039",
        "codigo_siafisico": "123",
        "codigo_catmat_catser": "456",
        "quantidade_mensal": "2",
        "quantidade_total": "0",
        "valor_unitario": "1000.00",
    }
    dados.update(extras)
    return dados


def dados_contrato(empresa_id: str, numero: str = "001/2026", **extras) -> dict:
    """Corpo completo de cadastro de contrato (um item contínuo e um sob demanda)."""
    dados = {
        "numero": numero,
        "empresa_id": empresa_id,
        "apelido": "Limpeza sede",
        "objeto": "Serviços contínuos de limpeza predial",
        "data_inicio": date(2026, 1, 1).isoformat(),
        "vigencia_inicial_meses": 12,
        "vigencia_maxima_meses": 60,
        "periodicidade_meses": 1,
        "mes_reajuste": 1,
        "sei_gestao_numero": "SPI-PRC-2026/00001",
        "sei_gestao_link": "https://sei.sp.gov.br/gestao",
        "sei_execucao_numero": "SPI-PRC-2026/00002",
        "sei_execucao_link": "https://sei.sp.gov.br/execucao",
        "equipe": {},
        "itens": [item(), item("Material", "sob_demanda", quantidade_mensal="0", quantidade_total="100", valor_unitario="10.50")],
    }
    dados.update(extras)
    return dados


def criar_contrato(cliente: TestClient, cabecalho: dict, **extras) -> dict:
    """Cadastra um contrato pela API (criando a empresa, se não for informada) e devolve o detalhe."""
    empresa_id = extras.pop("empresa_id", None) or criar_empresa(cliente, cabecalho)["id"]
    r = cliente.post("/api/contratos", json=dados_contrato(empresa_id, **extras), headers=cabecalho)
    assert r.status_code == 201, r.text
    return r.json()


def restringir_contratos(cliente: TestClient, admin: dict, niveis: dict[int, str]) -> None:
    """Cadastra o recurso `contratos` com uma regra por usuário (ex.: {id: "MODIFICACAO"})."""
    # Cadastrar o recurso fecha o módulo (lista positiva): só quem tiver regra passa a acessar.
    # ACL = lista de controle de acesso por módulo (Leitura, Modificação, Controle total).
    r = cliente.post("/api/acl/recursos", json={"nome": "Contratos", "slug": "contratos"}, headers=admin)
    assert r.status_code == 201, r.text
    for usuario_id, nivel in niveis.items():
        corpo = {"recurso_id": r.json()["id"], "nivel": nivel, "usuarios_ids": [usuario_id], "setores_ids": []}
        assert cliente.post("/api/acl/regras", json=corpo, headers=admin).status_code == 201


# --- Nota fiscal (PDF + XML) e retenção de tributos ------------------------------------------------

# CNPJs de emitente (empresa contratada) e tomador (SPI) usados por padrão no XML da nota.
CNPJ_CONTRATADA = gerar_cnpj("112223330001")  # empresa padrão de `criar_empresa`
CNPJ_SPI = "96480850000103"


def xml_nfe(valor: str, numero: str = "1", cnpj_emitente: str = CNPJ_CONTRATADA, cnpj_tomador: str = CNPJ_SPI,
            retencoes: dict | None = None, chave: str | None = None) -> bytes:
    """XML de NF-e (modelo 55) mínimo e autorizado, no layout da SEFAZ, para os testes."""
    # Chave de acesso de 44 dígitos montada a partir de UF, ano/mês, CNPJ e número (só precisa ter o formato certo).
    # retTrib traz os tributos retidos na nota (IRRF, previdência, PIS, COFINS, CSLL).
    chave = chave or f"35260{cnpj_emitente}55001{int(numero):09d}1{int(numero):08d}1"[:44].ljust(44, "0")
    r = {"vIRRF": "0.00", "vRetPrev": "0.00", "vRetPIS": "0.00", "vRetCOFINS": "0.00", "vRetCSLL": "0.00", **(retencoes or {})}
    ret = "".join(f"<{k}>{v}</{k}>" for k, v in r.items())
    return f"""<?xml version="1.0" encoding="UTF-8"?><nfeProc versao="4.00" xmlns="http://www.portalfiscal.inf.br/nfe">
<NFe><infNFe Id="NFe{chave}" versao="4.00"><ide><nNF>{numero}</nNF><serie>1</serie><dhEmi>2026-02-03T10:00:00-03:00</dhEmi></ide>
<emit><CNPJ>{cnpj_emitente}</CNPJ><xNome>ACME Serviços Ltda</xNome></emit>
<dest><CNPJ>{cnpj_tomador}</CNPJ><xNome>SECRETARIA DE PARCERIAS EM INVESTIMENTOS</xNome></dest>
<det nItem="1"><prod><xProd>Serviços de limpeza</xProd><qCom>1.0000</qCom><vUnCom>{valor}</vUnCom><vProd>{valor}</vProd></prod></det>
<total><ICMSTot><vNF>{valor}</vNF></ICMSTot><retTrib>{ret}</retTrib></total></infNFe></NFe>
<protNFe versao="4.00"><infProt><chNFe>{chave}</chNFe><cStat>100</cStat><xMotivo>Autorizado o uso da NF-e</xMotivo></infProt></protNFe>
</nfeProc>""".encode()


def juntar_nf(cliente, base: str, h: dict, valor: str, numero: str = "1", adicional: tuple[str, str] | None = None,
              recebida_em: str = "2026-02-05", prazo: str = "30", extras: tuple[tuple[str, str], ...] = (), despesas: tuple[tuple[str, str], ...] = (),
              ciente_falta_saldo: bool = False, **xml_extras):
    """Etapa 3: envia PDF + XML da nota e, se houver, de outras notas (`adicional=(valor, numero)` e `extras=[(valor, numero), …]`)."""
    # Lista de notas: a principal (com os extras do XML), a adicional e as demais; cada uma vira um par PDF + XML.
    notas = [(valor, numero, xml_extras)] + ([(*adicional, {})] if adicional else []) + [(v, n, {}) for v, n in extras]
    arquivos = []
    for i, (v, n, extra) in enumerate(notas):
        nome = "nf" if i == 0 else f"nf{i + 1}"
        arquivos.append(("arquivos", (f"{nome}.pdf", PDF, "application/pdf")))
        arquivos.append(("xmls", (f"{nome}.xml", xml_nfe(v, n, **extra), "application/xml")))
    corpo = json.dumps([{"arquivo": i, "xml": i} for i in range(len(notas))])
    dados = {"recebida_em": recebida_em, "prazo_pagamento_dias": prazo, "notas": corpo}
    if ciente_falta_saldo:
        dados["ciente_falta_saldo"] = "true"
    # Documentos de despesas variáveis: (tipo, valor) com um PDF cada
    if despesas:
        dados["despesas"] = json.dumps([{"tipo": t, "valor": v, "numero": str(i + 1), "arquivo": i} for i, (t, v) in enumerate(despesas)])
        arquivos += [("arquivos_despesas", (f"despesa{i + 1}.pdf", PDF, "application/pdf")) for i in range(len(despesas))]
    return cliente.post(f"{base}/nota-fiscal", data=dados, files=arquivos, headers=h)


def conferir_retencao(cliente, base: str, h: dict, principal: dict | None = None, adicional: dict | None = None, discriminacao: bool = True,
                      outras: tuple[dict, ...] = (), email: bool = True):
    """Etapa 4: salva a retenção de tributos (principal, adicional e `outras` notas, na ordem); devolve a resposta.

    Uma nota para a qual não se informou retenção (ex.: `adicional=None` com duas notas) fica de fora da gravação.
    """
    notas = cliente.get(base, headers=h).json()["notas_fiscais"]
    # Casa cada nota juntada com a retenção informada, na mesma ordem; None deixa a nota de fora.
    informadas = [principal or {}, adicional, *outras]
    corpo = {"notas": [{"nota_id": n["id"], **r} for n, r in zip(notas, informadas) if r is not None], "discriminacao_conferida": discriminacao, "enviar_email": email}
    return cliente.put(f"{base}/retencao", json=corpo, headers=h)


def trocar_equipe_pela_portaria(contrato_id: str, equipe: dict[str, int]) -> None:
    """Efeito da publicação de uma portaria sobre a equipe (a única via de troca): a equipe passa a ser exatamente a informada.

    Os testes que só precisam de uma equipe diferente usam isto em vez de percorrer nomeações, ciências e D.O.E."""
    import uuid

    from app.core.banco import FabricaSessao
    from app.models.contratos import PAPEIS_EQUIPE
    from app.services.contratos import servico_contratos, setor_equipes
    from app.services.servico_auditoria import auditar

    with FabricaSessao() as sessao:
        contrato = servico_contratos.obter_contrato(sessao, uuid.UUID(str(contrato_id)))
        # Aplica a equipe nova, grava (flush) e ressincroniza os setores de equipe, como faria a publicação da portaria.
        mudancas = servico_contratos.aplicar_equipe_por_ids(sessao, contrato, {papel: equipe.get(papel) for papel in PAPEIS_EQUIPE})
        sessao.flush()
        setor_equipes.sincronizar(sessao)
        if mudancas:
            auditar(sessao, "teste", "contrato.equipe.alterar", f"Contrato {contrato.numero}", alvo_tipo="contrato", alvo_id=contrato.id, dados={"campos": mudancas})
        sessao.commit()


def corpo_conclusao(base: str, notas: list[str], prazo: int = 3) -> dict:
    """Corpo do `POST /medicao/concluir`: o e-mail à contratada é obrigatório, então leva todos os prepostos ativos com e-mail da empresa.

    Sem nenhum preposto, cadastra um direto no banco (os testes de outras etapas não se importam com quem recebe)."""
    import uuid

    from sqlalchemy import select

    from app.core.banco import FabricaSessao
    from app.models.contratos import Contrato
    from app.models.contratos.empresa import PrepostoEmpresa

    # Extrai o id do contrato da URL da competência (/api/contratos/{id}/competencias/...).
    contrato_id = uuid.UUID(base.split("/competencias/")[0].rsplit("/", 1)[1])
    with FabricaSessao() as sessao:
        empresa_id = sessao.get(Contrato, contrato_id).empresa_id
        prepostos = list(sessao.scalars(select(PrepostoEmpresa).where(PrepostoEmpresa.empresa_id == empresa_id, PrepostoEmpresa.ativo.is_(True), PrepostoEmpresa.email != "")))
        if not prepostos:
            novo = PrepostoEmpresa(empresa_id=empresa_id, nome="Preposto Padrão", email="preposto.padrao@acme.com", ativo=True)
            sessao.add(novo)
            sessao.commit()
            prepostos = [novo]
        ids = [str(p.id) for p in prepostos]
    return {"notas_empenho_ids": notas, "prepostos_ids": ids, "prazo_contestacao_dias": prazo}


def definir_parametros(**campos) -> None:
    """Grava parâmetros de Contratos para o teste (ex.: `definir_parametros(corte_alertas_a_partir_de=date(2000, 1, 1))`) e limpa o cache."""
    from app.core.banco import FabricaSessao
    from app.services.contratos import servico_parametros

    with FabricaSessao() as sessao:
        linha = servico_parametros.parametros(sessao)
        for campo, valor in campos.items():
            setattr(linha, campo, valor)
        sessao.commit()
    # Os parâmetros ficam em cache na memória: sem limpar, o teste continuaria vendo os valores antigos.
    servico_parametros.limpar_cache()


def preparar_registro_prorrogacao(cliente, base: str, h: dict, calculo: str = "pro_rata") -> dict:
    """Deixa o rascunho da prorrogação pronto para registrar: escolhe o cálculo dos meses quebrados (se houver) e gera a memória de cálculo.

    `base` é a URL do contrato (`/api/contratos/{id}`). Devolve o rascunho atualizado."""
    p = cliente.get(f"{base}/prorrogacao", headers=h).json()
    # Meses quebrados (vigência que não começa no dia 1) exigem escolher entre pro rata e integral antes de gerar a memória.
    if p["memoria"] and p["memoria"]["precisa_escolher"]:
        corpo = {"meses": p["meses"], "regra_sob_demanda": p["regra_sob_demanda"], "calculo_mes_quebrado": calculo,
                 "plano_sob_demanda": [{"item_id": i["item_id"], "limite": i["limite"], "apontamentos": i["apontamentos"]} for i in p["itens_sob_demanda"]]}
        r = cliente.put(f"{base}/prorrogacao", json=corpo, headers=h)
        assert r.status_code == 200, r.text
    r = cliente.post(f"{base}/prorrogacao/memoria/arquivos", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def escolher_calculo(cliente, url: str, h: dict, modo: str = "automatico") -> dict:
    """Responde "Cálculo manual ou automático?" do reajuste ou da repactuação (`url` = URL do procedimento).

    A memória e a conclusão só andam depois dessa escolha. Devolve o painel atualizado."""
    r = cliente.put(f"{url}/modo-retroativo", json={"modo": modo}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def cientes_de_falta_de_saldo(contrato_id: str) -> list[dict]:
    """Ciências de falta de saldo nas NEs gravadas na auditoria do contrato (os `dados` de cada uma, na ordem)."""
    import uuid

    from sqlalchemy import select

    from app.core.banco import FabricaSessao
    from app.models import RegistroAuditoria

    with FabricaSessao() as s:
        return list(s.scalars(select(RegistroAuditoria.dados).where(RegistroAuditoria.acao == "contrato.execucao.saldo_ne.ciente",
                                                                     RegistroAuditoria.alvo_id == str(uuid.UUID(contrato_id))).order_by(RegistroAuditoria.id)))
