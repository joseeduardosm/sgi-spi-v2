"""
===============================================================================
ARQUIVO: e01_verificacao.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Etapa 1 — verifica se o servidor atende os pré-requisitos mínimos para o SGI.

RESUMO TÉCNICO:
Checa versão do Ubuntu (≥22.04), espaço em disco (≥10 GB livres em /),
versão do Python (≥3.10) e se o script está sendo executado como root.
Esta etapa NUNCA é marcada como concluída permanentemente — re-verifica
sempre para garantir que o servidor continua apto.

NEGÓCIO:
Evita que a instalação prossiga e falhe misteriosamente em etapas posteriores
por causa de um pré-requisito não atendido. Falha cedo com mensagem clara.

CONTEXTO NO SISTEMA:
Primeira etapa executada. O instalador não avança se ela falhar.
===============================================================================
"""

import os
import shutil

from .base import EtapaBase
from ..lib.processos import rodar


class E01Verificacao(EtapaBase):
    numero = 1
    nome = "e01_verificacao"
    titulo = "Verificação do sistema"

    def executar(self) -> None:
        self._verificar_root()
        self._verificar_ubuntu()
        self._verificar_disco()
        self._verificar_python()

    def _verificar_root(self) -> None:
        """O instalador precisa de root para instalar pacotes e configurar serviços."""
        if os.geteuid() != 0:
            raise RuntimeError(
                "Este instalador deve ser executado como root.\n"
                "Use: sudo bash instalar-com-codex.sh"
            )
        self._ok("Executando como root")

    def _verificar_ubuntu(self) -> None:
        """Verifica Ubuntu 22.04 ou superior."""
        cod, saida = rodar(["lsb_release", "-rs"], timeout=5)
        if cod != 0:
            raise RuntimeError(
                "Não foi possível determinar a versão do sistema operacional. "
                "Este instalador suporta apenas Ubuntu 22.04+."
            )

        try:
            versao = float(saida.strip())
        except ValueError:
            raise RuntimeError(f"Versão do SO não reconhecida: '{saida}'")

        if versao < 22.04:
            raise RuntimeError(
                f"Ubuntu {saida} detectado. Necessário Ubuntu 22.04 ou superior."
            )

        # Lê o nome completo para exibição (ex: "Ubuntu 22.04.3 LTS")
        _, nome_so = rodar(["lsb_release", "-ds"], timeout=5)
        self._ok(f"Sistema operacional: {nome_so or saida}")

    def _verificar_disco(self) -> None:
        """Verifica pelo menos 10 GB livres na partição raiz."""
        uso = shutil.disk_usage("/")
        gb_livres = uso.free / (1024 ** 3)

        if gb_livres < 10:
            raise RuntimeError(
                f"Espaço em disco insuficiente: {gb_livres:.1f} GB livres em /. "
                "Necessário pelo menos 10 GB."
            )

        self._ok(f"Disco: {gb_livres:.1f} GB livres em /")

    def _verificar_python(self) -> None:
        """Verifica Python 3.10 ou superior."""
        import sys

        versao = sys.version_info
        if versao < (3, 10):
            raise RuntimeError(
                f"Python {versao.major}.{versao.minor} detectado. "
                "Necessário Python 3.10 ou superior."
            )

        self._ok(f"Python {versao.major}.{versao.minor}.{versao.micro}")
