# Criado por José Eduardo Santana Martins
# ARQUIVO: servico_absorcao.py
# FINALIDADE: Absorção de contrato — transfere dados de um contrato origem para um destino em preparação
# RESUMO TÉCNICO: Operação atômica; para cada grupo selecionado faz UPDATE contrato_id no banco via SQL direto
# NEGÓCIO: Corrige erros estruturantes que CorrecaoItens não resolve (número errado, itens trocados, equipe, etc.)
# CONTEXTO: Apenas controle_total pode executar; destino precisa estar em_preparacao=True
"""Serviço de absorção de contrato (`servico_absorcao.py`)."""

import uuid

from sqlalchemy import text, update
from sqlalchemy.orm import Session

from app.services.contratos.erros import ErroRegraContrato, SemPermissaoContrato
from app.models.contratos.absorcao import AbsorcaoContrato
from app.models.contratos.alteracoes import AlteracaoQuantidade, Prorrogacao, Reajuste, Repactuacao
from app.models.contratos.contrato import Contrato, DesignacaoEquipe, DocumentoContrato, ItemContrato
from app.models.contratos.diario import EmailSalvoDiario, OcorrenciaDiario
from app.models.contratos.execucao import Checklist, Competencia
from app.models.contratos.orcamento import NotaEmpenho
from app.models.contratos.portaria import PortariaContrato
from app.models.usuario import Usuario
from app.schemas.contratos.absorcao import (
    AvisioDependencia,
    ContagemGrupo,
    GravacaoAbsorcao,
    LeituraAbsorcao,
    PreviaAbsorcao,
)
from app.services.contratos import servico_contratos

# Mapa grupo → (tabela SQL, coluna FK) para os grupos que transferem via UPDATE contrato_id
_GRUPOS_FK: dict[str, tuple[str, str]] = {
    "itens":        ("contratos_itens",             "contrato_id"),
    "equipe":       ("contratos_equipe",            "contrato_id"),
    "portarias":    ("contratos_portarias",         "contrato_id"),
    "notas_empenho": ("contratos_notas_empenho",   "contrato_id"),
    "competencias": ("contratos_competencias",      "contrato_id"),
    "reajustes":    ("contratos_reajustes",         "contrato_id"),
    "repactuacoes": ("contratos_repactuacoes",      "contrato_id"),
    "prorrogacoes": ("contratos_prorrogacoes",      "contrato_id"),
    "alteracoes":   ("contratos_alteracoes",        "contrato_id"),
    "checklists":   ("contratos_checklists",        "contrato_id"),
    "diario":       ("contratos_diario_ocorrencias", "contrato_id"),
    "documentos":   ("contratos_documentos",        "contrato_id"),
}

# Mapa grupo → (modelo ORM, coluna contrato_id) para contagens
_GRUPOS_MODELO: dict[str, tuple[type, str]] = {
    "itens":         (ItemContrato,     "contrato_id"),
    "equipe":        (DesignacaoEquipe, "contrato_id"),
    "portarias":     (PortariaContrato, "contrato_id"),
    "notas_empenho": (NotaEmpenho,      "contrato_id"),
    "competencias":  (Competencia,      "contrato_id"),
    "reajustes":     (Reajuste,         "contrato_id"),
    "repactuacoes":  (Repactuacao,      "contrato_id"),
    "prorrogacoes":  (Prorrogacao,      "contrato_id"),
    "alteracoes":    (AlteracaoQuantidade, "contrato_id"),
    "checklists":    (Checklist,        "contrato_id"),
    "diario":        (OcorrenciaDiario, "contrato_id"),
    "documentos":    (DocumentoContrato, "contrato_id"),
}

# Seção e rótulo de cada grupo (para a UI)
_META_GRUPO: dict[str, tuple[str, str]] = {
    "dados_gerais":  ("Dados do contrato",         "Dados gerais (objeto, datas, vigência, modalidade, garantia)"),
    "numero":        ("Dados do contrato",         "Número do contrato"),
    "sei":           ("Dados do contrato",         "Processos SEI e processo financeiro"),
    "equipe":        ("Equipe e portarias",        "Equipe de gestão e fiscalização"),
    "portarias":     ("Equipe e portarias",        "Portarias de designação"),
    "notas_empenho": ("Financeiro",                "Notas de empenho"),
    "competencias":  ("Financeiro",                "Competências (medições, NFs, avaliações, checklists mensais)"),
    "reajustes":     ("Histórico de alterações",   "Reajustes"),
    "repactuacoes":  ("Histórico de alterações",   "Repactuações"),
    "prorrogacoes":  ("Histórico de alterações",   "Prorrogações"),
    "alteracoes":    ("Histórico de alterações",   "Aditamentos e supressões"),
    "itens":         ("Histórico de alterações",   "Itens do contrato"),
    "checklists":    ("Documentação e diário",     "Checklists de documentos"),
    "diario":        ("Documentação e diário",     "Diário de bordo (ocorrências)"),
    "documentos":    ("Documentação e diário",     "Documentos importantes"),
}


