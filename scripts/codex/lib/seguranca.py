"""
===============================================================================
ARQUIVO: seguranca.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Geração segura de secrets e proteção de credenciais nos logs do instalador.

RESUMO TÉCNICO:
Funções para gerar JWT secret, Fernet key, senhas aleatórias e hash bcrypt.
Também fornece uma função para mascarar credenciais antes de gravar em log.

NEGÓCIO:
Garante que o SGI seja instalado com credenciais únicas por servidor,
sem expor senhas em arquivos de log ou saídas de terminal.

CONTEXTO NO SISTEMA:
Importado pela etapa e04_ambiente.py para geração dos secrets do .env.
Importado por lib/terminal.py para mascarar saídas antes de exibir.
===============================================================================
"""

import re
import secrets
import string

import bcrypt
from cryptography.fernet import Fernet


def gerar_jwt_secret(tamanho: int = 48) -> str:
    """Gera uma chave JWT aleatória segura (base64url, sem padding)."""
    return secrets.token_urlsafe(tamanho)


def gerar_fernet_key() -> str:
    """Gera uma chave Fernet para cifrar senhas LDAP no .env."""
    return Fernet.generate_key().decode("ascii")


def gerar_senha_banco(tamanho: int = 32) -> str:
    """Gera uma senha hexadecimal para o PostgreSQL (somente letras e números)."""
    return secrets.token_hex(tamanho)


def gerar_senha_aleatoria(tamanho: int = 20) -> str:
    """Gera uma senha com letras, dígitos e símbolos básicos."""
    alfabeto = string.ascii_letters + string.digits + "!@#$%^&*"
    # Garante pelo menos um de cada categoria
    senha = [
        secrets.choice(string.ascii_uppercase),
        secrets.choice(string.ascii_lowercase),
        secrets.choice(string.digits),
        secrets.choice("!@#$%^&*"),
    ]
    senha += [secrets.choice(alfabeto) for _ in range(tamanho - 4)]
    secrets.SystemRandom().shuffle(senha)
    return "".join(senha)


def hash_bcrypt(senha: str) -> str:
    """Gera hash bcrypt da senha para armazenar no .env como HASH_SENHA_ADMIN."""
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(senha.encode("utf-8"), salt).decode("ascii")


# ---------------------------------------------------------------------------
# Mascaramento de credenciais em logs
# ---------------------------------------------------------------------------

# Padrões que indicam um valor sensível (chave = valor)
_PADROES_SENSIVEIS = re.compile(
    r"(senha|password|passwd|secret|token|chave|key|hash|pw)\s*[=:]\s*\S+",
    re.IGNORECASE,
)

# Strings que podem conter senhas diretamente (ex.: PGPASSWORD=xyz rsync ...)
_PGPASSWORD = re.compile(r"PGPASSWORD=[^\s]+")
_URL_COM_SENHA = re.compile(r"(postgresql\+\w+://[^:]+:)[^@]+(@)")


def mascarar(texto: str) -> str:
    """
    Mascara credenciais em texto antes de exibir em log.
    Substitui o valor por '***'.
    """
    texto = _PADROES_SENSIVEIS.sub(lambda m: m.group(0).split("=")[0] + "=***", texto)
    texto = _PGPASSWORD.sub("PGPASSWORD=***", texto)
    texto = _URL_COM_SENHA.sub(r"\1***\2", texto)
    return texto
