# Criado por José Eduardo Santana Martins
# Este arquivo serve para a RDM (Requisição de Mudança) das tarefas: rascunho, envio com número do Protocolo, aprovação com PDF e e-mail, reprovação.
"""RDM digital das tarefas (decisões do usuário, 06/11/2026 + Em Aprovação 25/11/2026).

| Situação da tarefa | Ação | Quem | Efeito |
|---|---|---|---|
| Em aprovação | salvar rascunho / **enviar** | responsáveis (e liderança) | Enviar reserva o número no Protocolo (tipo "RDM SGI", só na 1ª vez), RDM **pendente**; tarefa permanece em Em aprovação |
| Em aprovação, RDM pendente | **aprovar** | liderança | RDM **aprovada**; tarefa vai a Em andamento; PDF anexado; e-mail com o PDF |
| Em aprovação, RDM pendente | **reprovar** (motivo) | liderança | RDM **reprovada**, sem PDF; tarefa volta a Não iniciado (a_fazer) |
| Em andamento (legado) | salvar rascunho / **enviar** | responsáveis (e liderança) | Mesmo fluxo anterior: tarefa vai a Em validação |
| Em validação, RDM pendente | **aprovar** | liderança | RDM **aprovada**; tarefa volta a Em andamento |
| Em validação, RDM pendente | **reprovar** (motivo) | liderança | RDM **reprovada**; tarefa volta a Em andamento |
| Tarefa concluída | — | — | RDM aprovada vira **concluída** |

Uma RDM por tarefa; só tarefa com equipe. Com a RDM pendente, a validação mostra só aprovar/reprovar RDM.
"""

import io
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

import logging

from app.core.banco import agora_utc, hoje_sao_paulo
from app.models.protocolo import SequenciaProtocolo, TipoProtocolo
from app.models.tarefas import AnexoEventoTarefa, RdmTarefa, Tarefa
from app.models.usuario import Usuario
from app.schemas.tarefas_rdm import DOCUMENTOS_CONHECIMENTO, FormularioRdm, LinhaConhecimento, LinhaCronograma
from app.services.tarefas.servico_tarefas import DadosTarefa
from app.services import notificacoes, servico_anexos, servico_protocolo
from app.services.servico_auditoria import auditar
from app.services.tarefas import pdf_rdm
from app.services.tarefas import servico_tarefas as tarefas
from app.services.tarefas.servico_tarefas import ErroTarefa

registro_log = logging.getLogger(__name__)

NOME_TIPO = "RDM SGI"
CHAVE_TIPO = "rdm sgi"
# Faixa criada a cada ano; ampliada sozinha quando acaba
TAMANHO_FAIXA = 500
_SP_TZ = ZoneInfo("America/Sao_Paulo")


# ---------------------------------------------------------------------------------------------
# Leitura
# ---------------------------------------------------------------------------------------------

def da_tarefa(sessao: Session, tarefa: Tarefa) -> RdmTarefa | None:
    return sessao.scalar(select(RdmTarefa).where(RdmTarefa.tarefa_id == tarefa.id))


def rotulo(rdm: RdmTarefa) -> str:
    return pdf_rdm.rotulo(rdm)


def formulario_inicial(tarefa: Tarefa, autor: Usuario) -> FormularioRdm:
    """Valores iniciais: título da tarefa, quem preenche, o setor dele, hoje, as três etapas do cronograma e os cinco documentos."""
    f = FormularioRdm(titulo=tarefa.titulo[:300])
    f.identificacao.solicitante = autor.nome_completo or autor.login
    f.identificacao.area = (autor.departamento or "").strip()
    f.identificacao.data_solicitacao = hoje_sao_paulo()
    f.cronograma = [LinhaCronograma(etapa=e) for e in ("HOMOLOGAÇÃO", "EXECUÇÃO", "VALIDAÇÃO")]
    f.conhecimento = [LinhaConhecimento(tipo_documento=d) for d in DOCUMENTOS_CONHECIMENTO]
    return f


def pode_editar(sessao: Session, usuario: Usuario, tarefa: Tarefa, rdm: RdmTarefa | None) -> bool:
    """Responsáveis e liderança, com a tarefa ainda a fazer, em aprovação ou em andamento (e com equipe), RDM ainda não enviada ou reprovada."""
    if tarefa.equipe is None or tarefa.status not in ("a_fazer", "em_aprovacao", "em_andamento") or tarefa.controlada_externamente:
        return False
    if rdm is not None and rdm.situacao not in ("rascunho", "reprovada"):
        return False
    return usuario.id in tarefas.envolvidos(tarefa) or tarefas.eh_lider(sessao, usuario, tarefa)


