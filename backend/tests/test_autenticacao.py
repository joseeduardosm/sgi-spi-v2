# Criado por José Eduardo Santana Martins
# Este arquivo serve para testar login, sessão, perfil e a documentação OpenAPI.
"""Testes de login, sessão (token JWT) e da documentação OpenAPI da API."""

from datetime import UTC, datetime, timedelta

import jwt

from app.core.banco import FabricaSessao
from app.core.configuracao import obter_configuracao
from app.models import Usuario
from tests.conftest import criar_usuario


def test_login_valido(cliente):
    """Login correto devolve o token e os dados do usuário; o token traz o id no campo `sub`."""
    r = cliente.post("/api/autenticacao/login", json={"login": "root", "senha": "senha-teste"})
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["tipo_token"] == "bearer"
    assert corpo["expira_em_segundos"] == 3600
    assert corpo["usuario"]["login"] == "root"
    assert corpo["usuario"]["papeis"] == ["SuperRoot"]
    assert corpo["usuario"]["origem"] == "local"
    # Lê o conteúdo do token sem conferir a assinatura (só para inspecionar)
    conteudo = jwt.decode(corpo["token_acesso"], options={"verify_signature": False})
    assert conteudo["sub"] == str(corpo["usuario"]["id"]) and conteudo["tipo"] == "acesso"


def test_login_senha_errada(cliente):
    """Senha errada responde 401 com a mensagem padrão."""
    r = cliente.post("/api/autenticacao/login", json={"login": "root", "senha": "errada"})
    assert r.status_code == 401
    assert r.json() == {"detalhe": "Usuário ou senha inválidos.", "codigo": "nao_autenticado"}


def test_login_usuario_inexistente(cliente):
    """Login inexistente também responde 401 (sem revelar que o usuário não existe)."""
    r = cliente.post("/api/autenticacao/login", json={"login": "fulano", "senha": "senha-teste"})
    assert r.status_code == 401


def test_login_campos_ausentes_em_portugues(cliente):
    """Campo faltando responde 422 com a mensagem em português."""
    r = cliente.post("/api/autenticacao/login", json={"login": "root"})
    assert r.status_code == 422
    corpo = r.json()
    assert corpo["codigo"] == "validacao"
    assert corpo["erros"] == [{"campo": "senha", "mensagem": "campo obrigatório"}]


def test_sessao_com_token(cliente, admin):
    """Token válido dá acesso à sessão."""
    r = cliente.get("/api/autenticacao/sessao", headers=admin)
    assert r.status_code == 200
    assert r.json()["login"] == "root"


def test_sessao_sem_token(cliente):
    """Sem token: 401 com o cabeçalho `WWW-Authenticate: Bearer`."""
    r = cliente.get("/api/autenticacao/sessao")
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "Bearer"
    assert r.json()["codigo"] == "nao_autenticado"


def test_sessao_token_invalido(cliente):
    """Token mal formado: 401 "Token inválido."."""
    r = cliente.get("/api/autenticacao/sessao", headers={"Authorization": "Bearer abc.def.ghi"})
    assert r.status_code == 401
    assert r.json()["detalhe"] == "Token inválido."


def test_sessao_token_expirado(cliente):
    """Token vencido: 401 "Sessão expirada."."""
    # Gera um token que expirou há quase 2 horas, com a mesma chave da API
    config = obter_configuracao()
    passado = datetime.now(UTC) - timedelta(hours=2)
    expirado = jwt.encode(
        {"sub": "1", "iat": passado, "exp": passado + timedelta(minutes=1), "tipo": "acesso"},
        config.chave_secreta_jwt.get_secret_value(),
        algorithm=config.algoritmo_jwt,
    )
    r = cliente.get("/api/autenticacao/sessao", headers={"Authorization": f"Bearer {expirado}"})
    assert r.status_code == 401
    assert r.json()["detalhe"] == "Sessão expirada."


def test_rota_inexistente_em_portugues(cliente):
    """Rota inexistente responde 404 no formato padrão da API."""
    r = cliente.get("/api/nao-existe")
    assert r.status_code == 404 and r.json()["codigo"] == "nao_encontrado"


def test_saude(cliente):
    """A rota de saúde responde "ok"."""
    r = cliente.get("/api/saude")
    assert r.status_code == 200
    assert r.json()["situacao"] == "ok"


