"""
===============================================================================
ARQUIVO: e05_banco.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Etapa 5 — configura o PostgreSQL: cria o role e banco (se necessário)
e executa as migrations do Alembic.

RESUMO TÉCNICO:
Garante que o PostgreSQL esteja rodando. Cria o role sgi_spi e o banco
sgi_spi se não existirem. No modo homologação, o banco já foi restaurado
na etapa 3 (flag _banco_restaurado), então pula a criação e vai direto
para alembic upgrade head.

NEGÓCIO:
Inicializa o esquema do banco de dados. As migrations do Alembic são
idempotentes — rodar em banco já migrado não causa problemas.

CONTEXTO NO SISTEMA:
Depende de E03 (projeto em disco) e E04 (.env com URL_BANCO_DADOS).
O alembic precisa do venv do backend já instalado — instalado em E09,
mas como E05 roda antes, usa pip install -e . se necessário.
===============================================================================
"""

from pathlib import Path

from .base import EtapaBase
from ..configuracao import DIR_PROJETO_PADRAO, PG_BANCO, PG_ROLE, PG_PSQL_TIMEOUT
from ..lib.processos import (
    rodar,
    rodar_como_postgres,
    psql,
    psql_query,
    systemctl,
    checar_ou_errar,
)


class E05Banco(EtapaBase):
    numero = 5
    nome = "e05_banco"
    titulo = "Banco de dados (PostgreSQL)"

    def executar(self) -> None:
        self._garantir_postgres_rodando()
        banco_restaurado = self.estado.obter_config("_banco_restaurado") or False

        if banco_restaurado:
            self._log("Banco já restaurado da produção (etapa 3) — pulando criação")
            self._configurar_role()
        else:
            self._criar_role_e_banco()

        self._instalar_venv_backend()
        self._executar_migrations()

    def _garantir_postgres_rodando(self) -> None:
        """Garante que o PostgreSQL está ativo antes de qualquer operação."""
        cod, _ = systemctl("enable", "postgresql", timeout=10)
        cod, saida = systemctl("start", "postgresql", timeout=30)
        if cod != 0:
            raise RuntimeError(f"Não foi possível iniciar o PostgreSQL: {saida}")
        self._ok("PostgreSQL ativo")

    def _configurar_role(self) -> None:
        """
        Em modo homologação, o role pode já existir (veio do pg_restore).
        Garante que o role tem as permissões necessárias.
        """
        # Verifica se o role existe
        cod, existe = psql_query(
            f"SELECT 1 FROM pg_roles WHERE rolname='{PG_ROLE}';",
            timeout=PG_PSQL_TIMEOUT,
        )
        if existe.strip() == "1":
            self._ok(f"Role '{PG_ROLE}' já existe")
        else:
            # Role não veio no dump — cria agora
            db_senha = self.estado.obter_config("db_senha") or ""
            cod, saida = psql(
                f"CREATE ROLE {PG_ROLE} WITH LOGIN CREATEDB PASSWORD '{db_senha}';",
                timeout=PG_PSQL_TIMEOUT,
            )
            if cod != 0 and "already exists" not in saida:
                checar_ou_errar(cod, saida, f"CREATE ROLE {PG_ROLE} falhou")
            self._ok(f"Role '{PG_ROLE}' criado")

    def _criar_role_e_banco(self) -> None:
        """Modo produção — cria role e banco do zero."""
        db_senha = self.estado.obter_config("db_senha") or ""

        # Cria ou atualiza o role
        cod, saida = psql(
            f"SELECT 1 FROM pg_roles WHERE rolname='{PG_ROLE}';",
            timeout=PG_PSQL_TIMEOUT,
        )
        role_existe = "1" in saida

        if role_existe:
            # Atualiza a senha (pode ter mudado)
            cod, saida = psql(
                f"ALTER ROLE {PG_ROLE} WITH PASSWORD '{db_senha}';",
                timeout=PG_PSQL_TIMEOUT,
            )
            self._ok(f"Role '{PG_ROLE}' atualizado")
        else:
            cod, saida = psql(
                f"CREATE ROLE {PG_ROLE} WITH LOGIN CREATEDB PASSWORD '{db_senha}';",
                timeout=PG_PSQL_TIMEOUT,
            )
            if cod != 0 and "already exists" not in saida:
                checar_ou_errar(cod, saida, f"CREATE ROLE {PG_ROLE} falhou")
            self._ok(f"Role '{PG_ROLE}' criado")

        # Cria o banco se não existir
        cod, existe_banco = psql_query(
            f"SELECT 1 FROM pg_database WHERE datname='{PG_BANCO}';",
            timeout=PG_PSQL_TIMEOUT,
        )
        if existe_banco.strip() == "1":
            self._ok(f"Banco '{PG_BANCO}' já existe")
        else:
            cod, saida = psql(
                f"CREATE DATABASE {PG_BANCO} OWNER {PG_ROLE};",
                timeout=PG_PSQL_TIMEOUT,
            )
            if cod != 0 and "already exists" not in saida:
                checar_ou_errar(cod, saida, f"CREATE DATABASE {PG_BANCO} falhou")
            self._ok(f"Banco '{PG_BANCO}' criado")

    def _instalar_venv_backend(self) -> None:
        """Instala o venv do backend se ainda não existir."""
        dir_projeto = Path(self.estado.obter_config("dir_projeto") or DIR_PROJETO_PADRAO)
        dir_backend = dir_projeto / "backend"
        dir_venv = dir_backend / ".venv"

        # Verifica se o venv está completo (alembic instalado)
        if (dir_venv / "bin" / "alembic").exists():
            self._ok("Venv do backend já existe")
            return

        self._log("Criando venv do backend...")
        cod, saida = rodar(["python3", "-m", "venv", str(dir_venv)], timeout=30)
        checar_ou_errar(cod, saida, "python3 -m venv falhou")

        self._log("Instalando dependências do backend (pip install -r requirements.txt)...")
        reqs = dir_backend / "requirements.txt"
        if not reqs.exists():
            raise RuntimeError(f"requirements.txt não encontrado em {dir_backend}")
        cod, saida = rodar(
            [str(dir_venv / "bin" / "pip"), "install", "-q", "-r", str(reqs)],
            cwd=str(dir_backend),
            timeout=300,
        )
        checar_ou_errar(cod, saida, "pip install do backend falhou")
        self._ok("Dependências do backend instaladas")

    def _executar_migrations(self) -> None:
        """Executa alembic upgrade head para aplicar todas as migrations."""
        dir_projeto = Path(self.estado.obter_config("dir_projeto") or DIR_PROJETO_PADRAO)
        dir_backend = dir_projeto / "backend"
        alembic_bin = dir_backend / ".venv" / "bin" / "alembic"

        if not alembic_bin.exists():
            raise RuntimeError(
                f"alembic não encontrado em {alembic_bin}. "
                "O venv do backend pode não ter sido instalado corretamente."
            )

        self._log("Executando alembic upgrade head...")
        cod, saida = rodar(
            [str(alembic_bin), "upgrade", "head"],
            cwd=str(dir_backend),
            timeout=120,
        )
        checar_ou_errar(cod, saida, "alembic upgrade head falhou")
        self._ok("Migrations aplicadas (alembic upgrade head)")
