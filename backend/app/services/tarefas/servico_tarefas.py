# Criado por José Eduardo Santana Martins
# Este arquivo serve para as regras do Módulo Tarefas: permissões, pipeline, prazo, transferência, linha do tempo, carga e avisos.
"""Regras do Módulo Tarefas (tudo conferido no servidor).

**Papéis numa tarefa**
- *envolvidos*: os responsáveis (um ou mais, com os mesmos poderes; executam e a carga conta para cada um);
- *liderança*: dono e líderes da equipe da tarefa **e das equipes acima dela** (equipe pai), além do SuperRoot;
- *criador*: quem cadastrou.

**Pipeline** (`mover`)
| De → Para | Quem |
|---|---|
| a_fazer → em_andamento ("Iniciar") / em_andamento → a_fazer | envolvidos e liderança |
| em_andamento → em_validacao ("Entregar") | envolvidos (sem equipe: vai direto a concluída) |
| em_validacao → concluida ("Validar") | liderança |
| em_validacao → em_andamento ("Devolver") | liderança, com motivo |
| a_fazer/em_andamento → concluida | liderança |
| concluida → em_andamento ("Reabrir") | liderança, com motivo |

Prazo só muda por `alterar_prazo`, com justificativa. Transferência: para membros da equipe (a liderança pode enviar
a qualquer usuário ativo). Carga = peso da prioridade × urgência do prazo, só para a_fazer e em_andamento.
"""

import random
import re
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import BinaryIO
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.banco import agora_utc
from app.core.configuracao import obter_configuracao
from app.models.tarefas import (
    AnexoEventoTarefa, EquipeTarefas, EventoTarefa, ItemChecklistTarefa, LiderEquipeTarefas, MarcadorTarefa,
    EstagioTarefa, MarcoTarefa, MembroEquipeTarefas, ResponsavelTarefa, SeguidorTarefa, Tarefa, VinculoMarcadorTarefa,
)
from app.models.usuario import Usuario
from app.services.tarefas.descricao import sanitizar_descricao, texto_da_descricao
from app.services import servico_anexos, notificacoes
from app.services.tarefas import paleta
from app.services.servico_auditoria import auditar

ROTULOS_STATUS = {
    "a_fazer": "Não iniciado", "em_aprovacao": "Em aprovação",
    "em_andamento": "Em andamento", "atrasado": "Atrasado",
    "em_validacao": "Em validação", "concluida": "Concluída",
}
ROTULOS_PRIORIDADE = {"baixa": "Baixa", "normal": "Normal", "alta": "Alta", "critica": "Crítica"}
PESOS = {"baixa": 1, "normal": 3, "alta": 5, "critica": 8}
FUSO_LOCAL = ZoneInfo("America/Sao_Paulo")
OPERACIONAIS = ("a_fazer", "em_aprovacao", "em_andamento", "atrasado")
MAXIMO_ANEXOS = 5
# Quantas tarefas recentes da equipe entram na conta dos marcadores "mais usados"
MARCADORES_JANELA_USO = 1000
DIAS_VALIDACAO_PARADA = 2
# Escalonamento por atraso: a tarefa operacional atrasada há 1+ dia avisa a liderança da equipe; há 3+ dias, também a liderança da equipe acima
# (tarefa pessoal escala só ao criador). Cada nível avisa uma vez por prazo: prazo novo reinicia o escalonamento.
DIAS_ESCALONAR_LIDERANCA = 1
DIAS_ESCALONAR_ACIMA = 3


class ErroTarefa(Exception):
    """Regra violada: 400 (ou `status` 403/404/409)."""

    def __init__(self, detalhe: str, status: int = 400, codigo: str = "invalido") -> None:
        super().__init__(detalhe)
        self.status, self.codigo = status, codigo


def _nome(usuario: Usuario | None) -> str:
    return (usuario.nome_completo or usuario.login) if usuario else "Sistema"


def _data_hora(valor: datetime) -> str:
    from zoneinfo import ZoneInfo

    return valor.astimezone(ZoneInfo("America/Sao_Paulo")).strftime("%d/%m/%Y %H:%M")


def _comparavel(valor: datetime | None) -> datetime:
    """SQLite devolve datas sem fuso: trata como UTC para comparar. None retorna datetime.max (futuro distante)."""
    from datetime import timezone

    if valor is None:
        return datetime.max.replace(tzinfo=timezone.utc)
    return valor if valor.tzinfo else valor.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------------------------------------
# Papéis
# ---------------------------------------------------------------------------------------------

def cadeia_equipes(sessao: Session, equipe: EquipeTarefas | None) -> list[EquipeTarefas]:
    """A equipe e as equipes acima dela (protegido contra ciclos)."""
    resultado, vistos = [], set()
    while equipe is not None and equipe.id not in vistos:
        vistos.add(equipe.id)
        resultado.append(equipe)
        equipe = sessao.get(EquipeTarefas, equipe.equipe_pai_id) if equipe.equipe_pai_id else None
    return resultado


def lideranca(sessao: Session, equipe: EquipeTarefas | None) -> set[int]:
    """Dono e líderes da equipe e das equipes acima dela."""
    ids: set[int] = set()
    for e in cadeia_equipes(sessao, equipe):
        if e.dono_id:
            ids.add(e.dono_id)
        ids |= {l.usuario_id for l in e.lideres}
    return ids


def membros(equipe: EquipeTarefas | None) -> set[int]:
    if equipe is None:
        return set()
    return {m.usuario_id for m in equipe.membros} | {l.usuario_id for l in equipe.lideres} | ({equipe.dono_id} if equipe.dono_id else set())


def envolvidos(tarefa: Tarefa) -> set[int]:
    ids = {p.usuario_id for p in tarefa.responsaveis}
    if tarefa.responsavel_id:
        ids.add(tarefa.responsavel_id)
    return ids


def eh_lider(sessao: Session, usuario: Usuario, tarefa: Tarefa) -> bool:
    if usuario.superusuario:
        return True
    if tarefa.equipe is None:
        # Tarefa pessoal: quem criou atua como liderança (valida, devolve, reabre)
        return usuario.id == tarefa.criado_por_id
    return usuario.id in lideranca(sessao, tarefa.equipe)


def pode_ver(sessao: Session, usuario: Usuario, tarefa: Tarefa) -> bool:
    return (
        usuario.superusuario or usuario.id in envolvidos(tarefa) or usuario.id == tarefa.criado_por_id
        or usuario.id in membros(tarefa.equipe) or eh_lider(sessao, usuario, tarefa)
    )


def pode_editar(sessao: Session, usuario: Usuario, tarefa: Tarefa) -> bool:
    return usuario.id in envolvidos(tarefa) or usuario.id == tarefa.criado_por_id or eh_lider(sessao, usuario, tarefa)


def acoes(sessao: Session, usuario: Usuario, tarefa: Tarefa) -> list[str]:
    """Ações que o usuário pode fazer agora (a tela mostra só essas)."""
    lider, editor = eh_lider(sessao, usuario, tarefa), pode_editar(sessao, usuario, tarefa)
    executor = usuario.id in envolvidos(tarefa) or lider
    s = tarefa.status
    lista: list[str] = []
    if tarefa.tarefa_pai_id is not None:
        return _acoes_subtarefa(sessao, usuario, tarefa, lider, editor, executor)
    if editor and s != "concluida":
        lista += ["editar", "prazo", "transferir"]
    if editor:
        lista.append("comentar")

    from app.services.tarefas import servico_rdm

    # Tarefa sem equipe: iniciar direto (fluxo pessoal)
    if executor and s == "a_fazer" and tarefa.equipe is None:
        lista.append("iniciar")
    # Tarefa com equipe: solicitar aprovação via RDM
    if executor and s == "a_fazer" and tarefa.equipe is not None:
        lista.append("solicitar_aprovacao")

    # Em aprovação: executor pode preencher/enviar RDM e cancelar; liderança pode decidir
    if s == "em_aprovacao":
        rdm_ap = servico_rdm.da_tarefa(sessao, tarefa)
        if executor:
            # pode preencher e reenviar RDM (gerar_rdm abre o formulário já preenchido)
            if rdm_ap is None or rdm_ap.situacao in ("rascunho", "reprovada"):
                lista.append("gerar_rdm")
            lista.append("cancelar_aprovacao")
        if lider and rdm_ap is not None and rdm_ap.situacao == "pendente":
            lista += ["aprovar_rdm", "reprovar_rdm"]

    # Em andamento: entregar e pausar; gerar_rdm só para tarefa sem equipe (backward compat)
    if executor and s == "em_andamento":
        lista += ["pausar", "entregar"]
        if tarefa.equipe is None:
            rdm_and = servico_rdm.da_tarefa(sessao, tarefa)
            if rdm_and is None or rdm_and.situacao in ("rascunho", "reprovada"):
                lista.append("gerar_rdm")

    # Atrasado: mesmas saídas de em_andamento (ações com nome próprio, mapeadas no pipeline)
    if executor and s == "atrasado":
        lista += ["pausar_atrasado", "entregar_atrasado"]

    # Em validação: liderança valida/devolve; com RDM pendente, aprova/reprova a RDM
    if lider and s == "em_validacao":
        rdm_val = servico_rdm.da_tarefa(sessao, tarefa)
        lista += ["aprovar_rdm", "reprovar_rdm"] if rdm_val is not None and rdm_val.situacao == "pendente" else ["validar", "devolver"]

    if lider and s in OPERACIONAIS:
        lista.append("concluir")
    if lider and s == "concluida":
        lista.append("reabrir")
    if lider or usuario.id == tarefa.criado_por_id:
        lista.append("excluir")
    if tarefa.controlada_externamente:
        # Quem move e conclui é o módulo de origem (ex.: Contratos): fica só comentar, e a liderança ajusta responsáveis, prazo e transferência
        permitidas = {"comentar"} | ({"editar", "prazo", "transferir"} if lider and s != "concluida" else set())
        lista = [a for a in lista if a in permitidas]
    return lista


