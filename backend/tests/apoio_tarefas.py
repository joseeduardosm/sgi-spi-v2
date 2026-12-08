"""
===============================================================================
ARQUIVO: apoio_tarefas.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Atalhos dos testes do módulo Tarefas para levar uma tarefa pela esteira atual:
iniciar (RDM enviada e aprovada na tarefa de equipe; "Iniciar" direto na
pessoal), concluir as subtarefas e entregar.

RESUMO TÉCNICO:
- `formulario_rdm()`: RDM válida, com uma atividade no plano de execução,
  uma de rollback e janela daqui a 2 dias (a aprovação cria 2 subtarefas).
- `iniciar(...)`: tarefa de equipe recebe a RDM enviada pelo executor e
  aprovada pela liderança; a aprovação cria as subtarefas do plano em Não
  iniciado. Tarefa pessoal usa "iniciar".
- `concluir_subtarefas(...)`: inicia e conclui cada subtarefa aberta.
- `entregar(...)`: conclui as subtarefas e entrega a principal.
Todos chamam a API (`/api/tarefas/...`).

FINALIDADE DE NEGÓCIO:
Decisão de 2026-12-08:
- só a tarefa principal de equipe passa por RDM e validação;
- a subtarefa vai de Não iniciado a Em andamento e a Concluída;
- a principal só é entregue com as subtarefas concluídas.

CONTEXTO NO SISTEMA:
Usado pelos testes test_tarefas*.py. Rotas em app/api/routes/tarefas.py;
regras em app/services/tarefas/.
===============================================================================
"""

from datetime import timedelta

from app.core.banco import hoje_sao_paulo

URL = "/api/tarefas"


def formulario_rdm(**mudancas) -> dict:
    """RDM completa e válida (uma atividade no plano de execução, janela daqui a 2 dias); os argumentos substituem seções."""
    dia = (hoje_sao_paulo() + timedelta(days=2)).isoformat()
    corpo = {
        "titulo": "Executar a tarefa",
        "identificacao": {"tipo": "PROGRAMADA", "solicitante": "Executor", "area": "CAS1", "data_solicitacao": hoje_sao_paulo().isoformat()},
        "objetivo": "Executar a tarefa.", "justificativa": "Necessária.",
        "categorizacao": {"acao": "INSTALAÇÃO", "finalidade": "CORREÇÃO", "prioridade": "MÉDIA", "risco": "BAIXO", "impacto": "MÉDIO"},
        "janela": {"inicio_data": dia, "inicio_hora": "07:00", "fim_data": dia, "fim_hora": "18:00", "tempo": "11 horas"},
        "plano_execucao": [{"atividade": "Executar", "executor": "CAS1", "etapa": "EXECUÇÃO"}],
        "rollback": [{"atividade": "Desfazer", "tempo": "00:30", "executor": "CAS1"}],
        "complementares": {"categoria": "Servidores", "riscos": "Nenhum", "pre_requisitos": []},
    }
    corpo.update(mudancas)
    return corpo


def iniciar(cliente, h_executor, h_lider, numero: int, **formulario):
    """Leva a tarefa a Em andamento pela esteira atual e devolve a resposta da última chamada.

    Tarefa de equipe: o executor envia a RDM e a liderança aprova. Tarefa pessoal: "iniciar".
    """
    tarefa = cliente.get(f"{URL}/{numero}", headers=h_executor).json()
    if tarefa["status"] != "a_fazer":
        return None  # já iniciada (ex.: reaberta)
    if tarefa.get("equipe") is None or "iniciar" in tarefa.get("acoes", []):
        return cliente.post(f"{URL}/{numero}/mover", json={"acao": "iniciar"}, headers=h_executor)
    enviada = cliente.post(f"{URL}/{numero}/rdm/enviar", json=formulario_rdm(**formulario), headers=h_executor)
    assert enviada.status_code == 200, enviada.text
    return cliente.post(f"{URL}/{numero}/rdm/aprovar", headers=h_lider)


def subtarefas(cliente, h, numero: int) -> list[dict]:
    """Subtarefas da tarefa principal (as ligadas no detalhe)."""
    return cliente.get(f"{URL}/{numero}", headers=h).json()["subtarefas"]


def concluir_subtarefas(cliente, h, numero: int) -> None:
    """Inicia (se preciso) e conclui cada subtarefa aberta da principal, como `h`."""
    for sub in subtarefas(cliente, h, numero):
        detalhe = cliente.get(f"{URL}/{sub['numero']}", headers=h).json()
        if detalhe["status"] == "concluida":
            continue
        if detalhe["status"] == "a_fazer":
            assert cliente.post(f"{URL}/{sub['numero']}/mover", json={"acao": "iniciar"}, headers=h).status_code == 200
        r = cliente.post(f"{URL}/{sub['numero']}/mover", json={"acao": "concluir_subtarefa"}, headers=h)
        assert r.status_code == 200, r.text


def entregar(cliente, h, numero: int, texto: str = ""):
    """Conclui as subtarefas abertas e entrega a principal (Em validação; a pessoal já conclui)."""
    concluir_subtarefas(cliente, h, numero)
    return cliente.post(f"{URL}/{numero}/mover", json={"acao": "entregar", "texto": texto}, headers=h)
