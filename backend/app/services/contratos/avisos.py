# Criado por José Eduardo Santana Martins
# Este arquivo serve para gerar os avisos automáticos dos contratos na caixa de notificações.
"""Avisos automáticos do módulo de contratos (caixa de notificações).

Cada função é chamada no ponto do fluxo em que o evento acontece, antes do commit da operação: o aviso é
gravado na mesma transação. As chaves impedem avisos repetidos; os de pendência são encerrados quando a
ação é feita (sem exigir ciência). Os e-mails automáticos já existentes (diário, medição, NF, retenção)
continuam como estão; a caixa é um canal a mais.

Chaves:
- `diario:{ocorrencia}`, `medicao:{competencia}:{AAAAMMDDHHMMSS}`: informativos à equipe;
- `retencao:{competencia}`: pendência do Financeiro, encerrada ao salvar a retenção;
- `finais:{competencia}`: pendência da equipe (CADIN e checklist), encerrada ao gerar o consolidado;
- `prorrogacao:{id}`, `reajuste:{id}`, `alteracao:{id}`: informativos à equipe;
- `ob-sigeo:{competencia}:{codigo da OB}`: pendência da equipe, uma por OB sugerida pela conferência do SIGEO (a mesma OB
  nunca avisa de novo); encerrada quando a competência recebe a OB (`ob_concluida`);
- `ob-sigeo-resumo:{contrato}:{AAAAMMDD}`: resumo diário à equipe das OBs que continuam para conferir; o do dia anterior é encerrado;
- `atraso:{competencia}` e `vencimento:{contrato}:{AAAAMMDD}:{marco}`: gerados pelos lembretes diários
  (`app.tarefas.notificacoes`), encerrados ao concluir a medição e ao registrar a prorrogação.
"""

from sqlalchemy.orm import Session

from app.services.tarefas.descricao import texto_da_descricao
from app.core.banco import agora_utc
from app.models.contratos import Competencia, Contrato
from app.models.usuario import Usuario
from app.services import notificacoes


def ids_da_equipe(contrato: Contrato) -> list[int]:
    """Usuários da equipe vigente do contrato."""
    from app.services.contratos.servico_contratos import designacoes_vigentes

    return [d.usuario_id for d in designacoes_vigentes(contrato)]


def _identificacao(contrato: Contrato) -> str:
    return f"Contrato {contrato.numero}" + (f" – {contrato.apelido}" if contrato.apelido else "")


def _rota_competencia(contrato: Contrato, competencia: Competencia, etapa: str | None = None) -> str:
    return f"/contratos/{contrato.id}/execucao/{competencia.identificador}" + (f"?etapa={etapa}" if etapa else "")


def avisar_equipe(sessao: Session, contrato: Contrato, assunto: str, corpo: str, *, chave: str, link: str,
                  categoria: str = "comunicado", prioridade: str = "normal", autor: Usuario | None = None, evento: str) -> None:
    """Aviso à equipe vigente (menos o autor da ação)."""
    notificacoes.notificar(sessao, ids_da_equipe(contrato), assunto, corpo, chave=chave, categoria=categoria, prioridade=prioridade,
                                link=link, contrato_id=contrato.id, autor=autor, evento=evento)


def ocorrencia_registrada(sessao: Session, contrato: Contrato, ocorrencia, autor: Usuario) -> None:
    glosa = " (com glosa)" if ocorrencia.possui_glosa else ""
    avisar_equipe(
        sessao, contrato, f"{_identificacao(contrato)}: nova ocorrência no diário de bordo{glosa}",
        f"{ocorrencia.registrada_por_nome} registrou uma ocorrência em {ocorrencia.data_ocorrencia:%d/%m/%Y}{glosa}:\n\n{texto_da_descricao(ocorrencia.descricao)}",
        chave=f"diario:{ocorrencia.id}", link=f"/contratos/{contrato.id}?aba=diario",
        prioridade="alta" if ocorrencia.possui_glosa else "normal", autor=autor, evento="contratos.ocorrencia_diario")


def _sem_aviso(competencia: Competencia) -> bool:
    """Competência retroativa (anterior ao corte de alertas): não gera avisos na caixa de notificações."""
    from app.services.contratos.servico_competencias import anterior_ao_corte

    return anterior_ao_corte(competencia)