def _acoes_subtarefa(sessao: Session, usuario: Usuario, tarefa: Tarefa, lider: bool, editor: bool, executor: bool) -> list[str]:
    """Subtarefa (decisão de 2026-12-08): sem RDM e sem validação. Não iniciado → Em andamento → (Atrasado) → Concluída.

    Inicia direto (mesmo sendo de equipe) e quem executa ou a liderança conclui. Reabrir só com a tarefa principal ainda aberta.
    """
    s = tarefa.status
    lista: list[str] = []
    if editor and s != "concluida":
        lista += ["editar", "prazo", "transferir"]
    if editor:
        lista.append("comentar")
    if executor and s == "a_fazer":
        lista.append("iniciar")
    if executor and s == "em_andamento":
        lista += ["pausar", "concluir_subtarefa"]
    if executor and s == "atrasado":
        lista += ["pausar_atrasado", "concluir_subtarefa"]
    if lider and s == "concluida":
        mae = sessao.get(Tarefa, tarefa.tarefa_pai_id)
        if mae is not None and mae.status not in ("em_validacao", "concluida"):
            lista.append("reabrir")
    if lider or usuario.id == tarefa.criado_por_id:
        lista.append("excluir")
    if tarefa.controlada_externamente:
        permitidas = {"comentar"} | ({"editar", "prazo", "transferir"} if lider and s != "concluida" else set())
        lista = [a for a in lista if a in permitidas]
    return lista


def subtarefas_abertas(sessao: Session, mae: Tarefa) -> list[Tarefa]:
    """Subtarefas da tarefa principal ainda não concluídas (as controladas por outro módulo também contam)."""
    return list(sessao.scalars(select(Tarefa).where(Tarefa.tarefa_pai_id == mae.id, Tarefa.status != "concluida").order_by(Tarefa.numero)))


def _exigir_nao_concluida(tarefa: Tarefa, acao: str) -> None:
    """Tarefa concluída não aceita mudança de prazo, edição ou transferência: é preciso reabri-la (mensagem clara para telas desatualizadas)."""
    if tarefa.status == "concluida":
        raise ErroTarefa(f"A tarefa #{tarefa.numero} já foi concluída: não é possível {acao}. Peça a quem lidera a equipe para reabri-la.", 403, "tarefa_concluida")


def exigir_nao_controlada(tarefa: Tarefa, acao: str) -> None:
    """Tarefa controlada por outro módulo não aceita esta ação: o andamento dela é feito lá."""
    if tarefa.controlada_externamente:
        raise ErroTarefa(f"A tarefa #{tarefa.numero} é controlada pelo módulo Contratos: não é possível {acao}. Trate a etapa no módulo Contratos.", 403, "controlada_externamente")


def _exigir(condicao: bool, detalhe: str) -> None:
    if not condicao:
        raise ErroTarefa(detalhe, 403, "sem_permissao")


def obter(sessao: Session, usuario: Usuario, numero: int) -> Tarefa:
    tarefa = sessao.scalar(select(Tarefa).where(Tarefa.numero == numero))
    if tarefa is None or not pode_ver(sessao, usuario, tarefa):
        # Sem permissão, responde como inexistente (não revela que a tarefa existe)
        raise ErroTarefa("Tarefa não encontrada.", 404, "nao_encontrado")
    return tarefa


# ---------------------------------------------------------------------------------------------
# Linha do tempo e avisos
# ---------------------------------------------------------------------------------------------

def _evento(sessao: Session, tarefa: Tarefa, tipo: str, autor: Usuario | None, titulo: str, texto: str = "", **dados) -> EventoTarefa:
    evento = EventoTarefa(tarefa_id=tarefa.id, tipo=tipo, autor_id=autor.id if autor else None, autor_nome=_nome(autor),
                          titulo=titulo, texto=texto, dados={k: v for k, v in dados.items() if v is not None}, criado_em=agora_utc())
    sessao.add(evento)
    return evento


def _link(tarefa: Tarefa) -> str:
    return f"/tarefas/{tarefa.numero}"


def seguidores(sessao: Session, tarefa: Tarefa) -> set[int]:
    return set(sessao.scalars(select(SeguidorTarefa.usuario_id).where(SeguidorTarefa.tarefa_id == tarefa.id)))


def _avisar(sessao: Session, ids: set[int], assunto: str, corpo: str, tarefa: Tarefa, chave: str, autor: Usuario | None = None,
            prioridade: str = "normal", categoria: str = "atribuicao", janela: bool = False, exceto: set[int] | None = None, *, evento: str) -> None:
    # Quem segue a tarefa (sem ser responsável) recebe os avisos informativos (comunicados e prazos), não as pendências nem as atribuições
    if categoria in ("comunicado", "prazo") and tarefa.id is not None:
        ids = set(ids) | seguidores(sessao, tarefa)
    ids = set(ids) - (exceto or set())
    notificacoes.notificar(
        sessao, list(ids), assunto, corpo, chave=chave, categoria=categoria, prioridade=prioridade, link=_link(tarefa), tarefa_id=tarefa.id, autor=autor, abrir_em_janela=janela, evento=evento)


def _rotulo(tarefa: Tarefa) -> str:
    return f"#{tarefa.numero} {tarefa.titulo}"


# ---------------------------------------------------------------------------------------------
# Cadastro e edição
# ---------------------------------------------------------------------------------------------

@dataclass
class DadosTarefa:
    titulo: str
    descricao: str
    prazo: datetime | None = None
    prioridade: str = "normal"
    equipe_id: uuid.UUID | None = None
    # Responsáveis: o primeiro é o principal; vazio = quem cadastra
    responsaveis_ids: tuple[int, ...] = ()
    marcadores_ids: tuple[uuid.UUID, ...] = ()
    # Gerada por uma série recorrente (o sistema avisa todos os responsáveis, inclusive quem criou a série)
    recorrencia_id: uuid.UUID | None = None
    ocorrencia_em: date | None = None
    automatica: bool = False
    checklist: tuple[str, ...] = ()
    # Subtarefa: número da tarefa mãe já resolvida em id
    tarefa_pai_id: uuid.UUID | None = None


def _usuario_ativo(sessao: Session, usuario_id: int) -> Usuario:
    u = sessao.get(Usuario, usuario_id)
    if u is None or not u.ativo:
        raise ErroTarefa("Pessoa inexistente ou inativa.")
    return u


def _conferir_pessoas(sessao: Session, autor: Usuario, equipe: EquipeTarefas | None, ids: set[int]) -> None:
    """Numa equipe, os responsáveis são da equipe (a liderança pode incluir qualquer usuário ativo)."""
    for i in ids:
        _usuario_ativo(sessao, i)
    if equipe is not None and not autor.superusuario and autor.id not in lideranca(sessao, equipe):
        fora = ids - membros(equipe)
        if fora:
            raise ErroTarefa("Só é possível atribuir a tarefa a membros da equipe. Peça à liderança para incluir outras pessoas.")


def _marcadores(sessao: Session, equipe: EquipeTarefas | None, ids: tuple[uuid.UUID, ...]) -> list[MarcadorTarefa]:
    lista = list(sessao.scalars(select(MarcadorTarefa).where(MarcadorTarefa.id.in_(ids)))) if ids else []
    for m in lista:
        if m.equipe_id is not None and (equipe is None or m.equipe_id != equipe.id):
            raise ErroTarefa(f"O marcador \"{m.nome}\" é de outra equipe.")
    return lista


def criar(sessao: Session, autor: Usuario, dados: DadosTarefa, arquivos: list[tuple[str, BinaryIO]] | None = None) -> Tarefa:
    """Cria a tarefa. Os `arquivos` (até 5) entram anexados ao evento "Tarefa criada", na mesma transação: se um deles for recusado, nada é criado."""
    arquivos = arquivos or []
    if len(arquivos) > MAXIMO_ANEXOS:
        raise ErroTarefa(f"Envie no máximo {MAXIMO_ANEXOS} arquivos por vez.")
    equipe = sessao.get(EquipeTarefas, dados.equipe_id) if dados.equipe_id else None
    if dados.equipe_id and (equipe is None or not equipe.ativa):
        raise ErroTarefa("Equipe inexistente ou inativa.")
    if equipe is not None and not autor.superusuario:
        _exigir(autor.id in membros(equipe) or autor.id in lideranca(sessao, equipe), "Só membros e liderança da equipe cadastram tarefas nela.")
        if autor.id not in lideranca(sessao, equipe):
            dados.prioridade = "normal"
    responsavel = dados.responsaveis_ids[0] if dados.responsaveis_ids else autor.id
    pessoas = {responsavel, *dados.responsaveis_ids}
    _conferir_pessoas(sessao, autor, equipe, pessoas)
    numero = (sessao.scalar(select(func.max(Tarefa.numero))) or 0) + 1
    tarefa = Tarefa(
        numero=numero, titulo=dados.titulo, descricao=dados.descricao, equipe_id=equipe.id if equipe else None, criado_por_id=autor.id,
        responsavel_id=responsavel, prazo=dados.prazo, prazo_original=dados.prazo, prioridade=dados.prioridade,
        ordem=-numero, criado_em=agora_utc(), recorrencia_id=dados.recorrencia_id, ocorrencia_em=dados.ocorrencia_em, tarefa_pai_id=dados.tarefa_pai_id,
    )
    tarefa.equipe = equipe
    tarefa.estagio_id = estagio_da_categoria(sessao, tarefa.equipe_id, "a_fazer")
    tarefa.checklist = [ItemChecklistTarefa(texto=t, posicao=i) for i, t in enumerate(dados.checklist)]
    tarefa.responsaveis = [ResponsavelTarefa(usuario_id=i) for i in sorted(pessoas)]
    tarefa.marcadores = _marcadores(sessao, equipe, dados.marcadores_ids)
    sessao.add(tarefa)
    sessao.flush()
    evento = _evento(sessao, tarefa, "criada", autor, "Tarefa criada pela recorrência" if dados.automatica else "Tarefa criada", prazo=dados.prazo.isoformat() if dados.prazo else None, responsavel=_nome(sessao.get(Usuario, responsavel)))
    if arquivos:
        sessao.flush()
        try:
            for nome, conteudo in arquivos:
                anexo = servico_anexos.guardar_arquivo(sessao, conteudo, nome, "tarefa-comentario", autor.id)
                sessao.add(AnexoEventoTarefa(evento_id=evento.id, anexo_id=anexo.id))
        except servico_anexos.ErroAnexo as erro:
            sessao.rollback()
            raise ErroTarefa(str(erro)) from erro
    anexos_txt = f" Ela já tem {len(arquivos)} arquivo(s) anexado(s)." if arquivos else ""
    quem = "A recorrência criada por " + _nome(autor) + " gerou para você" if dados.automatica else f"{_nome(autor)} atribuiu a você"
    prazo_txt = f", com prazo em {_data_hora(dados.prazo)}" if dados.prazo else " (prazo a definir)"
    _avisar(sessao, pessoas, f"Nova tarefa: {_rotulo(tarefa)}",
            f"{quem} a tarefa {_rotulo(tarefa)}{prazo_txt} "
            f"(prioridade {ROTULOS_PRIORIDADE[dados.prioridade].lower()}).{anexos_txt}", tarefa, f"tarefa-criada:{tarefa.id}",
            autor=None if dados.automatica else autor, evento="tarefas.atribuida")
    auditar(sessao, autor.login, "tarefas.criar", _rotulo(tarefa), autor_id=autor.id, alvo_tipo="tarefa", alvo_id=tarefa.id)
    sessao.commit()
    return tarefa


