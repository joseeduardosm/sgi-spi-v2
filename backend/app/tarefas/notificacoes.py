# Criado por José Eduardo Santana Martins
# Este arquivo serve para executar as tarefas agendadas das notificações (fila de e-mails e lembretes diários).
"""Tarefas agendadas das notificações.

Uso (pelos timers do systemd, ou à mão para testar):
    backend/.venv/bin/python -m app.tarefas.notificacoes despachar   # a cada 2 minutos
    backend/.venv/bin/python -m app.tarefas.notificacoes lembretes   # todo dia às 07:00

- **despachar:** gera os avisos das notícias agendadas que acabaram de aparecer no portal e envia por e-mail os avisos
  automáticos marcados para e-mail (ex.: designação na equipe,
  vencimento), entregues nos últimos 2 dias e ainda não enviados. As mensagens avulsas saem na hora.
- **lembretes:** gera na caixa (e por e-mail) os avisos de vencimento do contrato (90, 60 e 30 dias),
  de competência com medição atrasada e o lembrete de ciência pendente. No Módulo RH, marca como gozados os afastamentos aprovados que terminaram
  e lembra o aprovador de pedidos parados há 3 dias. Tudo idempotente: rodar de novo no mesmo dia não repete avisos.
"""

import logging
import sys
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.banco import FabricaSessao, agora_utc
from app.models.auditoria import RegistroAuditoria
from app.models.contratos import Competencia, Contrato
from app.models.notificacao import EntregaNotificacao, Notificacao
from app.models.usuario import Usuario
from app.services import notificacoes
from app.services.notificacoes import despacho, navegador
from app.services.contratos import servico_parametros
from app.services.contratos.servico_competencias import anterior_ao_corte
from app.services.servico_auditoria import auditar

log = logging.getLogger("sgi_spi.notificacoes")

MARCOS_VENCIMENTO = (30, 60, 90)
DIAS_LEMBRETE_CIENCIA = 3


def despachar_pendentes(sessao: Session) -> int:
    """Rede de segurança do despacho: envia (e-mail imediato e navegador) o que ficou pendente nos últimos 2 dias."""
    return despacho.despachar_pendentes(sessao)


def _avisar_vencimentos(sessao: Session, contratos: list[Contrato], dia: date) -> int:
    from app.services.contratos import avisos
    from app.services.contratos.servico_contratos import situacao

    gerados = 0
    for contrato in contratos:
        if situacao(contrato) not in ("ativo", "a_vencer"):
            continue
        dias = (contrato.data_fim - dia).days
        marco = next((m for m in MARCOS_VENCIMENTO if dias <= m), None)
        if marco is None or dias < 0:
            continue
        mensagem = notificacoes.notificar(
            sessao, avisos.ids_da_equipe(contrato),
            f"Contrato {contrato.numero} vence em {dias} dia(s) ({contrato.data_fim:%d/%m/%Y})",
            f"A vigência atual do contrato {contrato.numero}" + (f" – {contrato.apelido}" if contrato.apelido else "")
            + f" termina em {contrato.data_fim:%d/%m/%Y}. Verifique a prorrogação ou a nova contratação.",
            # A data de fim entra na chave: depois de uma prorrogação, os marcos valem de novo
            chave=f"vencimento:{contrato.id}:{contrato.data_fim:%Y%m%d}:{marco}", categoria="prazo",
            prioridade="alta" if marco == 30 else "normal", link=f"/contratos/{contrato.id}/prorrogacao", contrato_id=contrato.id, evento="contratos.vencimento_contrato")
        gerados += bool(mensagem)
    return gerados


def _avisar_atrasos(sessao: Session, contratos: list[Contrato], dia: date) -> int:
    from app.services.contratos import avisos

    gerados = 0
    for contrato in contratos:
        for competencia in contrato.competencias:
            if competencia.tipo != "regular" or competencia.medicao_concluida_em is not None or anterior_ao_corte(competencia):
                continue
            if (dia - competencia.periodo_fim).days <= servico_parametros.valor("dias_atraso"):
                continue
            mensagem = notificacoes.notificar(
                sessao, avisos.ids_da_equipe(contrato),
                f"Contrato {contrato.numero}: medição de {competencia.numero_competencia} atrasada",
                f"O período da competência {competencia.numero_competencia} terminou em {competencia.periodo_fim:%d/%m/%Y} "
                f"e a medição ainda não foi concluída.",
                chave=f"atraso:{competencia.id}", categoria="pendencia", prioridade="alta",
                link=f"/contratos/{contrato.id}/execucao/{competencia.identificador}", contrato_id=contrato.id, evento="contratos.medicao_atrasada")
            gerados += bool(mensagem)
    return gerados


