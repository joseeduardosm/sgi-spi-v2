# Criado por José Eduardo Santana Martins
# Este arquivo serve para expor as rotas de checklists, formulários de avaliação e competências de execução.
"""Rotas da execução (`/api/contratos/{contrato_id}/…`): checklists, formulários e competências.

Visão geral do fluxo mensal:
- **Checklists** e **formulários de avaliação** são configurados por contrato, em versões. Só uma
  versão de cada fica ativa; ela é copiada para cada competência gerada.
- **Competência** é o período de execução (mês civil ou grupo de meses, conforme a periodicidade).
  Ela passa por etapas em ordem: 1 medição → 2 avaliação → 3 nota fiscal → 4 CADIN →
  5 checklist → 6 consolidado → 7 ordem bancária (OB), que debita as Notas de Empenho.

Quase todas as rotas de escrita devolvem o detalhe completo da competência já atualizado, para
a tela se redesenhar sem precisar de uma segunda requisição.
"""

import re
import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Query, UploadFile, status
from fastapi.responses import FileResponse, Response
from pydantic import TypeAdapter, ValidationError
from sqlalchemy.orm import Session

from app.api.respostas import INVALIDO, RESPOSTAS_AUTENTICADAS, resposta_nao_encontrado
from app.api.routes.contratos.comum import ARQUIVO_RECUSADO, SEM_VINCULO, arquivo_pdf, pode_ler, pode_lancar_ob, pode_modificar, traduzir_erros
from app.core.banco import obter_sessao
from app.core.erros import ErroApi
from app.models.contratos import Competencia
from app.models.usuario import Usuario
from app.schemas.contratos.execucao import (
    AlteracaoPedirEnvio,
    DespachoCompetencia,
    ResultadoBuscaObSigeo,
    JuntarObSigeo,
    GrupoFinanceiro,
    PrepostoDoEmail,
    ItemDespesaVariavel,
    ItemNotaFiscal,
    ConclusaoMedicao,
    EnvioMedicaoAvaliacao,
    ReemissaoMedicao,
    GravacaoRecusa,
    GravacaoRetencao,
    DetalheCompetencia,
    GravacaoAvaliacaoGestor,
    GravacaoAvaliacaoInicial,
    GravacaoChecklist,
    GravacaoFormulario,
    CienciaMedicaoEntrada,
    GravacaoMedicao,
    LeituraChecklist,
    LeituraFormulario,
    PainelExecucao,
    Reabertura,
    ReaproveitamentoDocumento,
)
from app.services.contratos.servico_contratos import obter_contrato
from app.services.contratos import servico_competencias as competencias
from app.services.contratos import servico_notificacoes, servico_retencao
from app.services.contratos import servico_configuracao_execucao as configuracao

roteador = APIRouter(prefix="/contratos/{contrato_id}", tags=["Contratos: execução"], responses=RESPOSTAS_AUTENTICADAS)
# Respostas de erro documentadas em comum pelas rotas de escrita
NAO_ENCONTRADO = resposta_nao_encontrado("Contrato")
NAO_ENCONTRADA = resposta_nao_encontrado("Contrato ou competência")
ESCRITA = {**INVALIDO, **SEM_VINCULO}


# ---------------------------------------------------------------------------------------------
# Checklists
# ---------------------------------------------------------------------------------------------

@roteador.get("/checklists", response_model=list[LeituraChecklist], summary="Versões do checklist", responses=NAO_ENCONTRADO,
              description="Mais recente primeiro (sem as excluídas). Exige ACL `contratos` ≥ LEITURA.")
def listar_checklists(contrato_id: uuid.UUID, sessao: Session = Depends(obter_sessao), _: Usuario = Depends(pode_ler)):
    """Versões do checklist do contrato (a ativa e as inativas)."""
    with traduzir_erros():
        return configuracao.listar_checklists(sessao, contrato_id)


@roteador.post("/checklists", response_model=list[LeituraChecklist], status_code=status.HTTP_201_CREATED, summary="Criar checklist (versão inativa)",
               description="Cria uma versão inativa. Exige poder editar o contrato. Devolve a lista.", responses={**NAO_ENCONTRADO, **ESCRITA})
def criar_checklist(contrato_id: uuid.UUID, dados: GravacaoChecklist, sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_modificar)):
    """Cria uma versão nova, sempre inativa; é preciso ativá-la depois."""
    with traduzir_erros(sessao):
        configuracao.criar_checklist(sessao, contrato_id, dados, autor)
        return configuracao.listar_checklists(sessao, contrato_id)


@roteador.put("/checklists/{checklist_id}", response_model=list[LeituraChecklist], summary="Editar checklist inativo",
              description="Versões ativas não são editadas. Exige poder editar o contrato.", responses={**NAO_ENCONTRADO, **ESCRITA})
def alterar_checklist(contrato_id: uuid.UUID, checklist_id: uuid.UUID, dados: GravacaoChecklist, sessao: Session = Depends(obter_sessao),
                      autor: Usuario = Depends(pode_modificar)):
    """Edita uma versão inativa (ativas ficam congeladas para não mudar competências em andamento)."""
    with traduzir_erros(sessao):
        configuracao.alterar_checklist(sessao, contrato_id, checklist_id, dados, autor)
        return configuracao.listar_checklists(sessao, contrato_id)


@roteador.put("/checklists/{checklist_id}/itens/{item_id}/pedir-envio", response_model=list[LeituraChecklist], summary="Pedir para enviar um documento",
              description="Liga ou desliga \"Pedir para enviar\" de um documento do checklist, **inclusive no checklist ativo** (as demais opções ficam "
              "congeladas). Documentos marcados são pedidos à empresa, com a observação, no e-mail da medição concluída. Exige poder editar o contrato.",
              responses={**NAO_ENCONTRADO, **ESCRITA})
def definir_pedir_envio(contrato_id: uuid.UUID, checklist_id: uuid.UUID, item_id: uuid.UUID, dados: AlteracaoPedirEnvio,
                        sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_modificar)):
    """Marca ou desmarca o pedido de envio de um documento do checklist."""
    with traduzir_erros(sessao):
        configuracao.definir_pedir_envio(sessao, contrato_id, checklist_id, item_id, dados.pedir_envio, autor)
        return configuracao.listar_checklists(sessao, contrato_id)


@roteador.post("/checklists/{checklist_id}/duplicar", response_model=list[LeituraChecklist], status_code=status.HTTP_201_CREATED,
               summary="Duplicar checklist", description="Cria nova versão inativa com o mesmo conteúdo.", responses={**NAO_ENCONTRADO, **ESCRITA})
def duplicar_checklist(contrato_id: uuid.UUID, checklist_id: uuid.UUID, sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_modificar)):
    """Copia uma versão (útil para criar a próxima a partir da ativa)."""
    with traduzir_erros(sessao):
        configuracao.duplicar_checklist(sessao, contrato_id, checklist_id, autor)
        return configuracao.listar_checklists(sessao, contrato_id)


@roteador.post("/checklists/{checklist_id}/ativar", response_model=list[LeituraChecklist], summary="Ativar checklist",
               description="Desativa as demais versões. As competências já criadas não mudam: cada uma copia a versão ativa quando chega à etapa do checklist "
               "(documentos já anexados com o mesmo nome e os incluídos durante o processo são mantidos).", responses={**NAO_ENCONTRADO, **ESCRITA})
def ativar_checklist(contrato_id: uuid.UUID, checklist_id: uuid.UUID, sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_modificar)):
    """Ativa a versão e a aplica às competências que ainda não chegaram ao checklist."""
    with traduzir_erros(sessao):
        configuracao.ativar_checklist(sessao, contrato_id, checklist_id, autor)
        return configuracao.listar_checklists(sessao, contrato_id)


@roteador.delete("/checklists/{checklist_id}", response_model=list[LeituraChecklist], summary="Excluir checklist inativo",
                 description="Exclusão lógica; versões ativas não são excluídas. Devolve a lista.", responses={**NAO_ENCONTRADO, **ESCRITA})
def excluir_checklist(contrato_id: uuid.UUID, checklist_id: uuid.UUID, sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_modificar)):
    """Exclusão lógica de uma versão inativa."""
    with traduzir_erros(sessao):
        configuracao.excluir_checklist(sessao, contrato_id, checklist_id, autor)
        return configuracao.listar_checklists(sessao, contrato_id)


# ---------------------------------------------------------------------------------------------
# Formulários de avaliação
# ---------------------------------------------------------------------------------------------

@roteador.get("/formularios", response_model=list[LeituraFormulario], summary="Versões do formulário de avaliação", responses=NAO_ENCONTRADO,
              description="Mais recente primeiro. Exige ACL `contratos` ≥ LEITURA.")