# Caminhos do módulo de contratos que devem aparecer na OpenAPI (documentados em docs/endpoints/contratos-*.md).
# Ao criar, alterar ou remover uma rota, atualize esta lista e a documentação na mesma alteração.
CAMINHOS_CONTRATOS = {
    "/api/contratos/empresas",
    "/api/contratos/empresas/opcoes",
    "/api/contratos/empresas/{empresa_id}",
    "/api/contratos/empresas/{empresa_id}/prepostos",
    "/api/contratos/empresas/{empresa_id}/prepostos/{preposto_id}",
    "/api/contratos/modelos",
    "/api/contratos/migracao-sgi",
    "/api/contratos/migracao-sgi/rascunho",
    "/api/contratos/importacao-xlsx",
    "/api/contratos/importacao-xlsx/previa",
    "/api/contratos/importacao-xlsx/modelo",
    "/api/contratos/{contrato_id}/{recurso}/importacao-xlsx/modelo",
    "/api/contratos/{contrato_id}/{recurso}/importacao-xlsx/previa",
    "/api/contratos/{contrato_id}/checklists/importacao-xlsx",
    "/api/contratos/{contrato_id}/formularios/importacao-xlsx",
    "/api/contratos/modelos/importacao-xlsx/{tipo}/modelo",
    "/api/contratos/modelos/importacao-xlsx/{tipo}/previa",
    "/api/contratos/modelos/importacao-xlsx/{tipo}",
    "/api/contratos/{contrato_id}/exportacao-xlsx",
    "/api/contratos/{contrato_id}/checklists/{checklist_id}/xlsx",
    "/api/contratos/{contrato_id}/formularios/{formulario_id}/xlsx",
    "/api/contratos/{contrato_id}/diario",
    "/api/contratos/{contrato_id}/diario/pdf",
    "/api/contratos/{contrato_id}/diario/{ocorrencia_id}/reenviar",
    "/api/contratos/{contrato_id}/diario/emails-salvos/{email_id}",
    "/api/contratos/{contrato_id}/rascunhos/{tipo}",
    "/api/contratos/{contrato_id}/diario/{ocorrencia_id}/anexos/{anexo_id}",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/medicao/reemitir",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/reenviar-email-avaliacao",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/reenviar-email-nf",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/retencao",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/retencao/recusar",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/recusas/{recusa_id}/reenviar-email",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/reenviar-email-retencao",
    "/api/contratos/modelos/{modelo_id}",
    "/api/contratos/relatorios/notas-empenho",
    "/api/contratos/relatorios/previsao-orcamentaria",
    "/api/contratos/painel",
    "/api/contratos/painel/lista",
    "/api/contratos/painel/vigencias",
    "/api/contratos/calendario",
    "/api/sla/politicas",
    "/api/contratos/verificar-documento",
    "/api/contratos",
    "/api/contratos/proximo-numero",
    "/api/contratos/opcoes-usuarios",
    "/api/contratos/{contrato_id}",
    "/api/contratos/{contrato_id}/itens/pdf",
    "/api/contratos/{contrato_id}/historico",
    "/api/contratos/{contrato_id}/vizinhos",
    "/api/contratos/exportar",
    "/api/contratos/{contrato_id}/processo-financeiro",
    "/api/contratos/{contrato_id}/processo-financeiro/pedido",
    "/api/contratos/{contrato_id}/documentos",
    "/api/contratos/{contrato_id}/documentos/{codigo}",
    "/api/contratos/{contrato_id}/documentos/{codigo}/arquivo",
    "/api/contratos/{contrato_id}/previsao",
    "/api/contratos/{contrato_id}/previsao/{sequencia_vigencia}",
    "/api/contratos/{contrato_id}/previsao/{sequencia_vigencia}/xlsx",
    "/api/contratos/{contrato_id}/notas-empenho",
    "/api/contratos/{contrato_id}/orcamento-executivo",
    "/api/contratos/{contrato_id}/notas-empenho/{nota_id}",
    "/api/contratos/{contrato_id}/notas-empenho/{nota_id}/cancelamentos",
    "/api/contratos/{contrato_id}/checklists",
    "/api/contratos/{contrato_id}/checklists/{checklist_id}",
    "/api/contratos/{contrato_id}/checklists/{checklist_id}/duplicar",
    "/api/contratos/{contrato_id}/checklists/{checklist_id}/ativar",
    "/api/contratos/{contrato_id}/checklists/{checklist_id}/itens/{item_id}/pedir-envio",
    "/api/contratos/{contrato_id}/formularios",
    "/api/contratos/{contrato_id}/formularios/{formulario_id}",
    "/api/contratos/{contrato_id}/formularios/{formulario_id}/duplicar",
    "/api/contratos/{contrato_id}/formularios/{formulario_id}/ativar",
    "/api/contratos/{contrato_id}/execucao",
    "/api/contratos/{contrato_id}/execucao/gerar",
    "/api/contratos/{contrato_id}/competencias/identificador/{identificador}",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/arquivos/{anexo_id}",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/adicional",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/medicao",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/medicao/ciencia",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/medicao/concluir",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/avaliacao/inicial",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/avaliacao/gestor",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/avaliacao/ciencia",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/avaliacao/pdf",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/avaliacao/enviar",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/avaliacao/assinada",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/avaliacao/reconsideracao",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/nota-fiscal",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/cadin",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/ordem-bancaria/reenviar-email",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/cadin/{consulta_id}/reenviar-email",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/checklist/concluir",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/checklist/reaproveitar-todos",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/checklist/{documento_id}/reaproveitar",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/checklist/{documento_id}",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/checklist/incluir",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/consolidado",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/despacho",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/ordem-bancaria",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/ordem-bancaria/sigeo",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/ordem-bancaria/sigeo/juntar",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/zerar",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/reabrir",
    "/api/contratos/{contrato_id}/competencias/{competencia_id}/creditos/{credito_id}",
    "/api/contratos/{contrato_id}/prorrogacao",
    "/api/contratos/{contrato_id}/prorrogacao/ciencia",
    "/api/contratos/{contrato_id}/prorrogacao/memoria/arquivos",
    "/api/contratos/{contrato_id}/prorrogacao/checklist/incluir",
    "/api/contratos/{contrato_id}/prorrogacao/checklist/{documento_id}",
    "/api/contratos/{contrato_id}/portarias",
    "/api/contratos/{contrato_id}/portarias/{portaria_id}/nomeacoes",
    "/api/contratos/{contrato_id}/portarias/{portaria_id}/autoridade",
    "/api/contratos/{contrato_id}/portarias/{portaria_id}/evidencia",
    "/api/contratos/{contrato_id}/pagamentos",
    "/api/portarias/ciencias",
    "/api/portarias/{portaria_id}/ciencia",
    "/api/contratos/{contrato_id}/portarias/{portaria_id}/aceite",
    "/api/contratos/{contrato_id}/portarias/{portaria_id}/publicacao",
    "/api/contratos/{contrato_id}/portarias/{portaria_id}/devolucao",
    "/api/contratos/{contrato_id}/portarias/{portaria_id}/cancelamento",
    "/api/portarias/autoridades",
    "/api/portarias/autoridades/usuarios",
    "/api/tarefas/{numero}/memorial",
    "/api/contratos/modelos/portaria/placeholders",
    "/api/contratos/modelos/email-ob/placeholders",
    "/api/contratos/modelos/prorrogacao/placeholders",
    "/api/contratos/modelos/despacho/placeholders",
    "/api/contratos/modelos/email-cadin/placeholders",
    "/api/portarias/autoridades/{autoridade_id}",
    "/api/contratos/{contrato_id}/prorrogacao/parecer",
    "/api/contratos/{contrato_id}/prorrogacao/minutas",
    "/api/contratos/{contrato_id}/prorrogacao/minutas/{variante}",
    "/api/contratos/{contrato_id}/prorrogacao/dados-minuta",
    "/api/contratos/{contrato_id}/prorrogacao/enquadramento",
    "/api/contratos/{contrato_id}/prorrogacao/enquadramento/planilha",
    "/api/contratos/{contrato_id}/prorrogacoes/{prorrogacao_id}/pos-assinatura",
    "/api/contratos/{contrato_id}/prorrogacoes/{prorrogacao_id}/garantia/planilha",
    "/api/contratos/{contrato_id}/prorrogacao/registrar",
    "/api/contratos/{contrato_id}/prorrogacoes",
    "/api/contratos/{contrato_id}/prorrogacoes/arquivos/{anexo_id}",
    "/api/contratos/{contrato_id}/prorrogacoes/{prorrogacao_id}",
    "/api/contratos/{contrato_id}/vigencias-retroativas",
    "/api/contratos/{contrato_id}/vigencias-retroativas/{vigencia_id}",
    "/api/contratos/{contrato_id}/reajustes",
    "/api/contratos/{contrato_id}/repactuacoes",
    "/api/contratos/{contrato_id}/repactuacoes/{repactuacao_id}/linhas",
    "/api/contratos/{contrato_id}/repactuacoes/{repactuacao_id}/previa",
    "/api/contratos/{contrato_id}/repactuacoes/{repactuacao_id}/mes-quebrado",
    "/api/contratos/{contrato_id}/repactuacoes/{repactuacao_id}/modo-retroativo",
    "/api/contratos/{contrato_id}/repactuacoes/{repactuacao_id}/memoria",
    "/api/contratos/{contrato_id}/repactuacoes/{repactuacao_id}/checklist/incluir",
    "/api/contratos/{contrato_id}/repactuacoes/{repactuacao_id}/checklist/{documento_id}",
    "/api/contratos/{contrato_id}/repactuacoes/{repactuacao_id}/consolidado",
    "/api/contratos/{contrato_id}/repactuacoes/{repactuacao_id}/finalizar",
    "/api/contratos/{contrato_id}/repactuacoes/{repactuacao_id}/cancelar",
    "/api/contratos/{contrato_id}/repactuacoes/{repactuacao_id}/diferenca-manual",
    "/api/contratos/{contrato_id}/repactuacoes/{repactuacao_id}/arquivos/{anexo_id}",
    "/api/contratos/{contrato_id}/reajustes/{reajuste_id}/evidencia",
    "/api/contratos/{contrato_id}/reajustes/{reajuste_id}/memoria",
    "/api/contratos/{contrato_id}/reajustes/{reajuste_id}/memoria/previa",
    "/api/contratos/{contrato_id}/reajustes/{reajuste_id}/memoria/arquivos",
    "/api/contratos/{contrato_id}/reajustes/{reajuste_id}/concluir",
    "/api/contratos/{contrato_id}/reajustes/{reajuste_id}/cancelar",
    "/api/contratos/{contrato_id}/reajustes/{reajuste_id}/modo-retroativo",
    "/api/contratos/{contrato_id}/reajustes/{reajuste_id}/diferenca-manual",
    "/api/contratos/{contrato_id}/reajustes/{reajuste_id}/arquivos/{anexo_id}",
    "/api/contratos/{contrato_id}/itens/correcoes",
    "/api/contratos/{contrato_id}/itens/correcoes/previa",
    "/api/contratos/{contrato_id}/itens/correcoes/{correcao_id}/confirmar",
    "/api/contratos/{contrato_id}/itens/correcoes/{correcao_id}/recusar",
    "/api/contratos/{contrato_id}/itens/correcoes/{correcao_id}/cancelar",
    "/api/contratos/{contrato_id}/itens/historico",
    "/api/contratos/{contrato_id}/eventos",
    "/api/contratos/{contrato_id}/{tipo}/{registro_id}/sem-efeito",
    "/api/contratos/{contrato_id}/prepostos",
    "/api/contratos/{contrato_id}/financeiro",
    "/api/contratos/{contrato_id}/alteracoes",
    "/api/contratos/{contrato_id}/alteracoes/{alteracao_id}/documentos/{tipo}",
    "/api/contratos/{contrato_id}/alteracoes/{alteracao_id}/quantitativos",
    "/api/contratos/{contrato_id}/alteracoes/{alteracao_id}/ciencia",
    "/api/contratos/{contrato_id}/alteracoes/{alteracao_id}/memoria",
    "/api/contratos/{contrato_id}/alteracoes/{alteracao_id}/consolidado",
    "/api/contratos/{contrato_id}/alteracoes/{alteracao_id}/concluir",
    "/api/contratos/{contrato_id}/alteracoes/{alteracao_id}/cancelar",
    "/api/contratos/{contrato_id}/alteracoes/{alteracao_id}/arquivos/{anexo_id}",
}


