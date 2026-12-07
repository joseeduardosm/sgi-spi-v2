# Criado por José Eduardo Santana Martins
# Este arquivo serve para aplicar as regras de cadastro, edição, equipe, documentos e histórico do contrato.
"""Contratos: carteira, cadastro, edição, equipe, documentos importantes e histórico por campo.

Também concentra funções usadas pelos outros serviços do módulo: carregar o contrato com tudo
o que os cálculos precisam (`obter_contrato`), conferir quem pode editar (`exigir_edicao`),
montar as vigências e calcular os totais.
"""

import re
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import BinaryIO
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select

from sqlalchemy.orm import Session, selectinload

from app.core.banco import agora_utc
from app.models.acl import NivelAcl
from app.models.anexo import Anexo
from app.models.contratos import (
    PAPEIS_EQUIPE,
    AlteracaoQuantidade,
    Checklist,
    Competencia,
    Contrato,
    DesignacaoEquipe,
    DocumentoContrato,
    EmpresaContratada,
    ItemContrato,
    NotaEmpenho,
    PrevisaoVigencia,
    Reajuste,
)
from app.models.contratos.execucao import QuantidadeMesParcialItem
from app.models.usuario import Usuario
from app.schemas.contratos.contratos import (
    ObParaConferirCarteira,
    AlteracaoCampo,
    AutoridadeDespacho,
    DetalheContrato,
    GradeMesParcial,
    GravacaoContrato,
    GravacaoItem,
    GravacaoMesParcial,
    LeituraDocumento,
    LeituraPagamento,
    ArquivoPagamento,
    LeituraItem,
    LeituraVigencia,
    LinhaItemMesParcial,
    MarcoLinhaTempo,
    MembroEquipe,
    PaginaContratos,
    VizinhosContrato,
    PermissoesContrato,
    ProximoNumero,
    ResumoContrato,
)
from app.schemas.contratos.empresas import OpcaoEmpresa
from app.services import servico_acl, servico_anexos
from app.services.contratos import calculos, setor_equipes, valores
from app.services.contratos.catalogo_documentos import CATALOGO, POR_CODIGO, nome_download
from app.services.contratos.erros import ErroRegraContrato, RegistroNaoEncontrado, SemPermissaoContrato
from app.services.servico_auditoria import auditar, auditar_alteracoes, historico_campos

# Datas "de hoje" seguem o horário de Brasília
FUSO = ZoneInfo("America/Sao_Paulo")
# Slug do módulo na ACL
RECURSO = "contratos"
# Campos do contrato acompanhados pelo histórico "quem alterou, quando, de → para"
CAMPOS_AUDITADOS = (
    "numero", "empresa_id", "apelido", "autoridade_despacho_id", "objeto", "data_inicio", "data_fim", "vigencia_inicial_meses",
    "vigencia_maxima_meses", "periodicidade_meses", "mes_reajuste", "liberar_todas_competencias", "permite_medicao_adicional", "alertas_a_partir_de", "sei_gestao_numero", "sei_gestao_link",
    "sei_execucao_numero", "sei_execucao_link", "processo_financeiro", "situacao_forcada",
    "modalidade_contratacao", "exige_garantia", "garantia_modalidade", "garantia_percentual", "garantia_valor", "garantia_emissor", "garantia_cnpj_emissor", "garantia_apolice",
)
# Campos do item que não mudam depois de salvo (mudar exigiria excluir e criar outro item)
# Nada mais é imutável no PUT; tipo e calcula_pro_rata precisam passar por CorrecaoItens
CAMPOS_ITEM_IMUTAVEIS: tuple[str, ...] = ()
# Campos que só podem ser corrigidos via CorrecaoItens (votação coletiva), não pelo PUT direto
CAMPOS_ITEM_SO_VIA_VERSAO = ("calcula_pro_rata", "tipo")
# Campos editáveis livremente no PUT do contrato
CAMPOS_ITEM_EDITAVEIS = (
    "descricao", "unidade_fornecimento", "codigo_classe", "codigo_natureza_despesa", "codigo_siafisico",
    "codigo_catmat_catser", "quantidade_mensal", "quantidade_total", "valor_unitario",
)


def hoje() -> date:
    """Data civil em São Paulo (as regras de vigência e execução usam o fuso local)."""
    return datetime.now(FUSO).date()


# ---------------------------------------------------------------------------------------------
# Carregamento e permissões
# ---------------------------------------------------------------------------------------------

def opcoes_carga_completa() -> list:
    """Tudo o que os cálculos de vigência, saldo e valor precisam, sem uma consulta por item."""
    # `selectinload` busca cada relacionamento em uma consulta separada para todos os registros de uma vez,
    # evitando o problema de "N+1 consultas" (uma por item, uma por competência...)
    return [
        selectinload(Contrato.itens),
        selectinload(Contrato.equipe),
        selectinload(Contrato.empresa),
        selectinload(Contrato.prorrogacoes),
        selectinload(Contrato.vigencias_retroativas),
        selectinload(Contrato.previsoes).selectinload(PrevisaoVigencia.limites),
        selectinload(Contrato.previsoes).selectinload(PrevisaoVigencia.apontamentos),
        selectinload(Contrato.competencias).selectinload(Competencia.itens),
        selectinload(Contrato.reajustes).selectinload(Reajuste.itens),
        selectinload(Contrato.alteracoes).selectinload(AlteracaoQuantidade.itens),
        selectinload(Contrato.notas_empenho).selectinload(NotaEmpenho.movimentos),
        selectinload(Contrato.checklists).selectinload(Checklist.itens),
        selectinload(Contrato.formularios),
    ]


def obter_contrato(sessao: Session, contrato_id: uuid.UUID) -> Contrato:
    """Contrato completo pelo id, ou `RegistroNaoEncontrado` (vira 404)."""
    contrato = sessao.scalar(select(Contrato).where(Contrato.id == contrato_id).options(*opcoes_carga_completa()))
    if contrato is None:
        raise RegistroNaoEncontrado("Contrato")
    return contrato


def designacoes_vigentes(contrato: Contrato, momento: datetime | None = None) -> list[DesignacaoEquipe]:
    """Designações da equipe válidas no momento (as trocas encerram a anterior com `valido_ate`)."""
    agora = momento or agora_utc()
    return [
        d for d in contrato.equipe
        if (d.valido_de is None or _utc(d.valido_de) <= agora) and (d.valido_ate is None or _utc(d.valido_ate) > agora)
    ]


def _utc(valor: datetime) -> datetime:
    """Garante fuso UTC na data (necessário para comparar com `agora_utc`)."""
    # SQLite devolve datas sem fuso; tudo é gravado em UTC
    return valor if valor.tzinfo else valor.replace(tzinfo=ZoneInfo("UTC"))


# Papel gravado na ciência do SuperRoot que não integra a equipe do contrato
PAPEL_ADMINISTRADOR = "administrador"


def integra_equipe(contrato: Contrato, usuario: Usuario) -> bool:
    """Indica se o usuário está na equipe vigente do contrato (em qualquer um dos seis papéis)."""
    return any(d.usuario_id == usuario.id for d in designacoes_vigentes(contrato))


def papel_para_ciencia(sessao: Session, contrato: Contrato, usuario: Usuario) -> str | None:
    """Papel com que o usuário registra ciência: o da equipe vigente ou, para o SuperRoot e quem tem controle total em Contratos, "administrador"."""
    designacao = next((d for d in designacoes_vigentes(contrato) if d.usuario_id == usuario.id), None)
    if designacao:
        return designacao.papel
    return PAPEL_ADMINISTRADOR if pode_editar(sessao, contrato, usuario) else None


def pode_dar_ciencia(sessao: Session, contrato: Contrato, usuario: Usuario) -> bool:
    """Integrante vigente da equipe ou SuperRoot (que registra ciência em qualquer contrato, para efeito de teste)."""
    return papel_para_ciencia(sessao, contrato, usuario) is not None


def eh_administrador(sessao: Session, usuario: Usuario) -> bool:
    """SuperRoot ou controle total em Contratos: faz tudo sobre qualquer contrato (como um SuperRoot do módulo)."""
    return usuario.superusuario or servico_acl.resolver_acesso(sessao, usuario, RECURSO) == NivelAcl.CONTROLE_TOTAL


def pode_excluir(sessao: Session, contrato: Contrato, usuario: Usuario) -> bool:
    """Administrador (qualquer contrato) ou quem tem ACL ≥ MODIFICACAO e criou o contrato ou integra a equipe vigente dele."""
    return eh_administrador(sessao, usuario) or pode_editar(sessao, contrato, usuario)


