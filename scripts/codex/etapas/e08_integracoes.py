"""
===============================================================================
ARQUIVO: e08_integracoes.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Etapa 8 — testa conectividade com integrações externas opcionais (SMTP e GLPI).

RESUMO TÉCNICO:
Testa SMTP via socket TCP na porta 25/587/465. Testa GLPI via curl HTTP.
Nunca bloqueia a instalação — apenas reporta o status para o técnico saber
quais integrações precisam ser configuradas depois.

NEGÓCIO:
O SGI funciona sem SMTP e sem GLPI, mas o técnico deve saber se estas
integrações estão acessíveis no ambiente onde a instalação está ocorrendo.

CONTEXTO NO SISTEMA:
Etapa 8 de 9 — roda depois de serviços mas antes do build do frontend.
Sempre conclui com sucesso independente do resultado dos testes.
===============================================================================
"""

import socket
from .base import EtapaBase
from ..lib.processos import rodar


class E08Integracoes(EtapaBase):
    numero = 8
    nome = "e08_integracoes"
    titulo = "Integrações (verificação opcional)"

    def executar(self) -> None:
        # Teste de SMTP
        self._testar_smtp()

        # Teste de GLPI (se configurado)
        self._testar_glpi()

        # Esta etapa nunca falha — integrações são opcionais
        self._ok("Verificação de integrações concluída")

    def _testar_smtp(self) -> None:
        """Testa se o servidor SMTP está acessível na rede."""
        # Tenta conectar em portas SMTP comuns
        portas_smtp = [587, 25, 465]
        hosts_smtp = ["localhost", "smtp.local", "mail"]

        acessivel = False
        for host in hosts_smtp:
            for porta in portas_smtp:
                try:
                    with socket.create_connection((host, porta), timeout=3):
                        self._ok(f"SMTP acessível: {host}:{porta}")
                        acessivel = True
                        break
                except (OSError, ConnectionRefusedError):
                    continue
            if acessivel:
                break

        if not acessivel:
            self._aviso(
                "SMTP não acessível na rede local. "
                "Notificações por e-mail não funcionarão até que seja configurado."
            )

    def _testar_glpi(self) -> None:
        """Testa se o GLPI está acessível via HTTP."""
        # Tenta hosts GLPI comuns na rede local
        hosts_glpi = ["glpi", "glpi.local", "suporte", "10.23.0.1"]

        for host in hosts_glpi:
            cod, saida = rodar(
                ["curl", "-sSf", "--max-time", "3", f"http://{host}"],
                timeout=5,
            )
            if cod == 0:
                self._ok(f"GLPI acessível: http://{host}")
                return

        self._aviso(
            "GLPI não encontrado automaticamente. "
            "Configure a URL do GLPI manualmente nas configurações do SGI se necessário."
        )
