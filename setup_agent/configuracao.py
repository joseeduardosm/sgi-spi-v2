"""
===============================================================================
ARQUIVO: configuracao.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Configuração do Setup Agent lida de variáveis de ambiente com prefixo SETUP_*.

RESUMO TÉCNICO:
Usa pydantic-settings para ler variáveis de ambiente (SETUP_PORTA, SETUP_ADMIN_HASH
etc.) e validar os tipos. O arquivo .env do SGI (backend/.env) também é lido como
fonte secundária para obter a chave JWT do SGI — usada ao validar tokens SuperRoot.

FINALIDADE DE NEGÓCIO:
Permite que o Setup Agent saiba em qual porta escutar, onde estão os repositórios,
qual é a URL interna do SGI e como verificar a senha do admin local.

CONTEXTO NO SISTEMA:
Importado por main.py e por autenticacao.py.
Independente do backend do SGI: não importa nada de app/.
===============================================================================
"""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# Raiz do projeto (três níveis acima: setup_agent/ → projeto/)
DIRETORIO_PROJETO = Path(__file__).resolve().parent.parent


class ConfiguracaoSetup(BaseSettings):
    """Configuração do Setup Agent.

    Todas as variáveis têm prefixo SETUP_ no ambiente (ex.: SETUP_PORTA=8080).
    O arquivo .env do backend é lido como fonte secundária para a chave JWT do SGI.
    Variáveis sem padrão são obrigatórias — o agente não sobe sem elas.
    """

    model_config = SettingsConfigDict(
        # Variáveis do ambiente têm prefixo SETUP_
        env_prefix="SETUP_",
        # Lê o .env do backend como fonte secundária (sem prefixo SETUP_)
        env_file=DIRETORIO_PROJETO / "backend" / ".env",
        env_file_encoding="utf-8",
        # Variáveis desconhecidas são ignoradas (o .env do backend tem muitas)
        extra="ignore",
    )

    # Porta em que o Setup Agent escuta
    porta: int = Field(8080, gt=0, lt=65536)

    # Hash bcrypt da senha do admin local (único usuário do Setup Agent)
    # Gerado com: python3 -c "import bcrypt; print(bcrypt.hashpw(b'senha', bcrypt.gensalt()).decode())"
    admin_hash: SecretStr = Field(..., description="Hash bcrypt da senha do admin local (obrigatório)")

    # Paths dos repositórios gerenciados pelo agente
    projeto_path: Path = DIRETORIO_PROJETO
    vault_path: Path = DIRETORIO_PROJETO.parent / "vault"

    # URL interna do SGI SPI (usado para verificar tokens SuperRoot quando o SGI está up)
    sgi_url: str = "http://127.0.0.1:8000"

    # Chave JWT do SGI — lida do .env do backend (campo CHAVE_SECRETA_JWT, sem prefixo)
    # Permite validar a assinatura dos tokens do SGI sem chamar a API
    chave_secreta_jwt: SecretStr | None = Field(None, alias="chave_secreta_jwt")

    # Diretório de dados do agente (setup.db, staging, backups)
    data_path: Path = Field(default_factory=lambda: DIRETORIO_PROJETO / "setup_agent" / "data")

    model_config = SettingsConfigDict(
        env_prefix="SETUP_",
        env_file=[
            DIRETORIO_PROJETO / "setup_agent" / ".env",   # configuração própria do agente
            DIRETORIO_PROJETO / "backend" / ".env",        # para ler a chave JWT do SGI
        ],
        env_file_encoding="utf-8",
        extra="ignore",
        # Para o campo sem prefixo (chave_secreta_jwt do .env do backend)
        populate_by_name=True,
    )


@lru_cache
def obter_configuracao() -> ConfiguracaoSetup:
    """Configuração única do Setup Agent (lida uma só vez na inicialização)."""
    return ConfiguracaoSetup()
