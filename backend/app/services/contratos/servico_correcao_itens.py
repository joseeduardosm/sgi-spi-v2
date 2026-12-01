# Criado por José Eduardo Santana Martins
# Este arquivo serve para as regras da correção de itens do contrato (proposta, votação por toda a equipe e sincronização das competências abertas).
"""Correção de erro de cadastro dos itens depois de geradas as competências.

Princípio: as competências **abertas** (medição não concluída) acompanham o cadastro; as **concluídas** são histórico e nunca mudam.
O autor **propõe**; todos os demais membros da equipe vigente precisam **aprovar** (ou um controle_total aprova sozinho).
Uma reprova cancela imediatamente. Enquanto pendente, o contrato fica suspenso para medição, reajuste e repactuação.
"""

import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.banco import agora_utc
from app.models.contratos import Contrato, CorrecaoItens, HistoricoItemContrato, ItemContrato
from app.models.contratos.correcoes import VotoCorrecaoItens
from app.models.usuario import Usuario
from app.schemas.contratos.correcoes import GravacaoCorrecao, GravacaoVoto
from app.services import notificacoes
from app.services.contratos import calculos, valores
from app.services.contratos.erros import ErroRegraContrato, RegistroNaoEncontrado, SemPermissaoContrato
from app.services.contratos.servico_competencias import _periodos_por_inicio, competencias_abertas, sincronizar_abertas, sincronizar_competencia
from app.services.contratos.servico_contratos import designacoes_vigentes, eh_administrador, obter_contrato, pode_editar
from app.services.servico_auditoria import auditar

CAMPOS = ("valor_unitario", "quantidade_mensal", "quantidade_total", "unidade_fornecimento", "codigo_classe", "codigo_natureza_despesa", "codigo_siafisico",
          "codigo_catmat_catser", "calcula_pro_rata", "tipo")
DECIMAIS = ("valor_unitario", "quantidade_mensal", "quantidade_total")
BOOLEANOS = ("calcula_pro_rata",)
TIPOS_ITEM = ("continuo", "sob_demanda")
ZERO = Decimal(0)


def _nome(usuario: Usuario) -> str:
    return usuario.nome_completo or usuario.login


def _texto(valor: Any) -> str:
    return str(valor) if not isinstance(valor, Decimal) else format(valor.normalize(), "f")


def eh_gestor(contrato: Contrato, usuario: Usuario) -> bool:
    return any(d.usuario_id == usuario.id and d.papel == "gestor" for d in designacoes_vigentes(contrato))


def pode_propor(sessao: Session, contrato: Contrato, usuario: Usuario) -> bool:
    """Equipe vigente, criador, controle total em Contratos ou SuperRoot; bloqueia se já há correção pendente."""
    return pode_editar(sessao, contrato, usuario) and correcao_pendente(sessao, contrato.id) is None


def correcao_pendente(sessao: Session, contrato_id: uuid.UUID) -> "CorrecaoItens | None":
    """Retorna a correção com situacao='pendente' do contrato, se houver (no máximo uma por contrato)."""
    return sessao.scalars(
        select(CorrecaoItens).where(CorrecaoItens.contrato_id == contrato_id, CorrecaoItens.situacao == "pendente").limit(1)
    ).first()


def pode_votar(sessao: Session, contrato: Contrato, correcao: CorrecaoItens, usuario: Usuario) -> bool:
    """Pode votar quem: não é o autor, ainda não votou e tem permissão de edição no contrato (equipe, controle_total ou SuperRoot)."""
    if correcao.situacao != "pendente" or correcao.autor_id == usuario.id:
        return False
    ja_votou = any(v.usuario_id == usuario.id for v in correcao.votos)
    return not ja_votou and pode_editar(sessao, contrato, usuario)


def _faltam_votar(contrato: Contrato, correcao: CorrecaoItens) -> list[str]:
    """Nomes dos membros da equipe vigente que ainda não votaram (exceto o autor)."""
    ids_aprovados = {v.usuario_id for v in correcao.votos}
    faltam = []
    for d in designacoes_vigentes(contrato):
        if d.usuario_id != correcao.autor_id and d.usuario_id not in ids_aprovados:
            faltam.append(d.nome_usuario)
    return faltam


def _quorum_atingido(contrato: Contrato, correcao: CorrecaoItens) -> bool:
    """True quando todos os membros vigentes (exceto autor) aprovaram."""
    ids_equipe = {d.usuario_id for d in designacoes_vigentes(contrato)} - {correcao.autor_id}
    ids_aprovados = {v.usuario_id for v in correcao.votos if v.decisao == "aprovado"}
    return ids_equipe.issubset(ids_aprovados)