def test_openapi_documenta_endpoints(cliente, admin):
    """Falha quando endpoints mudam: atualize docs/ e esta lista na mesma alteração."""
    # A lista de caminhos precisa bater exatamente com a especificação gerada (a especificação exige login e a ACL `documentacao-api`)
    especificacao = cliente.get("/api/openapi.json", headers=admin).json()
    assert set(especificacao["paths"]) == {
        "/api/saude",
        "/api/reserva-espacos/contexto",
        "/api/reserva-espacos/agenda",
        "/api/reserva-espacos/disponibilidade",
        "/api/reserva-espacos/minhas",
        "/api/reserva-espacos/reservas",
        "/api/reserva-espacos/exportar",
        "/api/reserva-espacos/fila",
        "/api/reserva-espacos/reservas/{reserva_id}",
        "/api/reserva-espacos/reservas/predefinida",
        "/api/reserva-espacos/reservas/{reserva_id}/analise",
        "/api/reserva-espacos/reservas/{reserva_id}/cancelamento",
        "/api/reserva-espacos/usuarios",
        "/api/reserva-espacos/espacos",
        "/api/reserva-espacos/espacos/{espaco_id}",
        "/api/reserva-espacos/painel",
        "/api/reserva-espacos/configuracao",
        "/api/painel-executivo/acesso",
        "/api/painel-executivo/contratos",
        "/api/painel-executivo/rh",
        "/api/painel-executivo/tarefas",
        "/api/painel-executivo/{slide}/pdf",
        "/api/diretorio/ramais",
        "/api/diretorio/filtros",
        "/api/diretorio/ramais/{contato_id}",
        "/api/diretorio/ramais/{contato_id}/curtida",
        "/api/diretorio/ramais/{contato_id}/vcard",
        "/api/diretorio/ramais/{contato_id}/qrcode",
        "/api/diretorio/favoritos/{contato_id}",
        "/api/diretorio/aniversariantes",
        "/api/diretorio/aniversariantes/{aniversariante_id}/parabens",
        "/api/diretorio/preferencias",
        "/api/diretorio/foto",
        "/api/diretorio/fotos/{contato_id}",
        "/api/autenticacao/login",
        "/api/autenticacao/sessao",
        "/api/autenticacao/perfil",
        "/api/autenticacao/tema",
        "/api/busca",
        "/api/atalhos",
        "/api/integracao-sigeo",
        "/api/integracao-sigeo/testar",
        "/api/integracao-sigeo/conferir",
        "/api/integracao-sigeo/empenhos",
        "/api/contratos/parametros",
        "/api/menu",
        "/api/manuais",
        "/api/manuais/busca",
        "/api/manuais/imagem",
        "/api/manuais/livros/{livro_id}",
        "/api/manuais/paginas/{pagina_id}",
        "/api/integracao-bookstack",
        "/api/integracao-bookstack/testar",
        "/api/atalhos/gestao",
        "/api/atalhos/categorias",
        "/api/atalhos/categorias/{categoria_id}",
        "/api/atalhos/itens",
        "/api/atalhos/itens/{atalho_id}",
        "/api/chamados-glpi",
        "/api/chamados-glpi/solicitante",
        "/api/chamados",
        "/api/chamados/contexto",
        "/api/chamados/catalogo",
        "/api/chamados/meus",
        "/api/chamados/parametros/setores",
        "/api/chamados/parametros/expedientes",
        "/api/chamados/parametros/expedientes/{expediente_id}",
        "/api/chamados/parametros/slas",
        "/api/chamados/parametros/slas/{sla_id}",
        "/api/chamados/parametros/categorias",
        "/api/chamados/parametros/categorias-itil",
        "/api/chamados/parametros/categorias-itil/{itil_id}",
        "/api/chamados/categorias-itil",
        "/api/chamados/parametros/migracao-glpi",
        "/api/chamados/parametros/migracao-glpi/testar",
        "/api/chamados/parametros/migracao-glpi/executar",
        "/api/chamados/{numero}/categoria-itil",
        "/api/chamados/parametros/servicos/{servico_id}",
        "/api/chamados/{numero}",
        "/api/chamados/{numero}/assumir",
        "/api/chamados/{numero}/acompanhamentos",
        "/api/chamados/{numero}/solucao",
        "/api/chamados/{numero}/anexos/{anexo_id}",
        "/api/chamados/abertura/contexto",
        "/api/chamados/locais",
        "/api/chamados/pessoas",
        "/api/chamados/setores",
        "/api/chamados/aprovacoes/minhas",
        "/api/chamados/aprovacoes/{validacao_id}/responder",
        "/api/chamados/parametros/servicos/{servico_id}/campos",
        "/api/chamados/parametros/servicos/{servico_id}/campos/{campo_id}",
        "/api/chamados/{numero}/responsaveis",
        "/api/chamados/{numero}/pendente",
        "/api/chamados/{numero}/retomar",
        "/api/chamados/{numero}/nao-resolveu",
        "/api/chamados/{numero}/em-copia",
        "/api/chamados/{numero}/em-copia/{ator_id}",
        "/api/chamados/{numero}/tarefas",
        "/api/chamados/{numero}/tarefas/{tarefa_id}",
        "/api/chamados/{numero}/aprovacoes",
        "/api/chamados/{numero}/dados-pessoais/{campo_id}",
        "/api/chamados/parametros/geral",
        "/api/chamados/parametros/status",
        "/api/chamados/parametros/status/{status}",
        "/api/chamados/substatus",
        "/api/chamados/parametros/substatus",
        "/api/chamados/parametros/substatus/{substatus_id}",
        "/api/chamados/parametros/setores-atendimento",
        "/api/chamados/parametros/setores-atendimento/{setor_id}",
        "/api/chamados/parametros/recorrentes",
        "/api/chamados/parametros/recorrentes/{recorrente_id}",
        "/api/chamados/saude",
        "/api/chamados/eventos",
        "/api/chamados/painel",
        "/api/chamados/parametros/rh",
        "/api/chamados/parametros/painel",
        "/api/chamados/{numero}/satisfacao",
        "/api/chamados/respostas-prontas",
        "/api/chamados/motivos-pendencia",
        "/api/chamados/relatorios",
        "/api/chamados/relatorios/exportar",
        "/api/chamados/parametros/respostas-prontas",
        "/api/chamados/parametros/respostas-prontas/{resposta_id}",
        "/api/chamados/parametros/motivos-pendencia",
        "/api/chamados/parametros/motivos-pendencia/{motivo_id}",
        "/api/rede/contexto",
        "/api/rede/indicadores",
        "/api/rede/portas-alteradas",
        "/api/rede/portas-patch-um-lado",
        "/api/rede/equipamentos",
        "/api/rede/equipamentos/destinos-cadastro",
        "/api/rede/equipamentos/{equipamento_id}",
        "/api/rede/portas/{porta_id}",
        "/api/rede/portas/{porta_id}/conexao",
        "/api/rede/modelos",
        "/api/rede/modelos/{modelo_id}",
        "/api/rede/vlans",
        "/api/rede/vlans/{vlan_id}",
        "/api/rede/pontos",
        "/api/rede/pontos/{ponto_id}",
        "/api/rede/bens",
        "/api/rede/bens/{bem_id}/portas",
        "/api/rede/racks",
        "/api/rede/racks/{rack_id}",
        "/api/rede/salas",
        "/api/rede/topologia",
        "/api/rede/topologia/faces",
        "/api/rede/parametros",
        "/api/rede/portas/{porta_id}/caminho",
        "/api/rede/portas/{porta_id}/conexao/atras",
        "/api/rede/portas/{porta_id}/conexao/trocar",
        "/api/rede/leitura/testar",
        "/api/rede/equipamentos/{equipamento_id}/leitura",
        "/api/rede/equipamentos/{equipamento_id}/leitura/aplicar",
        "/api/rede/equipamentos/{equipamento_id}/acesso-ssh",
        "/api/rede/equipamentos/{equipamento_id}/scan-mac",
        "/api/rede/equipamentos/{equipamento_id}/scan-mac/aplicar",
        "/api/rede/portas/{porta_id}/conexao/atras/{dispositivo_id}",
        "/api/integracao-glpi",
        "/api/integracao-glpi/testar",
        "/api/favoritos",
        "/api/preferencias/colunas/{tela}",
        "/api/patrimonio/bens/{bem_id}/localizar",
        "/api/autenticacao/perfil/opcoes-gestor",
        "/api/autenticacao/perfil/opcoes-departamento",
        "/api/usuarios",
        "/api/usuarios/opcoes",
        "/api/usuarios/{usuario_id}",
        "/api/setores",
        "/api/setores/{setor_id}",
        "/api/acl/meus-acessos",
        "/api/acl/efetivo/{usuario_id}",
        "/api/acl/recursos",
        "/api/acl/recursos/{recurso_id}",
        "/api/acl/perfis",
        "/api/acl/perfis/{perfil_id}",
        "/api/acl/perfis/{perfil_id}/modulos/{recurso_id}",
        "/api/acl/perfis/{perfil_id}/usuarios",
        "/api/acl/perfis/{perfil_id}/setores",
        "/api/acl/usuarios/{usuario_id}/perfis",
        "/api/autenticacao/personificar",
        "/api/autenticacao/personificar/parar",
        "/api/acl/regras",
        "/api/acl/regras/{regra_id}",
        "/api/ldap/diretorios",
        "/api/ldap/diretorios/testar",
        "/api/ldap/diretorios/{diretorio_id}",
        "/api/ldap/diretorios/{diretorio_id}/testar",
        "/api/ldap/diretorios/{diretorio_id}/sincronizar",
        "/api/ldap/diretorios/{diretorio_id}/diagnosticar",
        "/api/smtp/servidores",
        "/api/rh/afastamentos",
        "/api/rh/afastamentos/aprovacoes",
        "/api/rh/afastamentos/meus",
        "/api/rh/afastamentos/painel",
        "/api/rh/afastamentos/painel/exportar",
        "/api/rh/afastamentos/{afastamento_id}",
        "/api/rh/afastamentos/{afastamento_id}/aprovar",
        "/api/rh/afastamentos/{afastamento_id}/ciencia",
        "/api/rh/afastamentos/{afastamento_id}/cancelar",
        "/api/rh/afastamentos/{afastamento_id}/recusar",
        "/api/rh/cadastro/alteracoes/{alteracao_id}/recusar",
        "/api/rh/cadastro/alteracoes/{alteracao_id}/validar",
        "/api/rh/cadastro/pendencias",
        "/api/rh/cadastro/usuarios/{usuario_id}",
        "/api/rh/cadastro/usuarios/{usuario_id}/funcionais",
        "/api/rh/papeis",
        "/api/rh/parametros",
        "/api/rh/cadastro/usuarios/{usuario_id}/periodo-vigente",
        "/api/rh/feriados",
        "/api/tarefas",
        "/api/tarefas/equipes",
        "/api/tarefas/equipes/{equipe_id}",
        "/api/tarefas/atividades",
        "/api/tarefas/atividades/{atividade_id}",
        "/api/tarefas/atividades/{atividade_id}/concluir",
        "/api/tarefas/equipes/{equipe_id}/atividade",
        "/api/tarefas/equipes/{equipe_id}/desempenho",
        "/api/tarefas/pessoas/{usuario_id}/desempenho",
        "/api/tarefas/contratos/sincronizar",
        "/api/tarefas/equipes/{equipe_id}/marcos",
        "/api/tarefas/equipes/{equipe_id}/status",
        "/api/tarefas/marcos/{marco_id}",
        "/api/tarefas/marcos/{marco_id}/atingir",
        "/api/tarefas/marcos/{marco_id}/reabrir",
        "/api/tarefas/equipes/{equipe_id}/estagios",
        "/api/tarefas/equipes/{equipe_id}/marcadores",
        "/api/tarefas/equipes/{equipe_id}/marcadores/{marcador_id}",
        "/api/tarefas/recorrencias/previa",
        "/api/tarefas/recorrencias",
        "/api/tarefas/recorrencias/{recorrencia_id}",
        "/api/tarefas/recorrencias/{recorrencia_id}/pausar",
        "/api/tarefas/recorrencias/{recorrencia_id}/retomar",
        "/api/tarefas/marcadores/{marcador_id}",
        "/api/tarefas/ordem",
        "/api/tarefas/pessoas",
        "/api/tarefas/pessoas/{usuario_id}/agenda",
        "/api/tarefas/relatorio",
        "/api/noticias",
        "/api/noticias/categorias",
        "/api/noticias/categorias/{categoria_id}",
        "/api/noticias/opcoes-setores",
        "/api/noticias/opcoes-usuarios",
        "/api/noticias/papel",
        "/api/noticias/publicas",
        "/api/noticias/publicas/{slug}",
        "/api/noticias/publicas/{slug}/arquivos/{anexo_id}",
        "/api/noticias/{noticia_id}",
        "/api/noticias/{noticia_id}/anexos",
        "/api/noticias/{noticia_id}/anexos/{anexo_id}",
        "/api/noticias/{noticia_id}/aprovar",
        "/api/noticias/{noticia_id}/arquivar",
        "/api/noticias/{noticia_id}/arquivos/{anexo_id}",
        "/api/noticias/{noticia_id}/capa",
        "/api/noticias/{noticia_id}/ciencias",
        "/api/noticias/{noticia_id}/desarquivar",
        "/api/noticias/{noticia_id}/devolver",
        "/api/noticias/{noticia_id}/enviar-revisao",
        "/api/noticias/{noticia_id}/revisoes",
        "/api/melhorias/acesso",
        "/api/melhorias/sugestoes",
        "/api/melhorias/sugestoes/exportar",
        "/api/melhorias/sugestoes/relatorio",
        "/api/melhorias/sugestoes/{numero}",
        "/api/melhorias/sugestoes/{numero}/prints/{anexo_id}",
        "/api/melhorias/sugestoes/{numero}/tarefa",
        "/api/melhorias/minhas",
        "/api/melhorias/minhas/{numero}",
        "/api/portal",
        "/api/portal/atalhos",
        "/api/portal/atalhos/ordem",
        "/api/portal/atalhos/{atalho_id}",
        "/api/portal/atalhos/{atalho_id}/imagem",
        "/api/portal/configuracao",
        "/api/tarefas/com-anexos",
        "/api/tarefas/{numero}",
        "/api/tarefas/rdms",
        "/api/tarefas/{numero}/rdm",
        "/api/tarefas/{numero}/rdm/enviar",
        "/api/tarefas/{numero}/rdm/aprovar",
        "/api/tarefas/{numero}/rdm/reprovar",
        "/api/tarefas/{numero}/rdm/pdf",
        "/api/tarefas/{numero}/anexos/{anexo_id}",
        "/api/tarefas/{numero}/checklist",
        "/api/tarefas/{numero}/comentarios",
        "/api/tarefas/{numero}/eventos/{evento_id}/remover",
        "/api/tarefas/{numero}/linha-do-tempo",
        "/api/tarefas/{numero}/mover",
        "/api/tarefas/{numero}/subtarefas",
        "/api/tarefas/{numero}/dependencias",
        "/api/tarefas/{numero}/estagio",
        "/api/tarefas/{numero}/atividades",
        "/api/tarefas/{numero}/seguir",
        "/api/tarefas/{numero}/marco",
        "/api/tarefas/{numero}/prazo",
        "/api/tarefas/{numero}/transferir",
        "/api/rh/afastamentos/lancamento",
        "/api/rh/relatorios/saldos",
        "/api/rh/cadastro/alteracoes/validar-lote",
        "/api/rh/cadastro/funcionais/importacao",
        "/api/rh/cadastro/funcionais/importacao/modelo",
        "/api/rh/cadastro/funcionais/importacao/previa",
        "/api/rh/feriados/{feriado_id}",
        "/api/rh/folha-ponto",
        "/api/rh/folha-ponto/competencias",
    "/api/rh/tipos-cargo",
    "/api/rh/tipos-cargo/{tipo_id}",
    "/api/rh/cargos",
    "/api/rh/cargos/{cargo_id}",
    "/api/rh/cargos/{cargo_id}/ocupacao",
    "/api/rh/cargos/{cargo_id}/vacancia",
    "/api/rh/exoneracoes/{ocupacao_id}",
    "/api/rh/exoneracoes/{ocupacao_id}/chamados",
    "/api/rh/cargos-a-reconciliar",
    "/api/rh/cargos-a-reconciliar/{usuario_id}",
    "/api/rh/organograma",
    "/api/rh/modelos",
    "/api/rh/modelos/placeholders",
    "/api/rh/modelos/{tipo}",
    "/api/rh/modelos/{tipo}/restaurar",
    "/api/rh/checklists",
    "/api/rh/checklists/{checklist_id}",
    "/api/rh/admissoes",
    "/api/rh/admissoes/solicitacoes",
    "/api/rh/admissoes/tipos-protocolo",
    "/api/rh/admissoes/{admissao_id}",
    "/api/rh/admissoes/{admissao_id}/cancelar",
    "/api/rh/admissoes/{admissao_id}/chamado",
    "/api/rh/admissoes/{admissao_id}/foto",
    "/api/rh/admissoes/{admissao_id}/documentos/concluir",
    "/api/rh/admissoes/{admissao_id}/documentos/{documento_id}",
    "/api/rh/admissoes/{admissao_id}/documentos/{documento_id}/comprovante",
    "/api/rh/admissoes/{admissao_id}/documentos/incluir",
    "/api/rh/admissoes/{admissao_id}/documentos/{documento_id}/incluido",
    "/api/rh/admissoes/{admissao_id}/documentos/{documento_id}/arquivo",
    "/api/admin/backups",
    "/api/admin/versoes",
    "/api/admin/versoes/buscar",
    "/api/admin/versoes/atualizar",
    "/api/admin/versoes/aprovar",
    "/api/admin/backups/arquivo/{nome}",
    "/api/admin/backups/arquivo/{nome}/link",
    "/api/admin/backups/arquivo/{nome}/baixar",
    "/api/admin/backups/importar",
    "/api/rh/admissoes/{admissao_id}/resolucao",
    "/api/rh/admissoes/{admissao_id}/resolucao.pdf",
    "/api/rh/admissoes/{admissao_id}/resolucao/copia",
    "/api/rh/admissoes/{admissao_id}/protocolo",
    "/api/rh/admissoes/{admissao_id}/protocolo/liberar",
    "/api/rh/admissoes/{admissao_id}/publicacao",
    "/api/rh/admissoes/{admissao_id}/publicacao.pdf",
    "/api/rh/admissoes/{admissao_id}/email",
    "/api/rh/admissoes/{admissao_id}/posse",
    "/api/rh/admissoes/{admissao_id}/termo",
    "/api/rh/admissoes/{admissao_id}/termo.pdf",
    "/api/rh/admissoes/{admissao_id}/concluir",
    "/api/rh/pre-cadastros/{ficha_id}/validar",
    "/api/rh/boas-vindas",
    "/api/rh/boas-vindas/confirmar",
    "/api/rh/minha-bio",
    "/api/rh/minha-ficha",
    "/api/rh/pre-cadastros/importacao",
    "/api/rh/pre-cadastros/importacao/modelo",
    "/api/rh/pre-cadastros/importacao/previa",
    "/api/rh/pre-cadastros",
    "/api/rh/pre-cadastros/login-disponivel",
    "/api/rh/pre-cadastros/{ficha_id}",
    "/api/rh/usuarios/{usuario_id}/historico",
    "/api/rh/usuarios/{usuario_id}/historico.pdf",
        "/api/notificacoes",
        "/api/notificacoes/cliente-windows",
        "/api/notificacoes/resumo",
        "/api/notificacoes/lote",
        "/api/notificacoes/previa",
        "/api/assinatura-email/dados",
        "/api/assinatura-email/previa",
        "/api/assinatura-email/png",
        "/api/assinatura-email/html",
        "/api/patrimonio/acesso",
        "/api/patrimonio/baixas",
        "/api/patrimonio/baixas/{baixa_id}",
        "/api/patrimonio/baixas/{baixa_id}/bens",
        "/api/patrimonio/baixas/{baixa_id}/bens/{item_id}",
        "/api/patrimonio/baixas/{baixa_id}/conclusao",
        "/api/patrimonio/baixas/{baixa_id}/recusa",
        "/api/patrimonio/baixas/{baixa_id}/colaboradores",
        "/api/patrimonio/baixas/{baixa_id}/enviar",
        "/api/patrimonio/baixas/{baixa_id}/motivo",
        "/api/patrimonio/baixas/{baixa_id}/termo",
        "/api/patrimonio/bens",
        "/api/patrimonio/bens/chapa/{chapa}",
        "/api/patrimonio/bens/por-mac/{mac}",
        "/api/patrimonio/bens/sugestoes-descricao",
        "/api/patrimonio/bens/sugestoes-marca",
        "/api/patrimonio/bens/sugestoes-modelo",
        "/api/patrimonio/bens/{bem_id}",
        "/api/patrimonio/bens/{bem_id}/fotos",
        "/api/patrimonio/bens/{bem_id}/fotos/{foto_id}",
        "/api/patrimonio/bens/{bem_id}/fotos/{foto_id}/arquivo",
        "/api/patrimonio/bens/{bem_id}/historico",
        "/api/patrimonio/bens/{bem_id}/local",
        "/api/patrimonio/bens/{bem_id}/reverter",
        "/api/patrimonio/bens/{bem_id}/trajeto",
        "/api/patrimonio/bens/{bem_id}",
        "/api/patrimonio/bens/{bem_id}/perifericos",
        "/api/patrimonio/bens/{bem_id}/conectar",
        "/api/patrimonio/categorias-ti",
        "/api/patrimonio/categorias-ti/{categoria_id}",
        "/api/patrimonio/classificacoes",
        "/api/patrimonio/classificacoes/{classificacao_id}",
        "/api/patrimonio/classificacoes/{classificacao_id}/bens",
        "/api/patrimonio/classificacoes/{classificacao_id}/bens/{item_id}",
        "/api/patrimonio/classificacoes/{classificacao_id}/decisao",
        "/api/patrimonio/classificacoes/{classificacao_id}/colaboradores",
        "/api/patrimonio/classificacoes/{classificacao_id}/enviar",
        "/api/patrimonio/classificacoes/{classificacao_id}/itens/{item_id}/anexo",
        "/api/patrimonio/classificacoes/{classificacao_id}/justificativa",
        "/api/patrimonio/classificacoes/{classificacao_id}/justificativa/remover",
        "/api/patrimonio/exportar/{relatorio}",
        "/api/patrimonio/classificacoes/{classificacao_id}/relatorio",
        "/api/patrimonio/baixas/{baixa_id}/relatorio",
        "/api/patrimonio/localizacoes/andares/{andar_id}/areas-comuns",
        "/api/patrimonio/grupos",
        "/api/patrimonio/grupos/{grupo_id}",
        "/api/patrimonio/prefixos",
        "/api/patrimonio/prefixos/{prefixo_id}",
        "/api/patrimonio/localizacoes",
        "/api/patrimonio/localizacoes/lados/{lado_id}/salas",
        "/api/patrimonio/localizacoes/{localizacao_id}",
        "/api/patrimonio/localizacoes/{localizacao_id}/dados",
        "/api/patrimonio/movimentacoes",
        "/api/patrimonio/movimentacoes/{movimentacao_id}",
        "/api/patrimonio/movimentacoes/{movimentacao_id}/autorizar",
        "/api/patrimonio/movimentacoes/{movimentacao_id}/cancelar",
        "/api/patrimonio/movimentacoes/{movimentacao_id}/concluir",
        "/api/patrimonio/movimentacoes/{movimentacao_id}/receber",
        "/api/patrimonio/movimentacoes/{movimentacao_id}/recusar",
        "/api/patrimonio/opcoes-setores",
        "/api/patrimonio/opcoes-usuarios",
        "/api/patrimonio/painel",
        "/api/patrimonio/painel/grupo",
        "/api/patrimonio/parametros",
        "/api/protocolo/contratos/{contrato_id}",
        "/api/protocolo/exportar",
        "/api/protocolo/numeros/{numero_id}",
        "/api/protocolo/numeros/{numero_id}/anexo",
        "/api/protocolo/numeros/{numero_id}/anular",
        "/api/protocolo/numeros/{numero_id}/contrato",
        "/api/protocolo/numeros/{numero_id}/concluir-sem-documento",
        "/api/protocolo/numeros/{numero_id}/liberar",
        "/api/protocolo/numeros/{numero_id}/reservar",
        "/api/protocolo/numeros/{numero_id}/sigilo",
        "/api/protocolo/painel",
        "/api/protocolo/sequencias/{sequencia_id}",
        "/api/protocolo/sequencias/{sequencia_id}/faixa",
        "/api/protocolo/sequencias/{sequencia_id}/numeros",
        "/api/protocolo/sequencias/{sequencia_id}/proximo",
        "/api/protocolo/tipos",
        "/api/protocolo/tipos/{tipo_id}",
        "/api/protocolo/tipos/{tipo_id}/sequencias",
        "/api/contratacoes/documentos",
        "/api/contratacoes/documentos/{documento_id}",
        "/api/contratacoes/documentos/{documento_id}/conferencia",
        "/api/contratacoes/documentos/{documento_id}/contrato",
        "/api/contratacoes/documentos/{documento_id}/duplicar",
        "/api/contratacoes/documentos/{documento_id}/exportar/pdf",
        "/api/contratacoes/documentos/{documento_id}/exportar/word",
        "/api/contratacoes/documentos/{documento_id}/historico/{historico_id}/restaurar",
        "/api/contratacoes/documentos/{documento_id}/itens",
        "/api/contratacoes/documentos/{documento_id}/itens/{item_id}",
        "/api/contratacoes/documentos/{documento_id}/itens/{item_id}/duplicar",
        "/api/contratacoes/documentos/{documento_id}/itens/{item_id}/historico",
        "/api/contratacoes/documentos/{documento_id}/itens/{item_id}/limpar-filhos",
        "/api/contratacoes/documentos/{documento_id}/itens/{item_id}/linhas-tr",
        "/api/contratacoes/documentos/{documento_id}/itens/{item_id}/mover",
        "/api/contratacoes/documentos/{documento_id}/itens/{item_id}/revisoes",
        "/api/contratacoes/documentos/{documento_id}/itens/{item_id}/revisoes/{revisao_id}/aplicar",
        "/api/contratacoes/documentos/{documento_id}/itens/{item_id}/revisoes/{revisao_id}/resolver",
        "/api/contratacoes/documentos/{documento_id}/linhas-tr/{linha_id}",
        "/api/contratacoes/documentos/{documento_id}/lote",
        "/api/contratacoes/documentos/{documento_id}/lote/previa",
        "/api/contratacoes/documentos/{documento_id}/membros/{usuario_id}",
        "/api/contratacoes/documentos/{documento_id}/secoes",
        "/api/contratacoes/documentos/{documento_id}/secoes/{secao_id}",
        "/api/contratacoes/documentos/{documento_id}/secoes/{secao_id}/ordem",
        "/api/contratacoes/documentos/{documento_id}/situacao",
        "/api/contratacoes/documentos/{documento_id}/versoes",
        "/api/contratacoes/documentos/{documento_id}/versoes/{numero}",
        "/api/contratacoes/documentos/{documento_id}/versoes/{numero}/alteracoes",
        "/api/contratacoes/documentos/{documento_id}/versoes/{numero}/restaurar",
        "/api/contratacoes/importar-word",
        "/api/contratacoes/opcoes-usuarios",
        "/api/contratacoes/painel",
        "/api/contratacoes/por-contrato/{contrato_id}",
        "/api/notificacoes/changelog/rascunho",
        "/api/notificacoes/changelog/previa",
        "/api/notificacoes/changelog/envios",
        "/api/notificacoes/changelog/envios/{envio_id}",
        "/api/notificacoes/preferencias",
        "/api/notificacoes/navegador/inscricoes",
        "/api/notificacoes/navegador/inscricoes/remover",
        "/api/notificacoes/testar",
        "/api/notificacoes/silenciar",
        "/api/notificacoes/silenciados/{silenciado_id}",
        "/api/notificacoes/ciencia-por-token",
        "/api/notificacoes/obrigatorias",
        "/api/notificacoes/obrigatorias/{obrigatoria_id}",
        "/api/notificacoes/painel-entregas",
        "/api/notificacoes/changelog/contagem",
        "/api/mensagens",
        "/api/mensagens/resumo",
        "/api/notificacoes/destinatarios",
        "/api/notificacoes/enviadas",
        "/api/notificacoes/enviadas/{notificacao_id}",
        "/api/notificacoes/enviadas/{notificacao_id}/lembrar",
        "/api/notificacoes/{entrega_id}",
        "/api/notificacoes/{entrega_id}/ciencia",
        "/api/smtp/servidores/testar",
        "/api/smtp/servidores/{servidor_id}",
        "/api/smtp/servidores/{servidor_id}/testar",
        "/api/smtp/servidores/{servidor_id}/enviar-teste",
        *CAMINHOS_CONTRATOS,
    }
    # Confere também respostas documentadas, segurança e o nome do schema de validação
    login = especificacao["paths"]["/api/autenticacao/login"]["post"]["responses"]
    assert "401" in login and "422" in login
    assert especificacao["paths"]["/api/autenticacao/sessao"]["get"]["security"] == [{"TokenBearer": []}]
    esquemas = especificacao["components"]["schemas"]
    assert "HTTPValidationError" not in esquemas and "RespostaErroValidacao" in esquemas