def listar_formularios(contrato_id: uuid.UUID, sessao: Session = Depends(obter_sessao), _: Usuario = Depends(pode_ler)):
    """Versões do formulário de avaliação do contrato."""
    with traduzir_erros():
        return configuracao.listar_formularios(sessao, contrato_id)


@roteador.post("/formularios", response_model=list[LeituraFormulario], status_code=status.HTTP_201_CREATED,
               summary="Criar formulário (versão inativa)", description="Escala crescente, faixas de liberação e grupos com pesos somando 100%.",
               responses={**NAO_ENCONTRADO, **ESCRITA})
def criar_formulario(contrato_id: uuid.UUID, dados: GravacaoFormulario, sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_modificar)):
    """Cria um formulário (escala de notas, faixas de % liberado e grupos com pesos)."""
    with traduzir_erros(sessao):
        configuracao.criar_formulario(sessao, contrato_id, dados, autor)
        return configuracao.listar_formularios(sessao, contrato_id)


@roteador.put("/formularios/{formulario_id}", response_model=list[LeituraFormulario], summary="Editar formulário inativo",
              description="Versões ativas não são editadas.", responses={**NAO_ENCONTRADO, **ESCRITA})
def alterar_formulario(contrato_id: uuid.UUID, formulario_id: uuid.UUID, dados: GravacaoFormulario, sessao: Session = Depends(obter_sessao),
                       autor: Usuario = Depends(pode_modificar)):
    """Edita uma versão inativa do formulário."""
    with traduzir_erros(sessao):
        configuracao.alterar_formulario(sessao, contrato_id, formulario_id, dados, autor)
        return configuracao.listar_formularios(sessao, contrato_id)


@roteador.post("/formularios/{formulario_id}/duplicar", response_model=list[LeituraFormulario], status_code=status.HTTP_201_CREATED,
               summary="Duplicar formulário", description="Cria nova versão inativa.", responses={**NAO_ENCONTRADO, **ESCRITA})
def duplicar_formulario(contrato_id: uuid.UUID, formulario_id: uuid.UUID, sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_modificar)):
    """Copia uma versão do formulário."""
    with traduzir_erros(sessao):
        configuracao.duplicar_formulario(sessao, contrato_id, formulario_id, autor)
        return configuracao.listar_formularios(sessao, contrato_id)


@roteador.delete("/formularios/{formulario_id}", response_model=list[LeituraFormulario], summary="Excluir formulário inativo",
                 description="Exclusão lógica; versões ativas não são excluídas (`400`). As avaliações que já usaram a versão guardam a própria cópia. Devolve a lista.",
                 responses={**NAO_ENCONTRADO, **ESCRITA})
def excluir_formulario(contrato_id: uuid.UUID, formulario_id: uuid.UUID, sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_modificar)):
    """Exclusão lógica de uma versão inativa do formulário."""
    with traduzir_erros(sessao):
        configuracao.excluir_formulario(sessao, contrato_id, formulario_id, autor)
        return configuracao.listar_formularios(sessao, contrato_id)


@roteador.post("/formularios/{formulario_id}/ativar", response_model=list[LeituraFormulario], summary="Ativar formulário",
               description="Desativa as demais versões e aplica esta às competências na medição ou na avaliação, desde que a avaliação não esteja concluída nem tenha PDF gerado. Notas já lançadas nessas avaliações são descartadas (pertencem à versão antiga).",
               responses={**NAO_ENCONTRADO, **ESCRITA})
def ativar_formulario(contrato_id: uuid.UUID, formulario_id: uuid.UUID, sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_modificar)):
    """Ativa o formulário e o aplica às competências que ainda não concluíram a avaliação."""
    with traduzir_erros(sessao):
        configuracao.ativar_formulario(sessao, contrato_id, formulario_id, autor)
        return configuracao.listar_formularios(sessao, contrato_id)


# ---------------------------------------------------------------------------------------------
# Competências
# ---------------------------------------------------------------------------------------------

@roteador.get("/execucao", response_model=PainelExecucao, summary="Aba Execução", responses=NAO_ENCONTRADO,
              description="Pré-requisitos e competências agrupadas por vigência. Exige ACL `contratos` ≥ LEITURA.")
def painel_execucao(contrato_id: uuid.UUID, sessao: Session = Depends(obter_sessao), _: Usuario = Depends(pode_ler)):
    """Aba Execução do contrato: pré-requisitos para gerar competências e a lista delas por vigência."""
    with traduzir_erros():
        return competencias.painel(sessao, contrato_id)


@roteador.post("/execucao/gerar", response_model=PainelExecucao, summary="Gerar ou atualizar competências",
               description="Cria as competências que faltam (mês civil × periodicidade), ainda vazias: itens, formulário de avaliação e checklist são copiados "
               "quando a etapa correspondente começa. Depois disso, itens e ordem só mudam pelo SuperRoot. Pré-requisitos não atendidos → 400 com os motivos.",
               responses={**NAO_ENCONTRADO, **ESCRITA})
def gerar_competencias(contrato_id: uuid.UUID, sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_modificar)):
    """Gera as competências que faltam (operação idempotente: rodar duas vezes não duplica nada)."""
    with traduzir_erros(sessao):
        competencias.gerar_competencias(sessao, contrato_id, autor)
        return competencias.painel(sessao, contrato_id)


@roteador.get("/competencias/identificador/{identificador}", response_model=DetalheCompetencia, summary="Competência pelo identificador",
              description="`identificador` = `AAAA-MM`, `AAAA-MM-1`/`AAAA-MM-2` (mês dividido entre vigências), `AAAA-MM-dif` "
              "(diferença de reajuste), `AAAA-MM-dif-repactuacao` (diferença de repactuação), `AAAA-MM-dif-manual` / `AAAA-MM-dif-repactuacao-manual` "
              "(diferença retroativa informada manualmente) ou `AAAA-MM-adicional-N` (medição adicional). É a chave da tela `/contratos/:id/execucao/:identificador`.", responses=NAO_ENCONTRADA)
def competencia_por_identificador(
    contrato_id: uuid.UUID, identificador: str, sessao: Session = Depends(obter_sessao), usuario: Usuario = Depends(pode_ler)
):
    """Busca a competência pelo identificador legível usado na URL da tela (ex.: `2026-03`)."""
    # Recusa formatos inválidos logo aqui, como 404, sem consultar o banco
    if not re.fullmatch(r"\d{4}-\d{2}(-(\d|dif|dif-repactuacao(-\d{1,3})?|dif-manual(-\d{1,3})?|dif-repactuacao-manual(-\d{1,3})?|adicional-\d{1,3}))?", identificador):
        raise ErroApi(status.HTTP_404_NOT_FOUND, "Competência não encontrada.", "nao_encontrado")
    with traduzir_erros():
        competencia_id = competencias.localizar_competencia(sessao, contrato_id, identificador)
        return competencias.detalhar(sessao, contrato_id, competencia_id, usuario)


@roteador.get("/competencias/{competencia_id}", response_model=DetalheCompetencia, summary="Detalhe da competência",
              description="Todas as etapas, com o que já foi registrado. Exige ACL `contratos` ≥ LEITURA.", responses=NAO_ENCONTRADA)
def detalhar_competencia(contrato_id: uuid.UUID, competencia_id: uuid.UUID, sessao: Session = Depends(obter_sessao), usuario: Usuario = Depends(pode_ler)):
    """Detalhe completo da competência pelo id."""
    with traduzir_erros():
        return competencias.detalhar(sessao, contrato_id, competencia_id, usuario)


@roteador.get("/competencias/{competencia_id}/despacho", response_model=DespachoCompetencia, summary="Despacho de pagamento da competência",
              description="Texto do despacho (máscara ativa em Contratos → Modelos, preenchida com os dados do contrato e da competência) para mostrar formatado e copiar; "
              "não faz parte do consolidado. `html` nulo se não há máscara ativa. Exige ACL `contratos` ≥ LEITURA.", responses=NAO_ENCONTRADA)
def despacho_competencia(contrato_id: uuid.UUID, competencia_id: uuid.UUID, sessao: Session = Depends(obter_sessao), _: Usuario = Depends(pode_ler)):
    """Despacho de pagamento pronto para copiar."""
    with traduzir_erros():
        return competencias.montar_despacho(sessao, contrato_id, competencia_id)


@roteador.get("/competencias/{competencia_id}/arquivos/{anexo_id}", response_class=FileResponse, summary="Baixar arquivo da competência",
              description="Qualquer PDF da competência (memórias, NF, CADIN, checklist, avaliação, consolidado, OB).",
              responses={status.HTTP_200_OK: {"content": {"application/pdf": {}}}, **resposta_nao_encontrado("Arquivo")})
def baixar_arquivo(contrato_id: uuid.UUID, competencia_id: uuid.UUID, anexo_id: uuid.UUID, sessao: Session = Depends(obter_sessao),
                   _: Usuario = Depends(pode_ler)):
    """Baixa qualquer PDF ligado à competência; o serviço confere se o anexo pertence a ela."""
    with traduzir_erros():
        return competencias.arquivo_da_competencia(sessao, contrato_id, competencia_id, anexo_id)