def _versao(tarefa: Tarefa, versao: int | None) -> None:
    if versao is not None and versao != tarefa.versao:
        raise ErroTarefa("A tarefa foi alterada por outra pessoa. Recarregue a página e tente de novo.", 409, "conflito")


def propagar_responsaveis(sessao: Session, mae: Tarefa, entraram: set[int], sairam: set[int]) -> None:
    """Reflete nas subtarefas abertas a mudança de responsáveis da mãe: quem entra na mãe entra nas subs; quem sai da mãe sai das subs.

    Cada sub pode ter responsáveis a mais (os que a mãe não tem ficam como estão). Sub concluída não muda (histórico).
    """
    if not entraram and not sairam:
        return
    principal_mae = mae.responsavel_id
    for sub in sessao.scalars(select(Tarefa).where(Tarefa.tarefa_pai_id == mae.id, Tarefa.status != "concluida")):
        atuais = envolvidos(sub)
        ficam = (atuais - sairam) | entraram
        if not ficam:
            continue  # nunca deixa a sub sem responsável
        sub.responsaveis = [p for p in sub.responsaveis if p.usuario_id in ficam] + [ResponsavelTarefa(usuario_id=i) for i in sorted(ficam - atuais)]
        if sub.responsavel_id not in ficam:
            sub.responsavel_id = principal_mae if principal_mae in ficam else sorted(ficam)[0]
        if atuais != ficam:
            sub.versao += 1
            _evento(sessao, sub, "editada", None, "Responsáveis atualizados a partir da tarefa mãe",
                    campos={"responsaveis": {"entraram": sorted(_nome(sessao.get(Usuario, i)) for i in ficam - atuais), "sairam": sorted(_nome(sessao.get(Usuario, i)) for i in atuais - ficam)}})


def editar(sessao: Session, autor: Usuario, tarefa: Tarefa, titulo: str, descricao: str, prioridade: str,
           responsaveis_ids: tuple[int, ...], marcadores_ids: tuple[uuid.UUID, ...], versao: int | None) -> Tarefa:
    _exigir_nao_concluida(tarefa, "editá-la")
    _exigir(pode_editar(sessao, autor, tarefa), "Você não pode editar esta tarefa.")
    _versao(tarefa, versao)
    if tarefa.controlada_externamente and (titulo != tarefa.titulo or descricao != tarefa.descricao):
        exigir_nao_controlada(tarefa, "alterar o título ou a descrição")
    if tarefa.equipe_id and not autor.superusuario and autor.id not in lideranca(sessao, tarefa.equipe):
        prioridade = tarefa.prioridade
    if not responsaveis_ids:
        raise ErroTarefa("A tarefa precisa de ao menos um responsável.")
    novos = set(responsaveis_ids)
    if tarefa.tarefa_pai_id is not None:
        # A subtarefa herda os responsáveis da mãe: só pode ter outros além deles
        mae = sessao.get(Tarefa, tarefa.tarefa_pai_id)
        retirados = envolvidos(mae) - novos if mae is not None else set()
        if retirados:
            raise ErroTarefa("Os responsáveis da tarefa mãe valem também na subtarefa e não podem ser retirados dela: " + ", ".join(sorted(_nome(sessao.get(Usuario, i)) for i in retirados)) + ".")
    _conferir_pessoas(sessao, autor, tarefa.equipe, novos - envolvidos(tarefa))
    mudancas = {}
    for campo, valor in (("titulo", titulo), ("descricao", descricao), ("prioridade", prioridade)):
        if getattr(tarefa, campo) != valor:
            mudancas[campo] = {"de": getattr(tarefa, campo), "para": valor}
            setattr(tarefa, campo, valor)
    antes = envolvidos(tarefa)
    if novos != antes:
        tarefa.responsaveis = [p for p in tarefa.responsaveis if p.usuario_id in novos] + [
            ResponsavelTarefa(usuario_id=i) for i in sorted(novos - antes)]
        entrou = novos - antes
        # O responsável principal é o primeiro da lista; se ele saiu, passa para o primeiro que ficou
        if tarefa.responsavel_id not in novos:
            tarefa.responsavel_id = next(i for i in responsaveis_ids if i in novos)
        mudancas["responsaveis"] = {"entraram": sorted(_nome(sessao.get(Usuario, i)) for i in entrou),
                                     "sairam": sorted(_nome(sessao.get(Usuario, i)) for i in antes - novos)}
        if tarefa.tarefa_pai_id is None:
            propagar_responsaveis(sessao, tarefa, entrou, antes - novos)
        if entrou:
            _avisar(sessao, entrou, f"Você entrou na tarefa {_rotulo(tarefa)}", f"{_nome(autor)} incluiu você como responsável pela tarefa {_rotulo(tarefa)}.",
                    tarefa, f"tarefa-responsavel:{tarefa.id}:{tarefa.versao}", autor=autor, evento="tarefas.atribuida")
    marcadores = _marcadores(sessao, tarefa.equipe, marcadores_ids)
    if {m.id for m in marcadores} != {m.id for m in tarefa.marcadores}:
        mudancas["marcadores"] = {"de": sorted(m.nome for m in tarefa.marcadores), "para": sorted(m.nome for m in marcadores)}
        tarefa.marcadores = marcadores
    if mudancas:
        tarefa.versao += 1
        _evento(sessao, tarefa, "editada", autor, "Tarefa editada", campos=mudancas)
    sessao.commit()
    return tarefa


def alterar_prazo(sessao: Session, autor: Usuario, tarefa: Tarefa, novo: datetime, justificativa: str, versao: int | None) -> Tarefa:
    _exigir_nao_concluida(tarefa, "alterar o prazo")
    _exigir(pode_editar(sessao, autor, tarefa), "Você não pode alterar o prazo desta tarefa.")
    _versao(tarefa, versao)
    if not justificativa.strip():
        raise ErroTarefa("Informe a justificativa da mudança de prazo.")
    anterior = tarefa.prazo
    if anterior is not None and _comparavel(anterior) == _comparavel(novo):
        raise ErroTarefa("O novo prazo é igual ao atual.")
    tarefa.prazo, tarefa.versao = novo, tarefa.versao + 1
    _evento(sessao, tarefa, "prazo", autor, "Prazo alterado", justificativa.strip(), de=anterior.isoformat() if anterior else None, para=novo.isoformat())
    corpo_aviso = (f"{_nome(autor)} alterou o prazo de {_data_hora(anterior)} para {_data_hora(novo)}." if anterior
                   else f"{_nome(autor)} definiu o prazo para {_data_hora(novo)}.") + f"\n\nJustificativa: {justificativa.strip()}"
    _avisar(sessao, envolvidos(tarefa), f"Prazo alterado: {_rotulo(tarefa)}", corpo_aviso,
            tarefa, f"tarefa-prazo:{tarefa.id}:{tarefa.versao}", autor=autor, evento="tarefas.prazo_alterado")
    # Tarefa atrasada com novo prazo no futuro (ou hoje) volta automaticamente para Em andamento
    if tarefa.status == "atrasado":
        agora = agora_utc()
        novo_local = _comparavel(novo).astimezone(FUSO_LOCAL).date()
        if novo_local >= agora.astimezone(FUSO_LOCAL).date():
            tarefa.status, tarefa.versao = "em_andamento", tarefa.versao + 1
            tarefa.estagio_id = estagio_da_categoria(sessao, tarefa.equipe_id, "em_andamento")
            _evento(sessao, tarefa, "status", autor, "Tarefa voltou para Em andamento (prazo prorrogado)", "", de="atrasado", para="em_andamento")
    sessao.commit()
    return tarefa


# ---------------------------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------------------------

ACOES_PIPELINE = {
    "iniciar": ("a_fazer", "em_andamento"),                        # tarefa pessoal (sem equipe)
    "solicitar_aprovacao": ("a_fazer", "em_aprovacao"),             # tarefa com equipe: entra na fila de aprovação
    "cancelar_aprovacao": ("em_aprovacao", "a_fazer"),              # volta para A fazer sem motivo
    "pausar": ("em_andamento", "a_fazer"),
    "entregar": ("em_andamento", "em_validacao"),
    "entregar_atrasado": ("atrasado", "em_validacao"),              # entrega da coluna Atrasado
    "pausar_atrasado": ("atrasado", "a_fazer"),                     # volta ao início da coluna Atrasado
    "validar": ("em_validacao", "concluida"),
    "devolver": ("em_validacao", "em_andamento"),
    "concluir": (None, "concluida"),
    "reabrir": ("concluida", "em_andamento"),
    "concluir_subtarefa": ("em_andamento", "concluida"),           # subtarefa: sem validação (também da coluna Atrasado)
}
EXIGEM_MOTIVO = ("devolver", "reabrir")