def _avisar_pos_assinatura(sessao: Session, contratos: list[Contrato], dia: date) -> int:
    """Prorrogações assinadas: um aviso do prazo do PNCP perto de vencer, outro quando vence, e um da garantia sem comprovação (cada um uma vez só)."""
    from app.services import calendario_util
    from app.services.contratos import avisos, servico_pos_assinatura

    feriados = calendario_util.feriados_cadastrados(sessao)
    aviso = servico_parametros.valor("aviso_pncp_dias_uteis")
    gerados = 0
    for contrato in contratos:
        for p in contrato.prorrogacoes:
            situacao, restantes = servico_pos_assinatura.situacao_pncp(sessao, p, dia, feriados)
            if situacao == "vencido" or (situacao == "no_prazo" and restantes is not None and restantes <= aviso):
                vencido = situacao == "vencido"
                mensagem = notificacoes.notificar(
                    sessao, avisos.ids_da_equipe(contrato),
                    f"Contrato {contrato.numero}: " + (f"prazo do PNCP venceu em {p.pncp_prazo_ate:%d/%m/%Y}" if vencido else f"faltam {restantes} dia(s) útil(eis) para divulgar o aditivo no PNCP"),
                    f"A divulgação do termo aditivo da prorrogação no PNCP é condição de eficácia e deve ocorrer até {p.pncp_prazo_ate:%d/%m/%Y}. Registre a publicação na tela da prorrogação.",
                    chave=f"pncp:{p.id}:{'vencido' if vencido else 'aviso'}", categoria="prazo",
                    prioridade="alta", link=f"/contratos/{contrato.id}/prorrogacao", contrato_id=contrato.id, evento="contratos.pncp_prazo")
                gerados += bool(mensagem)
            if contrato.exige_garantia and p.garantia_comprovada_em is None and calendario_util.uteis_entre(p.assinada_em, dia, feriados) >= aviso:
                mensagem = notificacoes.notificar(
                    sessao, avisos.ids_da_equipe(contrato), f"Contrato {contrato.numero}: garantia da prorrogação sem comprovação",
                    f"O termo aditivo foi assinado em {p.assinada_em:%d/%m/%Y} e a comprovação da renovação da garantia ainda não foi registrada. Registre-a e envie os dados à DOF.",
                    chave=f"garantia:{p.id}", categoria="pendencia", prioridade="alta", link=f"/contratos/{contrato.id}/prorrogacao",
                    contrato_id=contrato.id, evento="contratos.garantia_pendente")
                gerados += bool(mensagem)
    return gerados


def _lembrar_ciencias(sessao: Session, dia: date) -> int:
    """Mensagens de prioridade alta/crítica sem ciência há exatamente 3 dias: um lembrete por e-mail."""
    entregas = sessao.scalars(
        select(EntregaNotificacao).join(Notificacao)
        .where(Notificacao.prioridade.in_(("alta", "critica")), EntregaNotificacao.ciente_em.is_(None), EntregaNotificacao.encerrada_em.is_(None))
        .options(selectinload(EntregaNotificacao.notificacao))
    )
    enviados = 0
    for entrega in entregas:
        if entrega.entregue_em.date() != dia - timedelta(days=DIAS_LEMBRETE_CIENCIA):
            continue
        # Só sai para quem ligou o e-mail do evento "Lembrete de ciência pendente" nas Preferências
        if despacho.enviar_lembrete_ciencia(sessao, entrega):
            enviados += 1
    return enviados


