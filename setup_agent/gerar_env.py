#!/usr/bin/env python3
"""Script para gerar o arquivo .env do Setup Agent com hash bcrypt da senha admin.

Uso:
    python3 setup_agent/gerar_env.py

O script pede a senha interativamente (sem mostrar na tela) e gera o .env.
"""
import getpass
import sys
from pathlib import Path

try:
    import bcrypt
except ImportError:
    print("Instale as dependências primeiro: pip install -r setup_agent/requirements.txt")
    sys.exit(1)

def main():
    env_path = Path(__file__).parent / ".env"

    if env_path.exists():
        resp = input(f"Arquivo {env_path} já existe. Sobrescrever? [s/N] ").strip().lower()
        if resp != "s":
            print("Cancelado.")
            return

    print("=== Configuração do SGI Setup Agent ===\n")
    senha = getpass.getpass("Senha do admin local (não aparece na tela): ")
    confirmacao = getpass.getpass("Confirme a senha: ")
    if senha != confirmacao:
        print("ERRO: As senhas não coincidem.")
        sys.exit(1)
    if len(senha) < 8:
        print("ERRO: A senha deve ter pelo menos 8 caracteres.")
        sys.exit(1)

    hash_bcrypt = bcrypt.hashpw(senha.encode("utf-8"), bcrypt.gensalt()).decode()

    porta = input("Porta do Setup Agent [8080]: ").strip() or "8080"
    projeto = input("Path do /projeto [/home/administrador/projeto]: ").strip() or "/home/administrador/projeto"
    vault = input("Path do /vault [/home/administrador/vault]: ").strip() or "/home/administrador/vault"
    sgi_url = input("URL interna do SGI [http://127.0.0.1:8000]: ").strip() or "http://127.0.0.1:8000"

    conteudo = f"""# Configuração do SGI Setup Agent — NÃO versionar
SETUP_PORTA={porta}
SETUP_ADMIN_HASH={hash_bcrypt}
SETUP_PROJETO_PATH={projeto}
SETUP_VAULT_PATH={vault}
SETUP_SGI_URL={sgi_url}
"""

    env_path.write_text(conteudo)
    env_path.chmod(0o600)
    print(f"\n✓ Arquivo criado em {env_path}")
    print(f"  Para iniciar: SETUP_ADMIN_HASH é o hash bcrypt da sua senha.")
    print(f"\nPróximos passos:")
    print(f"  1. sudo cp setup_agent/systemd/sgi-setup-agent.service /etc/systemd/system/")
    print(f"  2. sudo systemctl daemon-reload")
    print(f"  3. sudo systemctl enable --now sgi-setup-agent")
    print(f"  4. curl http://localhost:8080/saude")


if __name__ == "__main__":
    main()