def estagio_da_categoria(sessao: Session, equipe_id: uuid.UUID | None, categoria: str, desejado: uuid.UUID | None = None) -> uuid.UUID | None:
    """Estágio (coluna) que a tarefa ocupa ao entrar na categoria: o pedido (se for da equipe e da categoria) ou o primeiro da categoria.

    Equipe sem estágios cadastrados (ou tarefa pessoal) devolve None: a tarefa fica só pela situação.
    """
    if equipe_id is None:
        return None
    if desejado is not None:
        escolhido = sessao.get(EstagioTarefa, desejado)
        if escolhido is None or escolhido.equipe_id != equipe_id or escolhido.categoria != categoria:
            raise ErroTarefa("O estágio escolhido não pertence a esta equipe ou não corresponde à situação de destino.")
        return escolhido.id
    return sessao.scalar(select(EstagioTarefa.id).where(EstagioTarefa.equipe_id == equipe_id, EstagioTarefa.categoria == categoria).order_by(EstagioTarefa.posicao).limit(1))


def reavaliar_marco(sessao: Session, marco_id: uuid.UUID | None) -> None:
    """Marco com todas as tarefas concluídas fica atingido (e volta a aberto se entrar tarefa nova ou reabrir), salvo decisão manual da liderança."""
    marco = sessao.get(MarcoTarefa, marco_id) if marco_id else None
    if marco is None or marco.atingido_manual:
        return
    sessao.flush()
    estados = list(sessao.scalars(select(Tarefa.status).where(Tarefa.marco_id == marco.id)))
    if estados and all(e == "concluida" for e in estados) and marco.atingido_em is None:
        marco.atingido_em = agora_utc()
        equipe = sessao.get(EquipeTarefas, marco.equipe_id)
        if equipe is not None:
            _avisar_equipe_marco(sessao, equipe, marco)
    elif not all(e == "concluida" for e in estados) and marco.atingido_em is not None:
        marco.atingido_em = None


def _avisar_equipe_marco(sessao: Session, equipe: EquipeTarefas, marco: MarcoTarefa) -> None:
    ids = lideranca(sessao, equipe) | membros(equipe)
    notificacoes.notificar(
        sessao, list(ids), f"Marco atingido: {marco.nome}", f"Todas as tarefas do marco \"{marco.nome}\" da equipe {equipe.nome} foram concluídas.",
        chave=f"tarefa-marco:{marco.id}:{agora_utc():%Y%m%d%H%M%S}", categoria="comunicado", link=f"/tarefas/equipes/{equipe.id}", evento="tarefas.marco_atingido")


def dias_em_aberto(tarefa: Tarefa, agora: datetime) -> int | None:
    """Dias corridos (no calendário de São Paulo) desde a criação, enquanto a tarefa não está concluída; `None` se já concluiu."""
    if tarefa.status == "concluida":
        return None
    return max(0, (agora.astimezone(FUSO_LOCAL).date() - _comparavel(tarefa.criado_em).astimezone(FUSO_LOCAL).date()).days)


def dias_ate_concluir(tarefa: Tarefa) -> int:
    """Dias corridos da criação até a conclusão (tarefa concluída)."""
    fim = _comparavel(tarefa.concluida_em or tarefa.atualizado_em).astimezone(FUSO_LOCAL).date()
    return max(0, (fim - _comparavel(tarefa.criado_em).astimezone(FUSO_LOCAL).date()).days)


def somente_maes():
    """Condição que deixa só as tarefas-mãe: as subtarefas têm quadro próprio e não entram nas listas, buscas e painéis."""
    return Tarefa.tarefa_pai_id.is_(None)


def registrar_nas_subtarefas(sessao: Session, mae: Tarefa, autor: Usuario, movimento: str, **dados) -> None:
    """Registra no histórico de cada subtarefa que a mãe foi movida (sem alterar situação, estágio, ordem nem versão da subtarefa). Sem commit."""
    for sub in sessao.scalars(select(Tarefa).where(Tarefa.tarefa_pai_id == mae.id).order_by(Tarefa.numero)):
        _evento(sessao, sub, "editada", autor, f"Tarefa mãe #{mae.numero} movida: {movimento}", mae=mae.numero, **dados)



def _numeros(tarefas: list[Tarefa]) -> str:
    return ", ".join(f"#{t.numero}" for t in tarefas)


def mover(sessao: Session, autor: Usuario, tarefa: Tarefa, acao: str, texto: str = "", versao: int | None = None, estagio_id: uuid.UUID | None = None) -> Tarefa:
    if acao not in ACOES_PIPELINE:
        raise ErroTarefa("Ação desconhecida.")
    _versao(tarefa, versao)
    if acao not in acoes(sessao, autor, tarefa):
        de = ROTULOS_STATUS[tarefa.status]
        if acao == "reabrir" and tarefa.tarefa_pai_id is not None and tarefa.status == "concluida" and eh_lider(sessao, autor, tarefa):
            raise ErroTarefa("A tarefa principal está em validação ou concluída: reabra a tarefa principal antes de reabrir a subtarefa.", 409, "conflito")
        # Mensagens que dizem o motivo certo (a genérica deixava a pessoa sem saber se era a situação da tarefa ou a permissão)
        if tarefa.controlada_externamente:
            raise ErroTarefa("Esta tarefa é controlada por outro módulo (ex.: Contratos): ela avança e conclui por lá, e aqui só dá para comentar.", 403, "sem_permissao")
        if acao in ("validar", "devolver") and tarefa.status == "em_validacao" and not eh_lider(sessao, autor, tarefa):
            raise ErroTarefa(f"Só a liderança da equipe pode {acao} uma entrega em validação. Peça a quem lidera a equipe ({tarefa.equipe.nome if tarefa.equipe else 'da tarefa'}).", 403, "sem_permissao")
        raise ErroTarefa(f"Não é possível \"{acao}\" esta tarefa agora (situação: {de}), ou você não tem permissão para isso.", 403, "sem_permissao")
    texto = (texto or "").strip()
    if acao == "devolver":
        # O motivo da devolução vem do editor rico: HTML sanitizado (editor vazio vira vazio e cai no "informe o motivo")
        try:
            texto = sanitizar_descricao(texto).strip()
        except ValueError as erro:
            raise ErroTarefa(str(erro)) from erro
    elif len(texto) > 4000:
        raise ErroTarefa("O texto passa de 4000 caracteres.")
    if acao in EXIGEM_MOTIVO and not texto:
        raise ErroTarefa("Informe o motivo.")
    # A tarefa principal só vai para validação sem subtarefas abertas (decisão de 2026-12-08)
    if acao in ("entregar", "entregar_atrasado") and tarefa.tarefa_pai_id is None:
        abertas = subtarefas_abertas(sessao, tarefa)
        if abertas:
            raise ErroTarefa(f"Conclua as subtarefas antes de entregar a tarefa para validação. Ainda abertas: {_numeros(abertas)}.", 409,
                             "subtarefas_abertas")
    de, para = tarefa.status, ACOES_PIPELINE[acao][1]
    # Tarefa sem equipe não passa por validação: a entrega já conclui
    if acao == "entregar" and tarefa.equipe is None:
        para = "concluida"
    agora = agora_utc()
    # Contabiliza o tempo em andamento (inclui tarefas vindas de "atrasado", que ainda carregam em_andamento_desde)
    if tarefa.em_andamento_desde is not None:
        tarefa.segundos_em_andamento += max(0, int((agora - _comparavel(tarefa.em_andamento_desde)).total_seconds()))
        tarefa.em_andamento_desde = None
    # Registra quando entrou/saiu de "em aprovação" (mede tempo de espera)
    if de == "em_aprovacao":
        tarefa.em_aprovacao_desde = None
    if para == "em_aprovacao":
        tarefa.em_aprovacao_desde = agora
        tarefa.iniciada_em = tarefa.iniciada_em or agora
    if para == "em_andamento":
        tarefa.em_andamento_desde = agora
        tarefa.iniciada_em = tarefa.iniciada_em or agora
    if para == "em_validacao":
        tarefa.entregue_em = agora
    tarefa.concluida_em = agora if para == "concluida" else None
    tarefa.status, tarefa.versao = para, tarefa.versao + 1
    tarefa.estagio_id = estagio_da_categoria(sessao, tarefa.equipe_id, para, estagio_id)
    reavaliar_marco(sessao, tarefa.marco_id)
    # RDM: concluir a tarefa leva a RDM aprovada a "concluída e implantada"; reabrir a devolve a "aprovada"
    from app.services.tarefas import servico_rdm

    servico_rdm.ao_mudar_status(sessao, tarefa, para)
    tipo = {"entregar": "entregue", "entregar_atrasado": "entregue", "validar": "validada", "devolver": "devolvida", "reabrir": "reaberta"}.get(acao, "status")
    titulos = {
        "iniciar": "Tarefa iniciada",
        "solicitar_aprovacao": "Enviada para aprovação (RDM obrigatória)",
        "cancelar_aprovacao": "Aprovação cancelada: voltou para A fazer",
        "pausar": "Tarefa voltou para A fazer",
        "pausar_atrasado": "Tarefa voltou para A fazer",
        "entregar": "Entregue para validação",
        "entregar_atrasado": "Entregue para validação",
        "validar": "Entrega validada: tarefa concluída",
        "devolver": "Entrega devolvida",
        "concluir": "Tarefa concluída pela liderança",
        "reabrir": "Tarefa reaberta",
        "concluir_subtarefa": "Subtarefa concluída",
    }
    if acao == "entregar" and para == "concluida":
        tipo, titulos["entregar"] = "status", "Tarefa concluída"
    _evento(sessao, tarefa, tipo, autor, titulos[acao], texto, de=de, para=para)
    registrar_nas_subtarefas(sessao, tarefa, autor, f"{ROTULOS_STATUS[de]} → {ROTULOS_STATUS[para]}", de=de, para=para)
    # Mãe validada (ou concluída pela liderança): todas as subtarefas ainda abertas são concluídas junto com ela
    if para == "concluida" and acao in ("validar", "concluir", "entregar"):
        _concluir_subtarefas(sessao, autor, tarefa, agora)
    _avisos_pipeline(sessao, autor, tarefa, acao, para, texto)
    sessao.commit()
    return tarefa