def pode_editar(sessao: Session, contrato: Contrato, usuario: Usuario) -> bool:
    """SuperRoot, controle total em Contratos (qualquer contrato), criador ou integrante vigente da equipe: todos com os mesmos poderes sobre o contrato."""
    # Estar na equipe (ou ser o criador) já basta, sem exigir nível de ACL além do acesso ao módulo; o nível da ACL vale para o que não é de um contrato
    return eh_administrador(sessao, usuario) or contrato.criador_id == usuario.id or integra_equipe(contrato, usuario)


def exigir_edicao(sessao: Session, contrato: Contrato, usuario: Usuario) -> None:
    """Levanta `SemPermissaoContrato` (vira 403) se o usuário não pode alterar o contrato."""
    if not pode_editar(sessao, contrato, usuario):
        raise SemPermissaoContrato(
            "Somente o criador do contrato, os integrantes da equipe de gestão e fiscalização ou o SuperRoot podem alterá-lo."
        )


def permissoes(sessao: Session, contrato: Contrato, usuario: Usuario) -> PermissoesContrato:
    """Permissões do usuário no contrato, enviadas ao frontend para mostrar ou esconder botões."""
    nivel = servico_acl.resolver_acesso(sessao, usuario, RECURSO)
    return PermissoesContrato(
        pode_editar=pode_editar(sessao, contrato, usuario),
        pode_excluir=pode_excluir(sessao, contrato, usuario),
        # Só SuperRoot ou controle total em Contratos (é o que libera a aba Eventos; a rota dela também exige controle total)
        pode_administrar=eh_administrador(sessao, usuario),
        pode_gerir_autoridades=eh_administrador(sessao, usuario) or any(d.usuario_id == usuario.id and d.papel in ("gestor", "gestor_suplente") for d in designacoes_vigentes(contrato)),
        pode_editar_processo_financeiro=pode_editar_processo_financeiro(sessao, contrato, usuario),
    )


def pode_editar_processo_financeiro(sessao: Session, contrato: Contrato, usuario: Usuario) -> bool:
    """Quem edita o contrato ou o Financeiro (DOF): este só altera o Processo Financeiro, com o resto do contrato bloqueado."""
    from app.services.contratos.servico_retencao import eh_financeiro

    return pode_editar(sessao, contrato, usuario) or eh_financeiro(sessao, usuario)


def alterar_processo_financeiro(sessao: Session, contrato_id: uuid.UUID, valor: str, autor: Usuario) -> Contrato:
    """Grava só o Processo Financeiro (a tela do DOF), com o histórico "de → para" como na edição do contrato."""
    contrato = obter_contrato(sessao, contrato_id)
    if not pode_editar_processo_financeiro(sessao, contrato, autor):
        raise SemPermissaoContrato("Só a equipe do contrato ou o Financeiro (DOF) informam o processo financeiro.")
    antes = _dados_auditados(contrato)
    contrato.processo_financeiro = (valor or "").strip()
    contrato.versao += 1
    auditar_alteracoes(sessao, autor.login, autor.id, "contrato.alterar", "contrato", contrato.id, f"Contrato {contrato.numero}", antes, _dados_auditados(contrato))
    sessao.commit()
    return contrato


def pedir_processo_financeiro(sessao: Session, contrato_id: uuid.UUID, autor: Usuario) -> tuple[int, datetime, str]:
    """Avisa todo o Financeiro (DOF), por e-mail e no sino, para preencher o Processo Financeiro do contrato.

    Guarda no contrato quem pediu e quando (legenda do campo). Devolve (quantos receberam, instante do pedido, nome de quem pediu)."""
    from app.services import notificacoes
    from app.services.contratos.servico_retencao import usuarios_financeiro

    contrato = obter_contrato(sessao, contrato_id)
    exigir_edicao(sessao, contrato, autor)
    destinatarios = [u.id for u in usuarios_financeiro(sessao) if u.id != autor.id]
    if not destinatarios:
        raise ErroRegraContrato("Não há ninguém no Financeiro (DOF) para receber o pedido: confira o recurso Financeiro em Controle de acesso.")
    nome = contrato.apelido or contrato.empresa.razao_social
    notificacoes.notificar(
        sessao, destinatarios, f"Informe o processo financeiro do contrato {contrato.numero}",
        f"{autor.nome_completo or autor.login} pede o número do processo financeiro do contrato {contrato.numero} ({nome}, {contrato.empresa.razao_social}).\n\n"
        "Abra o link, preencha o campo \"Processo Financeiro\" e salve. Com ele, o SGI confere as ordens bancárias pagas no SIGEO e conclui sozinho a etapa de pagamento.",
        chave=f"processo-financeiro:{contrato.id}:{agora_utc().isoformat()}", link=f"/contratos/{contrato.id}/editar", categoria="pendencia",
        autor=autor, evento="contratos.pedido_processo_financeiro", forcar_email=True, contrato_id=contrato.id)
    contrato.processo_financeiro_pedido_em, contrato.processo_financeiro_pedido_por = agora_utc(), autor.nome_completo or autor.login
    auditar(sessao, autor.login, "contrato.processo_financeiro.pedir", f"Contrato {contrato.numero}", f"{len(destinatarios)} destinatário(s)",
            autor_id=autor.id, alvo_tipo="contrato", alvo_id=contrato.id)
    sessao.commit()
    return len(destinatarios), contrato.processo_financeiro_pedido_em, contrato.processo_financeiro_pedido_por


# ---------------------------------------------------------------------------------------------
# Cálculos derivados
# ---------------------------------------------------------------------------------------------

def vigencias(contrato: Contrato) -> list[calculos.Vigencia]:
    """Vigências do contrato: as retroativas, a inicial e uma por prorrogação registrada."""
    prorrogacoes = [(p.data_inicio, p.data_fim) for p in contrato.prorrogacoes]
    retroativas = [(v.data_inicio, v.data_fim) for v in contrato.vigencias_retroativas]
    return calculos.montar_vigencias(contrato.data_inicio, contrato.data_fim, contrato.vigencia_inicial_meses, prorrogacoes, retroativas)


def inicio_original(contrato: Contrato) -> date:
    """Início da vigência original: o do contrato, ou o dia seguinte ao fim da última retroativa."""
    return next(v for v in vigencias(contrato) if not v.retroativa).inicio


def item_valor(contrato: Contrato, item: ItemContrato, vigencia: calculos.Vigencia) -> calculos.ItemValor:
    """Item com a quantidade executada na vigência (cada vigência tem saldo próprio)."""
    return calculos.ItemValor(
        tipo=item.tipo,
        quantidade_mensal=item.quantidade_mensal,
        quantidade_total=valores.limite_na_vigencia(contrato, item, vigencia.sequencia),
        valor_unitario=item.valor_unitario,
        quantidade_executada=valores.executado_na_vigencia(contrato, item, vigencia.sequencia),
    )


def totais(contrato: Contrato) -> tuple[Decimal, Decimal]:
    """(base mensal atual, valor global da vigência atual).

    Valor global somado mês a mês (`valores.valor_global_vigencia`), com o preço e a quantidade de cada mês e, nos meses
    parciais, a quantidade definida pelo usuário: a mesma conta da medição, da previsão e do impacto das alterações
    (CT-2, decisão de 2026-12-07). O formulário de edição mostra só uma estimativa (preço atual × meses).
    """
    atual = vigencias(contrato)[-1]
    itens = [item_valor(contrato, i, atual) for i in contrato.itens]
    return calculos.base_mensal(itens), valores.valor_global_vigencia(contrato, atual)


def situacao(contrato: Contrato) -> str:
    """Situação do contrato hoje (ativo, a vencer, encerrado ou suspenso)."""
    return calculos.calcular_situacao(contrato.data_fim, contrato.situacao_forcada, hoje()).value


# ---------------------------------------------------------------------------------------------
# Consultas
# ---------------------------------------------------------------------------------------------

def partes_numero(numero: str) -> tuple[int | None, int | None]:
    """(sequencial, ano) quando o número segue NNN/AAAA ("12/2026" → (12, 2026)); senão (None, None).

    O número é livre; as partes só servem para ordenar a carteira e sugerir o próximo número.
    """
    achado = re.fullmatch(r"\s*(\d{1,6})\s*/\s*(\d{4})\s*", numero or "")
    return (int(achado.group(1)), int(achado.group(2))) if achado else (None, None)


def ordem_contratos():
    """Ordem da carteira: ano e sequencial do mais recente ao mais antigo; números livres por último, em ordem alfabética."""
    return (Contrato.ano.desc().nulls_last(), Contrato.sequencial.desc().nulls_last(), Contrato.numero)


