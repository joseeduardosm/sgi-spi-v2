# Criado por José Eduardo Santana Martins
# Este arquivo serve para expor as rotas da carteira, do cadastro, do detalhe, dos documentos e do histórico do contrato.
"""Rotas do contrato (`/api/contratos`): carteira, cadastro, detalhe, documentos e histórico.

Permissões em duas camadas:
1. ACL `contratos` (leitura, modificação ou controle total), conferida pelas dependências;
2. vínculo com o contrato (criador, equipe vigente ou SuperRoot), conferido no serviço para as
   alterações; a falta dele vira 403 `acesso_negado` via `traduzir_erros`.
"""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.respostas import CONFLITO, INVALIDO, RESPOSTAS_AUTENTICADAS, resposta_nao_encontrado
from app.api.routes.contratos.comum import (
    ARQUIVO_RECUSADO,
    SEM_VINCULO,
    arquivo_pdf,
    controle_total,
    pode_ler,
    pode_modificar,
    traduzir_erros,
)
from app.core.banco import obter_sessao
from app.models.usuario import Usuario
from app.schemas.contratos.contratos import (
    AlteracaoCampo,
    DetalheContrato,
    GradeMesParcial,
    GravacaoContrato,
    GravacaoMesParcial,
    GravacaoProcessoFinanceiro,
    LeituraDocumento,
    ResultadoPedidoProcesso,
    LeituraPagamento,
    PaginaContratos,
    VizinhosContrato,
    ProximoNumero,
)
from app.schemas.contratos.eventos import PaginaEventosContrato
from app.schemas.usuarios import OpcaoUsuario
from app.services import servico_admin_usuarios
from app.services.contratos import servico_contratos as servico
from app.services.contratos import servico_eventos
from app.services.contratos.relatorio_itens import relatorio_itens as relatorio_itens_pdf

roteador = APIRouter(prefix="/contratos", tags=["Contratos"], responses=RESPOSTAS_AUTENTICADAS)
NAO_ENCONTRADO = resposta_nao_encontrado("Contrato")
# Documentação da resposta 200 dos downloads de PDF
PDF = {status.HTTP_200_OK: {"content": {"application/pdf": {}}, "description": "Arquivo PDF."}}


@roteador.get(
    "",
    response_model=PaginaContratos,
    summary="Carteira de contratos",
    description="Busca por número (`012/2026`), empresa, apelido ou objeto. Mais recentes primeiro, ou a coluna escolhida em `ordenar_por` e `direcao`. "
    "**Só traz os contratos que o usuário criou ou em que integra a equipe vigente**; quem tem controle total em Contratos (administrador) e o SuperRoot veem a carteira inteira. "
    "Com `meus=true`, só os da equipe vigente (gestor, fiscais, suplentes…). Com `ob_para_conferir=true`, só os que têm OB do SIGEO esperando a conferência da equipe "
    "(cada item traz `obs_para_conferir`). Exige ACL `contratos` ≥ LEITURA.",
)
def listar_contratos(
    busca: str | None = Query(None, max_length=100),
    pagina: int = Query(1, ge=1),
    tamanho_pagina: int = Query(25, ge=1, le=100),
    meus: bool = Query(False, description="Só os contratos em que o usuário integra a equipe vigente."),
    ob_para_conferir: bool = Query(False, description="Só os contratos com OB do SIGEO esperando a conferência da equipe (filtro \"OB para conferir\")."),
    ordenar_por: Literal["numero", "empresa", "data_inicio", "data_fim", "situacao", "base_mensal", "valor_global"] = Query(
        "numero", description="Coluna da ordenação. Empates seguem a ordem padrão (mais recentes primeiro)."),
    direcao: Literal["asc", "desc"] = Query("desc", description="`desc` (padrão: número do mais recente ao mais antigo) ou `asc`."),
    sessao: Session = Depends(obter_sessao),
    usuario: Usuario = Depends(pode_ler),
) -> PaginaContratos:
    """Carteira: lista paginada com busca por número, empresa, apelido ou objeto e ordenação por coluna."""
    return servico.listar_contratos(sessao, busca, pagina, tamanho_pagina, usuario.id if meus else None, ordenar_por, direcao,
                                    None if servico.eh_administrador(sessao, usuario) else usuario.id, ob_para_conferir)


