"""
===============================================================================
ARQUIVO: agendador_aprovacao.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Mandar os lembretes do prazo de aprovação das releases.

RESUMO TÉCNICO:
AgendadorAprovacaoRelease roda numa thread em segundo plano a cada 15
minutos e chama `aprovacao.enviar_lembretes`: véspera (24 h antes do prazo)
e no prazo, uma vez cada, a quem está pendente. O advisory lock e os
carimbos de cada lembrete evitam repetição com vários workers ou reinícios.

FINALIDADE DE NEGÓCIO:
Decisão de 2026-12-07: o prazo só lembra e avisa; vencido, o root decide
(cobrar, trocar o aprovador ou aprovar no lugar dele com justificativa).

CONTEXTO NO SISTEMA:
Iniciado com a API só no ambiente de desenvolvimento (onde ficam as releases),
mesmo em modo homologação.
===============================================================================
"""

import logging
import threading

from app.core.banco import FabricaSessao
from app.core.configuracao import obter_configuracao
from app.services.releases import aprovacao

registro_log = logging.getLogger(__name__)
INTERVALO_VERIFICACAO = 900  # 15 minutos


class AgendadorAprovacaoRelease:
    """Thread em segundo plano que confere os prazos de aprovação a cada 15 minutos."""

    def __init__(self) -> None:
        """Prepara o sinal de parada (o `wait` dele serve de pausa interrompível)."""
        self._parar = threading.Event()

    def iniciar(self) -> None:
        """Inicia a thread só no dev (`AMBIENTE=desenvolvimento`)."""
        if obter_configuracao().ambiente != "desenvolvimento":
            return
        threading.Thread(target=self._executar, name="lembretes-aprovacao-release", daemon=True).start()

    def parar(self) -> None:
        """Sinaliza a thread para parar (API desligando)."""
        self._parar.set()

    def _executar(self) -> None:
        """Laço: espera 1 minuto depois da subida e confere a cada 15 minutos."""
        if self._parar.wait(60):
            return
        while True:
            try:
                with FabricaSessao() as sessao:
                    enviados = aprovacao.enviar_lembretes(sessao)
                if enviados:
                    registro_log.info("Lembretes de aprovação de release enviados: %s", enviados)
            except Exception:  # noqa: BLE001 — um erro não derruba a thread
                registro_log.exception("Falha nos lembretes de aprovação de release")
            if self._parar.wait(INTERVALO_VERIFICACAO):
                return