def chave_ordem(contrato: Contrato) -> tuple:
    """Mesma ordem de `ordem_contratos`, para listas já carregadas."""
    return (-(contrato.ano or 0), -(contrato.sequencial or 0), contrato.numero.lower())


# Colunas ordenáveis da carteira → chave de ordenação sobre a linha já calculada (`ResumoContrato`). A situação ordena pelo rótulo exibido.
ROTULO_SITUACAO = {"ativo": "ativo", "a_vencer": "a vencer", "encerrado": "encerrado", "suspenso": "suspenso"}
ORDENACOES_CARTEIRA = {
    "empresa": lambda r: r.empresa_razao_social.lower(),
    "data_inicio": lambda r: r.data_inicio,
    "data_fim": lambda r: r.data_fim,
    "situacao": lambda r: ROTULO_SITUACAO.get(r.situacao, r.situacao),
    "base_mensal": lambda r: r.base_mensal,
    "valor_global": lambda r: r.valor_global,
}


def _equipe_vigente(usuario_id: int):
    """Ids dos contratos em que a pessoa integra a equipe vigente."""
    agora = agora_utc()
    return select(DesignacaoEquipe.contrato_id).where(
        DesignacaoEquipe.usuario_id == usuario_id,
        or_(DesignacaoEquipe.valido_de.is_(None), DesignacaoEquipe.valido_de <= agora),
        or_(DesignacaoEquipe.valido_ate.is_(None), DesignacaoEquipe.valido_ate > agora),
    )


def _consulta_carteira(busca: str | None, equipe_de_usuario_id: int | None, restrito_a: int | None = None, ob_para_conferir: bool = False):
    """Consulta da carteira com a busca (apelido, objeto, empresa ou número) e, se pedido, só os contratos da equipe vigente do usuário.

    `ob_para_conferir` (filtro "OB para conferir"): só os contratos com competência esperando a OB e com pendência da conferência do SIGEO
    (ver `obs_para_conferir`), ou seja, uma OB achada no SIGEO que a equipe precisa conferir e juntar.

    `restrito_a` (quem não é administrador de Contratos) limita a carteira aos contratos que a pessoa criou ou em que integra a equipe vigente.
    """
    # O join com a empresa permite buscar pela razão social e pelo nome fantasia
    consulta = select(Contrato).join(EmpresaContratada, EmpresaContratada.id == Contrato.empresa_id)
    termo = (busca or "").strip().lower()
    if termo:
        padrao = f"%{termo}%"
        condicoes = [
            func.lower(Contrato.apelido).like(padrao),
            func.lower(Contrato.objeto).like(padrao),
            func.lower(EmpresaContratada.razao_social).like(padrao),
            func.lower(EmpresaContratada.nome_fantasia).like(padrao),
        ]
        # Número em qualquer formato (trecho), o número NNN/AAAA sem os zeros à esquerda ou só o sequencial (12)
        condicoes.append(func.lower(Contrato.numero).like(padrao))
        sequencial, ano = partes_numero(termo)
        if sequencial is not None:
            condicoes.append((Contrato.sequencial == sequencial) & (Contrato.ano == ano))
        elif termo.isdigit():
            condicoes.append(Contrato.sequencial == int(termo))
        consulta = consulta.where(or_(*condicoes))
    if restrito_a is not None:
        consulta = consulta.where(or_(Contrato.criador_id == restrito_a, Contrato.id.in_(_equipe_vigente(restrito_a))))
    if equipe_de_usuario_id is not None:
        consulta = consulta.where(Contrato.id.in_(_equipe_vigente(equipe_de_usuario_id)))
    if ob_para_conferir:
        consulta = consulta.where(Contrato.id.in_(select(Competencia.contrato_id).where(*_criterio_ob_para_conferir())))
    return consulta


def _criterio_ob_para_conferir() -> tuple:
    """Condições SQL de "OB para conferir": esperando a OB, sem OB juntada e com pendência gravada pela conferência do SIGEO."""
    return (Competencia.etapa_atual == "ordem_bancaria", Competencia.ob_anexo_id.is_(None), Competencia.ob_sigeo_pendencia.is_not(None))


def obs_para_conferir(contrato: Contrato) -> list[ObParaConferirCarteira]:
    """Competências do contrato com OB do SIGEO esperando a conferência da equipe (mesmo critério do filtro, nos dados já carregados)."""
    return [ObParaConferirCarteira(identificador=c.identificador, rotulo=c.numero_competencia)
            for c in sorted(contrato.competencias, key=lambda c: (c.periodo_inicio, c.tipo, c.numero_adicional))
            if c.etapa_atual == "ordem_bancaria" and c.ob_anexo_id is None and c.ob_sigeo_pendencia]


def listar_contratos(sessao: Session, busca: str | None, pagina: int, tamanho_pagina: int, equipe_de_usuario_id: int | None = None,
                     ordenar_por: str = "numero", direcao: str = "desc", restrito_a: int | None = None, ob_para_conferir: bool = False) -> PaginaContratos:
    """Carteira paginada, com busca por apelido, objeto, empresa ou número. Com `equipe_de_usuario_id`, só os contratos em que a pessoa integra a equipe vigente.

    Ordem padrão (`numero` decrescente): ano e sequencial do mais recente ao mais antigo, direto no banco. Qualquer outra ordem carrega os
    contratos da busca, ordena pelos valores já calculados (situação, vigência, valores) e só então pagina; empates seguem a ordem padrão.
    """
    consulta = _consulta_carteira(busca, equipe_de_usuario_id, restrito_a, ob_para_conferir)
    # Total antes de paginar; depois, a página pedida, dos contratos mais recentes para os mais antigos
    total = sessao.scalar(select(func.count()).select_from(consulta.subquery())) or 0
    if (ordenar_por, direcao) != ("numero", "desc"):
        todos = list(sessao.scalars(consulta.options(*opcoes_carga_resumo()).order_by(*ordem_contratos())).unique())
        if ordenar_por == "numero":
            # `chave_ordem` já é a ordem decrescente (mais recente primeiro): "asc" a inverte
            todos.sort(key=chave_ordem, reverse=direcao == "asc")
            linhas = [resumo(c) for c in todos]
        else:
            # Ordenação estável sobre a ordem padrão: os empates continuam do mais recente para o mais antigo
            linhas = sorted((resumo(c) for c in todos), key=ORDENACOES_CARTEIRA[ordenar_por], reverse=direcao == "desc")
        inicio = (pagina - 1) * tamanho_pagina
        return PaginaContratos(itens=linhas[inicio:inicio + tamanho_pagina], total=total, pagina=pagina, tamanho_pagina=tamanho_pagina)
    contratos = sessao.scalars(
        consulta.options(*opcoes_carga_resumo())
        .order_by(*ordem_contratos())
        .offset((pagina - 1) * tamanho_pagina)
        .limit(tamanho_pagina)
    )
    return PaginaContratos(itens=[resumo(c) for c in contratos], total=total, pagina=pagina, tamanho_pagina=tamanho_pagina)


def exportar_carteira(sessao: Session, busca: str | None, equipe_de_usuario_id: int | None, ordenar_por: str, direcao: str, restrito_a: int | None,
                      formato: str, autor: Usuario, ob_para_conferir: bool = False) -> tuple[bytes, str, str]:
    """Relatório da carteira (a mesma lista da tela: busca, "meus", ordem e escopo do usuário) em PDF ou XLSX, com os dados essenciais."""
    from app.services.documentos.pdf import DocumentoPdf
    from app.services.documentos.planilha import FORMATO_DATA, FORMATO_MOEDA, Aba, Coluna, gerar_planilha

    linhas = listar_contratos(sessao, busca, 1, 1_000_000, equipe_de_usuario_id, ordenar_por, direcao, restrito_a, ob_para_conferir).itens
    total_base = sum((l.base_mensal for l in linhas), Decimal(0))
    filtros = "; ".join(f for f in (f'busca "{busca.strip()}"' if (busca or "").strip() else "", "só meus contratos" if equipe_de_usuario_id else "",
                                      "só com OB para conferir" if ob_para_conferir else "") if f)
    subtitulo = f"{len(linhas)} contrato(s)" + (f" · {filtros}" if filtros else "")
    if formato == "xlsx":
        conteudo = gerar_planilha([Aba(
            "Contratos",
            [Coluna("Nº do contrato", largura=14), Coluna("Apelido", largura=34), Coluna("Empresa", largura=44), Coluna("Base mensal", FORMATO_MOEDA, 18),
             Coluna("Vigência início", FORMATO_DATA, 15), Coluna("Vigência fim", FORMATO_DATA, 15)],
            [[l.numero, l.apelido, l.empresa_razao_social, l.base_mensal, l.data_inicio, l.data_fim] for l in linhas],
            titulo=f"Carteira de contratos · {subtitulo}", rodape=["Total", "", "", total_base, "", ""],
        )])
        return conteudo, "carteira-de-contratos.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    documento = DocumentoPdf("Carteira de contratos", subtitulo, paisagem=True, autor=autor.nome_completo or autor.login)
    documento.tabela(
        ["Nº do contrato", "Apelido", "Empresa", "Base mensal", "Vigência início", "Vigência fim"],
        [[l.numero, l.apelido or "—", l.empresa_razao_social, _moeda(l.base_mensal), f"{l.data_inicio:%d/%m/%Y}", f"{l.data_fim:%d/%m/%Y}"] for l in linhas],
        larguras=[1.3, 3, 4, 1.6, 1.3, 1.3], alinhar_direita=[3],
        rodape=["Total", "", "", _moeda(total_base), "", ""],
    )
    return documento.gerar(), "carteira-de-contratos.pdf", "application/pdf"