def _depois(sessao: Session, contrato_id: uuid.UUID, competencia_id: uuid.UUID, usuario: Usuario) -> DetalheCompetencia:
    """Atalho usado pelas rotas de escrita para devolver o detalhe atualizado da competência."""
    return competencias.detalhar(sessao, contrato_id, competencia_id, usuario)


@roteador.post("/competencias/{competencia_id}/adicional", response_model=DetalheCompetencia, status_code=status.HTTP_201_CREATED,
               summary="Incluir nova medição (medição adicional)",
               description="`multipart/form-data`: `justificativa` (obrigatória) e `arquivo` (PDF opcional). Cria, no período da competência indicada, outra medição "
               "com os itens zerados, que segue todo o rito (ciências, avaliação, nota fiscal, retenção, CADIN, checklist, consolidado e OB) de forma independente. "
               "Exige o contrato com \"medição adicional\" permitida (`409` se não) e a justificativa (`400`). Devolve o detalhe da nova medição.",
               responses={**NAO_ENCONTRADA, **ESCRITA, **ARQUIVO_RECUSADO})
def incluir_adicional(contrato_id: uuid.UUID, competencia_id: uuid.UUID, justificativa: str = Form(...), arquivo: UploadFile | None = File(None),
                      sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_modificar)):
    """Cria a medição adicional e abre o detalhe dela."""
    with traduzir_erros(sessao):
        conteudo, nome = arquivo_pdf(arquivo) if arquivo is not None and arquivo.filename else (None, "")
        nova = competencias.incluir_medicao_adicional(sessao, contrato_id, competencia_id, justificativa, conteudo, nome, autor)
        return _depois(sessao, contrato_id, nova.id, autor)


@roteador.delete("/competencias/{competencia_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Excluir medição adicional",
                 description="Apaga a medição adicional com todo o seu conteúdo (itens, ciências, avaliação, nota fiscal, retenção, CADIN, checklist), para a equipe "
                 "refazê-la do zero. Permitido a quem edita a execução do contrato (`403` se não). Só vale para medição adicional (`409` nas demais) e não paga "
                 "(`409`: zere a competência antes, o que estorna a OB). Os arquivos ficam guardados no histórico de anexos. Auditoria: `contrato.execucao.adicional.excluir`.",
                 responses={**NAO_ENCONTRADA, **ESCRITA})
def excluir_adicional(contrato_id: uuid.UUID, competencia_id: uuid.UUID, sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_modificar)):
    """Exclui a medição adicional."""
    with traduzir_erros(sessao):
        competencias.excluir_medicao_adicional(sessao, contrato_id, competencia_id, autor)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@roteador.put("/competencias/{competencia_id}/medicao", response_model=DetalheCompetencia, summary="Salvar medição",
              description="Quantidades medidas de todos os itens e NEs em ordem de consumo (saldo somado ≥ total medido). "
              "Liberada após o fim do período. Qualquer alteração apaga as ciências já registradas.", responses={**NAO_ENCONTRADA, **ESCRITA})
def salvar_medicao(contrato_id: uuid.UUID, competencia_id: uuid.UUID, dados: GravacaoMedicao, sessao: Session = Depends(obter_sessao),
                   autor: Usuario = Depends(pode_modificar)):
    """Etapa 1: grava as quantidades medidas e as NEs escolhidas; alterar invalida as ciências."""
    with traduzir_erros(sessao):
        competencias.salvar_medicao(sessao, contrato_id, competencia_id, dados, autor)
        return _depois(sessao, contrato_id, competencia_id, autor)


@roteador.post("/competencias/{competencia_id}/medicao/ciencia", response_model=DetalheCompetencia, summary="Registrar minha ciência na medição",
               description="Somente integrantes vigentes da equipe (ou controle total, como `administrador`), uma vez por pessoa. Exige a medição salva. "
               "Se o saldo livre das NEs não cobre o valor a pagar, cada pessoa precisa assumir a falta: sem `ciente_falta_saldo`, `409 saldo_ne_insuficiente` "
               "(com `contrato`, `notas`, `necessario`, `disponivel`, `falta`, `etapa`); com ele, a ciência é registrada e a falta vai para a auditoria. "
               "Depois, se a medição passa do total do objeto na vigência: sem `ciente_acima_do_objeto`, `409 medicao_acima_do_objeto` (com `contrato` e `itens`).",
               responses={**NAO_ENCONTRADA, **ESCRITA})
def ciencia_medicao(contrato_id: uuid.UUID, competencia_id: uuid.UUID, dados: CienciaMedicaoEntrada | None = None, sessao: Session = Depends(obter_sessao),
                    autor: Usuario = Depends(pode_modificar)):
    """Etapa 1: registra a ciência do usuário logado (uma ciência já basta para concluir)."""
    with traduzir_erros(sessao):
        competencias.registrar_ciencia(sessao, contrato_id, competencia_id, autor, ciente_falta_saldo=bool(dados and dados.ciente_falta_saldo),
                                       ciente_acima_do_objeto=bool(dados and dados.ciente_acima_do_objeto))
        return _depois(sessao, contrato_id, competencia_id, autor)


@roteador.post("/competencias/{competencia_id}/medicao/ciencias/cancelar", response_model=DetalheCompetencia,
               summary="Corrigir antes: cancelar as ciências da medição",
               description="Alguém da equipe vigente ou com controle total prefere corrigir a falta de saldo nas NEs antes de seguir: todas as ciências "
               "da medição são canceladas (auditoria `contrato.execucao.medicao.ciencias_canceladas`) e precisam ser registradas de novo depois da correção. "
               "Só na etapa da medição (`400`); sem papel na equipe nem controle total, `403`.",
               responses={**NAO_ENCONTRADA, **ESCRITA})
def cancelar_ciencias_medicao(contrato_id: uuid.UUID, competencia_id: uuid.UUID, sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_modificar)):
    """Etapa 1: cancela todas as ciências para a equipe corrigir a falta de saldo antes."""
    with traduzir_erros(sessao):
        competencias.cancelar_ciencias_para_corrigir(sessao, contrato_id, competencia_id, autor)
        return _depois(sessao, contrato_id, competencia_id, autor)


@roteador.get("/prepostos", response_model=list[PrepostoDoEmail], summary="Prepostos que podem receber os e-mails da execução",
              description="Prepostos **ativos com e-mail** da empresa contratada, para a escolha de quem recebe o comunicado quando a caixa \"Enviar por e-mail\" é marcada. Exige ACL `contratos` ≥ LEITURA.",
              responses=NAO_ENCONTRADA)
def prepostos_do_email(contrato_id: uuid.UUID, sessao: Session = Depends(obter_sessao), _: Usuario = Depends(pode_ler)):
    with traduzir_erros():
        contrato = obter_contrato(sessao, contrato_id)
        return [PrepostoDoEmail(id=p.id, nome=p.nome, email=p.email, cargo=p.cargo) for p in contrato.empresa.prepostos if p.ativo and p.email]


@roteador.get("/financeiro", response_model=list[GrupoFinanceiro], summary="Usuários do Financeiro por subsetor",
              description="Usuários ativos **com e-mail** do Financeiro (recurso ACL `financeiro`, Modificação ou mais), agrupados pelo setor de cada um (`setor_id` nulo = sem setor), para escolher quem recebe o aviso da nota fiscal. "
              "Exige ACL `contratos` ≥ LEITURA.", responses=NAO_ENCONTRADA)
def financeiro_do_email(contrato_id: uuid.UUID, sessao: Session = Depends(obter_sessao), _: Usuario = Depends(pode_ler)):
    with traduzir_erros():
        obter_contrato(sessao, contrato_id)
        return servico_retencao.grupos_financeiro(sessao)


@roteador.post("/competencias/{competencia_id}/medicao/concluir", response_model=DetalheCompetencia, summary="Concluir medição e gerar memória",
               description="Exige ao menos uma ciência de integrante da equipe, a mesma seleção de NEs salva e nenhum item acima do saldo "
               "líquido. Gera a memória de cálculo (nova versão só se os dados mudaram), soma o executado nos itens e avança a etapa. "
               "O e-mail à contratada é **obrigatório**: com ou sem avaliação, o contrato precisa de `prepostos_ids` (um ou mais prepostos ativos com e-mail da empresa; `422` se vazio, `400` se algum "
               "não for apto) e `prazo_contestacao_dias` (dias úteis, 1 a 60). **Sem avaliação de qualidade** eles vêm neste corpo; **com avaliação** podem ser omitidos aqui e informados ao finalizar a avaliação (`POST /avaliacao/enviar`). O sistema envia **um único e-mail** à equipe e aos prepostos escolhidos, só depois de concluídas a medição e a avaliação de qualidade (quando houver): "
               "sem avaliação, logo em seguida (segundo plano); com avaliação, ao concluí-la. O e-mail leva a memória de cálculo, o documento executivo "
               "com o valor líquido a faturar, o relatório de avaliação (quando houver) e o diário de bordo do período, e abre o prazo de contestação da "
               "contratada (`contestacao` no detalhe). Juntar a nota fiscal encerra o prazo.", responses={**NAO_ENCONTRADA, **ESCRITA})