def medicao_concluida(sessao: Session, contrato: Contrato, competencia: Competencia, autor: Usuario) -> None:
    """Informativo à equipe; encerra o aviso de medição atrasada, se houver."""
    notificacoes.encerrar(sessao, chave=f"atraso:{competencia.id}")
    if _sem_aviso(competencia):
        return
    avisar_equipe(
        sessao, contrato, f"{_identificacao(contrato)}: medição de {competencia.numero_competencia} concluída",
        f"{autor.nome_completo or autor.login} concluiu a medição da competência {competencia.numero_competencia}. "
        "A próxima etapa já está liberada.",
        chave=f"medicao:{competencia.id}:{agora_utc():%Y%m%d%H%M%S}", link=_rota_competencia(contrato, competencia), autor=autor, evento="contratos.medicao_concluida")


def medicao_adicional_incluida(sessao: Session, contrato: Contrato, competencia: Competencia, autor: Usuario) -> None:
    """Informativo à equipe: foi incluída uma nova medição (e pagamento) em uma competência, com a justificativa."""
    avisar_equipe(
        sessao, contrato, f"{_identificacao(contrato)}: nova medição incluída ({competencia.numero_competencia})",
        f"{autor.nome_completo or autor.login} incluiu a {competencia.numero_competencia} no contrato. Justificativa: {competencia.adicional_justificativa}",
        chave=f"medicao-adicional:{competencia.id}", link=_rota_competencia(contrato, competencia), autor=autor, evento="contratos.medicao_adicional")


def nota_fiscal_juntada(sessao: Session, contrato: Contrato, competencia: Competencia, autor: Usuario) -> None:
    """Pendência do Financeiro: conferir a retenção de tributos (encerrada em `retencao_conferida`); encerra a pendência da recusa, se houver."""
    from app.services.contratos.servico_retencao import usuarios_financeiro

    for recusa in competencia.recusas:
        notificacoes.encerrar(sessao, chave=f"recusa-nf:{competencia.id}:{recusa.ordem}")
    if _sem_aviso(competencia):
        return

    notificacoes.notificar(
        sessao, [u.id for u in usuarios_financeiro(sessao)],
        f"{_identificacao(contrato)}: conferir retenção de tributos ({competencia.numero_competencia})",
        f"A nota fiscal da competência {competencia.numero_competencia} foi juntada por {autor.nome_completo or autor.login}. "
        "Confira a tributação e as retenções na etapa \"Retenção de tributos\".",
        chave=f"retencao:{competencia.id}", categoria="pendencia", prioridade="alta",
        link=_rota_competencia(contrato, competencia, "retencao"), contrato_id=contrato.id, autor=autor, evento="contratos.conferir_retencao")


def nota_recusada(sessao: Session, contrato: Contrato, competencia: Competencia, recusa, autor: Usuario) -> None:
    """Encerra a pendência do Financeiro e avisa a equipe (pendência) de que a nota foi recusada e outra deve ser juntada."""
    notificacoes.encerrar(sessao, chave=f"retencao:{competencia.id}")
    avisar_equipe(
        sessao, contrato, f"{_identificacao(contrato)}: nota fiscal recusada ({competencia.numero_competencia})",
        f"{recusa.recusada_por_nome} recusou a nota fiscal da competência {competencia.numero_competencia} (recusa nº {recusa.ordem}). "
        f"Justificativa: {recusa.justificativa}\n\nJunte outra nota fiscal na etapa \"Nota fiscal\".",
        chave=f"recusa-nf:{competencia.id}:{recusa.ordem}", link=_rota_competencia(contrato, competencia, "nota_fiscal"), categoria="pendencia",
        prioridade="alta", autor=autor, evento="contratos.nota_recusada")


def retencao_conferida(sessao: Session, contrato: Contrato, competencia: Competencia, autor: Usuario) -> None:
    """Encerra a pendência do Financeiro e avisa a equipe do que falta (encerrado ao gerar o consolidado)."""
    notificacoes.encerrar(sessao, chave=f"retencao:{competencia.id}")
    from app.services.contratos.servico_competencias import etapas_abertas

    faltam = [e for e in etapas_abertas(competencia) if e in ("cadin", "checklist")]
    if "checklist" in faltam:
        faltam.append("cadin")  # o CADIN só abre depois do checklist
    texto_faltam = " e ".join({"cadin": "CADIN", "checklist": "checklist"}[e] for e in faltam)
    avisar_equipe(
        sessao, contrato, f"{_identificacao(contrato)}: retenção conferida ({competencia.numero_competencia})",
        f"{autor.nome_completo or autor.login} conferiu a retenção de tributos da competência {competencia.numero_competencia}."
        + (f" Falta concluir: {texto_faltam}; depois, gere o documento consolidado." if faltam else " Já é possível gerar o documento consolidado."),
        chave=f"finais:{competencia.id}", link=_rota_competencia(contrato, competencia), categoria="pendencia", autor=autor, evento="contratos.retencao_conferida")


