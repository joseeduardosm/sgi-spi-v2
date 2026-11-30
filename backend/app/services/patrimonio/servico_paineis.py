# Criado por José Eduardo Santana Martins
# Este arquivo serve para calcular os painéis do Patrimônio: indicadores do topo, agrupamento (andar, sala, setor, grupo) e bens fora de garantia.
"""Painéis do Patrimônio.

O bem baixado sai dos painéis. Bens com "dados contábeis pendentes" entram na contagem, mas ficam fora dos totais de valor e aparecem numa lista
própria. O valor que vale é o atual informado no bem (normalmente o do SAM); sem ele, o calculado pela depreciação.
"""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.banco import FUSO_SAO_PAULO, hoje_sao_paulo
from app.models.patrimonio import Baixa, Bem, Classificacao, EventoPatrimonio, GrupoMaterial, Localizacao, Movimentacao
from app.models.usuario import Usuario
from app.services.patrimonio import servico_bens
from app.services.patrimonio.servico_localizacoes import rotulo_curto

AGRUPAMENTOS = ("andar", "sala", "setor", "grupo")


def _bens_do_painel(sessao: Session, situacao: str | None, conservacao: int | None, garantia: str | None) -> list[Bem]:
    consulta = select(Bem).where(Bem.situacao != "baixado").options(*servico_bens.OPCOES_AO_CARREGAR)
    if situacao:
        consulta = consulta.where(Bem.situacao == situacao)
    if conservacao:
        consulta = consulta.where(Bem.conservacao == conservacao)
    bens = list(sessao.scalars(consulta))
    if garantia:
        bens = [b for b in bens if servico_bens.situacao_garantia(b) == garantia]
    return bens


def _chave(bem: Bem, agrupar_por: str) -> tuple[str, str]:
    """Chave de ordenação e rótulo do grupo."""
    sala = bem.localizacao
    if agrupar_por == "andar":
        if sala.andar is None:
            return ("zz", "Sem andar")
        rotulo = "Subsolo" if sala.andar == -1 else "Térreo" if sala.andar == 0 else f"{sala.andar}º andar"
        return (f"{sala.andar + 1:03d}", rotulo)
    if agrupar_por == "sala":
        return (sala.codigo or sala.nome, rotulo_curto(sala))
    if agrupar_por == "setor":
        nome = sala.setor.nome if sala.setor else "Sem setor"
        return (nome.lower(), nome)
    nome = bem.grupo.nome if bem.grupo else "Sem grupo"
    return (nome.lower(), nome)