def concluir_medicao(contrato_id: uuid.UUID, competencia_id: uuid.UUID, dados: ConclusaoMedicao, tarefas: BackgroundTasks,
                     sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_modificar)):
    """Etapa 1: conclui a medição, gera a memória de cálculo em PDF, libera a etapa seguinte e, com o pacote pronto, envia o e-mail único."""
    with traduzir_erros(sessao):
        competencias.concluir_medicao(
            sessao, contrato_id, competencia_id, dados.notas_empenho_ids, autor, dados.prepostos_ids, dados.prazo_contestacao_dias,
        )
        _enviar_pacote_se_pronto(sessao, tarefas, competencia_id)
        return _depois(sessao, contrato_id, competencia_id, autor)


def _enviar_pacote_se_pronto(sessao: Session, tarefas: BackgroundTasks, competencia_id: uuid.UUID) -> None:
    """Agenda o e-mail único quando o envio foi solicitado e medição e avaliação já estão concluídas (rodada nova após reabertura = reemissão)."""
    competencia = sessao.get(Competencia, competencia_id)
    if competencia is None or not competencia.medicao_envio_solicitado or not competencias.pacote_da_medicao_pronto(competencia):
        return
    # Já enviado com sucesso na rodada anterior (medição reaberta): é uma nova comunicação, com nova versão do documento executivo
    reemissao = competencia.email_medicao_enviado_em is not None
    if reemissao and competencia.email_medicao_ok is None:
        reemissao = False
    tarefas.add_task(servico_notificacoes.notificar_medicao, competencia_id, None, reemissao)


@roteador.post("/competencias/{competencia_id}/medicao/reemitir", response_model=DetalheCompetencia, summary="Reemitir a comunicação da medição",
               description="Depois de uma contestação aceita (ou para repetir um envio que falhou): regenera o documento executivo (nova versão), reenvia o e-mail "
               "único à equipe e aos prepostos e reinicia o prazo de contestação, com `prazo_contestacao_dias` e `prepostos_ids` novos (opcionais; sem eles valem os anteriores). "
               "Só com a medição e a avaliação concluídas, o e-mail já enviado e a nota fiscal ainda não juntada (`400`). Mesma permissão de edição do contrato. "
               "Substitui o antigo reenvio livre do e-mail da medição.", responses={**NAO_ENCONTRADA, **ESCRITA})
def reemitir_medicao(contrato_id: uuid.UUID, competencia_id: uuid.UUID, dados: ReemissaoMedicao, sessao: Session = Depends(obter_sessao),
                     autor: Usuario = Depends(pode_modificar)):
    """Reemissão síncrona (a tela mostra o resultado na hora)."""
    with traduzir_erros(sessao):
        servico_notificacoes.exigir_reemissao_medicao(sessao, contrato_id, competencia_id, autor, dados.prepostos_ids)
        servico_notificacoes.notificar_medicao(competencia_id, dados.prepostos_ids, True, dados.prazo_contestacao_dias)
        sessao.expire_all()
        return _depois(sessao, contrato_id, competencia_id, autor)


# --- Etapa 2: avaliação ----------------------------------------------------------------------

@roteador.put("/competencias/{competencia_id}/avaliacao/inicial", response_model=DetalheCompetencia, summary="Salvar avaliação inicial",
              description="Nota de cada item (da escala); abaixo da máxima exige justificativa. Qualquer integrante da equipe.",
              responses={**NAO_ENCONTRADA, **ESCRITA})
def avaliacao_inicial(contrato_id: uuid.UUID, competencia_id: uuid.UUID, dados: GravacaoAvaliacaoInicial, sessao: Session = Depends(obter_sessao),
                      autor: Usuario = Depends(pode_modificar)):
    """Etapa 2: notas da avaliação inicial feita pela equipe."""
    with traduzir_erros(sessao):
        competencias.salvar_avaliacao_inicial(sessao, contrato_id, competencia_id, dados, autor)
        return _depois(sessao, contrato_id, competencia_id, autor)


@roteador.put("/competencias/{competencia_id}/avaliacao/gestor", response_model=DetalheCompetencia, summary="Salvar avaliação do gestor",
              description="Só quando alguma nota inicial ficou abaixo da máxima (senão, 400 e vale a nota inicial). Nota do gestor por item "
              "(complemento obrigatório abaixo da máxima) e complemento geral. Define a nota final e o % liberado.",
              responses={**NAO_ENCONTRADA, **ESCRITA})
def avaliacao_gestor(contrato_id: uuid.UUID, competencia_id: uuid.UUID, dados: GravacaoAvaliacaoGestor, sessao: Session = Depends(obter_sessao),
                     autor: Usuario = Depends(pode_modificar)):
    """Etapa 2: notas do gestor, que definem a nota final e o percentual do pagamento liberado."""
    with traduzir_erros(sessao):
        competencias.salvar_avaliacao_gestor(sessao, contrato_id, competencia_id, dados, autor)
        return _depois(sessao, contrato_id, competencia_id, autor)


@roteador.post("/competencias/{competencia_id}/avaliacao/ciencia", response_model=DetalheCompetencia, summary="Registrar minha ciência no ateste",
               description="Qualquer integrante vigente da equipe, uma vez por pessoa, depois das notas fechadas "
               "(avaliação inicial e, se alguma nota ficou abaixo da máxima, a do gestor). Uma ciência já libera o PDF.", responses={**NAO_ENCONTRADA, **ESCRITA})
def ciencia_ateste(contrato_id: uuid.UUID, competencia_id: uuid.UUID, sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_ler)):
    """Etapa 2: ciência de um integrante da equipe no ateste."""
    # Aqui basta ACL de leitura: a permissão real é integrar a equipe vigente do contrato
    with traduzir_erros(sessao):
        competencias.registrar_ciencia_ateste(sessao, contrato_id, competencia_id, autor)
        return _depois(sessao, contrato_id, competencia_id, autor)


@roteador.post("/competencias/{competencia_id}/avaliacao/pdf", response_model=DetalheCompetencia, summary="Exportar PDF da avaliação",
               description="Exige ao menos uma ciência da equipe no ateste (as demais podem ser registradas depois). Em segundo plano, envia o "
               "PDF aos prepostos ativos (cópia para a equipe) pedindo a devolução assinada, **só com `enviar_email=true`** (query, padrão `false`); o resultado fica em `avaliacao.email`.", responses={**NAO_ENCONTRADA, **ESCRITA})
def pdf_avaliacao(contrato_id: uuid.UUID, competencia_id: uuid.UUID, tarefas: BackgroundTasks, enviar_email: bool = False,
                  prepostos_ids: Annotated[list[uuid.UUID] | None, Query(description="Prepostos que recebem (`null` = todos os ativos).")] = None, sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_modificar)):
    """Etapa 2: gera o PDF do relatório de avaliação e, em segundo plano, o envia aos prepostos para assinatura."""
    with traduzir_erros(sessao):
        competencias.gerar_pdf_avaliacao(sessao, contrato_id, competencia_id, autor)
        if enviar_email:
            tarefas.add_task(servico_notificacoes.notificar_avaliacao, competencia_id, prepostos_ids)
        return _depois(sessao, contrato_id, competencia_id, autor)


@roteador.post("/competencias/{competencia_id}/reenviar-email-avaliacao", response_model=DetalheCompetencia,
               summary="Reenviar o relatório de avaliação à contratada",
               description="Envia de novo aos prepostos (cópia para a equipe) o PDF da avaliação para assinatura. Exige o PDF gerado. "
               "Mesma permissão de edição do contrato.", responses={**NAO_ENCONTRADA, **ESCRITA})
def reenviar_email_avaliacao(contrato_id: uuid.UUID, competencia_id: uuid.UUID, sessao: Session = Depends(obter_sessao),
                             autor: Usuario = Depends(pode_modificar)):
    """Reenvio síncrono (a tela mostra o resultado na hora)."""
    with traduzir_erros(sessao):
        servico_notificacoes.exigir_reenvio_avaliacao(sessao, contrato_id, competencia_id, autor)
        servico_notificacoes.notificar_avaliacao(competencia_id)
        sessao.expire_all()
        return _depois(sessao, contrato_id, competencia_id, autor)