def _item_ou_erro(contrato: Contrato, item_id: uuid.UUID) -> ItemContrato:
    item = next((i for i in contrato.itens if i.id == item_id), None)
    if item is None:
        raise ErroRegraContrato("Um dos itens não pertence a este contrato.")
    return item


def _itens_com_reajuste(contrato: Contrato) -> set[uuid.UUID]:
    return {linha.item_id for r in valores._reajustes(contrato) for linha in r.itens}


def _itens_com_alteracao(contrato: Contrato) -> set[uuid.UUID]:
    return {linha.item_id for a in valores._alteracoes(contrato) for linha in a.itens}


def montar_mudancas(contrato: Contrato, dados: GravacaoCorrecao) -> list[dict]:
    """Compara os valores propostos com o cadastro e valida as regras; devolve só o que muda."""
    reajustados, aditados = _itens_com_reajuste(contrato), _itens_com_alteracao(contrato)
    mudancas = []
    for proposto in dados.itens:
        item = _item_ou_erro(contrato, proposto.id)
        campos: dict[str, dict] = {}
        for campo in CAMPOS:
            novo = getattr(proposto, campo)
            if novo is None:
                continue
            atual = getattr(item, campo)
            if campo in DECIMAIS:
                mudou = Decimal(novo) != Decimal(atual)
            elif campo in BOOLEANOS:
                mudou = bool(novo) != bool(atual)
            else:
                mudou = str(novo).strip() != str(atual)
            if mudou:
                campos[campo] = {"de": _texto(atual), "para": _texto(novo).strip()}
        if not campos:
            continue
        if "valor_unitario" in campos and item.id in reajustados:
            raise ErroRegraContrato(f"O preço de \"{item.descricao}\" já foi reajustado: use o reajuste (ou a repactuação) para mudá-lo.")
        if ("quantidade_mensal" in campos or "quantidade_total" in campos) and item.id in aditados:
            raise ErroRegraContrato(f"A quantidade de \"{item.descricao}\" já foi aditada ou suprimida: use um novo aditamento ou supressão.")
        # Determina o tipo resultante (pode estar sendo alterado nesta correção)
        novo_tipo = campos["tipo"]["para"] if "tipo" in campos else item.tipo
        if "tipo" in campos and campos["tipo"]["para"] not in TIPOS_ITEM:
            raise ErroRegraContrato(f"\"{item.descricao}\": tipo inválido. Use 'continuo' ou 'sob_demanda'.")
        if "quantidade_total" in campos and novo_tipo != "sob_demanda":
            raise ErroRegraContrato(f"\"{item.descricao}\" é contínuo: a quantidade total é calculada (mensal × meses). Mude o tipo primeiro.")
        novo_mensal = Decimal(campos["quantidade_mensal"]["para"]) if "quantidade_mensal" in campos else item.quantidade_mensal
        novo_total = Decimal(campos["quantidade_total"]["para"]) if "quantidade_total" in campos else item.quantidade_total
        if novo_tipo == "continuo" and novo_mensal <= 0:
            raise ErroRegraContrato(f"\"{item.descricao}\": item contínuo exige quantidade mensal maior que zero.")
        if novo_tipo == "sob_demanda" and novo_total <= 0:
            raise ErroRegraContrato(f"\"{item.descricao}\": item sob demanda exige quantidade total maior que zero (informe a quantidade total junto com a mudança de tipo).")
        mudancas.append({"item_id": str(item.id), "descricao": item.descricao, "campos": campos})
    if not mudancas:
        raise ErroRegraContrato("Nenhum valor mudou em relação ao cadastro atual.")
    return mudancas


def _copias(contrato: Contrato, mudancas: list[dict]) -> list[ItemContrato]:
    """Itens do contrato com os valores propostos, sem tocar no cadastro (transientes)."""
    por_item = {m["item_id"]: m["campos"] for m in mudancas}
    saida = []
    for item in contrato.itens:
        copia = ItemContrato(**{c.key: getattr(item, c.key) for c in ItemContrato.__mapper__.column_attrs})
        for campo, par in por_item.get(str(item.id), {}).items():
            if campo in DECIMAIS:
                setattr(copia, campo, Decimal(par["para"]))
            elif campo in BOOLEANOS:
                setattr(copia, campo, par["para"].lower() == "true")
            else:
                setattr(copia, campo, par["para"])
        saida.append(copia)
    return saida