def _concluir_subtarefas(sessao: Session, autor: Usuario, mae: Tarefa, agora) -> None:
    """Conclui as subtarefas abertas da mãe validada: situação, estágio, marco, histórico e avisos. As controladas por outro módulo ficam de fora. Sem commit."""
    for sub in sessao.scalars(select(Tarefa).where(Tarefa.tarefa_pai_id == mae.id, Tarefa.status != "concluida").order_by(Tarefa.numero)):
        if sub.controlada_externamente:
            continue
        de = sub.status
        if sub.em_andamento_desde is not None:
            sub.segundos_em_andamento += max(0, int((agora - _comparavel(sub.em_andamento_desde)).total_seconds()))
            sub.em_andamento_desde = None
        sub.iniciada_em = sub.iniciada_em or agora
        sub.entregue_em = sub.entregue_em or agora
        sub.status, sub.concluida_em, sub.versao = "concluida", agora, sub.versao + 1
        sub.estagio_id = estagio_da_categoria(sessao, sub.equipe_id, "concluida")
        reavaliar_marco(sessao, sub.marco_id)
        _evento(sessao, sub, "validada", autor, f"Concluída junto com a tarefa mãe #{mae.numero}", "", de=de, para="concluida", mae=mae.numero)
        notificacoes.encerrar(sessao, prefixo=f"tarefa-validacao:{sub.id}:")
        notificacoes.encerrar(sessao, prefixo=f"tarefa-validacao-parada:{sub.id}:")
        notificacoes.encerrar(sessao, prefixo=f"tarefa-prazo-aviso:{sub.id}:")
        _avisar(sessao, envolvidos(sub), f"Tarefa concluída: {_rotulo(sub)}", f"{_nome(autor)} validou a tarefa mãe {_rotulo(mae)}; a subtarefa {_rotulo(sub)} foi concluída junto com ela.",
                sub, f"tarefa-concluida:{sub.id}:{sub.versao}", autor=autor, categoria="comunicado", evento="tarefas.concluida")


def _avisos_pipeline(sessao: Session, autor: Usuario, tarefa: Tarefa, acao: str, para: str, texto: str) -> None:
    executores = envolvidos(tarefa)
    lideres = lideranca(sessao, tarefa.equipe) if tarefa.equipe else ({tarefa.criado_por_id} - {None})
    prefixo_validacao = f"tarefa-validacao:{tarefa.id}:"
    prefixo_aprovacao = f"tarefa-aprovacao:{tarefa.id}:"
    # Tarefa enviada para aprovação: liderança precisa analisar a RDM
    if acao == "solicitar_aprovacao":
        _avisar(sessao, lideres, f"RDM aguardando aprovação: {_rotulo(tarefa)}",
                f"{_nome(autor)} solicitou aprovação para a tarefa {_rotulo(tarefa)}. Preencha a RDM e encaminhe para revisão.",
                tarefa, f"{prefixo_aprovacao}{tarefa.versao}", autor=autor, categoria="pendencia", prioridade="alta", evento="tarefas.aguardando_validacao")
        return
    # Cancelar aprovação ou aprovação concedida: encerra os avisos de aprovação pendente
    if acao == "cancelar_aprovacao" or para == "em_andamento":
        notificacoes.encerrar(sessao, prefixo=prefixo_aprovacao)
    if acao in ("entregar", "entregar_atrasado") and para == "em_validacao":
        _avisar(sessao, lideres, f"Aguardando validação: {_rotulo(tarefa)}",
                f"{_nome(autor)} entregou a tarefa {_rotulo(tarefa)} para validação." + (f"\n\nComentário: {texto}" if texto else ""),
                tarefa, f"{prefixo_validacao}{tarefa.versao}", autor=autor, categoria="pendencia", prioridade="alta", evento="tarefas.aguardando_validacao")
        return
    # Qualquer saída de "em validação" encerra os avisos de validação pendente
    notificacoes.encerrar(sessao, prefixo=prefixo_validacao)
    notificacoes.encerrar(sessao, prefixo=f"tarefa-validacao-parada:{tarefa.id}:")
    if acao == "validar":
        _avisar(sessao, executores, f"Entrega validada: {_rotulo(tarefa)}", f"{_nome(autor)} validou a entrega. A tarefa {_rotulo(tarefa)} está concluída.",
                tarefa, f"tarefa-validada:{tarefa.id}:{tarefa.versao}", autor=autor, categoria="comunicado", evento="tarefas.entrega_validada")
    elif acao == "devolver":
        _avisar(sessao, executores, f"Entrega devolvida: {_rotulo(tarefa)}",
                f"{_nome(autor)} devolveu a tarefa {_rotulo(tarefa)} para ajustes.\n\nMotivo: {texto_da_descricao(texto)}",
                tarefa, f"tarefa-devolvida:{tarefa.id}:{tarefa.versao}", autor=autor, categoria="pendencia", prioridade="alta", evento="tarefas.entrega_devolvida")
    elif acao == "reabrir":
        _avisar(sessao, executores, f"Tarefa reaberta: {_rotulo(tarefa)}", f"{_nome(autor)} reabriu a tarefa {_rotulo(tarefa)}.\n\nMotivo: {texto}",
                tarefa, f"tarefa-reaberta:{tarefa.id}:{tarefa.versao}", autor=autor, categoria="pendencia", evento="tarefas.reaberta")
    elif acao in ("concluir",) or (acao == "entregar" and para == "concluida"):
        _avisar(sessao, executores | lideres, f"Tarefa concluída: {_rotulo(tarefa)}", f"{_nome(autor)} concluiu a tarefa {_rotulo(tarefa)}.",
                tarefa, f"tarefa-concluida:{tarefa.id}:{tarefa.versao}", autor=autor, categoria="comunicado", evento="tarefas.concluida")
    if para == "concluida":
        notificacoes.encerrar(sessao, prefixo=f"tarefa-prazo-aviso:{tarefa.id}:")


# ---------------------------------------------------------------------------------------------
# Transferência, comentários, checklist e exclusão
# ---------------------------------------------------------------------------------------------

def transferir(sessao: Session, autor: Usuario, tarefa: Tarefa, para_id: int, justificativa: str, novo_prazo: datetime | None,
               versao: int | None) -> Tarefa:
    _exigir_nao_concluida(tarefa, "transferi-la")
    _exigir("transferir" in acoes(sessao, autor, tarefa), "Você não pode transferir esta tarefa.")
    _versao(tarefa, versao)
    if not justificativa.strip():
        raise ErroTarefa("Informe a justificativa da transferência.")
    destino = _usuario_ativo(sessao, para_id)
    if destino.id == tarefa.responsavel_id:
        raise ErroTarefa("Essa pessoa já é a responsável.")
    lider = eh_lider(sessao, autor, tarefa)
    if tarefa.equipe is not None and not lider and destino.id not in membros(tarefa.equipe):
        raise ErroTarefa("Transferência só para membros da equipe. Para outra pessoa, peça à liderança.")
    anterior = sessao.get(Usuario, tarefa.responsavel_id) if tarefa.responsavel_id else None
    antes_transferencia = envolvidos(tarefa)
    tarefa.responsaveis = [p for p in tarefa.responsaveis if p.usuario_id != tarefa.responsavel_id] + (
        [] if destino.id in envolvidos(tarefa) else [ResponsavelTarefa(usuario_id=destino.id)])
    tarefa.responsavel_id = destino.id
    if tarefa.tarefa_pai_id is None:
        depois = envolvidos(tarefa)
        propagar_responsaveis(sessao, tarefa, depois - antes_transferencia, antes_transferencia - depois)
    prazo_anterior = tarefa.prazo
    if novo_prazo is not None and (tarefa.prazo is None or _comparavel(novo_prazo) != _comparavel(tarefa.prazo)):
        tarefa.prazo = novo_prazo
    tarefa.versao += 1
    _evento(sessao, tarefa, "transferida", autor, f"Transferida de {_nome(anterior)} para {_nome(destino)}", justificativa.strip(),
            de=_nome(anterior), para=_nome(destino), prazo_de=prazo_anterior.isoformat() if prazo_anterior and tarefa.prazo != prazo_anterior else None,
            prazo_para=tarefa.prazo.isoformat() if tarefa.prazo and tarefa.prazo != prazo_anterior else None)
    prazo_aviso = f" (prazo {_data_hora(tarefa.prazo)})" if tarefa.prazo else ""
    _avisar(sessao, {destino.id}, f"Tarefa transferida para você: {_rotulo(tarefa)}",
            f"{_nome(autor)} transferiu a você a tarefa {_rotulo(tarefa)}{prazo_aviso}.\n\nJustificativa: {justificativa.strip()}",
            tarefa, f"tarefa-transferida:{tarefa.id}:{tarefa.versao}", autor=autor, evento="tarefas.atribuida")
    sessao.commit()
    return tarefa


def _mencionados(sessao: Session, autor: Usuario, tarefa: Tarefa, texto: str) -> set[int]:
    """Pessoas citadas com @login no comentário que podem ver a tarefa (responsáveis, criador, equipe, liderança e seguidores)."""
    logins = {m.lower() for m in re.findall(r"@([A-Za-z0-9._-]+)", texto or "")}
    if not logins:
        return set()
    visiveis = envolvidos(tarefa) | ({tarefa.criado_por_id} - {None}) | seguidores(sessao, tarefa)
    if tarefa.equipe is not None:
        visiveis |= membros(tarefa.equipe) | lideranca(sessao, tarefa.equipe)
    achados = set(sessao.scalars(select(Usuario.id).where(func.lower(Usuario.login).in_(logins), Usuario.ativo.is_(True))))
    return (achados & visiveis) - {autor.id}