def pode_decidir(sessao: Session, usuario: Usuario, tarefa: Tarefa, rdm: RdmTarefa | None) -> bool:
    # Aprova/reprova em Em aprovação (novo fluxo) ou Em validação (fluxo legado)
    if rdm is None or rdm.situacao != "pendente":
        return False
    if tarefa.status not in ("em_aprovacao", "em_validacao"):
        return False
    return tarefas.eh_lider(sessao, usuario, tarefa)


def pendente(sessao: Session, tarefa: Tarefa) -> bool:
    """Tarefa em validação com RDM aguardando a liderança (a validação comum fica escondida)."""
    rdm = da_tarefa(sessao, tarefa)
    return rdm is not None and rdm.situacao == "pendente"


# ---------------------------------------------------------------------------------------------
# Rascunho e envio
# ---------------------------------------------------------------------------------------------

def _guardar(sessao: Session, tarefa: Tarefa, rdm: RdmTarefa | None, formulario: FormularioRdm) -> RdmTarefa:
    if rdm is None:
        rdm = RdmTarefa(tarefa_id=tarefa.id, situacao="rascunho")
        sessao.add(rdm)
    rdm.titulo = formulario.titulo.strip()[:300]
    rdm.dados = formulario.model_dump(mode="json")
    return rdm


def salvar(sessao: Session, autor: Usuario, tarefa: Tarefa, formulario: FormularioRdm) -> RdmTarefa:
    rdm = da_tarefa(sessao, tarefa)
    if not pode_editar(sessao, autor, tarefa, rdm):
        raise ErroTarefa("A RDM só pode ser preenchida pelos responsáveis com a tarefa em andamento (e enquanto não estiver aguardando aprovação).", 403, "sem_permissao")
    rdm = _guardar(sessao, tarefa, rdm, formulario)
    sessao.commit()
    return rdm


def _parse_dt_janela(texto: str) -> datetime | None:
    """Converte 'dd/mm/aaaa hh:mm' (SP) para datetime aware. Retorna None se inválido."""
    try:
        naive = datetime.strptime(texto.strip(), "%d/%m/%Y %H:%M")
        return naive.replace(tzinfo=_SP_TZ)
    except (ValueError, AttributeError):
        return None


def faltas(formulario: FormularioRdm) -> list[str]:
    """Campos obrigatórios para enviar (o restante é opcional)."""
    f = formulario
    falta = []
    if not f.titulo.strip():
        falta.append("título (assunto)")
    if not f.identificacao.tipo:
        falta.append("tipo da mudança")
    if not f.objetivo.strip():
        falta.append("objetivo")
    if not f.justificativa.strip():
        falta.append("justificativa")
    inicio_dt = _parse_dt_janela(f.janela.inicio)
    fim_dt = _parse_dt_janela(f.janela.fim)
    if not inicio_dt or not fim_dt:
        falta.append("janela de implantação (data/hora de início e de fim no formato dd/mm/aaaa hh:mm)")
    elif fim_dt <= inicio_dt:
        falta.append("janela de implantação (o fim é anterior ou igual ao início)")
    if not any(a.atividade.strip() for a in f.plano_execucao):
        falta.append("ao menos uma atividade no plano de execução")
    if not any(a.atividade.strip() for a in f.rollback):
        falta.append("ao menos uma atividade no plano de remediação (rollback)")
    return falta


def _tipo_protocolo(sessao: Session, autor: Usuario) -> TipoProtocolo:
    """O tipo "RDM SGI" no Protocolo (criado no primeiro uso; numerado só pelo sistema)."""
    tipo = sessao.scalar(select(TipoProtocolo).where(TipoProtocolo.nome_chave == CHAVE_TIPO))
    if tipo is None:
        tipo = TipoProtocolo(nome=NOME_TIPO, nome_chave=CHAVE_TIPO)
        sessao.add(tipo)
        sessao.flush()
        auditar(sessao, autor.login, "protocolo.tipo.criar", NOME_TIPO, autor_id=autor.id, alvo_tipo="protocolo_tipo", alvo_id=tipo.id,
                dados={"origem": "tarefas.rdm"})
    return tipo