@roteador.get(
    "/proximo-numero",
    response_model=ProximoNumero,
    summary="Próximo número de contrato do ano",
    description="Sugestão para o cadastro: maior sequencial do ano + 1. Exige ACL `contratos` ≥ LEITURA.",
)
def proximo_numero(
    ano: int = Query(..., ge=2000, le=9999), sessao: Session = Depends(obter_sessao), _: Usuario = Depends(pode_ler)
) -> ProximoNumero:
    """Sugere o próximo número livre do ano (o usuário pode trocar; o número é único por ano)."""
    return servico.proximo_numero(sessao, ano)


@roteador.get(
    "/opcoes-usuarios",
    response_model=list[OpcaoUsuario],
    summary="Usuários para a equipe de gestão e fiscalização",
    description="Usuários ativos do portal, para os seis papéis da equipe. Não exige ACL `usuarios`. "
    "Exige ACL `contratos` ≥ MODIFICACAO.",
)
def opcoes_usuarios(
    busca: str | None = Query(None, max_length=100),
    limite: int = Query(20, ge=1, le=100),
    sessao: Session = Depends(obter_sessao),
    _: Usuario = Depends(pode_modificar),
) -> list[OpcaoUsuario]:
    """Usuários para montar a equipe, sem exigir acesso ao módulo Usuários."""
    return servico_admin_usuarios.opcoes(sessao, busca, limite)


# Antes de `/{contrato_id}`: senão "exportar" seria lido como id de contrato
@roteador.get(
    "/exportar",
    summary="Exportar a carteira (PDF ou XLSX)",
    description="Relatório com os dados essenciais da carteira (nº do contrato, apelido, empresa, base mensal, início e fim da vigência) e o total da base mensal. "
    "Usa os mesmos `busca`, `meus`, `ob_para_conferir`, `ordenar_por` e `direcao` da tela e o mesmo escopo: só os contratos que o usuário criou ou em que integra a equipe; "
    "o administrador de Contratos e o SuperRoot exportam a carteira inteira. Exige ACL `contratos` ≥ LEITURA.",
    responses={status.HTTP_200_OK: {"content": {"application/pdf": {}, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {}},
                                    "description": "Arquivo para download."}},
)
def exportar_carteira(
    formato: Literal["pdf", "xlsx"] = Query("xlsx"),
    busca: str | None = Query(None, max_length=100),
    meus: bool = Query(False, description="Só os contratos em que o usuário integra a equipe vigente."),
    ob_para_conferir: bool = Query(False, description="Só os contratos com OB do SIGEO esperando a conferência da equipe (filtro \"OB para conferir\")."),
    ordenar_por: Literal["numero", "empresa", "data_inicio", "data_fim", "situacao", "base_mensal", "valor_global"] = Query("numero"),
    direcao: Literal["asc", "desc"] = Query("desc"),
    sessao: Session = Depends(obter_sessao),
    usuario: Usuario = Depends(pode_ler),
) -> Response:
    """Gera o arquivo na memória e devolve como download."""
    conteudo, nome, tipo = servico.exportar_carteira(sessao, busca, usuario.id if meus else None, ordenar_por, direcao,
                                                     None if servico.eh_administrador(sessao, usuario) else usuario.id, formato, usuario,
                                                     ob_para_conferir)
    return Response(conteudo, media_type=tipo, headers={"Content-Disposition": f'attachment; filename="{nome}"'})


@roteador.get("/{contrato_id}", response_model=DetalheContrato, summary="Detalhe do contrato", responses=NAO_ENCONTRADO,
              description="Dados, vigências, itens com saldos, equipe vigente e permissões do usuário. Exige ACL `contratos` ≥ LEITURA.")
