"""
===============================================================================
ARQUIVO: e06_nginx.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Etapa 6 — configura o nginx como proxy reverso para o SGI com TLS.

RESUMO TÉCNICO:
Verifica se já existe certificado SSL. Se não existir, gera autoassinado com
SAN para o domínio/IP configurado. Renderiza o template nginx/sgi-spi.conf
substituindo os placeholders (__PORTA__, __PROJETO__, __DOMINIO__, __DEFAULT__).
Escreve a config em sites-available, cria symlink em sites-enabled,
verifica com nginx -t e recarrega.

NEGÓCIO:
Expõe o SGI na porta 443 (HTTPS) com redirecionamento automático da 80.

CONTEXTO NO SISTEMA:
Depende de E03 (projeto em disco com template nginx) e E04 (domínio configurado).
O nginx atende na porta 443 e faz proxy para uvicorn na 8000 (API)
e serve os arquivos estáticos do frontend (gerados na E09).
===============================================================================
"""

from pathlib import Path
import datetime

from .base import EtapaBase
from ..configuracao import (
    DIR_PROJETO_PADRAO,
    NGINX_SITE,
    NGINX_SITES_AVAILABLE,
    NGINX_SITES_ENABLED,
    SSL_CERTS_DIR,
    SSL_PRIVATE_DIR,
)
from ..lib.processos import rodar, systemctl, checar_ou_errar


class E06Nginx(EtapaBase):
    numero = 6
    nome = "e06_nginx"
    titulo = "Nginx (proxy reverso + TLS)"

    def executar(self) -> None:
        dir_projeto = Path(self.estado.obter_config("dir_projeto") or DIR_PROJETO_PADRAO)
        dominio = self.estado.obter_config("dominio") or "localhost"

        cert_path = SSL_CERTS_DIR / f"{dominio}.fullchain.crt"
        key_path = SSL_PRIVATE_DIR / f"{dominio}.key"

        self._garantir_certificado(dominio, cert_path, key_path)
        self._configurar_nginx(dir_projeto, dominio, cert_path, key_path)
        self._testar_e_recarregar()

    def _garantir_certificado(
        self, dominio: str, cert_path: Path, key_path: Path
    ) -> None:
        """Gera certificado autoassinado se não existir."""
        if cert_path.exists() and key_path.exists():
            self._ok(f"Certificado SSL já existe: {cert_path.name}")
            return

        self._log(f"Gerando certificado autoassinado para '{dominio}'...")

        SSL_CERTS_DIR.mkdir(parents=True, exist_ok=True)
        SSL_PRIVATE_DIR.mkdir(parents=True, exist_ok=True)

        # SAN permite tanto hostname quanto IP no mesmo certificado
        # Se o domínio parecer um IP, usa IP SAN; senão usa DNS SAN
        import re
        eh_ip = bool(re.match(r"^\d{1,3}(\.\d{1,3}){3}$", dominio))
        san = f"IP:{dominio}" if eh_ip else f"DNS:{dominio}"

        # openssl req -x509: gera chave + certificado autoassinado em uma etapa
        cod, saida = rodar(
            [
                "openssl", "req", "-x509",
                "-newkey", "rsa:2048",
                "-keyout", str(key_path),
                "-out", str(cert_path),
                "-days", "3650",          # 10 anos — para ambiente interno
                "-nodes",                  # sem senha na chave privada
                "-subj", f"/CN={dominio}",
                "-addext", f"subjectAltName={san}",
            ],
            timeout=30,
        )
        checar_ou_errar(cod, saida, "Falha ao gerar certificado SSL autoassinado")

        # Protege a chave privada
        import os
        os.chmod(key_path, 0o600)

        self._ok(f"Certificado autoassinado gerado: {cert_path.name} (10 anos)")

    def _configurar_nginx(
        self,
        dir_projeto: Path,
        dominio: str,
        cert_path: Path,
        key_path: Path,
    ) -> None:
        """Renderiza o template nginx e escreve a configuração."""
        template_path = dir_projeto / "nginx" / "sgi-spi.conf"
        if not template_path.exists():
            raise RuntimeError(
                f"Template nginx não encontrado: {template_path}. "
                "O código do projeto foi clonado corretamente?"
            )

        template = template_path.read_text(encoding="utf-8")

        # Substitui os placeholders do template
        config = (
            template
            .replace("__PORTA__", "8000")
            .replace("__PROJETO__", str(dir_projeto))
            .replace("__DOMINIO__", dominio)
            .replace("__DEFAULT__", "default_server")
            # Substitui caminhos do certificado se o template usar placeholders
            .replace("__CERT__", str(cert_path))
            .replace("__KEY__", str(key_path))
        )

        # Se o template usa um caminho de cert diferente, atualiza
        # (o template atual usa caminhos fixos; verificamos se precisam ser ajustados)
        if "ssl_certificate " in config and str(cert_path) not in config:
            # Atualiza as linhas ssl_certificate e ssl_certificate_key
            linhas = []
            for linha in config.splitlines():
                if linha.strip().startswith("ssl_certificate ") and "_key" not in linha:
                    linha = f"    ssl_certificate {cert_path};"
                elif linha.strip().startswith("ssl_certificate_key "):
                    linha = f"    ssl_certificate_key {key_path};"
                linhas.append(linha)
            config = "\n".join(linhas)

        # Escreve em sites-available
        site_path = NGINX_SITES_AVAILABLE / NGINX_SITE
        site_path.write_text(config, encoding="utf-8")
        self._ok(f"Config nginx escrita: {site_path}")

        # Cria symlink em sites-enabled
        link_path = NGINX_SITES_ENABLED / NGINX_SITE
        if link_path.exists() or link_path.is_symlink():
            link_path.unlink()
        link_path.symlink_to(site_path)
        self._ok(f"Symlink criado: {link_path}")

        # Remove o default do nginx se existir (evita conflito de porta)
        default_link = NGINX_SITES_ENABLED / "default"
        if default_link.exists() or default_link.is_symlink():
            default_link.unlink()
            self._log("Site default do nginx removido")

    def _testar_e_recarregar(self) -> None:
        """Testa a configuração do nginx e recarrega."""
        # Habilita e inicia
        systemctl("enable", "nginx", timeout=10)
        cod, saida = systemctl("start", "nginx", timeout=30)
        if cod != 0:
            raise RuntimeError(f"nginx não iniciou: {saida}")

        # Testa a configuração
        cod, saida = rodar(["nginx", "-t"], timeout=15)
        if cod != 0:
            raise RuntimeError(f"nginx -t falhou: {saida}")
        self._ok("nginx -t: configuração válida")

        # Recarrega sem derrubar conexões
        cod, saida = rodar(["nginx", "-s", "reload"], timeout=15)
        if cod != 0:
            # Tenta restart se reload falhou
            cod, saida = systemctl("restart", "nginx", timeout=30)
            checar_ou_errar(cod, saida, "nginx restart falhou")

        self._ok("nginx recarregado")