def _sequencia_do_ano(sessao: Session, autor: Usuario) -> SequenciaProtocolo:
    """A sequência do ano corrente (começa em 1); se a faixa acabou, amplia em mais `TAMANHO_FAIXA` números."""
    tipo = _tipo_protocolo(sessao, autor)
    exercicio = hoje_sao_paulo().year
    sequencia = sessao.scalar(select(SequenciaProtocolo).where(SequenciaProtocolo.tipo_id == tipo.id, SequenciaProtocolo.exercicio == exercicio))
    if sequencia is None:
        sequencia = servico_protocolo._nova_sequencia(sessao, tipo, exercicio, 1, TAMANHO_FAIXA, None, autor)
        sessao.flush()
    from app.models.protocolo import NumeroProtocolo

    livre = sessao.scalar(select(NumeroProtocolo.id).where(NumeroProtocolo.sequencia_id == sequencia.id, NumeroProtocolo.reservado_em.is_(None),
                                                           NumeroProtocolo.anulado_em.is_(None)).limit(1))
    if livre is None:
        servico_protocolo.alterar_faixa(sessao, sequencia.id, sequencia.inicio, sequencia.fim + TAMANHO_FAIXA, autor)
    return sequencia


def formatar(numero: int, exercicio: int) -> str:
    """"1" em 2026 → "00001/2026" (cinco dígitos, decisão do usuário)."""
    return f"{numero:05d}/{exercicio}"


def enviar(sessao: Session, autor: Usuario, tarefa: Tarefa, formulario: FormularioRdm) -> RdmTarefa:
    """Salva, confere os obrigatórios, numera (1ª vez) e encaminha para aprovação ou validação conforme o status da tarefa."""
    rdm = da_tarefa(sessao, tarefa)
    if tarefa.equipe is None:
        raise ErroTarefa("A RDM é aprovada pela liderança da equipe: coloque a tarefa numa equipe antes.")
    if not pode_editar(sessao, autor, tarefa, rdm):
        raise ErroTarefa("Só os responsáveis enviam a RDM, com a tarefa ainda a fazer, em aprovação ou em andamento.", 403, "sem_permissao")
    # Se a tarefa ainda está em "A fazer", move para "Em aprovação" ao enviar
    if tarefa.status == "a_fazer":
        tarefas.mover(sessao, autor, tarefa, "solicitar_aprovacao", "RDM enviada: tarefa movida para Em aprovação.")
    # Fluxo novo (em_aprovacao): não exige "entregar" nas ações; fluxo legado (em_andamento): exige
    elif tarefa.status == "em_andamento":
        if "entregar" not in tarefas.acoes(sessao, autor, tarefa) and not tarefas.eh_lider(sessao, autor, tarefa):
            raise ErroTarefa("Você não pode entregar esta tarefa para validação.", 403, "sem_permissao")
    falta = faltas(formulario)
    if falta:
        raise ErroTarefa("Preencha antes de enviar: " + "; ".join(falta) + ".")
    reenvio = rdm is not None and rdm.situacao == "reprovada"
    rdm = _guardar(sessao, tarefa, rdm, formulario)
    sessao.flush()
    if rdm.numero_protocolo_id is None:
        # Número do Protocolo (o `proximo` grava e confirma a reserva)
        sequencia = _sequencia_do_ano(sessao, autor)
        numero = servico_protocolo.proximo(sessao, sequencia.id, f"RDM da tarefa #{tarefa.numero}: {rdm.titulo}"[:500], None, autor, fora_da_reserva=True)
        rdm = da_tarefa(sessao, tarefa)
        rdm.numero_protocolo_id, rdm.numero = numero.id, formatar(numero.numero, numero.sequencia.exercicio)
    rdm.situacao, rdm.enviada_em, rdm.enviada_por_id, rdm.enviada_por_nome = "pendente", agora_utc(), autor.id, tarefas._nome(autor)
    rdm.motivo_reprovacao = rdm.motivo_reprovacao if reenvio else ""
    auditar(sessao, autor.login, "tarefas.rdm.enviar", rotulo(rdm), autor_id=autor.id, alvo_tipo="tarefa_rdm", alvo_id=rdm.id, dados={"tarefa": tarefa.numero, "reenvio": reenvio})
    texto_evento = f"{rotulo(rdm)} enviada para aprovação" + (" (corrigida e reenviada)" if reenvio else "") + "."
    if tarefa.status == "em_aprovacao":
        # Fluxo novo: tarefa permanece em Em aprovação; apenas registra o evento e avisa a liderança
        tarefas._evento(sessao, tarefa, "rdm", autor, texto_evento, "", acao="enviada", numero=rdm.numero)
        lideres = tarefas.lideranca(sessao, tarefa.equipe)
        tarefas._avisar(sessao, lideres, f"RDM enviada: {tarefas._rotulo(tarefa)}",
                        f"{tarefas._nome(autor)} enviou a {rotulo(rdm)} da tarefa {tarefas._rotulo(tarefa)}. Analise e aprove ou reprove.",
                        tarefa, f"tarefa-rdm-enviada:{tarefa.id}:{tarefa.versao}", autor=autor, categoria="pendencia", prioridade="alta", evento="tarefas.aguardando_validacao")
        sessao.commit()
    else:
        # Fluxo legado (em_andamento): tarefa vai a Em validação pelo pipeline normal
        tarefas.mover(sessao, autor, tarefa, "entregar", texto_evento)
    return rdm