def _moeda(valor: Decimal) -> str:
    texto = f"{calculos.arredondar(valor):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {texto}"


def vizinhos_na_carteira(sessao: Session, contrato_id: uuid.UUID, busca: str | None, equipe_de_usuario_id: int | None = None,
                         ordenar_por: str = "numero", direcao: str = "desc", restrito_a: int | None = None, ob_para_conferir: bool = False) -> VizinhosContrato:
    """Contrato anterior e próximo na mesma lista que o usuário estava vendo (mesma busca, filtro "meus" e ordenação).

    Se o contrato não está nessa lista (ex.: a busca mudou), `posicao` e os vizinhos vêm vazios.
    """
    consulta = _consulta_carteira(busca, equipe_de_usuario_id, restrito_a, ob_para_conferir)
    if (ordenar_por, direcao) == ("numero", "desc"):
        ids = list(sessao.scalars(consulta.with_only_columns(Contrato.id).order_by(*ordem_contratos())))
    else:
        todos = list(sessao.scalars(consulta.options(*opcoes_carga_resumo()).order_by(*ordem_contratos())).unique())
        if ordenar_por == "numero":
            todos.sort(key=chave_ordem, reverse=direcao == "asc")
            ids = [c.id for c in todos]
        else:
            ids = [r.id for r in sorted((resumo(c) for c in todos), key=ORDENACOES_CARTEIRA[ordenar_por], reverse=direcao == "desc")]
    if contrato_id not in ids:
        return VizinhosContrato(total=len(ids))
    posicao = ids.index(contrato_id)
    return VizinhosContrato(
        anterior_id=ids[posicao - 1] if posicao > 0 else None,
        proximo_id=ids[posicao + 1] if posicao < len(ids) - 1 else None,
        posicao=posicao + 1,
        total=len(ids),
    )


def opcoes_carga_resumo() -> list:
    """Relacionamentos necessários para calcular os totais sem uma consulta por contrato."""
    return [
        selectinload(Contrato.itens),
        selectinload(Contrato.empresa),
        selectinload(Contrato.prorrogacoes),
        selectinload(Contrato.vigencias_retroativas),
        selectinload(Contrato.previsoes).selectinload(PrevisaoVigencia.limites),
        selectinload(Contrato.competencias).selectinload(Competencia.itens),
    ]


def resumo(contrato: Contrato) -> ResumoContrato:
    """Converte o contrato na linha da carteira (com base mensal e valor global calculados)."""
    from app.services.contratos.competencia_atual import competencia_atual, competencias_em_andamento

    base, valor = totais(contrato)
    return ResumoContrato(
        id=contrato.id,
        numero=contrato.numero,
        apelido=contrato.apelido,
        empresa_razao_social=contrato.empresa.razao_social,
        objeto=contrato.objeto,
        criador_id=contrato.criador_id,
        data_inicio=contrato.data_inicio,
        data_fim=contrato.data_fim,
        situacao=situacao(contrato),
        base_mensal=base,
        valor_global=valor,
        competencia_atual=competencia_atual(contrato),
        competencias_em_andamento=competencias_em_andamento(contrato),
        sem_competencias=not contrato.competencias,
        obs_para_conferir=obs_para_conferir(contrato),
    )


def leitura_itens(contrato: Contrato) -> list[LeituraItem]:
    """Itens do contrato com as quantidades e saldos da vigência atual."""
    atual = vigencias(contrato)[-1]
    itens = []
    for item in contrato.itens:
        valor = item_valor(contrato, item, atual)
        itens.append(
            LeituraItem(
                id=item.id,
                ordem=item.ordem,
                descricao=item.descricao,
                tipo=item.tipo,
                calcula_pro_rata=item.calcula_pro_rata,
                versao=item.versao,
                unidade_fornecimento=item.unidade_fornecimento,
                codigo_classe=item.codigo_classe,
                codigo_natureza_despesa=item.codigo_natureza_despesa,
                codigo_siafisico=item.codigo_siafisico,
                codigo_catmat_catser=item.codigo_catmat_catser,
                quantidade_mensal=item.quantidade_mensal,
                quantidade_total=calculos.quantidade_acumulada(valor, atual.meses),
                quantidade_original=item.quantidade_total,
                quantidade_executada=valor.quantidade_executada,
                quantidade_disponivel=calculos.quantidade_disponivel(valor, atual.meses),
                valor_unitario=item.valor_unitario,
                subtotal_mensal=calculos.arredondar(calculos.subtotal_mensal(valor)),
                vigencia_meses=atual.meses,
            )
        )
    return itens


def detalhar_contrato(sessao: Session, contrato_id: uuid.UUID, usuario: Usuario) -> DetalheContrato:
    """Monta o detalhe completo do contrato para a tela."""
    # Logins da equipe em uma consulta só: {usuario_id: login}
    contrato = obter_contrato(sessao, contrato_id)
    logins = dict(sessao.execute(select(Usuario.id, Usuario.login).where(Usuario.id.in_([d.usuario_id for d in contrato.equipe]))).all())
    criador = sessao.get(Usuario, contrato.criador_id) if contrato.criador_id else None
    # Equipe vigente na ordem fixa dos papéis (gestor, suplente, fiscais...)
    equipe = sorted(designacoes_vigentes(contrato), key=lambda d: PAPEIS_EQUIPE.index(d.papel))
    atual = vigencias(contrato)[-1].sequencia
    # Percentuais acumulados de aditamento e de supressão já concluídos na vigência atual
    acumulado = {
        tipo: sum((abs(a.impacto_percentual) for a in contrato.alteracoes if a.situacao == "concluida" and a.tipo == tipo and a.sequencia_vigencia == atual), Decimal(0))
        for tipo in ("aditamento", "supressao")
    }
    return DetalheContrato(
        # `**resumo(...)` reaproveita os campos da carteira e acrescenta os do detalhe
        **resumo(contrato).model_dump(),
        sequencial=contrato.sequencial,
        ano=contrato.ano,
        empresa=OpcaoEmpresa.model_validate(contrato.empresa, from_attributes=True),
        data_fim_prazo_inicial=calculos.calcular_data_fim(inicio_original(contrato), contrato.vigencia_inicial_meses),
        data_limite_maxima=calculos.data_limite_maxima(inicio_original(contrato), contrato.vigencia_maxima_meses),
        vigencia_inicial_meses=contrato.vigencia_inicial_meses,
        vigencia_maxima_meses=contrato.vigencia_maxima_meses,
        periodicidade_meses=contrato.periodicidade_meses,
        mes_reajuste=contrato.mes_reajuste,
        liberar_todas_competencias=contrato.liberar_todas_competencias,
        permite_medicao_adicional=contrato.permite_medicao_adicional,
        autoridade_despacho=AutoridadeDespacho(id=a.id, nome=a.nome_completo or a.login, cargo=a.cargo or "", departamento=a.departamento or "") if (a := contrato.autoridade_despacho) else None,
        alertas_a_partir_de=contrato.alertas_a_partir_de,
        sei_gestao_numero=contrato.sei_gestao_numero,
        sei_gestao_link=contrato.sei_gestao_link,
        sei_execucao_numero=contrato.sei_execucao_numero,
        sei_execucao_link=contrato.sei_execucao_link,
        processo_financeiro=contrato.processo_financeiro,
        processo_financeiro_pedido_em=contrato.processo_financeiro_pedido_em, processo_financeiro_pedido_por=contrato.processo_financeiro_pedido_por,
        modalidade_contratacao=contrato.modalidade_contratacao, exige_garantia=contrato.exige_garantia, garantia_modalidade=contrato.garantia_modalidade,
        garantia_percentual=contrato.garantia_percentual, garantia_valor=contrato.garantia_valor, garantia_emissor=contrato.garantia_emissor,
        garantia_cnpj_emissor=contrato.garantia_cnpj_emissor, garantia_apolice=contrato.garantia_apolice,
        situacao_forcada=contrato.situacao_forcada,
        vigencias=[LeituraVigencia(sequencia=v.sequencia, inicio=v.inicio, fim=v.fim, meses=v.meses) for v in vigencias(contrato)],
        marcos=marcos(contrato),
        aditamento_acumulado_percentual=acumulado["aditamento"],
        supressao_acumulada_percentual=acumulado["supressao"],
        itens=leitura_itens(contrato),
        equipe=[
            MembroEquipe(papel=d.papel, usuario_id=d.usuario_id, nome=d.nome_usuario, login=logins.get(d.usuario_id, ""), desde=d.valido_de)
            for d in equipe
        ],
        criador_nome=(criador.nome_completo or criador.login) if criador else None,
        permissoes=permissoes(sessao, contrato, usuario),
        versao=contrato.versao,
        criado_em=contrato.criado_em,
        atualizado_em=contrato.atualizado_em,
    )