def consultar_contrato(contrato_id: uuid.UUID, sessao: Session = Depends(obter_sessao), usuario: Usuario = Depends(pode_ler)) -> DetalheContrato:
    """Detalhe completo, incluindo o que o usuário logado pode fazer (as permissões guiam os botões da tela)."""
    with traduzir_erros():
        return servico.detalhar_contrato(sessao, contrato_id, usuario)


@roteador.post(
    "",
    response_model=DetalheContrato,
    status_code=status.HTTP_201_CREATED,
    summary="Cadastrar contrato",
    description="Cria o contrato com itens e equipe. O usuário vira o criador. Exige ACL `contratos` ≥ MODIFICACAO.",
    responses={**INVALIDO, **CONFLITO},
)
def criar_contrato(dados: GravacaoContrato, sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_modificar)) -> DetalheContrato:
    """Cria o contrato; quem cadastra fica registrado como criador e passa a poder editá-lo."""
    with traduzir_erros(sessao):
        contrato = servico.criar_contrato(sessao, dados, autor)
    return servico.detalhar_contrato(sessao, contrato.id, autor)


@roteador.put(
    "/{contrato_id}",
    response_model=DetalheContrato,
    summary="Alterar contrato",
    description="Substitui dados, equipe e a lista de itens. Exige `versao` igual à atual (senão 409). "
    "Itens salvos não mudam nome, tipo nem faturamento. Somente criador, equipe vigente ou SuperRoot, com ACL ≥ MODIFICACAO.",
    responses={**NAO_ENCONTRADO, **INVALIDO, **CONFLITO, **SEM_VINCULO},
)
def alterar_contrato(
    contrato_id: uuid.UUID, dados: GravacaoContrato, sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_modificar)
) -> DetalheContrato:
    """Altera o contrato com controle de concorrência: se outra pessoa salvou antes (`versao` diferente), responde 409."""
    with traduzir_erros(sessao):
        servico.alterar_contrato(sessao, contrato_id, dados, autor)
    return servico.detalhar_contrato(sessao, contrato_id, autor)


@roteador.delete(
    "/{contrato_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Excluir contrato",
    description="Remove o contrato e tudo o que depende dele. Controle total em Contratos exclui qualquer contrato; quem tem ACL ≥ MODIFICACAO exclui os que criou e aqueles em que integra a equipe vigente (`403` nos demais casos).",
    responses=NAO_ENCONTRADO,
)
def excluir_contrato(contrato_id: uuid.UUID, sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_modificar)) -> Response:
    """Exclui o contrato e todos os registros dependentes (itens, competências, anexos...)."""
    with traduzir_erros(sessao):
        servico.excluir_contrato(sessao, contrato_id, autor)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@roteador.get(
    "/{contrato_id}/historico",
    response_model=list[AlteracaoCampo],
    summary="Histórico de alterações por campo",
    description="Quem alterou, quando, de → para. Mais recentes primeiro. Exige ACL `contratos` ≥ LEITURA.",
    responses=NAO_ENCONTRADO,
)
def historico(contrato_id: uuid.UUID, sessao: Session = Depends(obter_sessao), _: Usuario = Depends(pode_ler)) -> list[AlteracaoCampo]:
    """Histórico campo a campo, lido da auditoria estruturada."""
    with traduzir_erros():
        return servico.historico(sessao, contrato_id)


