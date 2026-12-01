# Criado por José Eduardo Santana Martins
# ARQUIVO: absorcao.py (rotas)
# FINALIDADE: Expor as rotas de absorção de contrato (prévia, aplicar, histórico)
# RESUMO TÉCNICO: POST /absorcao/previa (simulação sem gravar), POST /absorcao (aplica), GET /absorcao (histórico)
# NEGÓCIO: Corrige erros estruturantes transferindo dados do contrato errado para um novo correto
# CONTEXTO: Apenas controle_total pode executar; destino precisa estar em_preparacao=True
"""Rotas de absorção de contrato (`/api/contratos/{id}/absorcao`)."""

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.respostas import INVALIDO, RESPOSTAS_AUTENTICADAS, resposta_nao_encontrado
from app.api.routes.contratos.comum import SEM_VINCULO, pode_ler, traduzir_erros
from app.core.banco import obter_sessao
from app.models.usuario import Usuario
from app.schemas.contratos.absorcao import GravacaoAbsorcao, LeituraAbsorcao, PreviaAbsorcao
from app.services.contratos import servico_absorcao as servico
from app.services.contratos.servico_contratos import obter_contrato

roteador = APIRouter(prefix="/contratos/{contrato_id}/absorcao", tags=["Contratos: absorção"], responses=RESPOSTAS_AUTENTICADAS)
NAO_ENCONTRADO = resposta_nao_encontrado("Contrato")
ESCRITA = {**NAO_ENCONTRADO, **INVALIDO, **SEM_VINCULO}


@roteador.post("/previa", response_model=PreviaAbsorcao, summary="Prévia da absorção (simulação sem gravar)",
               description="Retorna contagens por grupo e avisos de dependência cruzada. Não altera dados.",
               responses=ESCRITA)
def previa_absorcao(
    contrato_id: uuid.UUID,
    dados: GravacaoAbsorcao,
    sessao: Session = Depends(obter_sessao),
    usuario: Usuario = Depends(pode_ler),
) -> PreviaAbsorcao:
    with traduzir_erros():
        destino = obter_contrato(sessao, contrato_id)
        return servico.previa(sessao, destino, dados)


@roteador.post("", response_model=LeituraAbsorcao, status_code=status.HTTP_201_CREATED,
               summary="Executar absorção (apenas controle_total; destino deve estar em preparação)",
               description="Transfere os grupos selecionados do contrato origem para o destino de forma atômica. "
                           "Após a absorção, o destino é publicado (em_preparacao=False).",
               responses=ESCRITA)
def aplicar_absorcao(
    contrato_id: uuid.UUID,
    dados: GravacaoAbsorcao,
    sessao: Session = Depends(obter_sessao),
    usuario: Usuario = Depends(pode_ler),
) -> LeituraAbsorcao:
    with traduzir_erros():
        destino = obter_contrato(sessao, contrato_id)
        resultado = servico.aplicar(sessao, destino, dados, usuario)
        sessao.commit()
        return resultado


@roteador.get("", response_model=list[LeituraAbsorcao], summary="Histórico de absorções do contrato",
              responses=NAO_ENCONTRADO)
def listar_absorcoes(
    contrato_id: uuid.UUID,
    sessao: Session = Depends(obter_sessao),
    _: Usuario = Depends(pode_ler),
) -> list[LeituraAbsorcao]:
    return servico.listar(sessao, contrato_id)