# ---------------------------------------------------------------------------------------------
# Decisão da liderança
# ---------------------------------------------------------------------------------------------

def _voltar_para_a_fazer(sessao: Session, autor: Usuario, tarefa: Tarefa, titulo: str, texto: str):
    """Em aprovação → Não iniciado: cancela o pedido de aprovação, limpa estágio e encerra notificações pendentes."""
    de = tarefa.status
    tarefa.status, tarefa.versao = "a_fazer", tarefa.versao + 1
    tarefa.estagio_id = tarefas.estagio_da_categoria(sessao, tarefa.equipe_id, "a_fazer")
    tarefas.reavaliar_marco(sessao, tarefa.marco_id)
    notificacoes.encerrar(sessao, prefixo=f"tarefa-aprovacao:{tarefa.id}:")
    tarefas._evento(sessao, tarefa, "rdm", autor, titulo, texto, de=de, para="a_fazer")
    tarefas.registrar_nas_subtarefas(sessao, tarefa, autor, f"{tarefas.ROTULOS_STATUS[de]} → {tarefas.ROTULOS_STATUS['a_fazer']}", de=de, para="a_fazer")


def _voltar_para_andamento(sessao: Session, autor: Usuario, tarefa: Tarefa, tipo_evento: str, titulo: str, texto: str):
    """Em validação → Em andamento sem passar pelo "Devolver" (outros avisos): tempo em andamento, estágio, marco e histórico."""
    agora = agora_utc()
    de = tarefa.status
    tarefa.em_andamento_desde = agora
    tarefa.concluida_em = None
    tarefa.status, tarefa.versao = "em_andamento", tarefa.versao + 1
    tarefa.estagio_id = tarefas.estagio_da_categoria(sessao, tarefa.equipe_id, "em_andamento")
    tarefas.reavaliar_marco(sessao, tarefa.marco_id)
    notificacoes.encerrar(sessao, prefixo=f"tarefa-validacao:{tarefa.id}:")
    notificacoes.encerrar(sessao, prefixo=f"tarefa-validacao-parada:{tarefa.id}:")
    evento = tarefas._evento(sessao, tarefa, tipo_evento, autor, titulo, texto, de=de, para="em_andamento")
    tarefas.registrar_nas_subtarefas(sessao, tarefa, autor, f"{tarefas.ROTULOS_STATUS[de]} → {tarefas.ROTULOS_STATUS['em_andamento']}", de=de, para="em_andamento")
    return evento


def _buscar_usuario_por_nome(sessao: Session, nome: str) -> Usuario | None:
    """Busca usuário ativo pelo nome completo ou login (case-insensitive); usa o primeiro nome se vier CSV."""
    if not nome:
        return None
    nome_limpo = nome.strip().split(",")[0].strip().lower()
    if not nome_limpo:
        return None
    return sessao.scalar(
        select(Usuario).where(
            (func.lower(Usuario.nome_completo) == nome_limpo) | (func.lower(Usuario.login) == nome_limpo),
            Usuario.ativo.is_(True),
        )
    )