@roteador.get(
    "/{contrato_id}/eventos",
    response_model=PaginaEventosContrato,
    summary="Eventos do contrato (aba Eventos)",
    description="Tudo o que a auditoria registrou sobre o contrato, com nome em linguagem de usuário e categoria (`altera_contrato`, `execucao`, "
    "`documentos`, `equipe_cadastro`, `sem_efeito`). Filtros: `categoria`, `busca` (sem acento, em evento, autor, detalhe e conteúdo gravado). "
    "Ordem: `ordem` (`ocorrido_em`, `evento`, `autor`, `detalhe`) e `sentido` (`asc`/`desc`; padrão: mais recentes primeiro). Paginação: `pagina` "
    "e `por_pagina` (1 a 200; padrão 50). `por_categoria` traz a contagem de cada categoria com a busca atual. Nas conclusões de reajuste, "
    "repactuação, aditamento/supressão, prorrogação e vigência retroativa, a linha traz `registro_tipo`, `registro_id`, `sem_efeito`, "
    "`pode_tornar_sem_efeito` e `motivo_bloqueio`. Exige ACL `contratos` = CONTROLE_TOTAL.",
    responses=NAO_ENCONTRADO,
)
def eventos(
    contrato_id: uuid.UUID,
    categoria: Literal["altera_contrato", "execucao", "documentos", "equipe_cadastro", "sem_efeito"] | None = Query(None, description="Categoria (chip)."),
    busca: str = Query("", max_length=200, description="Texto a procurar."),
    ordem: Literal["ocorrido_em", "evento", "autor", "detalhe"] = Query("ocorrido_em"),
    sentido: Literal["asc", "desc"] = Query("desc"),
    pagina: int = Query(1, ge=1),
    por_pagina: int = Query(50, ge=1, le=200),
    sessao: Session = Depends(obter_sessao),
    usuario: Usuario = Depends(controle_total),
) -> PaginaEventosContrato:
    """Lista os eventos do contrato para quem administra contratos."""
    with traduzir_erros():
        return servico_eventos.listar(sessao, contrato_id, usuario, categoria, busca, ordem, sentido, pagina, por_pagina)


@roteador.put(
    "/{contrato_id}/processo-financeiro",
    response_model=DetalheContrato,
    summary="Informar o processo financeiro",
    description="Grava só o Processo Financeiro do contrato (o `COD_PROCESSO` das OBs no SIGEO). Permitido a quem edita o contrato e ao **Financeiro (DOF)** "
    "(Modificação ou mais no recurso ACL `financeiro`), que na tela de edição vê o resto do contrato bloqueado. Entra no histórico de alterações. "
    "Exige ACL `contratos` ≥ LEITURA.",
    responses={**NAO_ENCONTRADO},
)
def informar_processo_financeiro(contrato_id: uuid.UUID, dados: GravacaoProcessoFinanceiro, sessao: Session = Depends(obter_sessao),
                                 usuario: Usuario = Depends(pode_ler)) -> DetalheContrato:
    """O DOF preenche o processo financeiro pedido pela equipe."""
    with traduzir_erros(sessao):
        servico.alterar_processo_financeiro(sessao, contrato_id, dados.processo_financeiro, usuario)
        return servico.detalhar_contrato(sessao, contrato_id, usuario)


@roteador.post(
    "/{contrato_id}/processo-financeiro/pedido",
    response_model=ResultadoPedidoProcesso,
    summary="Pedir o processo financeiro ao DOF",
    description="Avisa todo o Financeiro (DOF: Modificação ou mais no recurso ACL `financeiro`), por e-mail e no sino, com o link da edição do contrato "
    "para preencher o Processo Financeiro (evento `contratos.pedido_processo_financeiro`). Grava no contrato quem pediu e quando (`processo_financeiro_pedido_por` e `processo_financeiro_pedido_em`, mostrados como legenda do campo). Só quem edita o contrato. `400` se não houver ninguém no Financeiro.",
    responses={**NAO_ENCONTRADO, **INVALIDO},
)
def pedir_processo_financeiro(contrato_id: uuid.UUID, sessao: Session = Depends(obter_sessao), usuario: Usuario = Depends(pode_ler)) -> ResultadoPedidoProcesso:
    """Pedido ao DOF."""
    with traduzir_erros(sessao):
        quantos, em, por = servico.pedir_processo_financeiro(sessao, contrato_id, usuario)
        return ResultadoPedidoProcesso(destinatarios=quantos, pedido_em=em, pedido_por=por)