def marcos(contrato: Contrato) -> list[MarcoLinhaTempo]:
    """Início, prazo inicial, termos aditivos, reajustes, aditamentos/supressões, vigência atual e máximo."""
    # Marcos fixos: início e fim do prazo inicial
    lista = [
        MarcoLinhaTempo(data=contrato.data_inicio, tipo="inicio", rotulo="Início"),
        MarcoLinhaTempo(
            data=calculos.calcular_data_fim(inicio_original(contrato), contrato.vigencia_inicial_meses), tipo="prazo_inicial",
            rotulo=f"Prazo inicial ({contrato.vigencia_inicial_meses}m)",
        ),
    ]
    for retroativa in contrato.vigencias_retroativas:
        numero = f" nº {retroativa.numero_termo}" if retroativa.numero_termo else ""
        lista.append(MarcoLinhaTempo(data=retroativa.data_inicio, tipo="termo_aditivo", rotulo=f"TA retroativo{numero} ({retroativa.meses}m)"))
    for prorrogacao in contrato.prorrogacoes:
        # Uma marca por prorrogação, reajuste e alteração (os cancelados não aparecem)
        numero = f" nº {prorrogacao.numero_termo}" if prorrogacao.numero_termo else ""
        lista.append(MarcoLinhaTempo(data=prorrogacao.data_inicio, tipo="termo_aditivo", rotulo=f"TA{numero} (+{prorrogacao.meses}m)"))
    for reajuste in contrato.reajustes:
        if reajuste.situacao not in ("cancelado", "sem_efeito"):
            rotulo = "Reajuste em elaboração" if reajuste.situacao == "rascunho" else "Reajuste aplicado"
            lista.append(MarcoLinhaTempo(data=reajuste.mes_referencia, tipo="reajuste", rotulo=rotulo))
    for repactuacao in contrato.repactuacoes:
        if repactuacao.situacao not in ("cancelado", "sem_efeito"):
            rotulo = "Repactuação em elaboração" if repactuacao.situacao == "rascunho" else f"Repactuação (CCT {repactuacao.data_base_cct:%m/%Y})"
            lista.append(MarcoLinhaTempo(data=repactuacao.mes_referencia, tipo="reajuste", rotulo=rotulo))
    for alteracao in contrato.alteracoes:
        if alteracao.situacao not in ("cancelada", "sem_efeito"):
            nome = "Aditamento" if alteracao.tipo == "aditamento" else "Supressão"
            sufixo = f" {abs(alteracao.impacto_percentual):.2f}%".replace(".", ",") if alteracao.situacao == "concluida" else " em elaboração"
            lista.append(MarcoLinhaTempo(data=alteracao.mes_efeito, tipo=alteracao.tipo, rotulo=f"{nome}{sufixo}"))
    lista.append(MarcoLinhaTempo(data=contrato.data_fim, tipo="vigencia_atual", rotulo="Vigência atual"))
    # Por fim, o fim da vigência atual e o limite máximo; a lista sai em ordem de data
    lista.append(MarcoLinhaTempo(
        data=calculos.data_limite_maxima(inicio_original(contrato), contrato.vigencia_maxima_meses), tipo="maximo",
        rotulo=f"Máximo ({contrato.vigencia_maxima_meses}m)",
    ))
    return sorted(lista, key=lambda m: m.data)


def proximo_numero(sessao: Session, ano: int) -> ProximoNumero:
    """Sugere o próximo número do ano: o maior sequencial já usado + 1."""
    maior = sessao.scalar(select(func.max(Contrato.sequencial)).where(Contrato.ano == ano)) or 0
    return ProximoNumero(numero=f"{maior + 1:03d}/{ano:04d}", sequencial=maior + 1, ano=ano)


# ---------------------------------------------------------------------------------------------
# Gravação
# ---------------------------------------------------------------------------------------------

def _dados_auditados(contrato: Contrato) -> dict:
    """Retrato dos campos auditados do contrato (para comparar antes e depois)."""
    dados = {c: getattr(contrato, c) for c in CAMPOS_AUDITADOS if c != "numero"}
    dados["numero"] = contrato.numero
    return dados


def numero_em_uso(sessao: Session, numero: str, exceto: uuid.UUID | None = None) -> bool:
    """Há outro contrato com o mesmo número?

    Mesmo texto sem diferenciar maiúsculas e espaços nas pontas; no padrão NNN/AAAA, também o mesmo
    sequencial e ano ("1/2026" e "001/2026" são o mesmo contrato).
    """
    condicao = func.lower(Contrato.numero) == numero.strip().lower()
    sequencial, ano = partes_numero(numero)
    if sequencial is not None:
        condicao = or_(condicao, (Contrato.sequencial == sequencial) & (Contrato.ano == ano))
    ids = sessao.scalars(select(Contrato.id).where(condicao)).all()
    return any(i != exceto for i in ids)


def _validar_cabecalho(sessao: Session, dados: GravacaoContrato, contrato: Contrato | None) -> str:
    """Valida número único e empresa; devolve o número já sem espaços nas pontas."""
    numero = dados.numero.strip()
    # O número não pode repetir, exceto o do próprio contrato na alteração
    if numero_em_uso(sessao, numero, contrato.id if contrato else None):
        raise ErroRegraContrato(f"Já existe um contrato com o número {numero}.", conflito=True)
    empresa = sessao.get(EmpresaContratada, dados.empresa_id)
    if empresa is None:
        raise ErroRegraContrato("Empresa não encontrada.")
    # Contrato existente pode manter uma empresa que foi inativada depois
    if not empresa.ativa and (contrato is None or contrato.empresa_id != empresa.id):
        raise ErroRegraContrato("Selecione uma empresa ativa.")
    if dados.autoridade_despacho_id is not None:
        autoridade = sessao.get(Usuario, dados.autoridade_despacho_id)
        mantida = contrato is not None and contrato.autoridade_despacho_id == dados.autoridade_despacho_id
        if autoridade is None or (not autoridade.ativo and not mantida):
            raise ErroRegraContrato("Selecione um usuário ativo como autoridade do despacho.")
    return numero