# --- Renovação deslizante do token ---------------------------------------------------------------

def _token(cliente, id_usuario: int, restam_minutos: float, inicio_horas_atras: float = 0.1, **extras) -> str:
    """Token de acesso do usuário com `restam_minutos` de validade (a sessão começou `inicio_horas_atras` horas atrás)."""
    config = obter_configuracao()
    agora = datetime.now(UTC)
    corpo = {"sub": str(id_usuario), "iat": agora - timedelta(hours=inicio_horas_atras), "ini": int((agora - timedelta(hours=inicio_horas_atras)).timestamp()),
             "exp": agora + timedelta(minutes=restam_minutos), "tipo": "acesso", **extras}
    return jwt.encode(corpo, config.chave_secreta_jwt.get_secret_value(), algorithm=config.algoritmo_jwt)


def _sessao(cliente, token: str):
    return cliente.get("/api/autenticacao/sessao", headers={"Authorization": f"Bearer {token}"})


def test_token_com_bastante_validade_nao_e_renovado(cliente, admin):
    uid = cliente.get("/api/autenticacao/sessao", headers=admin).json()["id"]
    r = _sessao(cliente, _token(cliente, uid, restam_minutos=50))
    assert r.status_code == 200 and "x-token-renovado" not in r.headers


def test_token_perto_de_vencer_e_renovado_e_o_novo_funciona(cliente, admin):
    uid = cliente.get("/api/autenticacao/sessao", headers=admin).json()["id"]
    r = _sessao(cliente, _token(cliente, uid, restam_minutos=10, login="root"))
    assert r.status_code == 200
    novo, expira_em = r.headers["x-token-renovado"], r.headers["x-token-expira-em"]
    # A validade recomeça (60 min), o início da sessão e as demais declarações se mantêm
    conteudo = jwt.decode(novo, obter_configuracao().chave_secreta_jwt.get_secret_value(), algorithms=["HS256"])
    assert conteudo["sub"] == str(uid) and conteudo["login"] == "root" and conteudo["tipo"] == "acesso"
    assert 55 * 60 < conteudo["exp"] - datetime.now(UTC).timestamp() <= 60 * 60 and expira_em.startswith(str(datetime.now(UTC).year))
    assert conteudo["ini"] < conteudo["iat"]
    assert _sessao(cliente, novo).status_code == 200