def comentar(sessao: Session, autor: Usuario, tarefa: Tarefa, texto: str, arquivos: list[tuple[str, BinaryIO]], em_resposta_a: uuid.UUID | None = None) -> EventoTarefa:
    _exigir("comentar" in acoes(sessao, autor, tarefa), "Você não pode comentar nesta tarefa.")
    # O comentário vem do editor rico: HTML sanitizado (editor vazio vira vazio) ou texto simples; menções, avisos e limites usam o texto puro
    try:
        texto = sanitizar_descricao((texto or "").strip()).strip()
    except ValueError as erro:
        raise ErroTarefa(str(erro)) from erro
    puro = texto_da_descricao(texto).strip()
    if not puro and not arquivos:
        raise ErroTarefa("Escreva um comentário ou anexe um arquivo.")
    if len(puro) > 4000:
        raise ErroTarefa(f"O comentário passa de 4000 caracteres ({len(puro)}).")
    if len(arquivos) > MAXIMO_ANEXOS:
        raise ErroTarefa(f"Envie no máximo {MAXIMO_ANEXOS} arquivos por vez.")
    titulo = "Comentário" if puro else ("Anexo" if len(arquivos) == 1 else f"{len(arquivos)} anexos")
    # Resposta: guarda quem e o que foi respondido (o trecho fica salvo, para a citação continuar legível se o original for removido depois)
    citado = None
    if em_resposta_a is not None:
        citado = sessao.get(EventoTarefa, em_resposta_a)
        # Qualquer registro com texto da linha do tempo pode ser respondido: comentário, entrega para validação, devolução, validação, prorrogação...
        if citado is None or citado.tarefa_id != tarefa.id or citado.tipo == "removido" or citado.removido_em is not None or not (citado.texto or "").strip():
            raise ErroTarefa("O registro a responder não existe nesta tarefa ou não tem texto.", 404, "nao_encontrado")
    evento = _evento(sessao, tarefa, "comentario", autor, titulo, texto,
                     resposta_a=str(citado.id) if citado else None, resposta_autor=citado.autor_nome if citado else None,
                     resposta_texto=(texto_da_descricao(citado.texto)[:240] + ("…" if len(texto_da_descricao(citado.texto)) > 240 else "")) if citado else None)
    sessao.flush()
    try:
        for nome, conteudo in arquivos:
            anexo = servico_anexos.guardar_arquivo(sessao, conteudo, nome, "tarefa-comentario", autor.id)
            sessao.add(AnexoEventoTarefa(evento_id=evento.id, anexo_id=anexo.id))
    except servico_anexos.ErroAnexo as erro:
        sessao.rollback()
        raise ErroTarefa(str(erro)) from erro
    tarefa.atualizado_em = agora_utc()
    outros = (envolvidos(tarefa) | ({tarefa.criado_por_id} - {None}))
    mencionados = _mencionados(sessao, autor, tarefa, puro)
    outros -= mencionados
    if mencionados:
        _avisar(sessao, mencionados, f"{_nome(autor)} mencionou você em {_rotulo(tarefa)}", f"{_nome(autor)} escreveu:\n\n{puro[:300]}",
                tarefa, f"tarefa-mencao:{evento.id}", autor=autor, categoria="atribuicao", prioridade="alta", evento="tarefas.mencao")
    resumo = puro[:300] + ("…" if len(puro) > 300 else "") if puro else f"{len(arquivos)} arquivo(s) anexado(s)."
    _avisar(sessao, outros, f"Novo comentário em {_rotulo(tarefa)}", f"{_nome(autor)} comentou:\n\n{resumo}",
            tarefa, f"tarefa-comentario:{evento.id}", autor=autor, categoria="comunicado", exceto=mencionados, evento="tarefas.comentario")
    sessao.commit()
    return evento


def remover_evento(sessao: Session, autor: Usuario, tarefa: Tarefa, evento_id: uuid.UUID, motivo: str) -> EventoTarefa:
    _exigir(autor.superusuario, "Só um SuperRoot remove itens da linha do tempo.")
    evento = sessao.get(EventoTarefa, evento_id)
    if evento is None or evento.tarefa_id != tarefa.id:
        raise ErroTarefa("Evento não encontrado.", 404, "nao_encontrado")
    if not motivo.strip():
        raise ErroTarefa("Informe o motivo da remoção.")
    evento.removido_em, evento.removido_por_nome, evento.motivo_remocao = agora_utc(), _nome(autor), motivo.strip()
    for vinculo in evento.anexos:
        servico_anexos.descartar(vinculo.anexo)
    _evento(sessao, tarefa, "removido", autor, "Item da linha do tempo removido", motivo.strip(), evento=str(evento.id))
    sessao.commit()
    return evento


def checklist(sessao: Session, autor: Usuario, tarefa: Tarefa, acao: str, texto: str = "", item_id: uuid.UUID | None = None) -> Tarefa:
    _exigir(pode_editar(sessao, autor, tarefa), "Você não pode alterar o checklist desta tarefa.")
    if acao == "incluir":
        if not texto.strip():
            raise ErroTarefa("Escreva o item.")
        tarefa.checklist.append(ItemChecklistTarefa(texto=texto.strip()[:300], posicao=len(tarefa.checklist)))
        descricao = f"Item incluído: {texto.strip()}"
    else:
        item = next((i for i in tarefa.checklist if i.id == item_id), None)
        if item is None:
            raise ErroTarefa("Item não encontrado.", 404, "nao_encontrado")
        if acao == "marcar":
            item.concluido_em = None if item.concluido_em else agora_utc()
            descricao = f"Item {'concluído' if item.concluido_em else 'reaberto'}: {item.texto}"
        else:
            tarefa.checklist.remove(item)
            descricao = f"Item removido: {item.texto}"
    _evento(sessao, tarefa, "checklist", autor, descricao)
    sessao.commit()
    return tarefa


def excluir(sessao: Session, autor: Usuario, tarefa: Tarefa) -> None:
    _exigir("excluir" in acoes(sessao, autor, tarefa), "Só quem criou a tarefa ou a liderança pode excluí-la.")
    for prefixo in ("tarefa-", ):
        notificacoes.encerrar(sessao, prefixo=f"{prefixo}validacao:{tarefa.id}:")
    auditar(sessao, autor.login, "tarefas.excluir", _rotulo(tarefa), autor_id=autor.id, alvo_tipo="tarefa", alvo_id=tarefa.id)
    sessao.delete(tarefa)
    sessao.commit()


# ---------------------------------------------------------------------------------------------
# Carga, listas e indicadores
# ---------------------------------------------------------------------------------------------

def carga(tarefa: Tarefa, agora: datetime) -> float:
    """Peso da prioridade × urgência do prazo (só a fazer e em andamento)."""
    # Tarefas controladas por outro módulo (medem trabalho de contratos) não pesam na carga da pessoa
    if tarefa.status not in OPERACIONAIS or tarefa.controlada_externamente:
        return 0.0
    if tarefa.prazo is None:
        return PESOS[tarefa.prioridade]
    dias = (_comparavel(tarefa.prazo) - agora).total_seconds() / 86400
    urgencia = 4 if dias < 0 else 3 if dias < 3 else 2 if dias <= 7 else 1.5 if dias <= 15 else 1
    return PESOS[tarefa.prioridade] * urgencia


def faixa(pontos: float) -> str:
    return "Baixa ocupação" if pontos <= 20 else "Ocupação moderada" if pontos <= 40 else "Alta ocupação" if pontos <= 60 else "Sobrecarga crítica"


def subtarefas_em_validacao(sessao: Session, maes: list[Tarefa]) -> int:
    """Quantas subtarefas das tarefas-mãe dadas aguardam validação (as subtarefas não entram nos demais contadores)."""
    ids = [t.id for t in maes if t.tarefa_pai_id is None]
    if not ids:
        return 0
    return sessao.scalar(select(func.count()).select_from(Tarefa).where(Tarefa.tarefa_pai_id.in_(ids), Tarefa.status == "em_validacao")) or 0


def indicadores(tarefas: list[Tarefa], agora: datetime, usuario_id: int | None = None, em_subtarefas: int = 0) -> dict:
    """Totais para os cartões. Com `usuario_id`, a carga é a dessa pessoa (tarefas em que está envolvida).

    `em_subtarefas` (de `subtarefas_em_validacao`) é informado à parte: não altera `em_validacao`, que só conta as tarefas da lista.
    """
    hoje = agora.astimezone(__import__("zoneinfo").ZoneInfo("America/Sao_Paulo")).date()
    operacionais = [t for t in tarefas if t.status in OPERACIONAIS]
    def local(d):  # noqa: E306
        return _comparavel(d).astimezone(__import__("zoneinfo").ZoneInfo("America/Sao_Paulo")).date()
    pontos = sum(carga(t, agora) for t in tarefas if usuario_id is None or usuario_id in envolvidos(t))
    return {
        "operacionais": len(operacionais),
        "atrasadas": sum(1 for t in operacionais if _comparavel(t.prazo) < agora),
        "vencem_hoje": sum(1 for t in operacionais if local(t.prazo) == hoje and _comparavel(t.prazo) >= agora),
        "criticas": sum(1 for t in operacionais if t.prioridade == "critica"),
        "em_validacao": sum(1 for t in tarefas if t.status == "em_validacao"),
        "subtarefas_em_validacao": em_subtarefas,
        "concluidas": sum(1 for t in tarefas if t.status == "concluida"),
        "carga": round(pontos, 1),
        "faixa": faixa(pontos),
    }


def equipes_visiveis(sessao: Session, usuario: Usuario) -> list[EquipeTarefas]:
    """Equipes em que a pessoa é membro ou liderança (e as abaixo das que lidera); SuperRoot vê todas."""
    todas = list(sessao.scalars(select(EquipeTarefas).where(EquipeTarefas.ativa.is_(True)).order_by(EquipeTarefas.nome)))
    if usuario.superusuario:
        return todas
    return [e for e in todas if usuario.id in membros(e) or usuario.id in lideranca(sessao, e)]


def equipes_lideradas(sessao: Session, usuario: Usuario) -> list[EquipeTarefas]:
    return [e for e in equipes_visiveis(sessao, usuario) if usuario.superusuario or usuario.id in lideranca(sessao, e)]


def minhas(sessao: Session, usuario: Usuario) -> list[Tarefa]:
    """Tarefas em que a pessoa está envolvida ou que criou. As nascidas de outro módulo (Contratos) ficam só na equipe, fora da fila pessoal."""
    envolvida = select(ResponsavelTarefa.tarefa_id).where(ResponsavelTarefa.usuario_id == usuario.id)
    return list(sessao.scalars(select(Tarefa).where(
        or_(Tarefa.id.in_(envolvida), Tarefa.criado_por_id == usuario.id, Tarefa.responsavel_id == usuario.id), Tarefa.origem_tipo.is_(None), somente_maes())))