def _contar(sessao: Session, modelo: type, contrato_id: uuid.UUID) -> int:
    """Conta registros de um modelo para um contrato."""
    from sqlalchemy import func, select
    col = getattr(modelo, "contrato_id")
    return sessao.scalar(select(func.count()).where(col == contrato_id)) or 0


def _numero_resultado(destino: Contrato, origem: Contrato, numero_modo: str) -> str:
    """Calcula o número que o destino terá após a absorção."""
    if numero_modo == "usar_origem":
        return origem.numero
    if numero_modo == "sufixo_v2":
        return origem.numero + "-v2"
    return destino.numero  # manter_provisorio


def previa(sessao: Session, destino: Contrato, dados: GravacaoAbsorcao) -> PreviaAbsorcao:
    """Simula a absorção: retorna contagens por grupo e avisos de dependência cruzada, sem gravar nada."""
    origem = sessao.get(Contrato, dados.contrato_origem_id)
    if origem is None:
        raise ErroRegraContrato("Contrato origem não encontrado.")
    if origem.id == destino.id:
        raise ErroRegraContrato("O contrato origem e o destino são o mesmo.")

    grupos_pedidos = dados.grupos_validos()
    contagens: list[ContagemGrupo] = []

    for grupo, (secao, rotulo) in _META_GRUPO.items():
        if grupo in ("dados_gerais", "numero", "sei"):
            # Campos diretos no Contrato: "contagem" são os campos relevantes preenchidos
            qtd_origem = 1  # sempre tem (são campos do contrato)
            if grupo == "dados_gerais":
                qtd_destino = 1 if destino.objeto.strip() else 0
            elif grupo == "numero":
                qtd_destino = 1 if destino.numero.strip() else 0
            else:
                qtd_destino = 1 if destino.sei_gestao_numero.strip() or destino.sei_execucao_numero.strip() else 0
            tem_dados = qtd_destino > 0
        elif grupo in _GRUPOS_MODELO:
            modelo, _ = _GRUPOS_MODELO[grupo]
            qtd_origem = _contar(sessao, modelo, origem.id)
            qtd_destino = _contar(sessao, modelo, destino.id)
            tem_dados = qtd_destino > 0
        else:
            continue

        contagens.append(ContagemGrupo(
            grupo=grupo, secao=secao, rotulo=rotulo,
            quantidade_origem=qtd_origem, quantidade_destino=qtd_destino,
            destino_tem_dados=tem_dados,
        ))

    # Avisos de dependência cruzada
    avisos: list[AvisioDependencia] = []
    historico_sem_itens = [g for g in ("reajustes", "repactuacoes") if g in grupos_pedidos]
    if historico_sem_itens and "itens" not in grupos_pedidos:
        avisos.append(AvisioDependencia(
            grupos_afetados=historico_sem_itens,
            mensagem=(
                "Os reajustes/repactuações referenciam itens do contrato origem. "
                "Recomendamos incluir 'Itens' na absorção, ou esses registros apontarão "
                "para itens que ficarão no contrato antigo."
            ),
        ))

    numero_res = _numero_resultado(destino, origem, dados.numero_modo) if "numero" in grupos_pedidos else destino.numero

    return PreviaAbsorcao(
        contrato_origem_id=origem.id,
        numero_origem=origem.numero,
        contagens=contagens,
        avisos=avisos,
        numero_resultado=numero_res,
        pode_absorver=True,
    )


