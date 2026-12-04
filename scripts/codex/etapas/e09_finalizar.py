"""
===============================================================================
ARQUIVO: e09_finalizar.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Etapa 9 (última) — compila o frontend Angular, ajusta permissões, reinicia
a API e verifica que o SGI está respondendo.

RESUMO TÉCNICO:
1. npm install --legacy-peer-deps no diretório frontend/
2. ng build --configuration production (com NODE_OPTIONS para limite de memória)
3. chmod o+x /home/administrador (nginx precisa traversar para servir arquivos)
4. systemctl restart sgi-spi-api
5. Health check: GET /api/saude em loop até receber {"situacao":"ok"} ou timeout

NEGÓCIO:
Garante que o SGI está de pé e acessível antes de declarar a instalação
como concluída.

CONTEXTO NO SISTEMA:
Última etapa. Se concluir com sucesso, todo o estado fica como "concluido"
e o instalador exibe a URL de acesso.
===============================================================================
"""

import os
import time
import urllib.request
import urllib.error
from pathlib import Path

from .base import EtapaBase
from ..configuracao import (
    DIR_PROJETO_PADRAO,
    NG_BUILD_TIMEOUT,
    API_SAUDE_URL,
    API_SAUDE_TENTATIVAS,
    API_SAUDE_INTERVALO,
)
from ..lib.processos import rodar, systemctl, checar_ou_errar


class E09Finalizar(EtapaBase):
    numero = 9
    nome = "e09_finalizar"
    titulo = "Build do frontend e verificação final"

    def executar(self) -> None:
        dir_projeto = Path(self.estado.obter_config("dir_projeto") or DIR_PROJETO_PADRAO)
        dir_frontend = dir_projeto / "frontend"

        self._npm_install(dir_frontend)
        self._ng_build(dir_frontend)
        self._ajustar_permissoes(dir_projeto)
        self._reiniciar_api()
        self._health_check()

    def _npm_install(self, dir_frontend: Path) -> None:
        """Instala as dependências do Node."""
        self._log("npm install --legacy-peer-deps...")
        cod, saida = rodar(
            ["npm", "install", "--legacy-peer-deps"],
            cwd=str(dir_frontend),
            timeout=600,
        )
        checar_ou_errar(cod, saida, "npm install falhou")
        self._ok("Dependências do frontend instaladas")

    def _ng_build(self, dir_frontend: Path) -> None:
        """Compila o frontend Angular para produção."""
        self._log(f"ng build (pode levar até {NG_BUILD_TIMEOUT // 60} minutos)...")

        # NODE_OPTIONS aumenta o heap do Node para builds grandes
        env = {**os.environ, "NODE_OPTIONS": "--max-old-space-size=4096"}

        cod, saida = rodar(
            ["node_modules/.bin/ng", "build", "--configuration", "production"],
            cwd=str(dir_frontend),
            timeout=NG_BUILD_TIMEOUT,
            env=env,
        )
        if cod != 0:
            raise RuntimeError(f"ng build falhou:\n{saida[-500:]}")

        # Verifica se o build gerou arquivos
        dist = dir_frontend / "dist"
        if not any(dist.rglob("index.html")):
            raise RuntimeError(
                f"ng build terminou (exit 0) mas não gerou index.html em {dist}. "
                "O build pode ter falhado silenciosamente."
            )

        self._ok("Frontend compilado com sucesso")

    def _ajustar_permissoes(self, dir_projeto: Path) -> None:
        """
        O nginx precisa traversar /home/administrador.
        O serviço sgi-spi-api (User=administrador) precisa ser dono dos arquivos
        para criar/escrever em uploads/, logs/, etc.
        O instalador roda como root (git clone / rsync como root), então
        todos os arquivos ficam owned by root — precisa corrigir.
        """
        import subprocess
        import grp
        home_admin = dir_projeto.parent  # /home/administrador
        if home_admin.name == "administrador":
            os.chmod(home_admin, 0o755)  # o+x para o nginx traversar
            self._ok(f"Permissão 755 definida em {home_admin}")

        # Corrige ownership do projeto para o usuário administrador
        # (clone/rsync rodou como root — todos os arquivos ficam owned by root)
        try:
            import pwd
            uid = pwd.getpwnam("administrador").pw_uid
            gid = pwd.getpwnam("administrador").pw_gid
            # Usa subprocess para fazer chown -R (mais rápido que Python recursivo)
            cod_chown, _ = rodar(
                ["chown", "-R", "administrador:administrador", str(dir_projeto)],
                timeout=120,
            )
            if cod_chown == 0:
                self._ok(f"Ownership corrigida: {dir_projeto} → administrador:administrador")
            else:
                self._log("Aviso: chown -R parcialmente falhou — pode haver arquivos inacessíveis")
        except KeyError:
            self._log("Aviso: usuário 'administrador' não encontrado — ownership não corrigida")

    def _reiniciar_api(self) -> None:
        """Reinicia o serviço da API para carregar o .env e o novo código."""
        self._log("Reiniciando sgi-spi-api...")
        cod, saida = systemctl("restart", "sgi-spi-api", timeout=30)
        if cod != 0:
            raise RuntimeError(f"systemctl restart sgi-spi-api falhou: {saida}")
        self._ok("sgi-spi-api reiniciado")

    def _health_check(self) -> None:
        """
        Aguarda a API responder com {"situacao":"ok"}.
        Tenta API_SAUDE_TENTATIVAS vezes com intervalo de API_SAUDE_INTERVALO segundos.
        """
        self._log(
            f"Aguardando API responder em {API_SAUDE_URL} "
            f"(até {API_SAUDE_TENTATIVAS * API_SAUDE_INTERVALO}s)..."
        )

        for tentativa in range(1, API_SAUDE_TENTATIVAS + 1):
            try:
                with urllib.request.urlopen(API_SAUDE_URL, timeout=3) as resp:
                    corpo = resp.read().decode("utf-8")
                    if '"situacao":"ok"' in corpo or '"situacao": "ok"' in corpo:
                        self._ok(f"API respondendo: {corpo[:80]}")
                        return
                    # Respondeu mas não com "ok" — pode estar iniciando
                    self._log(f"[{tentativa}/{API_SAUDE_TENTATIVAS}] API respondeu: {corpo[:80]}")
            except Exception:
                # Conexão recusada, timeout, etc. — API ainda está subindo
                pass

            time.sleep(API_SAUDE_INTERVALO)

        raise RuntimeError(
            f"API não respondeu após {API_SAUDE_TENTATIVAS * API_SAUDE_INTERVALO}s. "
            f"Verifique: systemctl status sgi-spi-api"
        )
