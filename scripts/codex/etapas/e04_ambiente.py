"""
===============================================================================
ARQUIVO: e04_ambiente.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Etapa 4 — gera o arquivo backend/.env com todos os secrets e configurações
necessárias para o SGI funcionar.

RESUMO TÉCNICO:
Coleta domínio e senha do admin do usuário. Gera automaticamente: JWT secret,
Fernet key, senha do banco e hash bcrypt do admin. No modo homologação adiciona
MODO_HOMOLOGACAO=true e URL_PUBLICA apontando para o IP local. Em produção
preserva .env existente se o usuário confirmar (para não sobrescrever secrets
já configurados).

NEGÓCIO:
Cada servidor tem seus próprios secrets — nunca reusa os de outro ambiente.
O .env não é versionado no Git por conter credenciais.

CONTEXTO NO SISTEMA:
Depende de E03 (projeto já existe em disco).
E05 (banco) e E06 (nginx) leem configurações geradas aqui.
===============================================================================
"""

import os
from pathlib import Path

from .base import EtapaBase
from ..configuracao import DIR_PROJETO_PADRAO, PG_BANCO
from ..lib import terminal as ui
from ..lib.seguranca import (
    gerar_jwt_secret,
    gerar_fernet_key,
    gerar_senha_banco,
    hash_bcrypt,
)


# Variáveis cujos valores não mudam entre instalações (padrões fixos)
_FIXOS = {
    "ALGORITMO_JWT": "HS256",
    "MINUTOS_EXPIRACAO_TOKEN": "480",
    "ORIGENS_CORS": "[]",
    "INTERVALO_SINCRONIZACAO_LDAP_MINUTOS": "60",
    "TEMPO_LIMITE_LDAP_SEGUNDOS": "10",
    "ANEXOS_TAMANHO_MAXIMO_MB": "50",
    "MIGRACAO_LOCAL_HOST": "1",
}