def test_sessao_maxima_para_a_renovacao(cliente, admin, monkeypatch):
    monkeypatch.setenv("HORAS_SESSAO_MAXIMA", "12")
    obter_configuracao.cache_clear()
    try:
        uid = cliente.get("/api/autenticacao/sessao", headers=admin).json()["id"]
        # Sessão de 13 horas: não renova mais (o token ainda vale até vencer); sessão de 2 horas renova
        assert "x-token-renovado" not in _sessao(cliente, _token(cliente, uid, restam_minutos=10, inicio_horas_atras=13)).headers
        assert "x-token-renovado" in _sessao(cliente, _token(cliente, uid, restam_minutos=10, inicio_horas_atras=2)).headers
    finally:
        monkeypatch.undo()
        obter_configuracao.cache_clear()


def test_token_antigo_sem_inicio_continua_valendo_e_renova(cliente, admin):
    uid = cliente.get("/api/autenticacao/sessao", headers=admin).json()["id"]
    agora = datetime.now(UTC)
    config = obter_configuracao()
    antigo = jwt.encode({"sub": str(uid), "iat": agora - timedelta(minutes=50), "exp": agora + timedelta(minutes=10), "tipo": "acesso"},
                        config.chave_secreta_jwt.get_secret_value(), algorithm=config.algoritmo_jwt)
    assert "x-token-renovado" in _sessao(cliente, antigo).headers


