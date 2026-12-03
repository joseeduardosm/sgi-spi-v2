"""
===============================================================================
ARQUIVO: e07_servicos.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Etapa 7 — instala e habilita todas as units systemd do SGI.

RESUMO TÉCNICO:
Lê todos os arquivos .service e .timer do diretório systemd/ do projeto,
substitui os placeholders (__USUARIO__, __PROJETO__) e copia para
/etc/systemd/system/. Depois faz daemon-reload e habilita/inicia cada unit.
O setup agent (sgi-setup-agent) é intencionalmente excluído — ele não
pertence ao runtime do SGI.

NEGÓCIO:
Garante que o SGI e seus processos de background (notificações, atualizações,
ping de rede, integração com SIGEO) sejam iniciados automaticamente no boot.

CONTEXTO NO SISTEMA:
Depende de E03 (projeto em disco com diretório systemd/).
Deve rodar antes de E09 (que faz restart do sgi-spi-api).
===============================================================================
"""

import os
from pathlib import Path

from .base import EtapaBase
from ..configuracao import DIR_PROJETO_PADRAO
from ..lib.processos import rodar, systemctl, checar_ou_errar


# Units que nunca devem ser instaladas pelo novo instalador
_UNITS_EXCLUIDAS = {
    "sgi-setup-agent.service",
    "sgi-spi-wizard.service",
}


class E07Servicos(EtapaBase):
    numero = 7
    nome = "e07_servicos"
    titulo = "Serviços systemd"

    def executar(self) -> None:
        dir_projeto = Path(self.estado.obter_config("dir_projeto") or DIR_PROJETO_PADRAO)
        dir_systemd_projeto = dir_projeto / "systemd"

        if not dir_systemd_projeto.exists():
            raise RuntimeError(
                f"Diretório systemd não encontrado: {dir_systemd_projeto}. "
                "O projeto foi clonado corretamente?"
            )

        usuario = "administrador"  # usuário fixo do SGI
        units_instaladas = self._instalar_units(dir_systemd_projeto, dir_projeto, usuario)

        # Recarrega o systemd para reconhecer as novas units
        cod, saida = rodar(["systemctl", "daemon-reload"], timeout=15)
        checar_ou_errar(cod, saida, "systemctl daemon-reload falhou")
        self._ok("systemctl daemon-reload executado")

        # Habilita e inicia cada unit instalada
        self._habilitar_units(units_instaladas)

    def _instalar_units(
        self,
        dir_systemd_projeto: Path,
        dir_projeto: Path,
        usuario: str,
    ) -> list[str]:
        """
        Copia e renderiza os arquivos .service e .timer para /etc/systemd/system/.
        Retorna lista de nomes de units instaladas.
        """
        units_instaladas = []
        dir_systemd_sistema = Path("/etc/systemd/system")

        for arquivo in sorted(dir_systemd_projeto.iterdir()):
            if arquivo.suffix not in (".service", ".timer"):
                continue
            if arquivo.name in _UNITS_EXCLUIDAS:
                self._log(f"Pulando {arquivo.name} (excluída do novo instalador)")
                continue

            conteudo = arquivo.read_text(encoding="utf-8")

            # Substitui placeholders de caminho e usuário
            conteudo = (
                conteudo
                .replace("__USUARIO__", usuario)
                .replace("__PROJETO__", str(dir_projeto))
                .replace("__HOME__", str(Path("/home") / usuario))
            )

            destino = dir_systemd_sistema / arquivo.name
            destino.write_text(conteudo, encoding="utf-8")
            units_instaladas.append(arquivo.name)
            self._log(f"Instalada: {arquivo.name}")

        self._ok(f"{len(units_instaladas)} units instaladas em /etc/systemd/system/")
        return units_instaladas

    def _habilitar_units(self, units: list[str]) -> None:
        """Habilita e inicia serviços; habilita timers (eles iniciam automaticamente)."""
        for unit in units:
            # Habilita (inicia no boot)
            cod, saida = systemctl("enable", unit, timeout=10)
            if cod != 0:
                self._aviso(f"enable {unit}: {saida[:80]}")

            # Inicia agora (timers precisam de start para disparar)
            cod, saida = systemctl("start", unit, timeout=15)
            if cod != 0:
                # Falha ao iniciar um timer/serviço secundário não é fatal
                # (pode falhar se a API ainda não estiver respondendo)
                self._aviso(f"start {unit}: {saida[:80]}")
            else:
                self._log(f"  ✓ {unit} iniciado")

        self._ok("Todos os serviços habilitados")