@roteador.get(
    "/{contrato_id}/vizinhos",
    response_model=VizinhosContrato,
    summary="Contrato anterior e próximo da lista",
    description="Com os mesmos `busca`, `meus`, `ob_para_conferir`, `ordenar_por` e `direcao` da carteira, devolve o contrato anterior e o próximo, a posição e o total, "
    "para navegar entre contratos sem voltar à lista. Fora da lista, `posicao` vem nula. Exige ACL `contratos` ≥ LEITURA.",
)
def vizinhos(
    contrato_id: uuid.UUID,
    busca: str | None = Query(None, max_length=100),
    meus: bool = Query(False, description="Só os contratos em que o usuário integra a equipe vigente."),
    ob_para_conferir: bool = Query(False, description="Só os contratos com OB do SIGEO esperando a conferência da equipe (filtro \"OB para conferir\")."),
    ordenar_por: Literal["numero", "empresa", "data_inicio", "data_fim", "situacao", "base_mensal", "valor_global"] = Query("numero"),
    direcao: Literal["asc", "desc"] = Query("desc"),
    sessao: Session = Depends(obter_sessao),
    usuario: Usuario = Depends(pode_ler),
) -> VizinhosContrato:
    """Anterior e próximo na ordem da carteira."""
    return servico.vizinhos_na_carteira(sessao, contrato_id, busca, usuario.id if meus else None, ordenar_por, direcao,
                                        None if servico.eh_administrador(sessao, usuario) else usuario.id, ob_para_conferir)


@roteador.get(
    "/{contrato_id}/pagamentos",
    response_model=list[LeituraPagamento],
    summary="Pagamentos do contrato",
    description="Um item \"Pagamento MM/AAAA\" por competência com a OB/PD juntada na última etapa, com o documento consolidado da mesma competência, a data da juntada e os "
                "ids dos anexos (baixe por `GET /competencias/{competencia_id}/arquivos/{anexo_id}`). Faz parte de Documentos Importantes. Exige ACL `contratos` ≥ LEITURA.",
    responses=NAO_ENCONTRADO,
)
def listar_pagamentos(contrato_id: uuid.UUID, sessao: Session = Depends(obter_sessao), _: Usuario = Depends(pode_ler)) -> list[LeituraPagamento]:
    with traduzir_erros():
        return servico.listar_pagamentos(sessao, contrato_id)


@roteador.get(
    "/{contrato_id}/documentos",
    response_model=list[LeituraDocumento],
    summary="Documentos importantes",
    description="Catálogo 001–023 (e termos aditivos 024+), anexados ou não. Exige ACL `contratos` ≥ LEITURA.",
    responses=NAO_ENCONTRADO,
)
def listar_documentos(contrato_id: uuid.UUID, sessao: Session = Depends(obter_sessao), _: Usuario = Depends(pode_ler)) -> list[LeituraDocumento]:
    """Lista o catálogo de documentos importantes, indicando quais já têm PDF anexado."""
    with traduzir_erros():
        return servico.listar_documentos(sessao, contrato_id)


@roteador.post(
    "/{contrato_id}/documentos/{codigo}",
    response_model=list[LeituraDocumento],
    summary="Anexar documento importante",
    description="`multipart/form-data` com o PDF em `arquivo`. Substitui o anterior. Códigos 1 a 23. "
    "Somente criador, equipe vigente ou SuperRoot, com ACL ≥ MODIFICACAO. Devolve a lista atualizada.",
    responses={**NAO_ENCONTRADO, **ARQUIVO_RECUSADO, **SEM_VINCULO},
)
def enviar_documento(
    contrato_id: uuid.UUID,
    codigo: int,
    arquivo: UploadFile = File(..., description="PDF"),
    sessao: Session = Depends(obter_sessao),
    autor: Usuario = Depends(pode_modificar),
) -> list[LeituraDocumento]:
    """Recebe o PDF de um documento do catálogo (substitui o anterior) e devolve a lista atualizada."""
    # `arquivo_pdf` desmembra o upload em (fluxo, nome original) para o serviço de anexos
    with traduzir_erros(sessao):
        servico.enviar_documento(sessao, contrato_id, codigo, *arquivo_pdf(arquivo), autor)
        return servico.listar_documentos(sessao, contrato_id)