def test_usuario_desativado_perde_o_acesso_mesmo_com_token_renovavel(cliente, admin):
    uid = criar_usuario("saiu")
    token = _token(cliente, uid, restam_minutos=10)
    assert _sessao(cliente, token).status_code == 200
    with FabricaSessao() as sessao:
        sessao.get(Usuario, uid).ativo = False
        sessao.commit()
    r = _sessao(cliente, token)
    assert r.status_code == 401 and "x-token-renovado" not in r.headers


def test_token_expirado_nao_e_renovado(cliente, admin):
    uid = cliente.get("/api/autenticacao/sessao", headers=admin).json()["id"]
    r = _sessao(cliente, _token(cliente, uid, restam_minutos=-1))
    assert r.status_code == 401 and "x-token-renovado" not in r.headers


def test_tema_da_interface_e_salvo_no_perfil(cliente, admin):
    """O tema escolhido é gravado na conta e volta na sessão; valor desconhecido é recusado."""
    assert cliente.get("/api/autenticacao/sessao", headers=admin).json()["tema"] == "auto"
    r = cliente.put("/api/autenticacao/tema", json={"tema": "escuro"}, headers=admin)
    assert r.status_code == 200 and r.json()["tema"] == "escuro"
    assert cliente.get("/api/autenticacao/sessao", headers=admin).json()["tema"] == "escuro"
    assert cliente.put("/api/autenticacao/tema", json={"tema": "roxo"}, headers=admin).status_code == 422
    assert cliente.put("/api/autenticacao/tema", json={"tema": "claro"}).status_code == 401