def agenda(sessao: Session, pessoa: Usuario, de: datetime, ate: datetime) -> list[Tarefa]:
    """Tarefas em que a pessoa está envolvida (responsável) para o painel de atribuição.

    Entram todas as abertas (a fazer, em andamento e em validação), qualquer que seja o prazo, e as
    concluídas dentro do período. Por decisão do usuário, quem atribui vê o título de todas elas.
    """
    envolvida = select(ResponsavelTarefa.tarefa_id).where(ResponsavelTarefa.usuario_id == pessoa.id)
    consulta = select(Tarefa).where(
        or_(Tarefa.id.in_(envolvida), Tarefa.responsavel_id == pessoa.id),
        or_(Tarefa.status != "concluida", Tarefa.concluida_em.between(de, ate)), somente_maes(),
    )
    return sorted(sessao.scalars(consulta), key=lambda t: (_comparavel(t.prazo), t.numero))


def da_equipe(sessao: Session, usuario: Usuario, equipe_id: uuid.UUID) -> tuple[EquipeTarefas, list[Tarefa]]:
    equipe = sessao.get(EquipeTarefas, equipe_id)
    if equipe is None or equipe not in equipes_visiveis(sessao, usuario):
        raise ErroTarefa("Equipe não encontrada.", 404, "nao_encontrado")
    ids = [e.id for e in _com_subequipes(sessao, equipe)] if (usuario.superusuario or usuario.id in lideranca(sessao, equipe)) else [equipe.id]
    return equipe, list(sessao.scalars(select(Tarefa).where(Tarefa.equipe_id.in_(ids), somente_maes())))


def _com_subequipes(sessao: Session, equipe: EquipeTarefas) -> list[EquipeTarefas]:
    todas = list(sessao.scalars(select(EquipeTarefas)))
    resultado, fila = [equipe], [equipe.id]
    while fila:
        pai = fila.pop()
        for e in todas:
            if e.equipe_pai_id == pai and e not in resultado:
                resultado.append(e)
                fila.append(e.id)
    return resultado


def da_pessoa(sessao: Session, usuario: Usuario, pessoa: Usuario) -> list[Tarefa]:
    """Tarefas de uma pessoa, vistas por ela mesma, pelo SuperRoot ou pela liderança (só as das equipes lideradas)."""
    tarefas = minhas(sessao, pessoa)
    if usuario.superusuario or usuario.id == pessoa.id:
        return tarefas
    visiveis = [t for t in tarefas if t.equipe is not None and usuario.id in lideranca(sessao, t.equipe)]
    if not visiveis and not any(pessoa.id in membros(e) for e in equipes_lideradas(sessao, usuario)):
        raise ErroTarefa("Pessoa fora das equipes que você lidera.", 403, "sem_permissao")
    return visiveis


def carga_das_pessoas(sessao: Session, ids: set[int], agora: datetime) -> dict[int, dict]:
    """Carga e contagens por pessoa (seletor de responsável e visão da liderança)."""
    resultado = {i: {"carga": 0.0, "a_fazer": 0, "em_aprovacao": 0, "em_andamento": 0, "atrasado": 0, "atrasadas": 0} for i in ids}
    if not ids:
        return resultado
    linhas = sessao.execute(select(ResponsavelTarefa.usuario_id, Tarefa).join(Tarefa, Tarefa.id == ResponsavelTarefa.tarefa_id)
                            .where(ResponsavelTarefa.usuario_id.in_(ids), Tarefa.status.in_(OPERACIONAIS), somente_maes()))
    for usuario_id, tarefa in linhas:
        r = resultado[usuario_id]
        r["carga"] += carga(tarefa, agora)
        r[tarefa.status] += 1
        r["atrasadas"] += int(tarefa.prazo is not None and _comparavel(tarefa.prazo) < agora)
    for r in resultado.values():
        r["carga"] = round(r["carga"], 1)
        r["faixa"] = faixa(r["carga"])
    return resultado


# ---------------------------------------------------------------------------------------------
# Lembretes diários (timer das 07:00)
# ---------------------------------------------------------------------------------------------

def _registrar_escalonamento(sessao: Session, tarefa: Tarefa, dias_atraso: int, prazo: date, memorial: dict[int, list[tuple[Tarefa, int]]]) -> bool:
    """Põe a tarefa atrasada no memorial de cada líder (nível 1: liderança direta; nível 2, a partir de 3 dias: as equipes acima).

    Devolve se a tarefa foi escalonada. Cada nível entra na linha do tempo da tarefa (evento `escalonada`) uma vez por prazo.
    """
    # `lideranca()` soma a equipe e todas as acima: nível 1 = só a liderança direta; nível 2 = quem está acima dela
    acima = lideranca(sessao, sessao.get(EquipeTarefas, tarefa.equipe.equipe_pai_id)) if tarefa.equipe and tarefa.equipe.equipe_pai_id else set()
    direta = (lideranca(sessao, tarefa.equipe) - acima) if tarefa.equipe else ({tarefa.criado_por_id} - {None})
    niveis = []
    if dias_atraso >= DIAS_ESCALONAR_LIDERANCA:
        niveis.append((1, direta))
    if dias_atraso >= DIAS_ESCALONAR_ACIMA:
        niveis.append((2, acima - direta))
    ja_registrados = {(e.dados.get("nivel"), e.dados.get("prazo")) for e in sessao.scalars(
        select(EventoTarefa).where(EventoTarefa.tarefa_id == tarefa.id, EventoTarefa.tipo == "escalonada"))}
    escalonada = False
    for nivel, ids in niveis:
        if not ids:
            continue
        escalonada = True
        for uid in ids:
            memorial.setdefault(uid, []).append((tarefa, dias_atraso))
        if (nivel, prazo.isoformat()) not in ja_registrados:
            _evento(sessao, tarefa, "escalonada", None, f"Escalonada (nível {nivel}): atrasada há {dias_atraso} dia(s)",
                    nivel=nivel, prazo=prazo.isoformat(), dias_atraso=dias_atraso, avisados=len(ids))
    return escalonada


def _enviar_memoriais(sessao: Session, memorial: dict[int, list[tuple[Tarefa, int]]], dia: date) -> int:
    """Um aviso (caixa + e-mail) por líder e por dia, com a tabela das tarefas atrasadas escalonadas para ele. Devolve quantos líderes receberam."""
    base = obter_configuracao().url_publica.rstrip("/")
    agora = agora_utc()
    nomes = {u.id: (u.nome_completo or u.login) for u in sessao.scalars(
        select(Usuario).where(Usuario.id.in_({t.responsavel_id for lista in memorial.values() for t, _ in lista if t.responsavel_id}))
    )}
    enviados = 0
    for uid, lista in memorial.items():
        unicas = sorted({t.id: (t, d) for t, d in lista}.values(), key=lambda x: (-x[1], x[0].numero))
        linhas = ["| Nº | Título | Responsável | Atraso | Em aberto | Link |", "| --- | --- | --- | --- | --- | --- |"]
        linhas += [f"| #{t.numero} | {t.titulo.replace('|', '/')} | {nomes.get(t.responsavel_id, 'sem responsável')} | {d} dia(s) | {dias_em_aberto(t, agora) or 0} dia(s) | {base}/tarefas/{t.numero} |" for t, d in unicas]
        corpo = (f"Você tem **{len(unicas)} tarefa(s) atrasada(s)** nas equipes que lidera. Cobre o andamento ou renegocie os prazos.\n\n" + "\n".join(linhas))
        aviso = notificacoes.notificar(
            sessao, [uid], f"Tarefas atrasadas das suas equipes: {len(unicas)}", corpo, chave=f"tarefa-escalonada:{uid}:{dia}",
            categoria="prazo", prioridade="alta", link="/tarefas", evento="tarefas.escalonada")
        enviados += 1 if aviso is not None else 0
    return enviados


def marcar_atrasadas(sessao: Session, dia: date) -> int:
    """Transição automática: Em andamento + prazo vencido → Atrasado (sem commit; chame antes de lembrar)."""
    agora = agora_utc()
    marcadas = 0
    for tarefa in sessao.scalars(select(Tarefa).where(Tarefa.status == "em_andamento")):
        if tarefa.prazo is None:
            continue
        prazo = _comparavel(tarefa.prazo).astimezone(FUSO_LOCAL).date()
        if prazo < dia:
            tarefa.status, tarefa.versao = "atrasado", tarefa.versao + 1
            tarefa.estagio_id = estagio_da_categoria(sessao, tarefa.equipe_id, "atrasado")
            _evento(sessao, tarefa, "status", None, "Tarefa marcada como atrasada (prazo vencido)", "", de="em_andamento", para="atrasado")
            marcadas += 1
    return marcadas


