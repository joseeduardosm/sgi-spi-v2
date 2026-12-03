"""
===============================================================================
ARQUIVO: e03_codigo.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Etapa 3 — obtém o código-fonte do SGI e (no modo homologação) o banco de dados
e o vault de produção.

RESUMO TÉCNICO:
Produção: git clone do GitHub (ou git pull se já existe).
Homologação: coleta credenciais SSH do servidor de produção, copia o projeto
via rsync, faz pg_dump, baixa e restaura o banco local, copia o vault.
O .env copiado é removido (cada ambiente tem o seu, gerado na etapa 4).
O estado salva _banco_restaurado=True para a etapa 5 pular a criação do banco.

NEGÓCIO:
Garante que o servidor de homologação tenha exatamente o mesmo estado de
código e dados que a produção, sem nenhuma intervenção manual.

CONTEXTO NO SISTEMA:
Depende de E01 (sistema OK) e E02 (rsync, sshpass e postgresql instalados).
A etapa E05 (banco) verifica o flag _banco_restaurado para pular pg_restore.
===============================================================================
"""

from pathlib import Path

from .base import EtapaBase
from ..configuracao import (
    GIT_REPO_PADRAO,
    GIT_RAMO_PADRAO,
    DIR_PROJETO_PADRAO,
    DIR_VAULT_PADRAO,
    ARQUIVO_DUMP,
    PG_BANCO,
    PG_RESTORE_TIMEOUT,
)
from ..lib import terminal as ui
from ..lib.processos import rodar, checar_ou_errar, rodar_como_postgres
from ..lib import ssh as SSH