def _criar_subtarefas_rdm(sessao: Session, autor: Usuario, tarefa: Tarefa, formulario: FormularioRdm, rdm: "RdmTarefa") -> list[str]:
    """RDM aprovada: as atividades das seções 7–11 viram subtarefas em Não iniciado (decisão de 2026-12-08).

    Título com o prefixo "RDM SGI XXXXX/AAAA - ". Responsáveis: os da tarefa principal (`criar_subtarefa` herda) e, quando a
    linha indica alguém encontrado pelo nome, essa pessoa também. Prazo: a data da linha (no máximo o da principal, que é o fim
    da janela); sem data, o da principal. Devolve as falhas (uma por linha), que a aprovação registra no histórico.
    """
    from app.services.tarefas import servico_subtarefas

    prefixo = f"RDM SGI {rdm.numero} - " if rdm.numero else "RDM SGI - "
    falhas: list[str] = []

    def _sub(titulo: str, responsavel_nome: str = "", data: date | None = None) -> None:
        titulo = titulo.strip()
        if not titulo:
            return
        prazo = None
        if data:
            prazo = datetime(data.year, data.month, data.day, 23, 59, tzinfo=ZoneInfo("America/Sao_Paulo"))
            if tarefa.prazo is not None and tarefas._comparavel(prazo) > tarefas._comparavel(tarefa.prazo):
                prazo = tarefa.prazo
        resp = _buscar_usuario_por_nome(sessao, responsavel_nome)
        try:
            servico_subtarefas.criar_subtarefa(sessao, autor, tarefa, servico_subtarefas.DadosSubtarefa(
                titulo=titulo[:200], prazo=prazo, responsaveis_ids=(resp.id,) if resp else ()))
        except ErroTarefa as erro:
            falhas.append(f"{titulo[:80]}: {erro}")

    # Seção 7 — Plano de execução
    for a in formulario.plano_execucao:
        if a.atividade.strip():
            _sub(prefixo + a.atividade.strip(), "", a.data_fim)
    # Seção 8 — Plano de comunicação
    for l in formulario.comunicacao:
        if l.quem.strip():
            partes = [p for p in [l.quem, l.momento, l.meio] if p.strip()]
            _sub(prefixo + "Comunicar: " + " — ".join(partes), l.responsavel, l.data)
    # Seção 9 — Rollback (cada atividade de remediação)
    for l in formulario.rollback:
        if l.atividade.strip():
            _sub(prefixo + l.atividade.strip() + " (Rollback)", l.executor)
    # Seção 10 — Gestão do conhecimento (ações que não são NÃO SE APLICA)
    for l in formulario.conhecimento:
        if l.acao.strip() and l.acao != "NÃO SE APLICA":
            _sub(prefixo + f"{l.acao}: {l.tipo_documento}", l.responsavel, l.data)
    # Seção 11 — Complementares: responsável pela execução e pela análise técnica
    x = formulario.complementares
    if x.responsavel_execucao.strip():
        _sub(prefixo + f"Executar mudança: {formulario.titulo}", x.responsavel_execucao)
    if x.responsavel_analise_tecnica.strip():
        _sub(prefixo + f"Análise técnica: {formulario.titulo}", x.responsavel_analise_tecnica)
    return falhas


def _exigir_decisao(sessao: Session, autor: Usuario, tarefa: Tarefa) -> RdmTarefa:
    rdm = da_tarefa(sessao, tarefa)
    if rdm is None or rdm.situacao != "pendente" or tarefa.status not in ("em_aprovacao", "em_validacao"):
        raise ErroTarefa("Esta tarefa não tem RDM aguardando aprovação.", 409, "conflito")
    if not tarefas.eh_lider(sessao, autor, tarefa):
        raise ErroTarefa(f"Só a liderança da equipe ({tarefa.equipe.nome if tarefa.equipe else ''}) aprova ou reprova a RDM.", 403, "sem_permissao")
    return rdm


def _decidir(rdm: RdmTarefa, autor: Usuario) -> None:
    from app.services.rh.papeis import setor_do_usuario

    rdm.decidida_em, rdm.decidida_por_id, rdm.decidida_por_nome = agora_utc(), autor.id, tarefas._nome(autor)
    rdm.decidida_por_cargo = (autor.cargo or "").strip()[:150]
    setor = setor_do_usuario(autor)
    rdm.decidida_por_setor = "" if setor == "Sem setor" else setor[:150]


def destinatarios_email(sessao: Session, tarefa: Tarefa, aprovador: Usuario) -> list[str]:
    """Responsáveis, seguidores e quem aprovou (decisão do usuário), sem repetir e só com e-mail cadastrado."""
    ids = tarefas.envolvidos(tarefa) | tarefas.seguidores(sessao, tarefa) | {aprovador.id}
    emails = []
    for u in sessao.scalars(select(Usuario).where(Usuario.id.in_(ids), Usuario.ativo.is_(True))):
        email = (u.email or "").strip()
        if email and email.lower() not in {e.lower() for e in emails}:
            emails.append(email)
    return sorted(emails, key=str.lower)