class E04Ambiente(EtapaBase):
    numero = 4
    nome = "e04_ambiente"
    titulo = "Arquivo de ambiente (.env)"

    def executar(self) -> None:
        dir_projeto = Path(self.estado.obter_config("dir_projeto") or DIR_PROJETO_PADRAO)
        env_path = dir_projeto / "backend" / ".env"

        # Em produção, preserva o .env existente se o usuário quiser
        if not self.estado.modo_homologacao and env_path.exists():
            if not ui.confirmar(
                f".env já existe em {env_path}. Regenerar (sobrescreve todos os secrets)?",
                padrao=False,
            ):
                self._ok(f".env existente preservado em {env_path}")
                # Lê o domínio do .env existente para usar nas próximas etapas
                self._ler_config_do_env_existente(env_path)
                return

        # Coleta os parâmetros que o usuário deve informar
        config = self._coletar_parametros(env_path)

        # Gera os secrets (todos novos a cada instalação)
        db_senha = gerar_senha_banco()
        jwt_secret = gerar_jwt_secret()
        fernet_key = gerar_fernet_key()
        hash_admin = hash_bcrypt(config["senha_admin"])

        # Monta a URL do banco
        url_banco = f"postgresql+psycopg://sgi_spi:{db_senha}@localhost:5432/{PG_BANCO}"

        # Salva no estado (a senha do banco é necessária na etapa 5)
        self.estado.definir_configs({
            "db_senha": db_senha,
            "dominio": config["dominio"],
            "url_publica": config["url_publica"],
        })

        # Monta o conteúdo do .env
        linhas = [
            f"AMBIENTE={'homologacao' if self.estado.modo_homologacao else 'producao'}",
            f"CHAVE_SECRETA_JWT={jwt_secret}",
            f"ALGORITMO_JWT={_FIXOS['ALGORITMO_JWT']}",
            f"MINUTOS_EXPIRACAO_TOKEN={_FIXOS['MINUTOS_EXPIRACAO_TOKEN']}",
            f"LOGIN_ADMIN={config['login_admin']}",
            f"HASH_SENHA_ADMIN={hash_admin}",
            f"NOME_ADMIN={config['nome_admin']}",
            f"ORIGENS_CORS={_FIXOS['ORIGENS_CORS']}",
            f"URL_BANCO_DADOS={url_banco}",
            f"CHAVE_CIFRA_LDAP={fernet_key}",
            f"INTERVALO_SINCRONIZACAO_LDAP_MINUTOS={_FIXOS['INTERVALO_SINCRONIZACAO_LDAP_MINUTOS']}",
            f"TEMPO_LIMITE_LDAP_SEGUNDOS={_FIXOS['TEMPO_LIMITE_LDAP_SEGUNDOS']}",
            f"ANEXOS_TAMANHO_MAXIMO_MB={_FIXOS['ANEXOS_TAMANHO_MAXIMO_MB']}",
            f"MIGRACAO_LOCAL_HOST={_FIXOS['MIGRACAO_LOCAL_HOST']}",
            f"URL_PUBLICA={config['url_publica']}",
        ]

        # Em homologação, adiciona a flag que desativa integrações reais
        if self.estado.modo_homologacao:
            linhas.append("MODO_HOMOLOGACAO=true")

        # Escreve o .env com permissão 640 (root:administrador)
        # O serviço sgi-spi-api roda como 'administrador', precisa ler o .env
        env_path.write_text("\n".join(linhas) + "\n", encoding="utf-8")
        import shutil
        import grp
        try:
            gid = grp.getgrnam("administrador").gr_gid
            os.chown(env_path, 0, gid)
            os.chmod(env_path, 0o640)
        except KeyError:
            # Grupo não existe — 600 por root (funciona se o serviço rodar como root)
            os.chmod(env_path, 0o600)

        # Quando o .env é regenerado (nova senha), E05 precisa re-rodar
        # para atualizar a senha do role no PostgreSQL
        self.estado.resetar_etapa("e05_banco")

        self._ok(f".env gerado em {env_path} (640 root:administrador)")
        self._log(f"Login admin: {config['login_admin']}")
        # Não loga a senha

    def _coletar_parametros(self, env_path: Path) -> dict:
        """Coleta do usuário os parâmetros que não podem ser gerados automaticamente."""
        # Reutiliza valores já salvos no estado (para re-execução após falha)
        dominio_salvo = self.estado.obter_config("dominio")
        url_publica_salva = self.estado.obter_config("url_publica")

        ui.separador("Configurações do ambiente")
        ui.nova_linha()

        dominio = ui.perguntar(
            "Domínio ou IP do servidor (ex: sgi.spi.sp.gov.br ou 10.23.0.253)",
            padrao=dominio_salvo or "",
        )

        # URL pública: em homologação sugere https://IP, em produção usa o domínio
        url_publica_padrao = url_publica_salva or f"https://{dominio}"
        url_publica = ui.perguntar("URL pública completa", padrao=url_publica_padrao)

        ui.nova_linha()
        ui.info("Configurações do usuário administrador do SGI:")
        login_admin_salvo = self.estado.obter_config("login_admin")
        nome_admin_salvo = self.estado.obter_config("nome_admin")
        senha_admin_salva = self.estado.obter_config("senha_admin")
        login_admin = ui.perguntar("Login do admin", padrao=login_admin_salvo or "root")
        nome_admin = ui.perguntar("Nome completo do admin", padrao=nome_admin_salvo or "Administrador do Sistema")
        senha_admin = ui.perguntar("Senha do admin", senha=True, padrao=senha_admin_salva)

        return {
            "dominio": dominio,
            "url_publica": url_publica,
            "login_admin": login_admin,
            "nome_admin": nome_admin,
            "senha_admin": senha_admin,
        }

    def _ler_config_do_env_existente(self, env_path: Path) -> None:
        """Lê o domínio e URL pública do .env existente e salva no estado."""
        try:
            for linha in env_path.read_text(encoding="utf-8").splitlines():
                if linha.startswith("URL_PUBLICA="):
                    self.estado.definir_config("url_publica", linha.split("=", 1)[1].strip())
                elif linha.startswith("URL_BANCO_DADOS="):
                    # Extrai a senha do banco da URL de conexão
                    # Formato: postgresql+psycopg2://usuario:senha@host:porta/banco
                    url = linha.split("=", 1)[1].strip()
                    try:
                        senha_parte = url.split("://")[1].split("@")[0].split(":")[1]
                        self.estado.definir_config("db_senha", senha_parte)
                    except (IndexError, ValueError):
                        pass
        except Exception:
            pass  # Se não conseguir ler, as próximas etapas vão pedir