@roteador.post("/competencias/{competencia_id}/avaliacao/enviar", response_model=DetalheCompetencia, summary="Enviar a Medição e a Avaliação à contratada",
               description="Finaliza a avaliação da equipe: exige ao menos uma ciência no ateste, gera o PDF do relatório (nova versão) e, em segundo plano, envia **um único e-mail** "
               "à equipe e aos prepostos escolhidos com a memória de cálculo, o relatório de avaliação (para assinatura e devolução), o documento executivo com o valor a faturar e o diário "
               "de bordo. O corpo traz `prepostos_ids` (ao menos um preposto ativo com e-mail) e `prazo_contestacao_dias` (dias úteis, 1 a 60); sem eles valem os já guardados (`400` se não houver). "
               "O prazo de contestação começa a contar a partir do e-mail. Se o e-mail já saiu, é uma reemissão (nova versão do documento executivo e novo prazo). Mesma permissão de edição do contrato.",
               responses={**NAO_ENCONTRADA, **ESCRITA})
def enviar_medicao_e_avaliacao(contrato_id: uuid.UUID, competencia_id: uuid.UUID, dados: EnvioMedicaoAvaliacao, tarefas: BackgroundTasks,
                               sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_modificar)):
    """Etapa 2: gera o relatório de avaliação e envia o e-mail único da medição."""
    with traduzir_erros(sessao):
        reemissao = competencias.enviar_medicao_e_avaliacao(sessao, contrato_id, competencia_id, dados.prepostos_ids, dados.prazo_contestacao_dias, autor)
        tarefas.add_task(servico_notificacoes.notificar_medicao, competencia_id, None, reemissao)
        return _depois(sessao, contrato_id, competencia_id, autor)


@roteador.post("/competencias/{competencia_id}/avaliacao/assinada", response_model=DetalheCompetencia,
               summary="Enviar relatório assinado pela contratada",
               description="`multipart/form-data` (`arquivo`, PDF). Conclui a etapa. Só depois do envio da Medição e da Avaliação (`POST /avaliacao/enviar`): sem o e-mail enviado, `400`.",
               responses={**NAO_ENCONTRADA, **ARQUIVO_RECUSADO, **SEM_VINCULO})
def avaliacao_assinada(contrato_id: uuid.UUID, competencia_id: uuid.UUID, arquivo: UploadFile = File(...),
                       sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_modificar)):
    """Etapa 2: recebe o relatório assinado pela contratada e conclui a etapa."""
    with traduzir_erros(sessao):
        competencias.enviar_avaliacao_assinada(sessao, contrato_id, competencia_id, *arquivo_pdf(arquivo), autor)
        return _depois(sessao, contrato_id, competencia_id, autor)


@roteador.post("/competencias/{competencia_id}/avaliacao/reconsideracao", response_model=DetalheCompetencia,
               summary="Reconsideração da avaliação (uma vez)", description="Justificativa da contratada em PDF (`arquivo`). Reabre a avaliação; "
               "só antes da nota fiscal.", responses={**NAO_ENCONTRADA, **ARQUIVO_RECUSADO, **SEM_VINCULO})
def reconsideracao(contrato_id: uuid.UUID, competencia_id: uuid.UUID, arquivo: UploadFile = File(...), sessao: Session = Depends(obter_sessao),
                   autor: Usuario = Depends(pode_modificar)):
    """Etapa 2: recebe o pedido de reconsideração da contratada (uma única vez) e reabre a avaliação."""
    with traduzir_erros(sessao):
        competencias.reconsiderar_avaliacao(sessao, contrato_id, competencia_id, *arquivo_pdf(arquivo), autor)
        return _depois(sessao, contrato_id, competencia_id, autor)


# --- Etapa 3: nota fiscal --------------------------------------------------------------------

@roteador.post("/competencias/{competencia_id}/nota-fiscal", response_model=DetalheCompetencia, summary="Juntar nota fiscal (PDF + XML)",
               description="`multipart/form-data`: uma ou mais notas (até 20). `notas` é um JSON com a lista final, na ordem desejada: "
               "cada item traz `id` (nota já registrada, que mantém os arquivos não trocados), `arquivo` e `xml` (posições nas listas de "
               "arquivos `arquivos` e `xmls`). O PDF é obrigatório em cada nota; o XML (NF-e ou NFS-e) é opcional: sem ele, informe `valor_bruto` (e, se quiser, `numero`) no item da nota; notas fora da lista são removidas. "
               "Data de recebimento e prazo de pagamento (1 a 3650 dias). Número, chave, valor e as retenções sugeridas vêm dos XMLs; "
               "o saldo livre das NEs precisa cobrir a soma. Conclui a etapa (próxima: retenção de tributos) e **sempre** envia em segundo plano "
               "o e-mail a todo o Financeiro (DOF) com cópia à equipe. **Com item marcado como despesa variável na medição**, é obrigatório juntar ao menos uma nota fiscal e ao menos um documento de despesa em `despesas` (JSON com `tipo` = `nota_debito`, `recibo` ou `outros`, `valor`, `numero` opcional e `arquivo` = posição na lista `arquivos_despesas`), e a soma deles precisa ser igual ao Subtotal - Despesas Variáveis. Só a nota fiscal vai para a validação do Financeiro (retenção); os documentos de despesa ficam juntados e entram no consolidado.", responses={**NAO_ENCONTRADA, **ARQUIVO_RECUSADO, **SEM_VINCULO})
def nota_fiscal(
    contrato_id: uuid.UUID,
    competencia_id: uuid.UUID,
    tarefas: BackgroundTasks,
    recebida_em: Annotated[date, Form(description="Data em que a Administração recebeu a NF.")],
    prazo_pagamento_dias: Annotated[int, Form(ge=1, le=3650)],
    notas: Annotated[str, Form(description='JSON: lista de {"id": uuid|null, "arquivo": posição|null, "xml": posição|null, "valor_bruto": decimal|null, "numero": texto|null}.')],
    arquivos: Annotated[list[UploadFile], File(description="PDFs das notas (referenciados por posição em `notas`).")] = [],
    xmls: Annotated[list[UploadFile], File(description="XMLs das notas (referenciados por posição em `notas`).")] = [],
    despesas: Annotated[str | None, Form(description='JSON: lista final de documentos de despesas variáveis, {"id": uuid|null, "tipo": "nota_debito"|"recibo"|"outros", "numero": texto|null, "valor": decimal, "arquivo": posição|null}. Obrigatória (ao menos um) com item de despesa variável na medição; vazia nas demais.')] = None,
    arquivos_despesas: Annotated[list[UploadFile], File(description="PDFs dos documentos de despesas variáveis (referenciados por posição em `despesas`).")] = [],
    sessao: Session = Depends(obter_sessao),
    autor: Usuario = Depends(pode_modificar),
):
    """Etapa 3: junta uma ou mais notas fiscais; os valores vêm dos XMLs ou, sem XML, do valor informado."""
    dados = {"recebida_em": recebida_em, "prazo_pagamento_dias": prazo_pagamento_dias}
    try:
        itens = [i.model_dump() for i in TypeAdapter(list[ItemNotaFiscal]).validate_json(notas)]
    except ValidationError as erro:
        raise ErroApi(422, "O campo `notas` precisa ser uma lista JSON de {id, arquivo, xml, valor_bruto, numero}.", "validacao") from erro
    try:
        itens_despesas = [i.model_dump() for i in TypeAdapter(list[ItemDespesaVariavel]).validate_json(despesas or "[]")]
    except ValidationError as erro:
        raise ErroApi(422, "O campo `despesas` precisa ser uma lista JSON de {id, tipo, numero, valor, arquivo}.", "validacao") from erro

    with traduzir_erros(sessao):
        # Os arquivos são opcionais por nota: ao corrigir depois de reabrir, os anteriores podem ser mantidos
        competencias.registrar_nota_fiscal(
            sessao, contrato_id, competencia_id, dados, itens, [arquivo_pdf(a) for a in arquivos],
            [(x.file, x.filename or "nota_fiscal.xml") for x in xmls], autor,
            despesas=itens_despesas, arquivos_despesas=[arquivo_pdf(a) for a in arquivos_despesas],
        )
        tarefas.add_task(servico_notificacoes.notificar_nf, competencia_id)
        return _depois(sessao, contrato_id, competencia_id, autor)


@roteador.post("/competencias/{competencia_id}/reenviar-email-nf", response_model=DetalheCompetencia, summary="Reenviar o e-mail da NF",
               description="Envia de novo ao Financeiro (cópia à equipe) o aviso da nota fiscal juntada.", responses={**NAO_ENCONTRADA, **ESCRITA})
def reenviar_email_nf(contrato_id: uuid.UUID, competencia_id: uuid.UUID, sessao: Session = Depends(obter_sessao),
                      autor: Usuario = Depends(pode_modificar)):
    """Reenvio síncrono (a tela mostra o resultado na hora)."""
    with traduzir_erros(sessao):
        servico_notificacoes.exigir_reenvio(sessao, contrato_id, competencia_id, autor, "nf")
        servico_notificacoes.notificar_nf(competencia_id)
        sessao.expire_all()
        return _depois(sessao, contrato_id, competencia_id, autor)


