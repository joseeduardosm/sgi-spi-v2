"""
===============================================================================
ARQUIVO: base.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Classe base abstrata para todas as etapas do instalador Codex.

RESUMO TÉCNICO:
Define o contrato que cada etapa deve implementar: número, nome interno,
título de exibição e método executar(). O orquestrador usa essa interface
para iterar pelas etapas sem precisar conhecer os detalhes de cada uma.

NEGÓCIO:
Padroniza o comportamento das etapas: sempre verificam se já foram concluídas,
registram início e fim no estado, e relançam RuntimeError em caso de falha.

CONTEXTO NO SISTEMA:
Importado por todos os arquivos e01_*.py até e09_*.py.
O orquestrador principal.py usa a lista de instâncias de EtapaBase.
===============================================================================
"""

from abc import ABC, abstractmethod

from ..estado import Estado
from ..lib import terminal as ui


class EtapaBase(ABC):
    """Contrato que toda etapa do instalador deve implementar."""

    # Número da etapa (1–9) — definido pela subclasse
    numero: int

    # Nome interno (chave usada no estado.json) — definido pela subclasse
    nome: str

    # Título exibido no terminal — definido pela subclasse
    titulo: str

    def __init__(self, estado: Estado):
        self.estado = estado

    def _log(self, mensagem: str) -> None:
        """Registra no estado + exibe no terminal."""
        self.estado.adicionar_log(self.nome, mensagem)
        ui.log(mensagem)

    def _ok(self, mensagem: str) -> None:
        self.estado.adicionar_log(self.nome, f"OK: {mensagem}")
        ui.ok(mensagem)

    def _aviso(self, mensagem: str) -> None:
        self.estado.adicionar_log(self.nome, f"AVISO: {mensagem}")
        ui.aviso(mensagem)

    def rodar(self) -> bool:
        """
        Executa a etapa com controle de estado.
        Retorna True se concluiu com sucesso, False se já estava concluída.
        Lança RuntimeError se falhar.
        """
        # Se já concluída, pula
        if self.estado.etapa_concluida(self.nome):
            ui.etapa_ja_concluida(self.titulo)
            return False

        ui.etapa_inicio(self.numero, self.titulo)
        self.estado.marcar_inicio(self.nome)

        try:
            self.executar()
        except RuntimeError as e:
            mensagem = str(e)
            self.estado.marcar_erro(self.nome, mensagem)
            ui.etapa_erro(self.titulo, mensagem)
            raise  # propaga para o orquestrador parar

        self.estado.marcar_concluido(self.nome)
        ui.etapa_concluida(self.titulo)
        return True

    @abstractmethod
    def executar(self) -> None:
        """
        Implementa a lógica da etapa.
        Deve lançar RuntimeError com mensagem clara em caso de falha.
        """
        ...