def _aplicar_cabecalho(contrato: Contrato, dados: GravacaoContrato, numero: str) -> None:
    """Copia os dados do cabeçalho para o contrato, respeitando as regras de vigência."""
    # Depois de uma prorrogação ou de uma vigência retroativa, as datas iniciais ficam travadas (as vigências dependem delas)
    datas_bloqueadas = bool(contrato.id and (contrato.prorrogacoes or contrato.vigencias_retroativas))
    if datas_bloqueadas and (
        dados.data_inicio != contrato.data_inicio or dados.vigencia_inicial_meses != contrato.vigencia_inicial_meses
    ):
        raise ErroRegraContrato("Depois de uma prorrogação ou vigência retroativa, a data inicial e a vigência inicial não podem ser alteradas.")
    soma_vigencias = dados.vigencia_inicial_meses + (sum(p.meses for p in contrato.prorrogacoes) if contrato.id else 0)
    # A vigência máxima não pode ficar menor que a soma das vigências já registradas
    if dados.vigencia_maxima_meses < soma_vigencias:
        raise ErroRegraContrato(f"A vigência máxima deve ser de ao menos {soma_vigencias} meses (soma das vigências registradas).")
    contrato.numero = numero
    contrato.sequencial, contrato.ano = partes_numero(numero)
    for campo in (
        "empresa_id", "apelido", "autoridade_despacho_id", "objeto", "data_inicio", "vigencia_inicial_meses", "vigencia_maxima_meses",
        "periodicidade_meses", "mes_reajuste", "liberar_todas_competencias", "permite_medicao_adicional", "alertas_a_partir_de", "sei_gestao_numero", "sei_gestao_link", "sei_execucao_numero",
        "sei_execucao_link", "situacao_forcada", "modalidade_contratacao", "exige_garantia", "garantia_modalidade", "garantia_percentual", "garantia_valor", "garantia_emissor",
        "garantia_apolice",
    ):
        setattr(contrato, campo, getattr(dados, campo))
    contrato.garantia_cnpj_emissor = "".join(c for c in (dados.garantia_cnpj_emissor or "") if c.isdigit())
    contrato.processo_financeiro = (dados.processo_financeiro or "").strip()
    if not datas_bloqueadas:
        # O fim da vigência é calculado pelo início e pelo prazo inicial
        contrato.data_fim = calculos.calcular_data_fim(dados.data_inicio, dados.vigencia_inicial_meses)


def itens_bloqueados(contrato: Contrato) -> bool:
    """Depois de geradas as competências, itens, ordem e vigência só mudam pelo SuperRoot."""
    return bool(contrato.id and contrato.competencias)


def _aplicar_itens(contrato: Contrato, itens: list[GravacaoItem], usuario: Usuario, administrador: bool = False) -> dict:
    """Sincroniza a lista de itens e devolve o resumo das mudanças para a auditoria."""
    atuais = {i.id: i for i in contrato.itens}
    # Mapa dos itens atuais e conjunto dos ids enviados
    enviados = {i.id for i in itens if i.id is not None}
    desconhecidos = enviados - set(atuais)
    if desconhecidos:
        raise ErroRegraContrato("Um dos itens enviados não pertence a este contrato.")
    mudancas: dict = {"adicionados": [], "removidos": [], "alterados": {}}
    for item_id, item in atuais.items():
        # 1º: remove os itens que não vieram na lista (se ainda não tiverem execução)
        if item_id not in enviados:
            if item.quantidade_executada > 0:
                raise ErroRegraContrato(f"O item \"{item.descricao}\" já tem execução e não pode ser excluído.")
            mudancas["removidos"].append(item.descricao)
            contrato.itens.remove(item)
    for ordem, dados in enumerate(itens, start=1):
        # 2º: percorre a lista na ordem recebida (a posição define a nova ordem); item sem id é novo
        if dados.id is None:
            novo = ItemContrato(ordem=ordem, **dados.model_dump(exclude={"id"}))
            contrato.itens.append(novo)
            mudancas["adicionados"].append(dados.descricao)
            continue
        item = atuais[dados.id]
        if CAMPOS_ITEM_IMUTAVEIS and any(getattr(item, c) != getattr(dados, c) for c in CAMPOS_ITEM_IMUTAVEIS):
            raise ErroRegraContrato(
                f"O item \"{item.descricao}\" tem campos imutáveis que não podem ser alterados diretamente."
            )
        for campo in CAMPOS_ITEM_SO_VIA_VERSAO:
            if getattr(item, campo) != getattr(dados, campo):
                rotulo = "tipo (contínuo/sob demanda)" if campo == "tipo" else "regra de pró-rata"
                raise ErroRegraContrato(
                    f"O {rotulo} de \"{item.descricao}\" só pode ser corrigido pela aba Correções de itens (requer aprovação da equipe)."
                )
        alterados = {
            # Registra, campo a campo, o que mudou (para a auditoria)
            c: {"de": getattr(item, c), "para": getattr(dados, c)}
            for c in CAMPOS_ITEM_EDITAVEIS
            if getattr(item, c) != getattr(dados, c)
        }
        if item.ordem != ordem:
            alterados["ordem"] = {"de": item.ordem, "para": ordem}
        for campo in CAMPOS_ITEM_EDITAVEIS:
            setattr(item, campo, getattr(dados, campo))
        item.ordem = ordem
        if alterados:
            mudancas["alterados"][item.descricao] = alterados
    houve = any(mudancas[c] for c in mudancas)
    # Com competências já geradas, só o SuperRoot pode mexer nos itens
    if houve and itens_bloqueados(contrato) and not administrador:
        raise ErroRegraContrato("As competências de execução já foram geradas: itens e ordem só podem ser alterados pelo SuperRoot ou por quem tem controle total em Contratos.")
    return mudancas if houve else {}


def _aplicar_equipe(sessao: Session, contrato: Contrato, dados: GravacaoContrato) -> dict:
    """Troca de designados a partir do corpo do contrato (cadastro inicial e SuperRoot)."""
    return aplicar_equipe_por_ids(sessao, contrato, {papel: getattr(dados.equipe, papel) for papel in PAPEIS_EQUIPE})


def equipe_difere(contrato: Contrato, dados: GravacaoContrato) -> bool:
    """Indica se o corpo traz uma equipe diferente da vigente (a equipe só muda por portaria, ou pelo SuperRoot)."""
    vigentes = {d.papel: d.usuario_id for d in designacoes_vigentes(contrato)}
    return any(vigentes.get(papel) != getattr(dados.equipe, papel) for papel in PAPEIS_EQUIPE)


def aplicar_equipe_por_ids(sessao: Session, contrato: Contrato, novos: dict[str, int | None], momento: datetime | None = None) -> dict:
    """Troca de designados: encerra a designação anterior e abre (ou reabre) a nova. `novos` = {papel: usuário ou None}.

    Papel ausente de `novos` fica como está. É o único ponto que grava a equipe: o cadastro inicial, o SuperRoot e a publicação
    da portaria passam por aqui.
    """
    agora = momento or agora_utc()
    # Designações vigentes indexadas pelo papel
    vigentes = {d.papel: d for d in designacoes_vigentes(contrato, agora)}
    alteracoes: dict = {}
    for papel in PAPEIS_EQUIPE:
        if papel not in novos:
            continue
        novo_id = novos[papel]
        # Mesmo usuário no papel: nada muda
        atual = vigentes.get(papel)
        if (atual.usuario_id if atual else None) == novo_id:
            continue
        if atual:
            # Encerra a designação anterior
            atual.valido_ate = agora
        nome_novo = None
        if novo_id is not None:
            usuario = sessao.get(Usuario, novo_id)
            if usuario is None or not usuario.ativo:
                raise ErroRegraContrato("Um dos usuários designados para a equipe não existe ou está inativo.")
            nome_novo = usuario.nome_completo or usuario.login
            existente = next((d for d in contrato.equipe if d.usuario_id == novo_id and d.papel == papel), None)
            if existente:
                # Se a pessoa já ocupou este papel antes, reabre a designação antiga em vez de criar outra
                existente.valido_de, existente.valido_ate, existente.nome_usuario = agora, None, nome_novo
            else:
                contrato.equipe.append(DesignacaoEquipe(usuario_id=novo_id, papel=papel, nome_usuario=nome_novo, valido_de=agora))
        alteracoes[f"equipe.{papel}"] = {"de": atual.nome_usuario if atual else None, "para": nome_novo}
    return alteracoes


def _avisar_designados(sessao: Session, contrato: Contrato, dados: GravacaoContrato, mudancas: dict, autor: Usuario) -> None:
    """Mensagem em janela para cada pessoa que passou a integrar a equipe (quem designou a si mesmo não recebe)."""
    from app.services import notificacoes
    from app.services.contratos.documentos_execucao import PAPEIS

    identificacao = contrato.apelido or contrato.empresa.razao_social if contrato.empresa else contrato.apelido
    for papel in PAPEIS_EQUIPE:
        usuario_id = getattr(dados.equipe, papel)
        if f"equipe.{papel}" not in mudancas or usuario_id is None or usuario_id == autor.id:
            continue
        rotulo = PAPEIS.get(papel, papel)
        notificacoes.notificar(
            sessao, [usuario_id], f"Você foi cadastrado como {rotulo} no contrato {contrato.numero}",
            f"{autor.nome_completo or autor.login} cadastrou você como {rotulo} no contrato {contrato.numero}"
            + (f" – {identificacao}" if identificacao else "") + f".\n\nObjeto: {contrato.objeto}",
            chave=f"equipe:{contrato.id}:{papel}:{usuario_id}:{agora_utc():%Y%m%d%H%M%S%f}", categoria="atribuicao", prioridade="alta",
            link=f"/contratos/{contrato.id}", contrato_id=contrato.id, abrir_em_janela=True, evento="contratos.equipe_incluido")