def lembrar(sessao: Session, dia: date) -> dict[str, int]:
    """Marca em_andamento com prazo vencido como atrasado, envia lembretes de prazo e verifica validações paradas."""
    agora = agora_utc()
    memorial: dict[int, list[tuple[Tarefa, int]]] = {}  # líder → tarefas atrasadas escalonadas para ele (um aviso por dia)
    contagem = {"vencem_amanha": 0, "atrasadas": 0, "validacao_parada": 0, "escalonadas": 0, "tarefas_escalonadas": 0,
                "marcadas_atrasadas": marcar_atrasadas(sessao, dia)}
    for tarefa in sessao.scalars(select(Tarefa).where(Tarefa.status.in_(OPERACIONAIS))):
        if tarefa.prazo is None:
            continue
        prazo = _comparavel(tarefa.prazo).astimezone(__import__("zoneinfo").ZoneInfo("America/Sao_Paulo")).date()
        if prazo == dia + timedelta(days=1):
            _avisar(sessao, envolvidos(tarefa), f"Vence amanhã: {_rotulo(tarefa)}", f"A tarefa {_rotulo(tarefa)} vence amanhã, {_data_hora(tarefa.prazo)}.",
                    tarefa, f"tarefa-prazo-aviso:{tarefa.id}:amanha:{prazo}", categoria="prazo", evento="tarefas.vence_amanha")
            contagem["vencem_amanha"] += 1
        elif prazo < dia:
            _avisar(sessao, envolvidos(tarefa), f"Tarefa atrasada: {_rotulo(tarefa)}",
                    f"A tarefa {_rotulo(tarefa)} passou do prazo ({_data_hora(tarefa.prazo)}). Atualize o andamento ou peça nova data.",
                    tarefa, f"tarefa-prazo-aviso:{tarefa.id}:atrasada:{dia}", categoria="prazo", prioridade="alta", evento="tarefas.atrasada")
            contagem["atrasadas"] += 1
            contagem["tarefas_escalonadas"] += _registrar_escalonamento(sessao, tarefa, (dia - prazo).days, prazo, memorial)
    contagem["escalonadas"] = _enviar_memoriais(sessao, memorial, dia)
    limite = agora - timedelta(days=DIAS_VALIDACAO_PARADA)
    for tarefa in sessao.scalars(select(Tarefa).where(Tarefa.status == "em_validacao", Tarefa.entregue_em <= limite)):
        lideres = lideranca(sessao, tarefa.equipe) if tarefa.equipe else ({tarefa.criado_por_id} - {None})
        _avisar(sessao, lideres, f"Validação pendente há {DIAS_VALIDACAO_PARADA}+ dias: {_rotulo(tarefa)}",
                f"A entrega da tarefa {_rotulo(tarefa)} aguarda sua validação desde {_data_hora(tarefa.entregue_em)}. Valide ou devolva com o motivo.",
                tarefa, f"tarefa-validacao-parada:{tarefa.id}:{tarefa.versao}", categoria="pendencia", prioridade="alta", janela=True, evento="tarefas.aguardando_validacao")
        contagem["validacao_parada"] += 1
    sessao.commit()
    return contagem


# ---------------------------------------------------------------------------------------------
# Equipes, marcadores e ordem
# ---------------------------------------------------------------------------------------------

def pode_configurar(usuario: Usuario, equipe: EquipeTarefas) -> bool:
    """Composição da equipe: dono ou SuperRoot."""
    return usuario.superusuario or equipe.dono_id == usuario.id


def salvar_equipe(sessao: Session, autor: Usuario, equipe_id: uuid.UUID | None, nome: str, equipe_pai_id: uuid.UUID | None,
                  lideres_ids: list[int], membros_ids: list[int]) -> EquipeTarefas:
    """Cria (quem cria é o dono) ou altera a equipe (dono ou SuperRoot)."""
    if equipe_id is None:
        equipe = EquipeTarefas(nome=nome, dono_id=autor.id, criado_em=agora_utc())
        sessao.add(equipe)
    else:
        equipe = sessao.get(EquipeTarefas, equipe_id)
        if equipe is None or not equipe.ativa:
            raise ErroTarefa("Equipe não encontrada.", 404, "nao_encontrado")
        _exigir(pode_configurar(autor, equipe), "Só o dono da equipe (ou um SuperRoot) altera a composição.")
        equipe.nome = nome
    if equipe_pai_id is not None:
        pai = sessao.get(EquipeTarefas, equipe_pai_id)
        if pai is None:
            raise ErroTarefa("Equipe superior inexistente.")
        if equipe.id is not None and any(e.id == equipe.id for e in cadeia_equipes(sessao, pai)):
            raise ErroTarefa("Uma equipe não pode ficar abaixo dela mesma.")
    equipe.equipe_pai_id = equipe_pai_id
    for i in set(lideres_ids) | set(membros_ids):
        _usuario_ativo(sessao, i)
    # Ajusta as listas sem recriar quem continua: trocar tudo reinsere o mesmo par (equipe, usuário) antes de apagar o antigo e viola a unicidade
    novos_lideres, novos_membros = set(lideres_ids), set(membros_ids) - set(lideres_ids)
    equipe.lideres = [l for l in equipe.lideres if l.usuario_id in novos_lideres] + [
        LiderEquipeTarefas(usuario_id=i) for i in sorted(novos_lideres - {l.usuario_id for l in equipe.lideres})]
    equipe.membros = [m for m in equipe.membros if m.usuario_id in novos_membros] + [
        MembroEquipeTarefas(usuario_id=i) for i in sorted(novos_membros - {m.usuario_id for m in equipe.membros})]
    sessao.flush()
    auditar(sessao, autor.login, "tarefas.equipe", nome, autor_id=autor.id, alvo_tipo="tarefa-equipe", alvo_id=equipe.id,
            dados={"lideres": sorted(set(lideres_ids)), "membros": sorted(set(membros_ids))})
    sessao.commit()
    return equipe


def excluir_equipe(sessao: Session, autor: Usuario, equipe_id: uuid.UUID) -> None:
    """Desativa a equipe (as tarefas continuam, sem equipe ativa para novas)."""
    equipe = sessao.get(EquipeTarefas, equipe_id)
    if equipe is None or not equipe.ativa:
        raise ErroTarefa("Equipe não encontrada.", 404, "nao_encontrado")
    _exigir(pode_configurar(autor, equipe), "Só o dono da equipe (ou um SuperRoot) exclui a equipe.")
    if sessao.scalar(select(func.count()).select_from(Tarefa).where(Tarefa.equipe_id == equipe.id, Tarefa.status != "concluida")):
        raise ErroTarefa("A equipe ainda tem tarefas em aberto. Conclua ou transfira antes de excluir.")
    equipe.ativa = False
    auditar(sessao, autor.login, "tarefas.equipe.excluir", equipe.nome, autor_id=autor.id, alvo_tipo="tarefa-equipe", alvo_id=equipe.id)
    sessao.commit()


def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)).lower()


def listar_marcadores(sessao: Session, equipe_id: uuid.UUID, busca: str = "", limite: int = 100) -> list[tuple[MarcadorTarefa, int]]:
    """Marcadores da equipe e os globais, com o uso nas últimas 1000 tarefas da equipe: mais usados primeiro, depois por nome.

    `busca` filtra por trecho do nome, sem diferenciar maiúsculas nem acentos (como o campo de etiquetas do Odoo).
    """
    recentes = select(Tarefa.id).where(Tarefa.equipe_id == equipe_id).order_by(Tarefa.numero.desc()).limit(MARCADORES_JANELA_USO).subquery()
    usos = dict(sessao.execute(
        select(VinculoMarcadorTarefa.marcador_id, func.count()).where(VinculoMarcadorTarefa.tarefa_id.in_(select(recentes.c.id)))
        .group_by(VinculoMarcadorTarefa.marcador_id)
    ).all())
    lista = list(sessao.scalars(select(MarcadorTarefa).where((MarcadorTarefa.equipe_id == equipe_id) | MarcadorTarefa.equipe_id.is_(None))))
    termo = _sem_acento(busca.strip())
    if termo:
        lista = [m for m in lista if termo in _sem_acento(m.nome)]
    lista.sort(key=lambda m: (-usos.get(m.id, 0), _sem_acento(m.nome)))
    return [(m, usos.get(m.id, 0)) for m in lista[:limite]]


def pode_criar_marcador(sessao: Session, autor: Usuario, equipe: EquipeTarefas) -> bool:
    """Quem cadastra tarefas na equipe (membros e liderança) cria marcadores na hora, como no Odoo."""
    return autor.superusuario or autor.id in lideranca(sessao, equipe) or autor.id in membros(equipe)


def salvar_marcador(sessao: Session, autor: Usuario, equipe_id: uuid.UUID, nome: str, cor_indice: int | None = None,
                    marcador_id: uuid.UUID | None = None) -> MarcadorTarefa:
    """Cria (membros e liderança; nome repetido devolve o existente) ou altera (só a liderança) um marcador da equipe."""
    equipe = sessao.get(EquipeTarefas, equipe_id)
    if equipe is None:
        raise ErroTarefa("Equipe não encontrada.", 404, "nao_encontrado")
    nome = nome.strip()
    existente = sessao.scalar(select(MarcadorTarefa).where(MarcadorTarefa.equipe_id == equipe.id, func.lower(MarcadorTarefa.nome) == nome.lower()))
    if marcador_id is None:
        _exigir(pode_criar_marcador(sessao, autor, equipe), "Só os membros e a liderança da equipe criam marcadores.")
        if existente is not None:
            return existente
        marcador = MarcadorTarefa(equipe_id=equipe.id)
        cor_indice = random.randint(1, 11) if cor_indice is None else cor_indice
    else:
        _exigir(autor.superusuario or autor.id in lideranca(sessao, equipe), "Só a liderança da equipe altera marcadores.")
        marcador = sessao.get(MarcadorTarefa, marcador_id)
        if marcador is None or marcador.equipe_id != equipe.id:
            raise ErroTarefa("Marcador não encontrado.", 404, "nao_encontrado")
        if existente is not None and existente.id != marcador.id:
            raise ErroTarefa("Já existe um marcador com esse nome na equipe.", 409, "conflito")
    marcador.nome = nome
    if cor_indice is not None:
        marcador.cor_indice, marcador.cor = cor_indice, paleta.borda(cor_indice)
    sessao.add(marcador)
    sessao.commit()
    return marcador


def excluir_marcador(sessao: Session, autor: Usuario, marcador_id: uuid.UUID) -> None:
    marcador = sessao.get(MarcadorTarefa, marcador_id)
    if marcador is None:
        raise ErroTarefa("Marcador não encontrado.", 404, "nao_encontrado")
    equipe = sessao.get(EquipeTarefas, marcador.equipe_id) if marcador.equipe_id else None
    _exigir(autor.superusuario or (equipe is not None and autor.id in lideranca(sessao, equipe)), "Só a liderança da equipe exclui marcadores.")
    sessao.delete(marcador)
    sessao.commit()


def reordenar(sessao: Session, autor: Usuario, numeros: list[int]) -> None:
    """Nova ordem manual (arrastar): só tarefas que a pessoa pode editar; as demais são ignoradas."""
    tarefas = {t.numero: t for t in sessao.scalars(select(Tarefa).where(Tarefa.numero.in_(numeros)))}
    for posicao, numero in enumerate(numeros):
        tarefa = tarefas.get(numero)
        if tarefa is not None and pode_editar(sessao, autor, tarefa):
            tarefa.ordem = posicao
    sessao.commit()