def painel(sessao: Session, *, agrupar_por: str = "andar", situacao: str | None = None, conservacao: int | None = None, garantia: str | None = None) -> dict:
    hoje = hoje_sao_paulo()
    bens = _bens_do_painel(sessao, situacao, conservacao, garantia)
    aquisicao = atual = Decimal(0)
    grupos: dict[tuple[str, str], dict] = defaultdict(lambda: {"quantidade": 0, "valor": Decimal(0)})
    fora_garantia, pendentes = [], []
    for bem in bens:
        grupo = grupos[_chave(bem, agrupar_por if agrupar_por in AGRUPAMENTOS else "andar")]
        grupo["quantidade"] += 1
        if bem.dados_contabeis_pendentes:
            pendentes.append(bem)
        else:
            valor = servico_bens.valor_efetivo(bem, hoje) or Decimal(0)
            aquisicao += bem.valor_aquisicao or 0
            atual += valor
            grupo["valor"] += valor
        if servico_bens.situacao_garantia(bem, hoje) == "vencida":
            fora_garantia.append(bem)
    em_aberto = sessao.scalar(select(func.count(Movimentacao.id)).where(Movimentacao.status.in_(("pendente", "autorizada")))) or 0
    movs_pendentes = sessao.scalar(select(func.count(Movimentacao.id)).where(Movimentacao.status == "pendente")) or 0
    movs_aprovadas = sessao.scalar(select(func.count(Movimentacao.id)).where(Movimentacao.status == "autorizada")) or 0
    movs_realizadas = sessao.scalar(select(func.count(Movimentacao.id)).where(Movimentacao.status == "concluida")) or 0
    solicitacoes = movs_pendentes \
        + (sessao.scalar(select(func.count(Classificacao.id)).where(Classificacao.status == "pendente")) or 0) \
        + (sessao.scalar(select(func.count(Baixa.id)).where(Baixa.status == "aguardando_aceite")) or 0)
    # Janela de hoje em São Paulo convertida para UTC (para comparar com os campos UTC do banco)
    inicio_hoje = datetime(hoje.year, hoje.month, hoje.day, tzinfo=FUSO_SAO_PAULO)
    inicio_amanha = inicio_hoje + timedelta(days=1)
    bens_cadastrados_hoje = sum(1 for b in bens if inicio_hoje <= b.criado_em < inicio_amanha)
    bens_atualizados_hoje = sum(1 for b in bens if inicio_hoje <= b.atualizado_em < inicio_amanha and not (inicio_hoje <= b.criado_em < inicio_amanha))
    return {
        "indicadores": {
            "total_bens": len(bens), "valor_aquisicao": aquisicao, "valor_atual": atual, "fora_garantia": len(fora_garantia),
            "aguardando_baixa": sum(1 for b in bens if b.situacao in ("inservivel", "extraviado")), "solicitacoes_pendentes": solicitacoes,
            "dados_contabeis_pendentes": len(pendentes), "movimentacoes_em_aberto": em_aberto,
            "bens_cadastrados_hoje": bens_cadastrados_hoje, "bens_atualizados_hoje": bens_atualizados_hoje,
            "movimentacoes_pendentes": movs_pendentes, "movimentacoes_aprovadas": movs_aprovadas, "movimentacoes_realizadas": movs_realizadas,
        },
        "agrupar_por": agrupar_por,
        "grupos": [{"chave": k[0], "rotulo": k[1], **v} for k, v in sorted(grupos.items())],
        "fora_garantia": [linha_garantia(b, hoje) for b in sorted(fora_garantia, key=lambda b: servico_bens.garantia_fim(b) or hoje)],
        "vencendo_90_dias": [linha_garantia(b, hoje) for b in bens if servico_bens.vence_em_90_dias(b, hoje)],
        "contabeis_pendentes": [{"id": b.id, "chapa": b.chapa, "rotulo": b.rotulo, "descricao": b.descricao, "sala": rotulo_curto(b.localizacao)} for b in pendentes],
    }


_ICONE: dict[str, str] = {
    "cadastrou": "📦",
    "atualizou": "✏️",
    "moveu": "📍",
    "mov_solicitada": "🚚",
    "mov_autorizada": "✅",
    "mov_concluida": "🏁",
    "mov_recusada": "❌",
    "classificou": "🔖",
    "lista_inservivel": "🗑️",
    "lista_extraviado": "❓",
    "baixou": "📤",
    "baixa_concluida": "📤",
}

_TITULO: dict[str, str] = {
    "cadastrou": "Bem cadastrado",
    "atualizou": "Bem atualizado",
    "moveu": "Bem movimentado",
    "mov_solicitada": "Movimentação solicitada",
    "mov_autorizada": "Movimentação autorizada",
    "mov_concluida": "Movimentação concluída",
    "mov_recusada": "Movimentação recusada",
    "classificou": "Bem classificado",
    "lista_inservivel": "Lista de inservíveis criada",
    "lista_extraviado": "Lista de extraviados criada",
    "baixou": "Bem baixado",
    "baixa_concluida": "Baixa concluída",
}


def _item(tipo: str, **kw) -> dict:
    return {"tipo": tipo, "icone": _ICONE[tipo], "titulo": _TITULO[tipo], **kw}