def previa(contrato: Contrato, mudancas: list[dict]) -> dict:
    """Competências abertas que mudariam e a variação do valor previsto. Não grava nada."""
    copias = _copias(contrato, mudancas)
    periodos = _periodos_por_inicio(contrato)
    linhas, total, fora = [], ZERO, 0
    for c in competencias_abertas(contrato):
        r = sincronizar_competencia(contrato, c, periodos, copias, aplicar=False)
        if r is None:
            fora += 1
            continue
        if not (r["alteradas"] or r["incluidas"] or r["removidas"]):
            continue
        variacao = calculos.arredondar(r["valor_depois"] - r["valor_antes"])
        total += variacao
        linhas.append({"competencia": c.numero_competencia, "identificador": c.identificador, "itens_alterados": r["alteradas"], "itens_incluidos": r["incluidas"],
                       "itens_removidos": r["removidas"], "valor_antes": str(calculos.arredondar(r["valor_antes"])), "valor_depois": str(calculos.arredondar(r["valor_depois"])),
                       "variacao": str(variacao), "medicao_iniciada": c.medicao_iniciada_em is not None, "ciencias_invalidadas": bool(c.ciencias)})
    congeladas = sum(1 for c in contrato.competencias if c.tipo == "regular" and c.medicao_concluida_em is not None)
    avisos = []
    if congeladas:
        avisos.append(f"{congeladas} competência(s) com medição concluída não mudam. Se o preço delas estava errado, use a repactuação ou o ajuste de competência concluída.")
    if fora:
        avisos.append(f"{fora} competência(s) aberta(s) não seguem o calendário atual do contrato e não serão atualizadas.")
    if any(l["ciencias_invalidadas"] for l in linhas):
        avisos.append("As ciências já dadas nas competências afetadas serão invalidadas e a equipe será avisada.")
    return {"competencias_abertas": linhas, "variacao_total": str(calculos.arredondar(total)), "congeladas": congeladas, "fora_do_calendario": fora, "avisos": avisos}


def _equipe_ids(contrato: Contrato) -> set[int]:
    return {d.usuario_id for d in designacoes_vigentes(contrato)} | ({contrato.criador_id} - {None})


def _avisar(sessao: Session, contrato: Contrato, correcao: CorrecaoItens, assunto: str, corpo: str, evento: str, autor: Usuario, extra_ids: set[int] | None = None) -> None:
    notificacoes.notificar(
        sessao, sorted(_equipe_ids(contrato) | (extra_ids or set())), assunto, corpo, chave=f"correcao-itens:{correcao.id}:{evento}",
        link=f"/contratos/{contrato.id}?aba=correcoes", contrato_id=contrato.id, autor=autor, evento="contratos.correcao_itens")


def listar(sessao: Session, contrato_id: uuid.UUID) -> list[CorrecaoItens]:
    return list(sessao.scalars(select(CorrecaoItens).where(CorrecaoItens.contrato_id == contrato_id).order_by(CorrecaoItens.criado_em.desc())))


def obter_correcao(sessao: Session, contrato_id: uuid.UUID, correcao_id: uuid.UUID) -> CorrecaoItens:
    correcao = sessao.get(CorrecaoItens, correcao_id)
    if correcao is None or correcao.contrato_id != contrato_id:
        raise RegistroNaoEncontrado("Correção")
    return correcao


def calcular_previa(sessao: Session, contrato_id: uuid.UUID, dados: GravacaoCorrecao, autor: Usuario) -> dict:
    contrato = obter_contrato(sessao, contrato_id)
    if not pode_propor(sessao, contrato, autor):
        raise SemPermissaoContrato("Só o gestor titular do contrato ou o SuperRoot propõem correções dos itens.")
    return previa(contrato, montar_mudancas(contrato, dados))