def test_documentacao_da_api_exige_login_e_acl(cliente, admin):
    """O OpenAPI só sai com token e permissão; as páginas Swagger/ReDoc são só a casca HTML (sem dados)."""
    from tests.conftest import cabecalho, criar_usuario

    assert cliente.get("/api/openapi.json").status_code == 401
    # As páginas abrem sem token, mas não trazem nenhuma especificação embutida
    for pagina in ("/api/documentacao", "/api/redoc"):
        resposta = cliente.get(pagina)
        assert resposta.status_code == 200 and "text/html" in resposta.headers["content-type"]
        assert '"paths"' not in resposta.text
    # Recurso fechado (como na migração): só o usuário com regra enxerga
    liberado = criar_usuario("doc_liberado")
    criar_usuario("doc_negado")
    recurso = cliente.post("/api/acl/recursos", json={"nome": "Documentação da API", "slug": "documentacao-api"}, headers=admin).json()
    regra = cliente.post("/api/acl/regras", json={"recurso_id": recurso["id"], "nivel": "LEITURA", "usuarios_ids": [liberado], "setores_ids": []}, headers=admin)
    assert regra.status_code == 201, regra.text
    assert cliente.get("/api/openapi.json", headers=cabecalho(cliente, "doc_negado")).status_code == 403
    assert cliente.get("/api/openapi.json", headers=cabecalho(cliente, "doc_liberado")).status_code == 200
