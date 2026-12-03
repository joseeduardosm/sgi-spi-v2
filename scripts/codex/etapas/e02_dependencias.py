"""
===============================================================================
ARQUIVO: e02_dependencias.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Etapa 2 — instala todas as dependências do sistema operacional necessárias
para o SGI funcionar (apt e Node.js 22).

RESUMO TÉCNICO:
Roda apt-get update + install para os pacotes base, depois verifica a versão
do Node. Se Node < 22 (ou ausente), adiciona o repositório NodeSource e
instala o Node 22 LTS. Usa DEBIAN_FRONTEND=noninteractive para evitar
prompts interativos do apt.

NEGÓCIO:
Garante que todas as dependências de sistema estejam disponíveis antes de
tentar instalar e configurar o SGI.

CONTEXTO NO SISTEMA:
Segunda etapa. Roda antes de qualquer operação com código, banco ou nginx.
===============================================================================
"""

from .base import EtapaBase
from ..configuracao import PACOTES_APT, NODE_VERSAO_MINIMA
from ..lib.processos import rodar, apt_update, apt_instalar, checar_ou_errar, comando_existe


class E02Dependencias(EtapaBase):
    numero = 2
    nome = "e02_dependencias"
    titulo = "Dependências do sistema"

    def executar(self) -> None:
        self._atualizar_apt()
        self._instalar_pacotes()
        self._verificar_ou_instalar_node()

    def _atualizar_apt(self) -> None:
        self._log("Atualizando lista de pacotes...")
        cod, saida = apt_update(timeout=180)
        if cod != 0:
            # apt update falha às vezes por GPG key ou mirror indisponível
            # Continua porque os pacotes podem já estar em cache
            self._aviso(f"apt-get update retornou {cod} — continuando")
        else:
            self._ok("Lista de pacotes atualizada")

    def _instalar_pacotes(self) -> None:
        self._log(f"Instalando {len(PACOTES_APT)} pacotes via apt...")
        cod, saida = apt_instalar(PACOTES_APT, timeout=600)
        checar_ou_errar(cod, saida, "apt-get install falhou")
        self._ok(f"Pacotes instalados: {', '.join(PACOTES_APT[:4])}... ({len(PACOTES_APT)} total)")

    def _verificar_ou_instalar_node(self) -> None:
        """Instala Node 22 LTS se versão atual for menor que NODE_VERSAO_MINIMA."""
        versao_atual = self._versao_node_atual()

        if versao_atual >= NODE_VERSAO_MINIMA:
            self._ok(f"Node.js {versao_atual} já instalado (≥{NODE_VERSAO_MINIMA})")
            return

        if versao_atual > 0:
            self._log(f"Node.js {versao_atual} encontrado — atualizando para {NODE_VERSAO_MINIMA}...")
        else:
            self._log(f"Node.js não encontrado — instalando versão {NODE_VERSAO_MINIMA}...")

        self._instalar_node_via_nodesource()

    def _versao_node_atual(self) -> int:
        """Retorna a versão major do Node atual, ou 0 se não instalado."""
        if not comando_existe("node"):
            return 0
        cod, saida = rodar(["node", "--version"], timeout=5)
        if cod != 0:
            return 0
        # Formato: "v22.1.0" → 22
        versao_str = saida.strip().lstrip("v").split(".")[0]
        try:
            return int(versao_str)
        except ValueError:
            return 0

    def _instalar_node_via_nodesource(self) -> None:
        """
        Instala Node 22 via repositório oficial NodeSource.
        Procedure: baixa o script de setup, executa, depois apt install nodejs.
        """
        # Baixa o script de setup do NodeSource
        self._log("Baixando script de setup do NodeSource...")
        cod, saida = rodar(
            [
                "curl", "-fsSL",
                f"https://deb.nodesource.com/setup_{NODE_VERSAO_MINIMA}.x",
                "-o", "/tmp/nodesource_setup.sh",
            ],
            timeout=60,
        )
        checar_ou_errar(cod, saida, "Falha ao baixar script NodeSource")

        # Executa o script de setup (adiciona o repositório)
        self._log("Configurando repositório NodeSource...")
        cod, saida = rodar(["bash", "/tmp/nodesource_setup.sh"], timeout=120)
        checar_ou_errar(cod, saida, "Falha ao configurar repositório NodeSource")

        # Instala o nodejs
        self._log("Instalando Node.js...")
        cod, saida = apt_instalar(["nodejs"], timeout=300)
        checar_ou_errar(cod, saida, "Falha ao instalar Node.js")

        # Verifica se a versão ficou correta
        versao = self._versao_node_atual()
        if versao < NODE_VERSAO_MINIMA:
            raise RuntimeError(
                f"Node.js instalado mas versão {versao} menor que {NODE_VERSAO_MINIMA}."
            )

        self._ok(f"Node.js {versao} instalado com sucesso")