def _enviar_email(sessao: Session, rdm: RdmTarefa, tarefa: Tarefa, aprovador: Usuario, pdf: bytes) -> str:
    """E-mail "RDM Tarefa #N - aprovada" com o PDF. Devolve o resultado (vai no histórico); falha de envio não desfaz a aprovação."""
    from app.services import servico_smtp
    from app.services.cliente_smtp import AnexoEmail, Mensagem

    para = destinatarios_email(sessao, tarefa, aprovador)
    if not para:
        return "sem destinatários com e-mail cadastrado"
    assunto = f"RDM Tarefa #{tarefa.numero} - aprovada"
    texto = (f"A {rotulo(rdm)} da tarefa #{tarefa.numero} ({tarefa.titulo}) foi aprovada por {rdm.decidida_por_nome}.\n\n"
             "O formulário da RDM preenchido segue em anexo (PDF) e também está anexado à tarefa no SGI SPI.")
    try:
        envio = servico_smtp.enviar_email(sessao, Mensagem(para=para, assunto=assunto, texto=texto, anexos=[AnexoEmail(nome=pdf_rdm.nome_arquivo(rdm), conteudo=pdf)]))
        return f"enviado para {len(para)} destinatário(s)" if envio.sucesso else f"falhou: {envio.mensagem}"
    except servico_smtp.SemServidorAtivo as erro:
        return f"não enviado: {erro}"


def _datas_expiradas(formulario: FormularioRdm) -> list[date]:
    """Retorna todas as datas de etapas da RDM que já passaram (anteriores a hoje)."""
    hoje = date.today()
    expiradas: list[date] = []
    for a in formulario.plano_execucao:
        for d in (a.data_inicio, a.data_fim):
            if d and d < hoje:
                expiradas.append(d)
    for c in formulario.comunicacao:
        if c.data and c.data < hoje:
            expiradas.append(c.data)
    for k in formulario.conhecimento:
        if k.data and k.data < hoje:
            expiradas.append(k.data)
    # Janela: parsear inicio (formato "DD/MM/YYYY HH:MM")
    try:
        inicio_rdm = datetime.strptime(formulario.janela.inicio, "%d/%m/%Y %H:%M").date()
        if inicio_rdm < hoje:
            expiradas.append(inicio_rdm)
    except (ValueError, AttributeError):
        pass
    return expiradas


def verificar_e_revogar_rdm_expirada(sessao: Session, sistema: Usuario, tarefa: Tarefa) -> bool:
    """Se a tarefa está em em_aprovacao com RDM com etapas expiradas, reverte para a_fazer e notifica o responsável. Retorna True se revogou."""
    if tarefa.status != "em_aprovacao":
        return False
    rdm = da_tarefa(sessao, tarefa)
    if rdm is None or rdm.situacao != "pendente":
        return False
    formulario = FormularioRdm.model_validate(rdm.dados or {})
    expiradas = _datas_expiradas(formulario)
    if not expiradas:
        return False
    mais_antiga = min(expiradas).strftime("%d/%m/%Y")
    rdm.situacao = "reprovada"
    rdm.motivo_reprovacao = (
        f"RDM revogada automaticamente: a etapa de {mais_antiga} já passou sem que a aprovação fosse concedida. "
        "Corrija as datas do plano e reenvie a RDM."
    )
    texto = (
        f"A RDM foi revogada automaticamente pois a etapa prevista para {mais_antiga} já passou "
        "sem que a aprovação fosse concedida. Acesse a tarefa, corrija as datas do plano e reenvie a RDM."
    )
    _voltar_para_a_fazer(sessao, sistema, tarefa, "RDM expirada — tarefa voltou para Não iniciado", texto)
    # Notificar responsáveis da tarefa
    responsaveis = tarefas.envolvidos(tarefa)
    if responsaveis:
        tarefas._avisar(sessao, responsaveis, f"RDM expirada: {tarefas._rotulo(tarefa)}", texto,
                        tarefa, f"tarefa-rdm-expirada:{tarefa.id}:{tarefa.versao}", autor=sistema,
                        categoria="prazo", prioridade="alta", evento="tarefas.rdm_expirada")
    sessao.commit()
    return True