def propor(sessao: Session, contrato_id: uuid.UUID, dados: GravacaoCorrecao, autor: Usuario) -> CorrecaoItens:
    """Registra a proposta (pendente) e avisa a equipe: todos os demais membros precisam votar."""
    contrato = obter_contrato(sessao, contrato_id)
    if not pode_editar(sessao, contrato, autor):
        raise SemPermissaoContrato("Só a equipe do contrato, o criador ou o SuperRoot propõem correções dos itens.")
    if correcao_pendente(sessao, contrato.id) is not None:
        raise ErroRegraContrato("Já há uma correção pendente para este contrato. Aguarde a votação ser concluída antes de propor outra.", conflito=True)
    mudancas = montar_mudancas(contrato, dados)
    correcao = CorrecaoItens(contrato_id=contrato.id, autor_id=autor.id, autor_nome=_nome(autor), justificativa=dados.justificativa.strip(),
                             mudancas=mudancas, previa=previa(contrato, mudancas))
    sessao.add(correcao)
    sessao.flush()
    _avisar(sessao, contrato, correcao, f"Correção de itens aguardando aprovação: contrato {contrato.numero}",
            f"{_nome(autor)} propôs corrigir {len(mudancas)} item(ns) do contrato {contrato.numero}.\n\nJustificativa: {correcao.justificativa}\n\n"
            "Acesse a aba Correções do contrato para aprovar ou reprovar. O contrato fica suspenso para medição, reajuste e repactuação até a votação ser concluída.", "proposta", autor)
    auditar(sessao, autor.login, "contrato.itens.correcao.propor", f"Contrato {contrato.numero}", autor_id=autor.id, alvo_tipo="contrato", alvo_id=contrato.id,
            dados={"correcao": str(correcao.id), "itens": len(mudancas)})
    sessao.commit()
    return correcao


def _pendente(sessao: Session, contrato_id: uuid.UUID, correcao_id: uuid.UUID) -> tuple[Contrato, CorrecaoItens]:
    contrato = obter_contrato(sessao, contrato_id)
    correcao = obter_correcao(sessao, contrato_id, correcao_id)
    if correcao.situacao != "pendente":
        raise ErroRegraContrato("Esta correção já foi decidida.", conflito=True)
    return contrato, correcao


def _aplicar(sessao: Session, contrato: Contrato, correcao: CorrecaoItens, aprovador: Usuario) -> None:
    """Grava o cadastro, sobe versão dos itens, registra histórico e sincroniza competências abertas."""
    # Verifica que o cadastro não mudou desde a proposta
    for m in correcao.mudancas:
        item = _item_ou_erro(contrato, uuid.UUID(m["item_id"]))
        for campo, par in m["campos"].items():
            if _texto(getattr(item, campo)) != par["de"]:
                raise ErroRegraContrato(f"O cadastro de \"{item.descricao}\" mudou depois da proposta. Cancele esta correção e proponha de novo.", conflito=True)
    contrato.versao_cadastro += 1
    for m in correcao.mudancas:
        item = _item_ou_erro(contrato, uuid.UUID(m["item_id"]))
        for campo, par in m["campos"].items():
            if campo in DECIMAIS:
                setattr(item, campo, Decimal(par["para"]))
            elif campo in BOOLEANOS:
                setattr(item, campo, par["para"].lower() == "true")
            else:
                setattr(item, campo, par["para"])
        # Incrementa a versão do item para habilitar o sufixo _v{n} na interface
        item.versao = (item.versao or 1) + 1
        sessao.add(HistoricoItemContrato(contrato_id=contrato.id, item_id=item.id, descricao_item=item.descricao, versao_cadastro=contrato.versao_cadastro,
                                         correcao_id=correcao.id, autor_id=correcao.autor_id, autor_nome=correcao.autor_nome, motivo=correcao.justificativa,
                                         campos=m["campos"]))
    correcao.situacao, correcao.decidido_por_id, correcao.decidido_por_nome = "aplicada", aprovador.id, _nome(aprovador)
    correcao.decidido_em, correcao.versao_cadastro = agora_utc(), contrato.versao_cadastro
    sessao.flush()
    mudadas = sincronizar_abertas(contrato)
    invalidadas = [c.numero_competencia for c, r in mudadas if r.get("ciencias_invalidadas")]
    corpo = (f"{_nome(aprovador)} aprovou e a correção de itens proposta por {correcao.autor_nome} foi aplicada no contrato {contrato.numero}. "
             f"{len(mudadas)} competência(s) aberta(s) foram atualizadas.")
    if invalidadas:
        corpo += f" As ciências da medição foram invalidadas em: {', '.join(invalidadas)}. Confira os valores e registre a ciência de novo."
    _avisar(sessao, contrato, correcao, f"Correção de itens aplicada: contrato {contrato.numero}", corpo, "aplicada", aprovador, {correcao.autor_id} - {None})
    auditar(sessao, aprovador.login, "contrato.itens.correcao.aplicar", f"Contrato {contrato.numero}", autor_id=aprovador.id, alvo_tipo="contrato", alvo_id=contrato.id,
            dados={"correcao": str(correcao.id), "competencias_atualizadas": len(mudadas), "ciencias_invalidadas": invalidadas})


