"""
===============================================================================
ARQUIVO: configuracao.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Constantes e configurações globais do instalador Codex.

RESUMO TÉCNICO:
Define caminhos, timeouts e valores padrão usados por todas as etapas.
Centraliza as constantes para facilitar ajustes sem mexer em código de lógica.

NEGÓCIO:
Permite adaptar o instalador a diferentes ambientes (caminhos, versões)
sem alterar a lógica de instalação.

CONTEXTO NO SISTEMA:
Importado por todos os módulos do instalador. Não tem dependências internas.
===============================================================================
"""

from pathlib import Path

# ---------------------------------------------------------------------------
# Caminhos do servidor
# ---------------------------------------------------------------------------

# Onde o estado do instalador é salvo — fora do projeto para sobreviver rsync
DIR_ESTADO = Path("/var/lib/sgi-codex")
ARQUIVO_ESTADO = DIR_ESTADO / "estado.json"

# Dump temporário do banco de produção (modo homologação)
ARQUIVO_DUMP = DIR_ESTADO / "dump_producao.dump"

# Venv isolado do instalador (criado pelo bootstrap bash)
DIR_VENV_CODEX = Path("/opt/sgi-codex/.venv")

# Caminho padrão do projeto SGI no servidor
DIR_PROJETO_PADRAO = Path("/home/administrador/projeto")

# Vault do Obsidian
DIR_VAULT_PADRAO = Path("/home/administrador/vault")

# ---------------------------------------------------------------------------
# PostgreSQL
# ---------------------------------------------------------------------------

# Nome do role e banco de dados do SGI
PG_ROLE = "sgi_spi"
PG_BANCO = "sgi_spi"

# Timeout do pg_restore em segundos — bancos de 20+ MB demoram mais de 10 min
PG_RESTORE_TIMEOUT = 3600

# Timeout de comandos psql simples
PG_PSQL_TIMEOUT = 60

# ---------------------------------------------------------------------------
# Nginx
# ---------------------------------------------------------------------------

NGINX_SITE = "sgi-spi"
NGINX_SITES_AVAILABLE = Path("/etc/nginx/sites-available")
NGINX_SITES_ENABLED = Path("/etc/nginx/sites-enabled")
SSL_CERTS_DIR = Path("/etc/ssl/certs")
SSL_PRIVATE_DIR = Path("/etc/ssl/private")

# ---------------------------------------------------------------------------
# Node / Angular
# ---------------------------------------------------------------------------

NODE_VERSAO_MINIMA = 22
NG_BUILD_TIMEOUT = 1800  # 30 minutos — build Angular pode demorar

# ---------------------------------------------------------------------------
# Versões mínimas do sistema operacional
# ---------------------------------------------------------------------------

UBUNTU_VERSAO_MINIMA = 22.04

# ---------------------------------------------------------------------------
# Pacotes apt necessários
# ---------------------------------------------------------------------------

PACOTES_APT = [
    "git",
    "python3",
    "python3-venv",
    "python3-pip",
    "nginx",
    "postgresql",
    "postgresql-contrib",
    "curl",
    "ca-certificates",
    "gnupg",
    "openssl",
    "sshpass",   # necessário para rsync autenticado no modo homologação
]

# ---------------------------------------------------------------------------
# Repositório padrão (modo produção)
# ---------------------------------------------------------------------------

GIT_REPO_PADRAO = "https://github.com/joseeduardosm/sgi-spi-v2.git"
GIT_RAMO_PADRAO = "estado-atual-servidor"

# ---------------------------------------------------------------------------
# Health check da API
# ---------------------------------------------------------------------------

API_SAUDE_URL = "http://127.0.0.1:8000/api/saude"
API_SAUDE_TENTATIVAS = 60     # tentativas
API_SAUDE_INTERVALO = 2       # segundos entre tentativas

# ---------------------------------------------------------------------------
# Versão do instalador
# ---------------------------------------------------------------------------

VERSAO = "1.0.0"