# --- Etapa 4: retenção de tributos -----------------------------------------------------------

@roteador.put("/competencias/{competencia_id}/retencao", response_model=DetalheCompetencia, summary="Salvar retenção de tributos",
              description="Retenções conferidas (IR, INSS, ISS, PIS, COFINS e CSLL; ≥ 0 e soma ≤ bruto) de cada nota fiscal, "
              "e a confirmação de que a discriminação é compatível com o objeto. Permitido ao Financeiro (Modificação ou mais no recurso ACL "
              "`financeiro`), à equipe do contrato e ao SuperRoot. Gera o PDF da conferência, avança para o CADIN e "
              "envia, em segundo plano e **só com `enviar_email = true`** (padrão `false`), o e-mail à equipe.", responses={**NAO_ENCONTRADA, **ESCRITA})
def salvar_retencao(contrato_id: uuid.UUID, competencia_id: uuid.UUID, dados: GravacaoRetencao, tarefas: BackgroundTasks,
                    sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_ler)):
    """Etapa 4: conferência do Financeiro."""
    with traduzir_erros(sessao):
        servico_retencao.salvar_retencao(
            sessao, contrato_id, competencia_id,
            {n.nota_id: n.model_dump(exclude={"nota_id"}) for n in dados.notas}, dados.discriminacao_conferida, autor,
        )
        if dados.enviar_email:
            tarefas.add_task(servico_notificacoes.notificar_retencao, competencia_id)
        return _depois(sessao, contrato_id, competencia_id, autor)


@roteador.post("/competencias/{competencia_id}/retencao/recusar", response_model=DetalheCompetencia, summary="Recusar a nota fiscal",
               description="O Financeiro (ou a equipe e o SuperRoot, com a mesma permissão da retenção) recusa a(s) nota(s) com **justificativa obrigatória** "
               "(mínimo de 10 caracteres). Gera o PDF da recusa (para juntar a um processo), guarda a trilha, **envia obrigatoriamente o e-mail à equipe do "
               "contrato e a todos os prepostos da empresa** (com o PDF anexado e a justificativa) e **reabre a etapa da nota fiscal**, onde se junta outra nota "
               "(XML opcional). O ciclo pode se repetir sem limite até o Financeiro conferir a retenção. CADIN e checklist já feitos são mantidos. "
               "`400` fora da etapa de retenção ou sem justificativa; `403` sem permissão.", responses={**NAO_ENCONTRADA, **ESCRITA})
def recusar_nota(contrato_id: uuid.UUID, competencia_id: uuid.UUID, dados: GravacaoRecusa, tarefas: BackgroundTasks,
                 sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_ler)):
    """Etapa 4: recusa da nota fiscal pelo Financeiro."""
    with traduzir_erros(sessao):
        recusa = servico_retencao.recusar_nota(sessao, contrato_id, competencia_id, dados.justificativa, autor)
        tarefas.add_task(servico_notificacoes.notificar_recusa, recusa.id)
        return _depois(sessao, contrato_id, competencia_id, autor)


@roteador.post("/competencias/{competencia_id}/recusas/{recusa_id}/reenviar-email", response_model=DetalheCompetencia,
               summary="Reenviar o e-mail de uma recusa", description="Envia de novo à equipe e a todos os prepostos o e-mail da recusa, com o PDF anexado.",
               responses={**resposta_nao_encontrado("Competência ou recusa"), **ESCRITA})
def reenviar_email_recusa(contrato_id: uuid.UUID, competencia_id: uuid.UUID, recusa_id: uuid.UUID, sessao: Session = Depends(obter_sessao),
                          autor: Usuario = Depends(pode_ler)):
    """Reenvio síncrono (a tela mostra o resultado na hora)."""
    with traduzir_erros(sessao):
        servico_notificacoes.exigir_reenvio_recusa(sessao, contrato_id, competencia_id, recusa_id, autor)
        servico_notificacoes.notificar_recusa(recusa_id)
        sessao.expire_all()
        return _depois(sessao, contrato_id, competencia_id, autor)


@roteador.post("/competencias/{competencia_id}/reenviar-email-retencao", response_model=DetalheCompetencia,
               summary="Reenviar o e-mail da retenção", description="Envia de novo à equipe o aviso das retenções conferidas.",
               responses={**NAO_ENCONTRADA, **ESCRITA})
def reenviar_email_retencao(contrato_id: uuid.UUID, competencia_id: uuid.UUID, sessao: Session = Depends(obter_sessao),
                            autor: Usuario = Depends(pode_ler)):
    """Reenvio síncrono (quem pode conferir a retenção)."""
    with traduzir_erros(sessao):
        servico_notificacoes.exigir_reenvio(sessao, contrato_id, competencia_id, autor, "retencao")
        servico_notificacoes.notificar_retencao(competencia_id)
        sessao.expire_all()
        return _depois(sessao, contrato_id, competencia_id, autor)


# --- Etapa 5: CADIN --------------------------------------------------------------------------

@roteador.post("/competencias/{competencia_id}/cadin", response_model=DetalheCompetencia, summary="Registrar consulta ao CADIN",
               description="`multipart/form-data`: `possui_pendencia`, `certidao` (PDF). Com pendência: `pendencia` (até 2000, obrigatória); a etapa continua aberta "
               "e o sistema envia, em segundo plano, o e-mail da máscara \"E-mail de CADIN\" (Contratos › Modelos) a **todos os prepostos ativos** da empresa, com a "
               "**equipe do contrato em cópia**, e guarda a cópia em PDF para o consolidado. Sem pendência, conclui a etapa.",
               responses={**NAO_ENCONTRADA, **ARQUIVO_RECUSADO, **SEM_VINCULO})
def cadin(
    contrato_id: uuid.UUID,
    competencia_id: uuid.UUID,
    possui_pendencia: Annotated[bool, Form()],
    tarefas: BackgroundTasks,
    certidao: UploadFile = File(...),
    pendencia: Annotated[str, Form(max_length=2000)] = "",
    sessao: Session = Depends(obter_sessao),
    autor: Usuario = Depends(pode_modificar),
):
    """Etapa 4: registra a consulta ao CADIN. Com pendência, a etapa fica aberta até regularizar e o e-mail sai aos prepostos."""
    with traduzir_erros(sessao):
        consulta_id = competencias.registrar_cadin(sessao, contrato_id, competencia_id, possui_pendencia, pendencia, arquivo_pdf(certidao), autor)
        if possui_pendencia:
            tarefas.add_task(servico_notificacoes.notificar_cadin, contrato_id, consulta_id)
        return _depois(sessao, contrato_id, competencia_id, autor)


@roteador.post("/competencias/{competencia_id}/cadin/{consulta_id}/reenviar-email", response_model=DetalheCompetencia, summary="Reenviar o e-mail da pendência no CADIN",
               description="Reenvia aos prepostos ativos (equipe em cópia) o e-mail da máscara \"E-mail de CADIN\" de uma consulta **com pendência**, em segundo plano. "
               "Quem pode editar o contrato. Útil quando o primeiro envio falhou (sem máscara ativa, sem preposto com e-mail ou SMTP fora do ar).",
               responses={**NAO_ENCONTRADA, **SEM_VINCULO})
def reenviar_email_cadin(contrato_id: uuid.UUID, competencia_id: uuid.UUID, consulta_id: uuid.UUID, tarefas: BackgroundTasks,
                         sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_modificar)):
    """Valida a permissão e agenda o reenvio."""
    with traduzir_erros(sessao):
        servico_notificacoes.exigir_reenvio_cadin(sessao, contrato_id, competencia_id, consulta_id, autor)
        tarefas.add_task(servico_notificacoes.notificar_cadin, contrato_id, consulta_id)
        return _depois(sessao, contrato_id, competencia_id, autor)


# --- Etapas 5 a 7 ----------------------------------------------------------------------------

@roteador.post("/competencias/{competencia_id}/checklist/concluir", response_model=DetalheCompetencia, summary="Concluir checklist",
               description="Conclui a etapa quando todos os documentos obrigatórios estão anexados; os opcionais podem ficar sem anexo.",
               responses={**NAO_ENCONTRADA, **ESCRITA})
def concluir_checklist(contrato_id: uuid.UUID, competencia_id: uuid.UUID, sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_modificar)):
    """Etapa 5: conclui o checklist quando todos os documentos obrigatórios estão anexados."""
    # Esta rota precisa vir antes de `/checklist/{documento_id}`, senão "concluir" seria lido como id
    with traduzir_erros(sessao):
        competencias.concluir_checklist(sessao, contrato_id, competencia_id, autor)
        return _depois(sessao, contrato_id, competencia_id, autor)