def aplicar(sessao: Session, destino: Contrato, dados: GravacaoAbsorcao, autor: Usuario) -> LeituraAbsorcao:
    """Executa a absorção de forma atômica.

    1. Valida permissão e estado do destino
    2. Para grupos de campos diretos: copia os valores do origem para o destino
    3. Para grupos com FK: UPDATE tabela SET contrato_id=destino WHERE contrato_id=origem
    4. Trata conflito de número
    5. Registra auditoria
    6. Se excluir_origem: exclui o contrato origem
    7. Marca destino como publicado (em_preparacao=False)
    """
    if not servico_contratos.eh_administrador(sessao, autor):
        raise SemPermissaoContrato("Somente o controle total pode executar a absorção de contratos.")
    if not destino.em_preparacao:
        raise ErroRegraContrato("O contrato destino não está em preparação. A absorção só pode ser feita antes da publicação.")

    origem = sessao.get(Contrato, dados.contrato_origem_id)
    if origem is None:
        raise ErroRegraContrato("Contrato origem não encontrado.")
    if origem.id == destino.id:
        raise ErroRegraContrato("O contrato origem e o destino são o mesmo.")

    grupos = dados.grupos_validos()
    numero_origem = origem.numero

    # --- Grupos de campos diretos ---
    if "dados_gerais" in grupos:
        destino.objeto = origem.objeto
        destino.data_inicio = origem.data_inicio
        destino.data_fim = origem.data_fim
        destino.vigencia_inicial_meses = origem.vigencia_inicial_meses
        destino.vigencia_maxima_meses = origem.vigencia_maxima_meses
        destino.periodicidade_meses = origem.periodicidade_meses
        destino.mes_reajuste = origem.mes_reajuste
        destino.modalidade_contratacao = origem.modalidade_contratacao
        destino.exige_garantia = origem.exige_garantia
        destino.garantia_modalidade = origem.garantia_modalidade
        destino.garantia_percentual = origem.garantia_percentual
        destino.garantia_valor = origem.garantia_valor
        destino.garantia_emissor = origem.garantia_emissor
        destino.garantia_cnpj_emissor = origem.garantia_cnpj_emissor
        destino.garantia_apolice = origem.garantia_apolice

    if "sei" in grupos:
        destino.sei_gestao_numero = origem.sei_gestao_numero
        destino.sei_gestao_link = origem.sei_gestao_link
        destino.sei_execucao_numero = origem.sei_execucao_numero
        destino.sei_execucao_link = origem.sei_execucao_link
        destino.processo_financeiro = origem.processo_financeiro

    # --- Grupos com FK: UPDATE via SQL direto para evitar carregar todas as instâncias em memória ---
    for grupo in grupos:
        if grupo not in _GRUPOS_FK:
            continue
        tabela, coluna = _GRUPOS_FK[grupo]
        sessao.execute(
            text(f"UPDATE {tabela} SET {coluna} = :destino WHERE {coluna} = :origem"),
            {"destino": str(destino.id), "origem": str(origem.id)},
        )

    # --- Tratamento do número ---
    numero_modo = dados.numero_modo
    if "numero" in grupos:
        if numero_modo == "usar_origem":
            # Destino assume o número da origem (origem será excluído ou já não usa mais)
            destino.numero = origem.numero
            destino.sequencial = origem.sequencial
            destino.ano = origem.ano
        elif numero_modo == "sufixo_v2":
            destino.numero = origem.numero + "-v2"
            destino.sequencial = None
            destino.ano = None
        # "manter_provisorio": destino.numero não muda
    else:
        numero_modo = "manter_provisorio"

    # --- Auditoria ---
    registro = AbsorcaoContrato(
        contrato_destino_id=destino.id,
        contrato_origem_id=origem.id if not dados.excluir_origem else None,
        numero_origem=numero_origem,
        grupos=grupos,
        numero_modo=numero_modo,
        excluir_origem=dados.excluir_origem,
        justificativa=dados.justificativa.strip(),
        autor_id=autor.id,
        autor_nome=autor.nome_completo or autor.login,
    )
    sessao.add(registro)

    # --- Excluir origem (antes do flush para evitar conflito de número) ---
    if dados.excluir_origem:
        # Limpa FKs do registro de auditoria antes de deletar (SET NULL não alcança o que ainda está em memória)
        registro.contrato_origem_id = None
        sessao.flush()
        servico_contratos.excluir_contrato(sessao, origem.id, autor)

    # --- Publicar o destino ---
    destino.em_preparacao = False
    sessao.flush()

    return LeituraAbsorcao(
        id=registro.id,
        contrato_destino_id=destino.id,
        contrato_origem_id=registro.contrato_origem_id,
        numero_origem=numero_origem,
        grupos=grupos,
        numero_modo=numero_modo,
        excluir_origem=dados.excluir_origem,
        justificativa=dados.justificativa.strip(),
        autor_nome=registro.autor_nome,
        criado_em=registro.criado_em,
    )


def listar(sessao: Session, contrato_id: uuid.UUID) -> list[LeituraAbsorcao]:
    """Histórico de absorções do contrato (como destino)."""
    from sqlalchemy import select
    registros = sessao.scalars(
        select(AbsorcaoContrato)
        .where(AbsorcaoContrato.contrato_destino_id == contrato_id)
        .order_by(AbsorcaoContrato.criado_em.desc())
    ).all()
    return [
        LeituraAbsorcao(
            id=r.id, contrato_destino_id=r.contrato_destino_id, contrato_origem_id=r.contrato_origem_id,
            numero_origem=r.numero_origem, grupos=r.grupos, numero_modo=r.numero_modo,
            excluir_origem=r.excluir_origem, justificativa=r.justificativa,
            autor_nome=r.autor_nome, criado_em=r.criado_em,
        )
        for r in registros
    ]