def aprovar(sessao: Session, autor: Usuario, tarefa: Tarefa) -> RdmTarefa:
    """Aprova: PDF, e-mail e tarefa vai para Em andamento (de Em aprovação ou Em validação)."""
    rdm = _exigir_decisao(sessao, autor, tarefa)
    # Bloquear aprovação se alguma etapa da RDM já passou
    formulario_check = FormularioRdm.model_validate(rdm.dados or {})
    expiradas = _datas_expiradas(formulario_check)
    if expiradas:
        mais_antiga = min(expiradas).strftime("%d/%m/%Y")
        raise ErroTarefa(
            f"Não é possível aprovar: a etapa de {mais_antiga} já passou. "
            "Corrija as datas do plano e reenvie a RDM antes de aprovar.",
            409, "conflito",
        )
    _decidir(rdm, autor)
    rdm.situacao, rdm.motivo_reprovacao = "aprovada", ""
    pdf = pdf_rdm.gerar(rdm, tarefa)
    anexo = servico_anexos.guardar_pdf_gerado(sessao, pdf, pdf_rdm.nome_arquivo(rdm), "tarefa-rdm", autor.id)
    rdm.pdf_anexo_id = anexo.id
    resultado_email = _enviar_email(sessao, rdm, tarefa, autor, pdf)
    formulario = FormularioRdm.model_validate(rdm.dados or {})
    if tarefa.status == "em_aprovacao":
        # Novo fluxo: Em aprovação → Em andamento (a tarefa é aprovada e começa a execução)
        agora = agora_utc()
        de = tarefa.status
        tarefa.em_aprovacao_desde = None
        tarefa.em_andamento_desde = agora
        tarefa.iniciada_em = tarefa.iniciada_em or agora
        tarefa.status, tarefa.versao = "em_andamento", tarefa.versao + 1
        tarefa.estagio_id = tarefas.estagio_da_categoria(sessao, tarefa.equipe_id, "em_andamento")
        tarefas.reavaliar_marco(sessao, tarefa.marco_id)
        # Prazo da tarefa = fim da janela de implantação da RDM
        prazo_janela = _parse_dt_janela(formulario.janela.fim)
        if prazo_janela:
            tarefa.prazo = prazo_janela
        notificacoes.encerrar(sessao, prefixo=f"tarefa-aprovacao:{tarefa.id}:")
        notificacoes.encerrar(sessao, prefixo=f"tarefa-rdm-enviada:{tarefa.id}:")
        evento = tarefas._evento(sessao, tarefa, "rdm", autor, f"{rotulo(rdm)} aprovada",
                                  f"RDM aprovada: a tarefa foi para Em andamento. E-mail: {resultado_email}.", de=de, para="em_andamento", acao="aprovada")
        tarefas.registrar_nas_subtarefas(sessao, tarefa, autor, f"{tarefas.ROTULOS_STATUS[de]} → {tarefas.ROTULOS_STATUS['em_andamento']}", de=de, para="em_andamento")
    else:
        # Fluxo legado (em_validacao): volta para Em andamento pelo helper existente
        evento = _voltar_para_andamento(sessao, autor, tarefa, "rdm", f"{rotulo(rdm)} aprovada",
                                        f"RDM aprovada: a tarefa voltou para Em andamento para a execução da mudança. E-mail: {resultado_email}.")
    sessao.flush()
    sessao.add(AnexoEventoTarefa(evento_id=evento.id, anexo_id=anexo.id))
    tarefas._avisar(sessao, tarefas.envolvidos(tarefa), f"RDM aprovada: {tarefas._rotulo(tarefa)}",
                    f"{tarefas._nome(autor)} aprovou a {rotulo(rdm)}. A tarefa foi para Em andamento; o PDF está anexado à tarefa.",
                    tarefa, f"tarefa-rdm-aprovada:{tarefa.id}:{tarefa.versao}", autor=autor, categoria="comunicado", evento="tarefas.entrega_validada")
    auditar(sessao, autor.login, "tarefas.rdm.aprovar", rotulo(rdm), autor_id=autor.id, alvo_tipo="tarefa_rdm", alvo_id=rdm.id,
            dados={"tarefa": tarefa.numero, "email": resultado_email})
    # Subtarefas para seções 7-11 (criadas na mesma transação, antes do commit)
    if tarefa.status == "em_andamento":
        # Falha numa subtarefa não desfaz a aprovação: fica registrada no histórico da tarefa e no log
        try:
            falhas = _criar_subtarefas_rdm(sessao, autor, tarefa, formulario, rdm)
        except Exception as erro:  # noqa: BLE001
            registro_log.exception("Falha ao criar as subtarefas da %s", rotulo(rdm))
            falhas = [f"erro inesperado: {erro}"]
        if falhas:
            tarefas._evento(sessao, tarefa, "rdm", autor, "Subtarefas da RDM não criadas", "\n".join(falhas))
    sessao.commit()
    # O PDF também vai para o número do Protocolo, que passa a "utilizado" (o `anexar` grava por conta própria)
    if rdm.numero_protocolo_id is not None:
        servico_protocolo.anexar(sessao, rdm.numero_protocolo_id, io.BytesIO(pdf), pdf_rdm.nome_arquivo(rdm), autor, ignorar_dono=True)
    return rdm