def criar_contrato(sessao: Session, dados: GravacaoContrato, autor: Usuario, commit: bool = True) -> Contrato:
    """Cadastra o contrato com itens e equipe; o autor fica como criador.

    Com `commit=False` a gravação fica pendente na sessão, para quem chama (ex.: a importação por
    XLSX) confirmar tudo numa transação só.
    """
    numero = _validar_cabecalho(sessao, dados, None)
    contrato = Contrato(criador_id=autor.id, versao=1)
    _aplicar_cabecalho(contrato, dados, numero)
    sessao.add(contrato)
    _aplicar_itens(contrato, dados.itens, autor)
    mudancas_equipe = _aplicar_equipe(sessao, contrato, dados)
    sessao.flush()
    setor_equipes.sincronizar(sessao)
    _avisar_designados(sessao, contrato, dados, mudancas_equipe, autor)
    auditar(sessao, autor.login, "contrato.criar", f"Contrato {contrato.numero}", autor_id=autor.id,
            alvo_tipo="contrato", alvo_id=contrato.id, dados={"numero": contrato.numero, "itens": len(dados.itens)})
    if commit:
        sessao.commit()
    return contrato


def alterar_contrato(sessao: Session, contrato_id: uuid.UUID, dados: GravacaoContrato, autor: Usuario) -> Contrato:
    """Altera o contrato inteiro (cabeçalho, itens e equipe) com controle de concorrência."""
    contrato = obter_contrato(sessao, contrato_id)
    exigir_edicao(sessao, contrato, autor)
    # Controle de concorrência otimista: se a versão lida não é a atual, alguém salvou antes
    if dados.versao is None or dados.versao != contrato.versao:
        raise ErroRegraContrato(
            "O contrato foi alterado por outra pessoa depois que você o abriu. Recarregue a página e refaça a alteração.",
            conflito=True,
        )
    numero = _validar_cabecalho(sessao, dados, contrato)
    antes = _dados_auditados(contrato)
    _aplicar_cabecalho(contrato, dados, numero)
    mudancas_itens = _aplicar_itens(contrato, dados.itens, autor, pode_editar(sessao, contrato, autor))
    # A equipe só muda por portaria (ver `servico_portaria`), nem o SuperRoot a altera por aqui
    if equipe_difere(contrato, dados):
        raise ErroRegraContrato("A equipe do contrato só muda por portaria de designação (aba Equipe → Nova portaria).")
    # Cada gravação incrementa a versão
    contrato.versao += 1
    # Três registros de auditoria: campos do cabeçalho, equipe e itens
    auditar_alteracoes(sessao, autor.login, autor.id, "contrato.alterar", "contrato", contrato.id,
                       f"Contrato {contrato.numero}", antes, _dados_auditados(contrato))
    if mudancas_itens:
        auditar(sessao, autor.login, "contrato.itens.alterar", f"Contrato {contrato.numero}", autor_id=autor.id,
                alvo_tipo="contrato", alvo_id=contrato.id, dados={"itens": mudancas_itens})
        if contrato.competencias:
            # Alteração direta (SuperRoot) com competências geradas: sobe a versão do cadastro, registra o histórico e sincroniza as abertas
            from app.models.contratos import HistoricoItemContrato
            from app.services.contratos.servico_competencias import sincronizar_abertas

            contrato.versao_cadastro += 1
            for descricao, campos in mudancas_itens.get("alterados", {}).items():
                item = next((i for i in contrato.itens if i.descricao == descricao), None)
                sessao.add(HistoricoItemContrato(contrato_id=contrato.id, item_id=item.id if item else None, descricao_item=descricao, versao_cadastro=contrato.versao_cadastro,
                                                 autor_id=autor.id, autor_nome=autor.nome_completo or autor.login, motivo="Alteração direta pelo SuperRoot no cadastro do contrato",
                                                 campos={c: {"de": str(v["de"]), "para": str(v["para"])} for c, v in campos.items()}))
            sessao.flush()
            sincronizar_abertas(contrato)
    sessao.commit()
    return contrato


def excluir_contrato(sessao: Session, contrato_id: uuid.UUID, autor: Usuario) -> None:
    """Exclui o contrato (administrador, ou criador ou integrante da equipe com ACL ≥ MODIFICACAO); os anexos são marcados como excluídos (os arquivos ficam em disco)."""
    contrato = obter_contrato(sessao, contrato_id)
    if not pode_excluir(sessao, contrato, autor):
        raise SemPermissaoContrato("Somente quem tem controle total em Contratos, quem criou o contrato ou quem integra a equipe dele pode excluí-lo.")
    # Todos os arquivos do contrato (documentos, execução, prorrogações, reajustes e alterações)
    for anexo in sessao.scalars(select(Anexo).where(Anexo.contrato_id == contrato.id, Anexo.excluido_em.is_(None))):
        servico_anexos.descartar(anexo)
    for documento in contrato.documentos:
        if documento.anexo and documento.anexo.excluido_em is None:
            servico_anexos.descartar(documento.anexo)
    auditar(sessao, autor.login, "contrato.excluir", f"Contrato {contrato.numero}", autor_id=autor.id,
            alvo_tipo="contrato", alvo_id=contrato.id, dados=_dados_auditados(contrato))
    sessao.delete(contrato)
    sessao.flush()
    # A equipe do contrato excluído deixa o setor sistêmico, se não integra outro contrato
    setor_equipes.sincronizar(sessao)
    sessao.commit()


# ---------------------------------------------------------------------------------------------
# Documentos importantes (repositório opcional; nada depende deles)
# ---------------------------------------------------------------------------------------------

def listar_documentos(sessao: Session, contrato_id: uuid.UUID) -> list[LeituraDocumento]:
    """Lista o catálogo inteiro (anexados ou não) mais os termos aditivos já anexados."""
    contrato = obter_contrato(sessao, contrato_id)
    anexados = {d.codigo_tipo: d for d in contrato.documentos}
    # Nomes de quem enviou cada documento, em uma consulta
    nomes = dict(
        sessao.execute(
            select(Usuario.id, func.coalesce(Usuario.nome_completo, Usuario.login)).where(
                Usuario.id.in_([d.enviado_por_id for d in contrato.documentos if d.enviado_por_id])
            )
        ).all()
    )
    # Códigos do catálogo (001–023) seguidos dos termos aditivos (024+) existentes
    codigos = [t.codigo for t in CATALOGO] + sorted(c for c in anexados if c not in POR_CODIGO)
    lista = []
    for codigo in codigos:
        documento = anexados.get(codigo)
        # Anexo marcado como excluído conta como "não anexado"
        anexo = documento.anexo if documento and documento.anexo and documento.anexo.excluido_em is None else None
        lista.append(
            LeituraDocumento(
                codigo=codigo,
                numero=f"{codigo:03d}",
                titulo=documento.titulo if documento else POR_CODIGO[codigo].titulo,
                anexado=anexo is not None,
                nome_arquivo=nome_download(codigo, contrato.numero_arquivo, documento.titulo if documento else ""),
                tamanho=anexo.tamanho if anexo else None,
                enviado_em=documento.enviado_em if anexo else None,
                enviado_por_nome=nomes.get(documento.enviado_por_id) if anexo else None,
            )
        )
    return lista


def listar_pagamentos(sessao: Session, contrato_id: uuid.UUID) -> list[LeituraPagamento]:
    """Pagamentos do contrato (mais recente primeiro): cada competência com OB/PD juntada vira "Pagamento MM/AAAA", com a OB e o consolidado num só item."""
    from app.models.contratos.execucao import Competencia

    obter_contrato(sessao, contrato_id)
    competencias = sessao.scalars(
        select(Competencia).where(Competencia.contrato_id == contrato_id, Competencia.ob_anexo_id.is_not(None)).order_by(Competencia.competencia.desc())
    )

    def arquivo(anexo) -> ArquivoPagamento | None:
        return ArquivoPagamento(anexo_id=anexo.id, nome=anexo.nome_original, tamanho=anexo.tamanho) if anexo is not None and anexo.excluido_em is None else None

    saida = []
    for c in competencias:
        ob = arquivo(c.ob_anexo)
        if ob is None:
            continue
        saida.append(LeituraPagamento(competencia_id=c.id, titulo=f"Pagamento {c.competencia:%m/%Y}", juntado_em=c.ob_enviada_em or c.concluida_em,
                                      ob=ob, consolidado=arquivo(c.consolidado_anexo)))
    return saida