def feed(sessao: Session, *, dias: int = 30, limite: int = 80) -> list[dict]:
    """Feed de acontecimentos do patrimônio — últimos `dias` dias, mais recentes primeiro."""
    # Corte temporal
    corte = datetime.now(timezone.utc) - timedelta(days=dias)
    itens: list[dict] = []

    # ── 1. Eventos de bens (bem a bem) ───────────────────────────────────────
    # Tipos relevantes para o feed; 'alterou' é agrupado por bem+hora para evitar ruído
    TIPOS_EVENTO = ("cadastrou", "moveu", "classificou", "baixou")
    rows = sessao.execute(
        select(EventoPatrimonio, Bem.chapa, Bem.descricao.label("bem_desc"), GrupoMaterial.nome.label("grupo_nome"))
        .join(Bem, Bem.id == EventoPatrimonio.bem_id)
        .outerjoin(GrupoMaterial, GrupoMaterial.id == Bem.grupo_id)
        .where(EventoPatrimonio.tipo.in_(TIPOS_EVENTO), EventoPatrimonio.ocorrido_em >= corte)
        .order_by(EventoPatrimonio.ocorrido_em.desc())
        .limit(limite)
    ).all()

    for ev, chapa, bem_desc, grupo_nome in rows:
        tipo_feed = "moveu" if ev.tipo == "moveu" else ("classificou" if ev.tipo == "classificou" else ("baixou" if ev.tipo == "baixou" else "cadastrou"))
        itens.append(_item(
            tipo_feed,
            id=str(ev.id),
            descricao=ev.texto or "",
            bem_id=ev.bem_id,
            bem_chapa=chapa,
            bem_descricao=bem_desc,
            bem_grupo=grupo_nome,
            processo_id=None,
            autor_nome=ev.autor_nome or "—",
            ocorrido_em=ev.ocorrido_em,
        ))

    # Eventos 'alterou' — deduplica por (bem_id, hora) em Python para evitar ruído
    alteracoes_rows = sessao.execute(
        select(EventoPatrimonio, Bem.chapa, Bem.descricao.label("bem_desc"), GrupoMaterial.nome.label("grupo_nome"))
        .join(Bem, Bem.id == EventoPatrimonio.bem_id)
        .outerjoin(GrupoMaterial, GrupoMaterial.id == Bem.grupo_id)
        .where(EventoPatrimonio.tipo == "alterou", EventoPatrimonio.ocorrido_em >= corte)
        .order_by(EventoPatrimonio.ocorrido_em.desc())
        .limit(limite * 8)
    ).all()

    vistos_alt: set[tuple] = set()
    for ev, chapa, bem_desc, grupo_nome in alteracoes_rows:
        hora = ev.ocorrido_em.replace(minute=0, second=0, microsecond=0)
        chave_alt = (ev.bem_id, hora)
        if chave_alt in vistos_alt:
            continue
        vistos_alt.add(chave_alt)
        itens.append(_item(
            "atualizou",
            id=f"alt-{ev.bem_id}-{hora.isoformat()}",
            descricao="",
            bem_id=ev.bem_id,
            bem_chapa=chapa,
            bem_descricao=bem_desc,
            bem_grupo=grupo_nome,
            processo_id=None,
            autor_nome=ev.autor_nome or "—",
            ocorrido_em=ev.ocorrido_em,
        ))

    # ── 2. Movimentações (ciclo de vida do processo) ─────────────────────────
    movs = sessao.execute(
        select(Movimentacao, Localizacao.nome.label("destino_nome"), Usuario.nome_completo.label("solicitante_nome"))
        .join(Localizacao, Localizacao.id == Movimentacao.destino_id)
        .outerjoin(Usuario, Usuario.id == Movimentacao.solicitante_id)
        .where(Movimentacao.solicitada_em >= corte)
        .order_by(Movimentacao.solicitada_em.desc())
        .limit(limite)
    ).all()

    decidido_por: dict = {}
    if movs:
        ids_mov = [m.Movimentacao.id for m in movs]
        rows_dec = sessao.execute(
            select(Movimentacao.id, Usuario.nome_completo)
            .outerjoin(Usuario, Usuario.id == Movimentacao.decidido_por_id)
            .where(Movimentacao.id.in_(ids_mov))
        ).all()
        decidido_por = {r.id: r.nome_completo for r in rows_dec}

    for row in movs:
        m = row.Movimentacao
        qtd = len(m.itens) if m.itens else 0
        desc_base = f"{qtd} bem(ns) → {row.destino_nome}"

        # Solicitada
        itens.append(_item(
            "mov_solicitada",
            id=f"movs-{m.id}",
            descricao=desc_base,
            bem_id=None, bem_chapa=None, bem_descricao=None, bem_grupo=None,
            processo_id=m.id,
            autor_nome=row.solicitante_nome or "—",
            ocorrido_em=m.solicitada_em,
        ))
        # Autorizada / recusada / concluída
        if m.decidido_em:
            tipo_dec = "mov_autorizada" if m.status == "autorizada" else ("mov_recusada" if m.status == "recusada" else "mov_concluida")
            itens.append(_item(
                tipo_dec,
                id=f"movd-{m.id}",
                descricao=desc_base,
                bem_id=None, bem_chapa=None, bem_descricao=None, bem_grupo=None,
                processo_id=m.id,
                autor_nome=decidido_por.get(m.id) or "—",
                ocorrido_em=m.decidido_em,
            ))
        if m.concluida_em and m.status == "concluida":
            itens.append(_item(
                "mov_concluida",
                id=f"movc-{m.id}",
                descricao=desc_base,
                bem_id=None, bem_chapa=None, bem_descricao=None, bem_grupo=None,
                processo_id=m.id,
                autor_nome=row.solicitante_nome or "—",
                ocorrido_em=m.concluida_em,
            ))

    # ── 3. Listas de classificação (inservíveis / extraviados) ───────────────
    classifs = sessao.execute(
        select(Classificacao, Usuario.nome_completo.label("solicitante_nome"))
        .outerjoin(Usuario, Usuario.id == Classificacao.solicitante_id)
        .where(Classificacao.criada_em >= corte, Classificacao.status != "rascunho")
        .order_by(Classificacao.criada_em.desc())
        .limit(50)
    ).all()

    for row in classifs:
        c = row.Classificacao
        qtd = len(c.itens) if c.itens else 0
        tipo_feed = "lista_inservivel" if c.tipo == "inservivel" else "lista_extraviado"
        itens.append(_item(
            tipo_feed,
            id=f"cls-{c.id}",
            descricao=f"Lista #{c.numero} — {qtd} bem(ns)",
            bem_id=None, bem_chapa=None, bem_descricao=None, bem_grupo=None,
            processo_id=c.id,
            autor_nome=row.solicitante_nome or "—",
            ocorrido_em=c.criada_em,
        ))

    # ── 4. Baixas concluídas ─────────────────────────────────────────────────
    baixas = sessao.execute(
        select(Baixa, Usuario.nome_completo.label("solicitante_nome"))
        .outerjoin(Usuario, Usuario.id == Baixa.solicitante_id)
        .where(Baixa.criada_em >= corte, Baixa.status == "concluida")
        .order_by(Baixa.criada_em.desc())
        .limit(30)
    ).all()

    for row in baixas:
        b = row.Baixa
        qtd = len(b.itens) if b.itens else 0
        itens.append(_item(
            "baixa_concluida",
            id=f"baixa-{b.id}",
            descricao=f"Baixa #{b.numero} — {qtd} bem(ns)",
            bem_id=None, bem_chapa=None, bem_descricao=None, bem_grupo=None,
            processo_id=b.id,
            autor_nome=row.solicitante_nome or "—",
            ocorrido_em=b.decidido_em or b.criada_em,
        ))

    # Ordena por data desc e limita
    itens.sort(key=lambda x: x["ocorrido_em"], reverse=True)
    return itens[:limite]


def linha_garantia(bem: Bem, hoje) -> dict:
    fim = servico_bens.garantia_fim(bem)
    return {"id": bem.id, "chapa": bem.chapa, "rotulo": bem.rotulo, "descricao": bem.descricao, "sala": rotulo_curto(bem.localizacao), "fim_garantia": fim,
            "dias": (fim - hoje).days if fim else None, "vence_em_90_dias": servico_bens.vence_em_90_dias(bem, hoje)}


def bens_do_grupo(sessao: Session, agrupar_por: str, chave: str, **filtros) -> list[Bem]:
    """Lista dos bens de uma barra do gráfico (clique no grupo)."""
    bens = _bens_do_painel(sessao, filtros.get("situacao"), filtros.get("conservacao"), filtros.get("garantia"))
    return [b for b in bens if _chave(b, agrupar_por)[0] == chave]