def reprovar(sessao: Session, autor: Usuario, tarefa: Tarefa, motivo: str) -> RdmTarefa:
    """Reprova com motivo: sem PDF. Em aprovação: tarefa permanece em aprovação. Em validação: tarefa volta a Em andamento."""
    rdm = _exigir_decisao(sessao, autor, tarefa)
    motivo = (motivo or "").strip()
    if not motivo:
        raise ErroTarefa("Informe o motivo da reprovação.")
    _decidir(rdm, autor)
    rdm.situacao, rdm.motivo_reprovacao = "reprovada", motivo[:4000]
    if tarefa.status == "em_aprovacao":
        # Tarefa volta para Não iniciado: Em aprovação é só a transição entre Não iniciado e Em andamento
        _voltar_para_a_fazer(sessao, autor, tarefa, f"{rotulo(rdm)} reprovada", motivo)
        tarefas._avisar(sessao, tarefas.envolvidos(tarefa), f"RDM reprovada: {tarefas._rotulo(tarefa)}",
                        f"{tarefas._nome(autor)} reprovou a {rotulo(rdm)}.\n\nMotivo: {motivo}\n\nCorrija a RDM e envie de novo (o número continua o mesmo).",
                        tarefa, f"tarefa-rdm-reprovada:{tarefa.id}:{tarefa.versao}", autor=autor, categoria="pendencia", prioridade="alta", evento="tarefas.entrega_devolvida")
    else:
        # Fluxo legado (em_validacao): volta para Em andamento
        _voltar_para_andamento(sessao, autor, tarefa, "devolvida", f"{rotulo(rdm)} reprovada", motivo)
        tarefas._avisar(sessao, tarefas.envolvidos(tarefa), f"RDM reprovada: {tarefas._rotulo(tarefa)}",
                        f"{tarefas._nome(autor)} reprovou a {rotulo(rdm)}.\n\nMotivo: {motivo}\n\nCorrija a RDM e envie de novo (o número continua o mesmo).",
                        tarefa, f"tarefa-rdm-reprovada:{tarefa.id}:{tarefa.versao}", autor=autor, categoria="pendencia", prioridade="alta", evento="tarefas.entrega_devolvida")
    auditar(sessao, autor.login, "tarefas.rdm.reprovar", rotulo(rdm), autor_id=autor.id, alvo_tipo="tarefa_rdm", alvo_id=rdm.id,
            dados={"tarefa": tarefa.numero, "motivo": motivo})
    sessao.commit()
    return rdm


def ao_mudar_status(sessao: Session, tarefa: Tarefa, para: str) -> None:
    """Chamado pelo pipeline: concluir a tarefa leva a RDM aprovada a concluída (verde); reabrir a devolve a aprovada. Sem commit."""
    rdm = da_tarefa(sessao, tarefa)
    if rdm is None:
        return
    if para == "concluida" and rdm.situacao == "aprovada":
        rdm.situacao = "concluida"
    elif para != "concluida" and rdm.situacao == "concluida":
        rdm.situacao = "aprovada"


# ---------------------------------------------------------------------------------------------
# Lista e selos
# ---------------------------------------------------------------------------------------------

def resumos(sessao: Session, ids_tarefas: list) -> dict:
    """{tarefa_id: (rótulo, situação)} das RDMs das tarefas (uma consulta, para o quadro)."""
    if not ids_tarefas:
        return {}
    return {r.tarefa_id: (rotulo(r), r.situacao) for r in sessao.scalars(select(RdmTarefa).where(RdmTarefa.tarefa_id.in_(ids_tarefas)))}


def listar(sessao: Session, usuario: Usuario, situacao: str | None = None) -> list[tuple[RdmTarefa, Tarefa]]:
    """RDMs já enviadas das tarefas que o usuário enxerga, da mais recente para a mais antiga."""
    consulta = select(RdmTarefa, Tarefa).join(Tarefa, Tarefa.id == RdmTarefa.tarefa_id).where(RdmTarefa.situacao != "rascunho")
    if situacao:
        consulta = consulta.where(RdmTarefa.situacao == situacao)
    itens = [(r, t) for r, t in sessao.execute(consulta.order_by(RdmTarefa.enviada_em.desc()))]
    return [(r, t) for r, t in itens if tarefas.pode_ver(sessao, usuario, t)]


def por_numero_protocolo(sessao: Session, ids_numeros: list) -> dict:
    """{numero_protocolo_id: (situação, número da tarefa)} para a grade do Protocolo."""
    if not ids_numeros:
        return {}
    linhas = sessao.execute(select(RdmTarefa.numero_protocolo_id, RdmTarefa.situacao, Tarefa.numero).join(Tarefa, Tarefa.id == RdmTarefa.tarefa_id)
                            .where(RdmTarefa.numero_protocolo_id.in_(ids_numeros)))
    return {n: (s, t) for n, s, t in linhas}
