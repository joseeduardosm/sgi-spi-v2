# Criado por José Eduardo Santana Martins
# Este arquivo serve para as regras das subtarefas.
"""Subtarefas.

- **Subtarefa:** tarefa de verdade (pipeline, responsáveis, prazo), ligada a uma mãe; só um nível (subtarefa não tem subtarefa).
  Herda equipe e marcadores da mãe; o prazo não passa do da mãe; sem responsáveis informados, vão os da mãe. A mãe só entra em
  validação ou conclui com todas as subtarefas concluídas (`servico_tarefas.mover`). Excluir a mãe leva as subtarefas (cascata no banco).
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.tarefas import Tarefa
from app.models.usuario import Usuario
from app.services.tarefas import servico_tarefas as servico
from app.services.tarefas.servico_tarefas import DadosTarefa, ErroTarefa


@dataclass
class DadosSubtarefa:
    titulo: str
    descricao: str = ""
    prazo: datetime | None = None
    prioridade: str | None = None
    responsaveis_ids: tuple[int, ...] = ()


def criar_subtarefa(sessao: Session, autor: Usuario, mae: Tarefa, dados: DadosSubtarefa) -> Tarefa:
    """Cria a subtarefa da `mae` (quem edita a mãe pode)."""
    servico._exigir(servico.pode_editar(sessao, autor, mae), "Você não pode criar subtarefas desta tarefa.")
    servico._exigir_nao_concluida(mae, "criar subtarefas")
    servico.exigir_nao_controlada(mae, "criar subtarefas")
    if mae.tarefa_pai_id is not None:
        raise ErroTarefa("Uma subtarefa não pode ter subtarefas.")
    # Subtarefas só com a tarefa principal em Em andamento ou Atrasado (decisão de 2026-12-08): antes disso a RDM ainda não foi
    # aprovada; em validação ou concluída, uma subtarefa nova reabriria o que já foi entregue
    if mae.status not in ("em_andamento", "atrasado"):
        raise ErroTarefa(f"Subtarefas só a partir de Em andamento (a tarefa #{mae.numero} está em {servico.ROTULOS_STATUS[mae.status]}).", 409, "conflito")
    prazo = dados.prazo or mae.prazo
    if servico._comparavel(prazo) > servico._comparavel(mae.prazo):
        raise ErroTarefa("O prazo da subtarefa não pode passar do prazo da tarefa mãe.")
    # A subtarefa herda sempre os responsáveis da mãe (o principal da mãe primeiro); os informados entram além deles
    da_mae = [mae.responsavel_id, *sorted(servico.envolvidos(mae) - {mae.responsavel_id})] if mae.responsavel_id else sorted(servico.envolvidos(mae))
    responsaveis = list(dict.fromkeys([*da_mae, *dados.responsaveis_ids]))
    sub = servico.criar(sessao, autor, DadosTarefa(
        titulo=dados.titulo, descricao=dados.descricao, prazo=prazo, prioridade=dados.prioridade or mae.prioridade, equipe_id=mae.equipe_id,
        responsaveis_ids=tuple(responsaveis), marcadores_ids=tuple(m.id for m in mae.marcadores), tarefa_pai_id=mae.id,
    ))
    servico._evento(sessao, mae, "editada", autor, f"Subtarefa criada: #{sub.numero} {sub.titulo}")
    sessao.commit()
    return sub


def da_mae(sessao: Session, mae: Tarefa) -> list[Tarefa]:
    """Subtarefas da tarefa-mãe (quadro próprio de subtarefas)."""
    return list(sessao.scalars(select(Tarefa).where(Tarefa.tarefa_pai_id == mae.id)))