def consolidado_gerado(sessao: Session, competencia: Competencia) -> None:
    notificacoes.encerrar(sessao, chave=f"finais:{competencia.id}")


def alteracao_concluida(sessao: Session, contrato: Contrato, tipo: str, registro_id, descricao: str, autor: Usuario) -> None:
    """Prorrogação, reajuste ou aditamento/supressão concluídos: informativo à equipe.

    A prorrogação encerra os avisos de vencimento da vigência anterior.
    """
    if tipo == "prorrogacao":
        notificacoes.encerrar(sessao, prefixo=f"vencimento:{contrato.id}:")
    avisar_equipe(
        sessao, contrato, f"{_identificacao(contrato)}: {descricao}",
        f"{autor.nome_completo or autor.login} concluiu: {descricao}.", chave=f"{tipo}:{registro_id}",
        link=f"/contratos/{contrato.id}", autor=autor, evento="contratos.alteracao_concluida")


def _moeda(valor) -> str:
    """R$ 1.234,56 (padrão brasileiro) a partir do texto ou número gravado na sugestão."""
    from decimal import Decimal

    return "R$ " + f"{Decimal(str(valor)):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def ob_para_conferir(sessao: Session, contrato: Contrato, competencia: Competencia, sugeridas: list[dict]) -> bool:
    """Pendência da equipe: a conferência do SIGEO achou OB(s) que podem ser desta competência e não pôde juntar sozinha.

    Um aviso por OB (chave com o código): se a mesma OB continua pendente no dia seguinte, não repete; se surgir outra, avisa de novo.
    Competência anterior ao corte de alertas (retroativa) não avisa. Devolve True se algum aviso novo saiu (o resumo diário pula essa competência).
    """
    if _sem_aviso(competencia) or not sugeridas:
        return False
    novo = False
    for ob in sugeridas:
        aviso = notificacoes.notificar(
            sessao, ids_da_equipe(contrato),
            f"{_identificacao(contrato)}: OB do SIGEO para conferir ({competencia.numero_competencia})",
            f"O SIGEO tem uma OB que pode ser da competência {competencia.numero_competencia}: {ob['numero']}, {_moeda(ob['valor'])}, "
            f"lançada em {ob['lancamento'][8:10]}/{ob['lancamento'][5:7]}/{ob['lancamento'][:4]} (\"{ob.get('descricao', '')}\").\n\n"
            f"Motivo: {competencia.ob_sigeo_pendencia}\n\nConfira e, se for dela, junte com um clique na etapa \"Ordem Bancária\".",
            chave=f"ob-sigeo:{competencia.id}:{ob['codigo']}", categoria="pendencia", prioridade="alta",
            link=_rota_competencia(contrato, competencia, "ordem_bancaria"), contrato_id=contrato.id, evento="contratos.ob_para_conferir")
        novo = novo or aviso is not None
    return novo


def resumo_obs_para_conferir(sessao: Session, contrato: Contrato, competencias: list[Competencia], dia) -> None:
    """Resumo diário à equipe: as competências do contrato que continuam com OB para conferir (encerra o resumo do dia anterior)."""
    notificacoes.encerrar(sessao, prefixo=f"ob-sigeo-resumo:{contrato.id}:")
    competencias = [c for c in competencias if not _sem_aviso(c)]
    if not competencias:
        return
    linhas = []
    for c in competencias:
        obs = ", ".join(f"{o['numero']} ({_moeda(o['valor'])})" for o in c.ob_sigeo_sugestoes or []) or "veja o motivo na etapa"
        linhas.append(f"- {c.numero_competencia}: {obs}")
    avisar_equipe(
        sessao, contrato, f"{_identificacao(contrato)}: {len(competencias)} competência(s) com OB do SIGEO para conferir",
        "Estas competências continuam esperando a conferência da OB achada no SIGEO:\n\n" + "\n".join(linhas)
        + "\n\nAbra a etapa \"Ordem Bancária\" de cada uma, confira e junte a OB com um clique.",
        chave=f"ob-sigeo-resumo:{contrato.id}:{dia:%Y%m%d}", link=_rota_competencia(contrato, competencias[0], "ordem_bancaria"),
        categoria="pendencia", evento="contratos.ob_para_conferir_resumo")


def ob_concluida(sessao: Session, competencia: Competencia) -> None:
    """A competência recebeu a OB (anexada, achada no SIGEO ou juntada pela sugestão): encerra os avisos de OB para conferir dela."""
    notificacoes.encerrar(sessao, prefixo=f"ob-sigeo:{competencia.id}:")