def gerar_lembretes(sessao: Session, dia: date | None = None) -> dict[str, int]:
    """Lembretes do dia. `dia` padrão: hoje em São Paulo."""
    from app.services.contratos.servico_contratos import hoje

    dia = dia or hoje()
    contratos = list(sessao.scalars(select(Contrato).options(
        selectinload(Contrato.equipe), selectinload(Contrato.competencias).selectinload(Competencia.itens), selectinload(Contrato.prorrogacoes),
    )))
    resultado = {"vencimentos": _avisar_vencimentos(sessao, contratos, dia), "atrasos": _avisar_atrasos(sessao, contratos, dia),
                 "pos_assinatura": _avisar_pos_assinatura(sessao, contratos, dia)}
    sessao.commit()
    resultado["despachados"] = despachar_pendentes(sessao)
    resultado["lembretes_ciencia"] = _lembrar_ciencias(sessao, dia)
    # Módulo RH: afastamentos aprovados que terminaram viram "gozado"; pedidos parados há 3 dias geram lembrete
    from app.services.rh import servico_afastamentos

    resultado["rh_gozados"] = servico_afastamentos.marcar_gozados(sessao, dia)
    # Férias: novos períodos aquisitivos (crédito), expirações e avisos de saldo prestes a expirar
    from app.services.rh import servico_periodos

    resultado["rh_periodos"] = servico_periodos.processar(sessao, dia)
    resultado["rh_lembretes"] = servico_afastamentos.lembrar_pendentes(sessao, dia)
    resultado["rh_boas_vindas"] = servico_afastamentos.dar_boas_vindas(sessao, dia)
    # Virada das competências dos contratos: cria as tarefas de cada etapa e corrige as que divergem do módulo Contratos
    from app.services.contratos import servico_tarefas_contratos

    virada = servico_tarefas_contratos.sincronizar_todas(sessao, dia)
    resultado["contratos_tarefas_criadas"], resultado["contratos_tarefas_atualizadas"] = virada.criadas, virada.atualizadas
    resultado["contratos_tarefas_erros"] = len(virada.erros)
    # Módulo Tarefas: vence amanhã, atrasadas e validação parada há 2+ dias
    from app.services.tarefas import servico_tarefas

    resultado["tarefas"] = servico_tarefas.lembrar(sessao, dia)
    # Tarefas recorrentes: cria as ocorrências cuja data chegou
    from app.services.tarefas import servico_recorrencias

    resultado["tarefas_recorrentes"] = servico_recorrencias.gerar_ocorrencias(sessao, dia)
    # Atividades agendadas das tarefas: as de hoje e as atrasadas
    from app.services.tarefas import servico_atividades

    resultado["tarefas_atividades"] = servico_atividades.lembrar(sessao, dia)
    # Status das equipes: lembrete semanal (segunda-feira) à liderança
    from app.services.tarefas import servico_marcos

    resultado["tarefas_lembrete_status"] = servico_marcos.lembrar(sessao, dia)
    # Protocolo: reservas sem documento há alguns dias
    from app.services import servico_protocolo

    resultado["protocolo"] = servico_protocolo.lembrar_reservas(sessao, dia)
    # Reserva de Espaços: lembrete um dia antes das reservas deferidas
    from app.services import servico_reserva_espacos

    resultado["reserva_espacos"] = servico_reserva_espacos.lembrar(sessao, dia)
    # Contratações: revisões e propostas sem resposta
    from app.services.contratacoes import conferencia

    resultado["contratacoes"] = conferencia.lembrar_revisoes_paradas(sessao, dia)
    resultado["resumos_enviados"] = despacho.enviar_resumos(sessao)
    resultado["inscricoes_navegador_limpas"] = navegador.limpar_inscricoes(sessao)
    # RDMs em aprovação com etapas expiradas: revoga automaticamente
    from app.models.tarefas import Tarefa
    from app.services.tarefas import servico_rdm as _servico_rdm
    from app.services.contratos.servico_tarefas_contratos import usuario_sistema as _usuario_sistema

    sistema = _usuario_sistema(sessao)
    if sistema:
        tarefas_em_aprovacao = list(sessao.scalars(select(Tarefa).where(Tarefa.status == "em_aprovacao")))
        rdms_revogadas = sum(
            1 for t in tarefas_em_aprovacao
            if _servico_rdm.verificar_e_revogar_rdm_expirada(sessao, sistema, t)
        )
        resultado["rdms_expiradas_revogadas"] = rdms_revogadas
    # Chamados com retorno agendado que já chegaram: retoma automaticamente
    from app.models.chamados import Chamado, STATUS_PENDENTE
    from app.services.chamados import acoes as _acoes_chamados
    from app.core.banco import agora_utc as _agora_utc

    agora = _agora_utc()
    chamados_agendados = list(sessao.scalars(
        select(Chamado).where(
            Chamado.tipo_pendencia == "retorno_agendado",
            Chamado.retorno_agendado_em <= agora,
            Chamado.status_base == STATUS_PENDENTE,
        )
    ))
    from app.services.chamados.servico import retomar_relogio

    for c in chamados_agendados:
        # Mesma retomada do botão "Retomar": soma o tempo útil parado, empurra o prazo e volta ao status de antes do pendente
        retomar_relogio(sessao, c, agora)
        c.tipo_pendencia = None
        c.retorno_agendado_em = None
        c.versao += 1
        from app.models.chamados import AcompanhamentoChamado
        c.acompanhamentos.append(AcompanhamentoChamado(autor_id=None, texto="Atendimento retomado pelo retorno agendado.", automatico=True, criado_em=agora))
        if c.responsavel_id:
            from app.services import notificacoes as _notif
            _notif.notificar(sessao, [c.responsavel_id], f"Chamado #{c.numero} voltou para atendimento",
                             f"O retorno agendado foi atingido. O chamado \"{c.titulo}\" voltou para "
                             f"{ {'novo': 'Novo', 'em_aprovacao': 'Em aprovação'}.get(c.status_base, 'Em atendimento')}.",
                             chave=f"retorno_agendado:{c.id}:{c.versao}", categoria="prazo", link=f"/chamados/{c.numero}",
                             evento="chamados.retorno_agendado")
    resultado["chamados_retorno_agendado"] = len(chamados_agendados)
    sessao.commit()
    return resultado


def main(argumentos: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    comando = argumentos[0] if argumentos else ""
    with FabricaSessao() as sessao:
        if comando == "despachar":
            # Notícias agendadas que acabaram de aparecer no portal: gera os avisos antes de enviar a fila de e-mails
            from app.services.noticias.servico_noticias import processar_publicacoes
            log.info("Avisos de notícias publicadas: %s", processar_publicacoes(sessao))
            log.info("Notificações despachadas: %s", despachar_pendentes(sessao))
            # E-mails de changelog agendados que já chegaram na hora
            from app.services import servico_changelog
            log.info("Changelog agendado enviado: %s", servico_changelog.processar_agendados(sessao))
        elif comando == "lembretes":
            log.info("Lembretes: %s", gerar_lembretes(sessao))
        else:
            print(__doc__)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