@roteador.post("/competencias/{competencia_id}/checklist/reaproveitar-todos", response_model=DetalheCompetencia,
               summary="Trazer os documentos válidos de outros contratos da empresa",
               description="Traz de uma vez todos os documentos da empresa (item marcado com `vale_outros_contratos`) ainda sem anexo que têm um igual (mesmo nome), "
               "com validade até o último dia do período, em outro contrato da mesma empresa. Com todos anexados, a etapa conclui sozinha. "
               "`400` quando não há nenhum para trazer.", responses={**NAO_ENCONTRADA, **ESCRITA})
def reaproveitar_todos(contrato_id: uuid.UUID, competencia_id: uuid.UUID, sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_modificar)):
    """Etapa 5: reaproveita, com confirmação do usuário, todos os documentos válidos de outros contratos da empresa."""
    # Esta rota precisa vir antes de `/checklist/{documento_id}`, senão "reaproveitar-todos" seria lido como id
    with traduzir_erros(sessao):
        competencias.reaproveitar_todos_de_outros_contratos(sessao, contrato_id, competencia_id, autor)
        return _depois(sessao, contrato_id, competencia_id, autor)


@roteador.post("/competencias/{competencia_id}/checklist/{documento_id}/reaproveitar", response_model=DetalheCompetencia,
               summary="Trazer o documento válido de outro contrato da empresa",
               description="Corpo `{\"origem_id\": uuid}` (a `sugestao_outro_contrato.origem_id` do documento). Copia o arquivo e a validade do mesmo documento da "
               "empresa, ainda válido, de outro contrato da mesma empresa. `400` quando o documento não é da empresa, já tem anexo ou a origem não vale mais.",
               responses={**resposta_nao_encontrado("Competência ou documento"), **ESCRITA})
def reaproveitar_documento(contrato_id: uuid.UUID, competencia_id: uuid.UUID, documento_id: uuid.UUID, dados: ReaproveitamentoDocumento,
                           sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_modificar)):
    """Etapa 5: reaproveita um documento de outro contrato da mesma empresa."""
    with traduzir_erros(sessao):
        competencias.reaproveitar_de_outro_contrato(sessao, contrato_id, competencia_id, documento_id, dados.origem_id, autor)
        return _depois(sessao, contrato_id, competencia_id, autor)


# Antes de `checklist/{documento_id}`: senão "incluir" seria lido como id do documento
@roteador.post("/competencias/{competencia_id}/checklist/incluir", response_model=DetalheCompetencia, summary="Incluir documento no checklist da competência",
               description="`multipart/form-data` (`nome`, `descricao` opcional e `arquivo`, PDF). O checklist do contrato é o ponto de partida: durante a etapa "
               "do checklist dá para incluir documentos que não estavam nele. O incluído vale só para esta competência, **nunca é obrigatório** (não trava a "
               "conclusão da etapa), entra no consolidado, pode ser excluído enquanto a etapa estiver aberta e não muda o checklist do contrato. "
               "`400` se a etapa do checklist não estiver aberta ou sem nome.",
               responses={**resposta_nao_encontrado("Competência"), **ARQUIVO_RECUSADO, **SEM_VINCULO})
def incluir_documento_mensal(contrato_id: uuid.UUID, competencia_id: uuid.UUID, nome: str = Form(..., max_length=500), descricao: str = Form("", max_length=1000),
                             arquivo: UploadFile = File(...), sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_modificar)):
    """Etapa 5: inclui um documento fora do modelo no checklist desta competência."""
    with traduzir_erros(sessao):
        competencias.incluir_documento_mensal(sessao, contrato_id, competencia_id, nome, descricao, *arquivo_pdf(arquivo), autor)
        return _depois(sessao, contrato_id, competencia_id, autor)


@roteador.delete("/competencias/{competencia_id}/checklist/{documento_id}", response_model=DetalheCompetencia, summary="Excluir documento incluído no checklist",
                 description="Só para documento incluído durante o processo (`incluido_no_processo`) e com a etapa do checklist aberta; os documentos do "
                 "checklist do contrato não saem (`400`). O arquivo é descartado (exclusão lógica).",
                 responses={**resposta_nao_encontrado("Competência ou documento"), **SEM_VINCULO})
def excluir_documento_mensal(contrato_id: uuid.UUID, competencia_id: uuid.UUID, documento_id: uuid.UUID, sessao: Session = Depends(obter_sessao),
                             autor: Usuario = Depends(pode_modificar)):
    """Etapa 5: exclui um documento incluído durante o processo."""
    with traduzir_erros(sessao):
        competencias.excluir_documento_mensal(sessao, contrato_id, competencia_id, documento_id, autor)
        return _depois(sessao, contrato_id, competencia_id, autor)


@roteador.post("/competencias/{competencia_id}/checklist/{documento_id}", response_model=DetalheCompetencia, summary="Anexar documento do checklist",
               description="`multipart/form-data` (`arquivo`, PDF; `validade`, data, **obrigatória** para documento com validade). Com todos os documentos anexados, a etapa conclui sozinha; com os obrigatórios, use `/checklist/concluir`. "
               "Ao concluir o checklist, os documentos com validade ainda válidos (até o último dia do período) são reaproveitados na competência seguinte.",
               responses={**resposta_nao_encontrado("Competência ou documento"), **ARQUIVO_RECUSADO, **SEM_VINCULO})
def documento_mensal(contrato_id: uuid.UUID, competencia_id: uuid.UUID, documento_id: uuid.UUID, arquivo: UploadFile = File(...),
                     validade: date | None = Form(None), sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_modificar)):
    """Etapa 5: anexa o PDF de um documento do checklist mensal."""
    with traduzir_erros(sessao):
        competencias.enviar_documento_mensal(sessao, contrato_id, competencia_id, documento_id, *arquivo_pdf(arquivo), autor, validade)
        return _depois(sessao, contrato_id, competencia_id, autor)


@roteador.post("/competencias/{competencia_id}/consolidado", response_model=DetalheCompetencia, summary="Gerar documento consolidado",
               description="Um único PDF na ordem de execução (medição, avaliação, NFs, retenção, CADIN, checklist e, por último, o "
               "resumo executivo), com contracapa antes de cada documento enviado e páginas numeradas em sequência. "
               "Quem pode editar o contrato também gera novamente (já existe um consolidado), inclusive depois da OB.",
               responses={**NAO_ENCONTRADA, **ESCRITA})
def consolidado(contrato_id: uuid.UUID, competencia_id: uuid.UUID, sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_modificar)):
    """Etapa 6: gera o PDF consolidado com todos os documentos da competência."""
    with traduzir_erros(sessao):
        competencias.gerar_consolidado(sessao, contrato_id, competencia_id, autor)
        return _depois(sessao, contrato_id, competencia_id, autor)


@roteador.post("/competencias/{competencia_id}/ordem-bancaria", response_model=DetalheCompetencia, summary="Anexar OB e concluir",
               description="`multipart/form-data` (`arquivo`, PDF de até 25 MB). Só com a competência na etapa `ordem_bancaria` (`etapa_atual`): debita nas NEs escolhidas, na ordem escolhida, o **valor a pagar** "
               "(soma das notas fiscais) e conclui a competência; o arquivo é a única informação da OB (sem número, data ou valor). Falta de saldo nas NEs, etapa errada ou arquivo inválido: `400`. "
               "Depois de aceita, repetir a chamada é recusado (`400`). Quem pode: quem edita o contrato (equipe vigente, criador, controle total ou SuperRoot, com Modificação em Contratos) "
               "**ou** quem tem no perfil a ação própria \"Lançar ordem bancária\" (vale em qualquer contrato, só para a OB).",
               responses={**NAO_ENCONTRADA, **ARQUIVO_RECUSADO, **SEM_VINCULO})
def ordem_bancaria(contrato_id: uuid.UUID, competencia_id: uuid.UUID, tarefas: BackgroundTasks, arquivo: UploadFile = File(...),
                   sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_lancar_ob)):
    """Etapa 8: anexa a OB, debita as NEs na ordem escolhida e conclui a competência; o e-mail de pagamento sai em segundo plano."""
    with traduzir_erros(sessao):
        competencias.registrar_ordem_bancaria(sessao, contrato_id, competencia_id, *arquivo_pdf(arquivo), autor)
        tarefas.add_task(servico_notificacoes.notificar_ob, contrato_id, competencia_id, True)
        return _depois(sessao, contrato_id, competencia_id, autor)