class E03Codigo(EtapaBase):
    numero = 3
    nome = "e03_codigo"
    titulo = "Código-fonte"

    def executar(self) -> None:
        if self.estado.modo_homologacao:
            self._executar_homologacao()
        else:
            self._executar_producao()

    # ---------------------------------------------------------------------------
    # Modo produção — clone/pull do GitHub
    # ---------------------------------------------------------------------------

    def _executar_producao(self) -> None:
        repo = self.estado.obter_config("git_repo") or GIT_REPO_PADRAO
        ramo = self.estado.obter_config("git_ramo") or GIT_RAMO_PADRAO
        dest = Path(self.estado.obter_config("dir_projeto") or DIR_PROJETO_PADRAO)

        if (dest / ".git").exists():
            self._log(f"Repositório já existe em {dest} — atualizando...")
            cod, saida = rodar(
                ["git", "-C", str(dest), "pull", "--ff-only"],
                timeout=120,
            )
            if cod != 0:
                # Pode ter mudanças locais — avisa mas não bloqueia
                self._aviso(f"git pull falhou ({saida[:100]}). Código mantido como está.")
            else:
                self._ok(f"Código atualizado (ramo {ramo})")
        else:
            self._log(f"Clonando {repo} (ramo {ramo})...")
            dest.parent.mkdir(parents=True, exist_ok=True)
            cod, saida = rodar(
                ["git", "clone", "--branch", ramo, repo, str(dest)],
                timeout=300,
            )
            checar_ou_errar(cod, saida, "git clone falhou")
            self._ok(f"Código clonado em {dest}")

    # ---------------------------------------------------------------------------
    # Modo homologação — copia de produção via SSH
    # ---------------------------------------------------------------------------

    def _executar_homologacao(self) -> None:
        # Coleta (ou reutiliza) credenciais de produção
        prod = self._obter_credenciais_producao()

        # 1. Testar conectividade SSH
        self._log(f"Conectando ao servidor de produção {prod['ip']}...")
        ok, msg = SSH.testar_conectividade(prod["ip"], prod["usuario"], prod["senha"])
        if not ok:
            raise RuntimeError(f"SSH para produção falhou: {msg}")
        self._ok(f"Conexão SSH estabelecida ✓")

        # 2. Detectar diretório do projeto em produção
        cliente = SSH.conectar(prod["ip"], prod["usuario"], prod["senha"])
        try:
            dir_prod = SSH.detectar_diretorio_projeto(cliente)
        finally:
            cliente.close()
        self._log(f"Diretório do projeto em produção: {dir_prod}")

        # 3. Copiar código via rsync
        dest = Path(self.estado.obter_config("dir_projeto") or DIR_PROJETO_PADRAO)
        self._log("Copiando código do projeto via rsync...")
        cod, saida = SSH.rsync_de_producao(
            prod["ip"], prod["usuario"], prod["senha"],
            dir_prod, str(dest),
            timeout=600,
        )
        checar_ou_errar(cod, saida, "rsync falhou")
        self._ok("Código copiado ✓")

        # 4. Remove o .env copiado — cada ambiente gera o seu na etapa 4
        env_copiado = dest / "backend" / ".env"
        if env_copiado.exists():
            env_copiado.unlink()
            self._log(".env de produção removido (será gerado na etapa 4)")

        # 5. Dump do banco de produção
        self._log("Copiando banco de dados de produção...")
        cod, msg = SSH.pg_dump_de_producao(
            prod["ip"], prod["usuario"], prod["senha"],
            prod["db_usuario"], prod["db_senha"], prod["db_nome"],
            ARQUIVO_DUMP,
            timeout=300,
        )
        if cod != 0:
            raise RuntimeError(f"pg_dump de produção falhou: {msg}")
        self._ok(f"pg_dump de produção concluído ✓")
        self._log(msg)

        # 6. Restaurar banco local
        self._restaurar_banco()

        # 7. Copiar vault (opcional — não bloqueia se falhar)
        self._copiar_vault(prod)

    def _obter_credenciais_producao(self) -> dict:
        """
        Lê credenciais do estado (se já foram informadas) ou coleta do usuário.
        Salva no estado para reutilizar se a etapa for reexecutada.
        """
        chaves_necessarias = ["ip", "usuario", "senha", "db_usuario", "db_senha", "db_nome"]
        cfg_atual = {k: self.estado.obter_config(f"prod_{k}") for k in chaves_necessarias}

        # Se todas as credenciais já foram informadas, reutiliza
        if all(cfg_atual[k] for k in chaves_necessarias):
            self._log("Reutilizando credenciais de produção já informadas")
            return cfg_atual

        # Coleta do usuário (primeira execução)
        ui.separador("Credenciais do servidor de produção")
        ui.info("Informe os dados do servidor de produção para copiar o ambiente.")
        ui.nova_linha()

        prod = {}
        prod["ip"] = ui.perguntar("IP do servidor de produção", padrao=cfg_atual.get("ip") or "")
        prod["usuario"] = ui.perguntar("Usuário SSH", padrao=cfg_atual.get("usuario") or "administrador")
        prod["senha"] = ui.perguntar("Senha SSH", senha=True)

        ui.nova_linha()
        ui.info("Credenciais do banco de dados de produção:")
        prod["db_usuario"] = ui.perguntar("Usuário do banco (PostgreSQL)", padrao=cfg_atual.get("db_usuario") or "sgi_spi")
        prod["db_senha"] = ui.perguntar("Senha do banco", senha=True)
        prod["db_nome"] = ui.perguntar("Nome do banco", padrao=cfg_atual.get("db_nome") or "sgi_spi")

        # Salva no estado (criptografado pela permissão 600 do arquivo)
        for k, v in prod.items():
            self.estado.definir_config(f"prod_{k}", v)

        return prod

    def _restaurar_banco(self) -> None:
        """Derruba o banco local (se existir), recria e restaura o dump de produção."""
        self._log("Restaurando banco local (pode demorar)...")

        # Para o SGI para liberar conexões ao banco
        rodar(["systemctl", "stop", "sgi-spi-api"], timeout=15)

        # Derruba conexões existentes ao banco (se houver)
        rodar_como_postgres(
            ["psql", "-c",
             f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
             f"WHERE datname='{PG_BANCO}' AND pid<>pg_backend_pid();"],
            timeout=15,
        )

        # Remove banco antigo se existir
        rodar_como_postgres(
            ["psql", "-c", f"DROP DATABASE IF EXISTS {PG_BANCO};"],
            timeout=30,
        )

        # Cria o banco limpo (o role sgi_spi pode não existir ainda — criamos sem erro)
        rodar_como_postgres(
            ["psql", "-c", f"CREATE ROLE {PG_BANCO} WITH LOGIN CREATEDB;"],
            timeout=10,
        )
        cod, saida = rodar_como_postgres(
            ["psql", "-c", f"CREATE DATABASE {PG_BANCO} OWNER {PG_BANCO};"],
            timeout=10,
        )
        if cod != 0 and "already exists" not in saida:
            checar_ou_errar(cod, saida, f"CREATE DATABASE {PG_BANCO} falhou")

        # Restaura o dump
        cod, saida = rodar_como_postgres(
            ["pg_restore", "-d", PG_BANCO, "-U", "postgres",
             "--no-owner", str(ARQUIVO_DUMP)],
            timeout=PG_RESTORE_TIMEOUT,
        )
        # pg_restore pode retornar código != 0 por avisos não-fatais
        # Verifica se o banco tem tabelas para confirmar sucesso real
        cod_check, tabelas = rodar_como_postgres(
            ["psql", "-d", PG_BANCO, "-tAc",
             "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='public';"],
            timeout=15,
        )
        try:
            num_tabelas = int(tabelas.strip())
        except ValueError:
            num_tabelas = 0

        if num_tabelas == 0:
            raise RuntimeError(
                f"pg_restore terminou mas o banco ficou vazio. Saída: {saida[:300]}"
            )

        self._ok(f"Banco restaurado ✓ ({num_tabelas} tabelas)")
        # Sinaliza para E05 que o banco já foi restaurado e não precisa ser criado de novo
        self.estado.definir_config("_banco_restaurado", True)

    def _copiar_vault(self, prod: dict) -> None:
        """Copia o vault do Obsidian de produção. Falha não bloqueia a instalação."""
        dest_vault = Path(self.estado.obter_config("dir_vault") or DIR_VAULT_PADRAO)
        prod_vault = str(Path(prod.get("dir_projeto") or "/home/administrador") / ".." / "vault")

        self._log("Copiando vault do Obsidian...")
        cod, saida = SSH.rsync_vault_de_producao(
            prod["ip"], prod["usuario"], prod["senha"],
            prod_vault, str(dest_vault),
            timeout=120,
        )
        if cod != 0:
            self._aviso(f"Vault não copiado (não crítico): {saida[:100]}")
        else:
            self._ok("Vault copiado ✓")