def enviar_documento(
    sessao: Session, contrato_id: uuid.UUID, codigo: int, arquivo: BinaryIO, nome_arquivo: str, autor: Usuario
) -> None:
    """Anexa (ou substitui) o PDF de um documento do catálogo."""
    # Termos aditivos (024+) entram só pelo fluxo da prorrogação
    if codigo not in POR_CODIGO:
        raise ErroRegraContrato("Tipo de documento inválido. Os termos aditivos são anexados pela prorrogação.")
    contrato = obter_contrato(sessao, contrato_id)
    exigir_edicao(sessao, contrato, autor)
    anexo = servico_anexos.guardar_pdf(sessao, arquivo, nome_arquivo, "contrato-documento", autor.id, contrato_id=contrato.id)
    # Primeiro envio cria o registro do documento; reenvio descarta o anexo anterior
    documento = next((d for d in contrato.documentos if d.codigo_tipo == codigo), None)
    if documento is None:
        documento = DocumentoContrato(codigo_tipo=codigo, titulo=POR_CODIGO[codigo].titulo)
        contrato.documentos.append(documento)
    elif documento.anexo:
        servico_anexos.descartar(documento.anexo)
    documento.anexo = anexo
    documento.enviado_em = agora_utc()
    documento.enviado_por_id = autor.id
    auditar(sessao, autor.login, "contrato.documento.enviar", f"Contrato {contrato.numero}", autor_id=autor.id,
            alvo_tipo="contrato", alvo_id=contrato.id,
            dados={"codigo": codigo, "titulo": documento.titulo, "arquivo": nome_arquivo, "sha256": anexo.sha256})
    sessao.commit()



def limpar_documento(sessao: Session, contrato_id: uuid.UUID, codigo: int, autor: Usuario) -> None:
    """Retira o PDF de um documento do catálogo (volta a "Não anexado").

    O arquivo não é apagado do disco: o anexo é descartado logicamente e a auditoria guarda qual era.
    """
    # Termos aditivos (024+) pertencem à prorrogação: saem só desfazendo a prorrogação
    if codigo not in POR_CODIGO:
        raise ErroRegraContrato("Tipo de documento inválido. Os termos aditivos só saem desfazendo a prorrogação.")
    contrato = obter_contrato(sessao, contrato_id)
    exigir_edicao(sessao, contrato, autor)
    documento = next((d for d in contrato.documentos if d.codigo_tipo == codigo), None)
    if documento is None or documento.anexo is None or documento.anexo.excluido_em is not None:
        raise RegistroNaoEncontrado("Documento")
    anexo = documento.anexo
    servico_anexos.descartar(anexo)
    auditar(sessao, autor.login, "contrato.documento.limpar", f"Contrato {contrato.numero}", autor_id=autor.id,
            alvo_tipo="contrato", alvo_id=contrato.id,
            dados={"codigo": codigo, "titulo": documento.titulo, "arquivo": anexo.nome_original, "sha256": anexo.sha256})
    # Sem o registro, o documento volta a aparecer como "Não anexado" no catálogo
    contrato.documentos.remove(documento)
    sessao.commit()


def documento_para_download(sessao: Session, contrato_id: uuid.UUID, codigo: int):
    """Resposta de download do documento, com o nome padronizado."""
    contrato = obter_contrato(sessao, contrato_id)
    documento = next((d for d in contrato.documentos if d.codigo_tipo == codigo), None)
    if documento is None or documento.anexo is None:
        raise RegistroNaoEncontrado("Documento")
    return servico_anexos.resposta_download(documento.anexo, nome_download(codigo, contrato.numero_arquivo, documento.titulo))


# ---------------------------------------------------------------------------------------------
# Histórico por campo
# ---------------------------------------------------------------------------------------------

def historico(sessao: Session, contrato_id: uuid.UUID) -> list[AlteracaoCampo]:
    """Histórico campo a campo do contrato, do mais recente para o mais antigo."""
    obter_contrato(sessao, contrato_id)
    alteracoes = []
    # Cada registro de auditoria pode conter vários campos; vira uma linha por campo
    for registro in historico_campos(sessao, "contrato", contrato_id):
        for campo, mudanca in ((registro.dados or {}).get("campos") or {}).items():
            alteracoes.append(
                AlteracaoCampo(campo=campo, de=mudanca.get("de"), para=mudanca.get("para"), autor=registro.autor, ocorrido_em=registro.ocorrido_em)
            )
    return alteracoes


def meses_parciais_grade(sessao: Session, contrato_id: uuid.UUID) -> GradeMesParcial:
    """Retorna a grade de meses parciais do contrato: itens contínuos × meses parciais.

    Para cada célula indica a quantidade automática (cálculo pro-rata) e o override manual do fiscal (se houver).
    """
    from app.services.contratos import servico_competencias
    contrato = obter_contrato(sessao, contrato_id)
    vigs = vigencias(contrato)
    meses = calculos.meses_parciais_do_contrato(vigs)
    if not meses:
        return GradeMesParcial(meses=[], linhas=[])
    # Carrega overrides existentes
    ids_itens = [item.id for item in contrato.itens if item.tipo == "continuo"]
    overrides: dict[tuple, "Decimal"] = {}
    if ids_itens:
        from sqlalchemy import select as _select
        rows = sessao.scalars(_select(QuantidadeMesParcialItem).where(QuantidadeMesParcialItem.item_id.in_(ids_itens))).all()
        overrides = {(r.item_id, r.competencia): r.quantidade_manual for r in rows}
    linhas = []
    for mes in meses:
        # Calcula o período de execução desse mês para obter o fator e a quantidade automática
        periodos = calculos.periodos_de_execucao(vigs, contrato.periodicidade_meses or 1)
        periodo = next((p for p in periodos if p.competencia == mes), None)
        for item in contrato.itens:
            if item.tipo != "continuo":
                continue
            fator = calculos.Decimal(0)
            qtd_auto = calculos.Decimal(0)
            if periodo:
                for parte in periodo.meses:
                    if parte.competencia != mes:
                        continue
                    f = parte.fator if item.calcula_pro_rata else calculos.Decimal(1)
                    qtd_auto += valores.quantidade_mensal_em(contrato, item, mes) * f
                    fator += parte.fator
            linhas.append(LinhaItemMesParcial(
                item_id=item.id,
                descricao=item.descricao,
                competencia=mes,
                fator=fator,
                quantidade_automatica=qtd_auto.quantize(calculos.Decimal("0.0001")),
                quantidade_manual=overrides.get((item.id, mes)),
            ))
    return GradeMesParcial(meses=meses, linhas=linhas)


def salvar_meses_parciais(sessao: Session, contrato_id: uuid.UUID, dados: GravacaoMesParcial, autor_id: int) -> GradeMesParcial:
    """Salva os overrides de quantidade para meses parciais; None remove o override.

    Apenas itens contínuos são aceitos. As competências devem ser meses parciais reais do contrato.
    """
    from sqlalchemy import select as _select
    contrato = obter_contrato(sessao, contrato_id)
    vigs = vigencias(contrato)
    meses_validos = set(calculos.meses_parciais_do_contrato(vigs))
    ids_itens = {item.id: item for item in contrato.itens if item.tipo == "continuo"}
    for linha in dados.linhas:
        if linha.item_id not in ids_itens:
            raise ErroRegraContrato(f"Item {linha.item_id} não é contínuo ou não pertence ao contrato.")
        if linha.competencia not in meses_validos:
            raise ErroRegraContrato(f"A competência {linha.competencia} não é um mês parcial deste contrato.")
        # Busca override existente
        row = sessao.scalars(_select(QuantidadeMesParcialItem).where(
            QuantidadeMesParcialItem.item_id == linha.item_id,
            QuantidadeMesParcialItem.competencia == linha.competencia,
        )).first()
        if linha.quantidade_manual is None:
            # Remove o override
            if row:
                sessao.delete(row)
        else:
            if row:
                row.quantidade_manual = linha.quantidade_manual
            else:
                from datetime import datetime as _dt, timezone as _tz
                sessao.add(QuantidadeMesParcialItem(
                    item_id=linha.item_id, competencia=linha.competencia,
                    quantidade_manual=linha.quantidade_manual, criado_por_id=autor_id,
                    criado_em=_dt.now(_tz.utc),
                ))
    sessao.commit()
    return meses_parciais_grade(sessao, contrato_id)