def votar(sessao: Session, contrato_id: uuid.UUID, correcao_id: uuid.UUID, usuario: Usuario, dados: "GravacaoVoto") -> CorrecaoItens:
    """Registra o voto (aprovado/reprovado) com justificativa. Reprova → cancela imediatamente. Quórum → aplica."""
    from app.schemas.contratos.correcoes import GravacaoVoto  # evita importação circular na assinatura de tipo

    contrato, correcao = _pendente(sessao, contrato_id, correcao_id)
    if not pode_votar(sessao, contrato, correcao, usuario):
        raise SemPermissaoContrato("Você não pode votar nesta correção: já votou, é o autor, ou não tem permissão no contrato.")

    voto = VotoCorrecaoItens(correcao_id=correcao.id, usuario_id=usuario.id, usuario_nome=_nome(usuario),
                              decisao=dados.decisao, justificativa=dados.justificativa.strip())
    sessao.add(voto)
    sessao.flush()
    # Recarrega os votos para o cálculo de quórum
    sessao.refresh(correcao)

    if dados.decisao == "reprovado":
        # Reprova imediata: cancela a correção
        correcao.situacao, correcao.decidido_por_id, correcao.decidido_por_nome = "cancelada", usuario.id, _nome(usuario)
        correcao.decidido_em = agora_utc()
        correcao.motivo_decisao = dados.justificativa.strip()
        _avisar(sessao, contrato, correcao, f"Correção de itens reprovada: contrato {contrato.numero}",
                f"{_nome(usuario)} reprovou a correção proposta por {correcao.autor_nome}.\n\nJustificativa: {correcao.motivo_decisao}", "reprovada", usuario, {correcao.autor_id} - {None})
        auditar(sessao, usuario.login, "contrato.itens.correcao.reprovar", f"Contrato {contrato.numero}", autor_id=usuario.id, alvo_tipo="contrato", alvo_id=contrato.id,
                dados={"correcao": str(correcao.id), "motivo": correcao.motivo_decisao})
        sessao.commit()
        return correcao

    # Voto de aprovação: verifica se é controle_total/SuperRoot (atalho) ou quórum completo
    if eh_administrador(sessao, usuario) or _quorum_atingido(contrato, correcao):
        _aplicar(sessao, contrato, correcao, usuario)
    else:
        # Avisa que ainda faltam votos
        faltam = _faltam_votar(contrato, correcao)
        _avisar(sessao, contrato, correcao, f"Voto registrado: correção de itens do contrato {contrato.numero}",
                f"{_nome(usuario)} aprovou a correção. Aguardando: {', '.join(faltam) or 'ninguém'}.", "voto", usuario)

    auditar(sessao, usuario.login, "contrato.itens.correcao.votar", f"Contrato {contrato.numero}", autor_id=usuario.id, alvo_tipo="contrato", alvo_id=contrato.id,
            dados={"correcao": str(correcao.id), "decisao": dados.decisao})
    sessao.commit()
    return correcao


def cancelar(sessao: Session, contrato_id: uuid.UUID, correcao_id: uuid.UUID, usuario: Usuario) -> CorrecaoItens:
    contrato, correcao = _pendente(sessao, contrato_id, correcao_id)
    if correcao.autor_id != usuario.id and not pode_editar(sessao, contrato, usuario):
        raise SemPermissaoContrato("Só quem propôs, a equipe do contrato, o criador ou o SuperRoot cancela a proposta.")
    correcao.situacao, correcao.decidido_por_id, correcao.decidido_por_nome, correcao.decidido_em = "cancelada", usuario.id, _nome(usuario), agora_utc()
    auditar(sessao, usuario.login, "contrato.itens.correcao.cancelar", f"Contrato {contrato.numero}", autor_id=usuario.id, alvo_tipo="contrato", alvo_id=contrato.id,
            dados={"correcao": str(correcao.id)})
    sessao.commit()
    return correcao


def historico(sessao: Session, contrato_id: uuid.UUID) -> list[HistoricoItemContrato]:
    obter_contrato(sessao, contrato_id)
    return list(sessao.scalars(select(HistoricoItemContrato).where(HistoricoItemContrato.contrato_id == contrato_id).order_by(HistoricoItemContrato.criado_em.desc())))