@roteador.delete(
    "/{contrato_id}/documentos/{codigo}",
    response_model=list[LeituraDocumento],
    summary="Limpar documento importante",
    description="Retira o PDF anexado (o documento volta a \"Não anexado\"; o arquivo fica guardado para auditoria). "
    "Códigos 1 a 23. Somente criador, equipe vigente ou SuperRoot, com ACL ≥ MODIFICACAO. Devolve a lista atualizada.",
    responses={**resposta_nao_encontrado("Documento"), **INVALIDO, **SEM_VINCULO},
)
def limpar_documento(
    contrato_id: uuid.UUID, codigo: int, sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_modificar)
) -> list[LeituraDocumento]:
    """Limpa o documento e devolve a lista atualizada."""
    with traduzir_erros(sessao):
        servico.limpar_documento(sessao, contrato_id, codigo, autor)
        return servico.listar_documentos(sessao, contrato_id)


@roteador.get(
    "/{contrato_id}/itens/pdf",
    response_class=Response,
    summary="Relatório dos itens em PDF",
    description="Relatório da aba Itens (A4 paisagem): identificação do contrato, itens com UF, tipo, códigos, quantidades "
    "(total, mensal, executada, disponível), valor unitário vigente, subtotal mensal, base mensal e valor global da vigência "
    "atual. Nome `ITENS_SPI_NNN_AAAA.pdf`. Exige ACL `contratos` ≥ LEITURA.",
    responses={**PDF, **NAO_ENCONTRADO},
)
def relatorio_itens(contrato_id: uuid.UUID, sessao: Session = Depends(obter_sessao), usuario: Usuario = Depends(pode_ler)) -> Response:
    """Gera o PDF na hora (nada é gravado)."""
    with traduzir_erros():
        conteudo, nome = relatorio_itens_pdf(sessao, contrato_id, usuario)
    return Response(conteudo, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{nome}"'})


@roteador.get(
    "/{contrato_id}/documentos/{codigo}/arquivo",
    response_class=FileResponse,
    summary="Baixar documento importante",
    description="Nome padronizado `PREFIXO_SPI_NNN_AAAA.pdf`. Exige ACL `contratos` ≥ LEITURA.",
    responses={**PDF, **resposta_nao_encontrado("Documento")},
)
def baixar_documento(contrato_id: uuid.UUID, codigo: int, sessao: Session = Depends(obter_sessao), _: Usuario = Depends(pode_ler)):
    """Baixa o PDF com o nome padronizado do catálogo."""
    with traduzir_erros():
        return servico.documento_para_download(sessao, contrato_id, codigo)


@roteador.get(
    "/{contrato_id}/meses-parciais",
    summary="Grade de meses parciais",
    description="Itens contínuos × meses parciais do contrato (início/fim fora do dia 1/último), com quantidade automática e override manual.",
    responses={**NAO_ENCONTRADO},
)
def obter_meses_parciais(contrato_id: uuid.UUID, sessao: Session = Depends(obter_sessao), _: Usuario = Depends(pode_ler)) -> GradeMesParcial:
    with traduzir_erros():
        return servico.meses_parciais_grade(sessao, contrato_id)


@roteador.put(
    "/{contrato_id}/meses-parciais",
    summary="Salvar quantidades de meses parciais",
    description="Define a quantidade de cada item em cada mês parcial. `quantidade_manual=null` remove o override.",
    responses={**NAO_ENCONTRADO, **INVALIDO},
)
def salvar_meses_parciais(contrato_id: uuid.UUID, dados: GravacaoMesParcial, sessao: Session = Depends(obter_sessao), usuario: Usuario = Depends(pode_modificar)) -> GradeMesParcial:
    with traduzir_erros():
        return servico.salvar_meses_parciais(sessao, contrato_id, dados, usuario.id)