@roteador.post("/competencias/{competencia_id}/ordem-bancaria/sigeo", response_model=ResultadoBuscaObSigeo, summary="Buscar a OB no SIGEO",
               description="Procura agora no SIGEO as OBs do Processo Financeiro do contrato cujo texto traz o mês da competência (ou, sem mês, o número da nota fiscal "
               "da competência, se ela não estiver em outra competência do contrato); se a soma for igual ao líquido a pagar, conclui a "
               "etapa (comprovante em PDF e débito nas NEs). Só com a competência na etapa `ordem_bancaria` e o contrato com Processo Financeiro (`400` nos demais casos). "
               "Se a OB ainda não saiu, ou não dá para ter certeza, nada é alterado e a resposta traz o motivo: a conferência geral do sistema tenta de novo. Mesma permissão do "
               "lançamento da OB (quem edita o contrato ou tem a ação \"Lançar ordem bancária\").",
               responses={**NAO_ENCONTRADA, **INVALIDO, **SEM_VINCULO})
def buscar_ob_sigeo(contrato_id: uuid.UUID, competencia_id: uuid.UUID, sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_lancar_ob)):
    """Busca a OB da competência no SIGEO; o e-mail de pagamento (se couber) sai pela conferência."""
    from app.services.contratos import servico_ob_sigeo

    with traduzir_erros(sessao):
        contrato = obter_contrato(sessao, contrato_id)
        competencia = next((c for c in contrato.competencias if c.id == competencia_id), None)
        if competencia is None:
            raise ErroApi(404, "Competência não encontrada.", "nao_encontrado")
        return ResultadoBuscaObSigeo(**servico_ob_sigeo.buscar_da_competencia(sessao, contrato, competencia))


@roteador.post("/competencias/{competencia_id}/ordem-bancaria/sigeo/juntar", response_model=DetalheCompetencia, summary="Juntar a OB sugerida pelo SIGEO",
               description="Conclui a competência com uma das OBs que a conferência do SIGEO sugeriu e não pôde juntar sozinha (`ob_sigeo_sugestoes` do detalhe; ex.: OB sem "
               "o mês no texto). Corpo: `{\"codigo\"}`. Gera o comprovante em PDF com o nome de quem confirmou, debita o **valor a pagar** nas NEs escolhidas (como na OB anexada) "
               "e envia o e-mail de pagamento em segundo plano. `400` se a competência não está na etapa `ordem_bancaria`, se a OB não está entre as sugeridas, se já foi "
               "juntada a outra competência. Sem saldo nas NEs, a última fica negativa até o reforço. Mesma permissão do lançamento da OB (quem edita o contrato ou tem a ação \"Lançar ordem bancária\").",
               responses={**NAO_ENCONTRADA, **INVALIDO, **SEM_VINCULO})
def juntar_ob_sigeo(contrato_id: uuid.UUID, competencia_id: uuid.UUID, corpo: JuntarObSigeo, tarefas: BackgroundTasks, sessao: Session = Depends(obter_sessao),
                    autor: Usuario = Depends(pode_lancar_ob)):
    """Junta a OB sugerida, conclui a competência e agenda o e-mail de pagamento."""
    from app.services.contratos import servico_ob_sigeo

    with traduzir_erros(sessao):
        contrato = obter_contrato(sessao, contrato_id)
        competencia = next((c for c in contrato.competencias if c.id == competencia_id), None)
        if competencia is None:
            raise ErroApi(404, "Competência não encontrada.", "nao_encontrado")
        servico_ob_sigeo.juntar_sugerida(sessao, contrato, competencia, corpo.codigo, autor)
        sessao.commit()
        tarefas.add_task(servico_notificacoes.notificar_ob, contrato_id, competencia_id, True)
        return _depois(sessao, contrato_id, competencia_id, autor)


@roteador.post("/competencias/{competencia_id}/ordem-bancaria/reenviar-email", response_model=DetalheCompetencia, summary="Reenviar o e-mail de pagamento",
               description="Reenvia aos prepostos ativos (equipe em cópia) o e-mail da máscara \"E-mail de pagamento\" de uma competência com a OB lançada, em segundo plano. "
               "Quem pode editar o contrato ou tem a ação \"Lançar ordem bancária\". Útil quando o primeiro envio falhou (sem máscara ativa, sem preposto com e-mail ou SMTP fora do ar).",
               responses={**NAO_ENCONTRADA, **SEM_VINCULO})
def reenviar_email_ob(contrato_id: uuid.UUID, competencia_id: uuid.UUID, tarefas: BackgroundTasks, sessao: Session = Depends(obter_sessao),
                      autor: Usuario = Depends(pode_lancar_ob)):
    """Valida a permissão e agenda o reenvio."""
    with traduzir_erros(sessao):
        servico_notificacoes.exigir_reenvio_ob(sessao, contrato_id, competencia_id, autor)
        tarefas.add_task(servico_notificacoes.notificar_ob, contrato_id, competencia_id)
        return _depois(sessao, contrato_id, competencia_id, autor)


@roteador.post("/competencias/{competencia_id}/zerar", response_model=DetalheCompetencia, summary="Zerar competência (SuperRoot ou gestor)",
               description="Volta a competência ao início: apaga a medição (quantidades medidas, ciências, memórias, NEs escolhidas) e descarta todas as "
               "etapas seguintes. Se estava paga, lança estorno dos débitos da OB. Anexos e histórico ficam guardados. Permitido ao SuperRoot e ao "
               "gestor vigente do contrato.", responses={**NAO_ENCONTRADA, **INVALIDO})
def zerar(contrato_id: uuid.UUID, competencia_id: uuid.UUID, sessao: Session = Depends(obter_sessao), autor: Usuario = Depends(pode_modificar)):
    """Zera todas as etapas da competência."""
    with traduzir_erros(sessao):
        competencias.zerar(sessao, contrato_id, competencia_id, autor)
        return _depois(sessao, contrato_id, competencia_id, autor)


@roteador.post("/competencias/{competencia_id}/reabrir", response_model=DetalheCompetencia, summary="Reabrir etapa (SuperRoot ou gestor)",
               description="Volta para uma etapa anterior com justificativa. A etapa escolhida mantém o preenchimento; as **posteriores são descartadas** "
               "(avaliação refeita em branco com o formulário ativo, nota fiscal, retenção, CADIN, checklist e consolidado começam vazios). Se a competência "
               "estava paga, lança **estorno** dos débitos da OB no extrato das NEs (o pagamento original permanece). Anexos e "
               "histórico ficam guardados. Permitido ao SuperRoot e ao gestor vigente do contrato.", responses={**NAO_ENCONTRADA, **INVALIDO})
def reabrir(contrato_id: uuid.UUID, competencia_id: uuid.UUID, dados: Reabertura, sessao: Session = Depends(obter_sessao),
            autor: Usuario = Depends(pode_modificar)):
    """Volta a competência para uma etapa anterior, com justificativa registrada na auditoria."""
    with traduzir_erros(sessao):
        competencias.reabrir(sessao, contrato_id, competencia_id, dados, autor)
        return _depois(sessao, contrato_id, competencia_id, autor)


@roteador.post("/competencias/{competencia_id}/creditos/{credito_id}", response_model=DetalheCompetencia, summary="Aplicar crédito de reajuste/repactuação na medição",
               description="O gestor aplica, **inteiro**, um crédito do fundo do contrato (desconto retroativo de reajuste ou repactuação, calculado ou "
               "informado manualmente; os de `creditos_disponiveis`) nesta medição regular ou adicional ainda aberta. Cada crédito é independente; nada é "
               "aplicado sozinho. Se o crédito passar do valor da medição, a sobra volta ao fundo na conclusão da medição. Apaga as ciências já registradas. "
               "`400` com a medição concluída, em competência de diferença ou com o crédito já aplicado; `404` se o crédito não é do contrato.",
               responses={**NAO_ENCONTRADA, **ESCRITA})
def aplicar_credito(contrato_id: uuid.UUID, competencia_id: uuid.UUID, credito_id: uuid.UUID, sessao: Session = Depends(obter_sessao),
                    autor: Usuario = Depends(pode_modificar)):
    """Aplica um crédito do fundo nesta medição."""
    with traduzir_erros(sessao):
        competencias.aplicar_credito(sessao, contrato_id, competencia_id, credito_id, autor)
        return _depois(sessao, contrato_id, competencia_id, autor)


@roteador.delete("/competencias/{competencia_id}/creditos/{credito_id}", response_model=DetalheCompetencia, summary="Retirar crédito da medição",
                 description="Devolve ao fundo do contrato um crédito aplicado nesta medição ainda aberta. Apaga as ciências já registradas. "
                 "`400` com a medição concluída; `404` se o crédito não está nesta medição.", responses={**NAO_ENCONTRADA, **ESCRITA})
def retirar_credito(contrato_id: uuid.UUID, competencia_id: uuid.UUID, credito_id: uuid.UUID, sessao: Session = Depends(obter_sessao),
                    autor: Usuario = Depends(pode_modificar)):
    """Devolve o crédito ao fundo."""
    with traduzir_erros(sessao):
        competencias.retirar_credito(sessao, contrato_id, competencia_id, credito_id, autor)
        return _depois(sessao, contrato_id, competencia_id, autor)
