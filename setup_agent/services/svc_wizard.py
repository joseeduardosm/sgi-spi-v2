"""
===============================================================================
ARQUIVO: services/svc_wizard.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Serviço de execução dos passos do wizard de instalação do SGI.
Cada passo é uma função nomeada e tipada — sem shell arbitrário.

RESUMO TÉCNICO:
- Passo 1: verificação do ambiente (Ubuntu, permissões, espaço)
- Passo 2: dependências do sistema (apt, Node 22)
- Passo 3: código (git clone / status do repositório)
- Passo 4: ambiente (backend/.env — senhas, domínio, modo)
- Passo 5: banco de dados (PostgreSQL, alembic upgrade head)
- Passo 6: nginx (certificado, config, habilitar)
- Passo 7: systemd (serviços e timers do SGI)
- Passo 8: integrações (testar SMTP, GLPI, BookStack, LDAP)
- Passo 9: finalizar (build Angular, restart SGI, health check)

CONTEXTO NO SISTEMA:
Chamado por routes/wizard.py via thread de fundo — cada passo
pode demorar minutos (apt, npm build) e atualiza o log em setup.db
enquanto executa. O frontend consulta GET /wizard/estado periodicamente.
===============================================================================
"""

import json
import logging
import subprocess
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from sqlalchemy.orm import Session

from setup_agent.banco import obter_sessao_sincrona
from setup_agent.configuracao import obter_configuracao
from setup_agent.models.wizard import PassoWizard

logger = logging.getLogger(__name__)

# Nomes dos passos em ordem
NOMES_PASSOS = {
    1: "Verificação",
    2: "Dependências",
    3: "Código",
    4: "Ambiente",
    5: "Banco de dados",
    6: "Nginx",
    7: "Systemd",
    8: "Integrações",
    9: "Finalizar",
}

# Lock para evitar dois passos rodando simultaneamente
_lock_execucao = threading.Lock()


# ---------------------------------------------------------------------------
# Utilitários internos
# ---------------------------------------------------------------------------

def _run(cmd: list[str], *, cwd: str | None = None, env: dict | None = None, timeout: int = 600) -> tuple[int, str]:
    """Executa um comando, retorna (código, saída combinada). Nunca usa shell=True."""
    try:
        resultado = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,  # impede sudo de pedir senha e travar
            cwd=cwd,
            env=env,
            timeout=timeout,
        )
        saida = (resultado.stdout + resultado.stderr).strip()
        return resultado.returncode, saida
    except FileNotFoundError:
        return 1, f"comando não encontrado: {cmd[0]}"


def _atualizar_log(db: Session, numero: int, linha: str):
    """Acrescenta uma linha ao log do passo no banco."""
    passo = db.get(PassoWizard, numero)
    if passo:
        timestamp = datetime.now(timezone.utc).strftime("%H:%M:%S")
        passo.log = (passo.log or "") + f"[{timestamp}] {linha}\n"
        db.commit()


def _marcar_em_andamento(db: Session, numero: int):
    passo = db.get(PassoWizard, numero)
    if passo:
        passo.estado = "em_andamento"
        passo.iniciado_em = datetime.now(timezone.utc)
        passo.log = ""
        db.commit()


def _marcar_concluido(db: Session, numero: int):
    passo = db.get(PassoWizard, numero)
    if passo:
        passo.estado = "concluido"
        passo.concluido_em = datetime.now(timezone.utc)
        db.commit()


def _marcar_erro(db: Session, numero: int, mensagem: str):
    passo = db.get(PassoWizard, numero)
    if passo:
        passo.estado = "erro"
        passo.log = (passo.log or "") + f"\n[ERRO] {mensagem}\n"
        db.commit()


# ---------------------------------------------------------------------------
# Inicialização dos passos no banco
# ---------------------------------------------------------------------------

def garantir_passos_no_banco():
    """Cria os registros de passo no banco se ainda não existirem."""
    with obter_sessao_sincrona() as db:
        for numero, nome in NOMES_PASSOS.items():
            if not db.get(PassoWizard, numero):
                db.add(PassoWizard(numero=numero, nome=nome, estado="pendente"))
        db.commit()


# ---------------------------------------------------------------------------
# Consulta de estado
# ---------------------------------------------------------------------------

def obter_estado_wizard() -> dict:
    """Retorna o estado completo do wizard (todos os passos)."""
    with obter_sessao_sincrona() as db:
        passos = db.query(PassoWizard).order_by(PassoWizard.numero).all()
        lista = [
            {
                "numero": p.numero,
                "nome": p.nome,
                "estado": p.estado,
                "log": p.log or "",
                "iniciado_em": p.iniciado_em.isoformat() if p.iniciado_em else None,
                "concluido_em": p.concluido_em.isoformat() if p.concluido_em else None,
            }
            for p in passos
        ]
    concluidos = sum(1 for p in lista if p["estado"] == "concluido")
    wizard_concluido = concluidos == 9
    return {
        "passos": lista,
        "total": 9,
        "concluidos": concluidos,
        "wizard_concluido": wizard_concluido,
    }


def salvar_configuracao_passo(numero: int, configuracao: dict):
    """Salva a configuração do passo sem executá-lo."""
    with obter_sessao_sincrona() as db:
        passo = db.get(PassoWizard, numero)
        if not passo:
            raise ValueError(f"Passo {numero} não encontrado")
        passo.configuracao = json.dumps(configuracao, ensure_ascii=False)
        db.commit()


def obter_log_passo(numero: int) -> str:
    """Retorna o log atual do passo."""
    with obter_sessao_sincrona() as db:
        passo = db.get(PassoWizard, numero)
        return passo.log if passo else ""


# ---------------------------------------------------------------------------
# Execução dos passos em background
# ---------------------------------------------------------------------------

def executar_passo_em_background(numero: int):
    """Dispara a execução do passo em thread separada (retorna imediatamente)."""
    if not _lock_execucao.acquire(blocking=False):
        raise RuntimeError("Outro passo está em execução no momento. Aguarde.")
    threading.Thread(
        target=_executar_passo_wrapper,
        args=(numero,),
        daemon=True,
    ).start()


def _executar_passo_wrapper(numero: int):
    """Envolve a execução do passo, liberando o lock ao final."""
    try:
        _executar_passo(numero)
    finally:
        _lock_execucao.release()


def _executar_passo(numero: int):
    executores: dict[int, Callable] = {
        1: _passo_1_verificacao,
        2: _passo_2_dependencias,
        3: _passo_3_codigo,
        4: _passo_4_ambiente,
        5: _passo_5_banco,
        6: _passo_6_nginx,
        7: _passo_7_systemd,
        8: _passo_8_integracoes,
        9: _passo_9_finalizar,
    }
    fn = executores.get(numero)
    if not fn:
        return
    with obter_sessao_sincrona() as db:
        _marcar_em_andamento(db, numero)
    try:
        fn(numero)
    except Exception as exc:
        logger.exception("Erro no passo %d do wizard", numero)
        with obter_sessao_sincrona() as db:
            _marcar_erro(db, numero, str(exc))


# ---------------------------------------------------------------------------
# Passo 1 — Verificação
# ---------------------------------------------------------------------------

def _passo_1_verificacao(numero: int):
    config = obter_configuracao()
    with obter_sessao_sincrona() as db:
        log = lambda msg: _atualizar_log(db, numero, msg)

        log("Verificando sistema operacional...")
        cod, saida = _run(["lsb_release", "-ds"])
        log(f"SO: {saida}")
        if cod != 0 or "Ubuntu" not in saida:
            _marcar_erro(db, numero, f"Sistema não suportado: {saida}. Requer Ubuntu.")
            return

        log("Verificando versão do Ubuntu...")
        cod, versao = _run(["lsb_release", "-rs"])
        try:
            v = float(versao.strip())
            if v < 22.0:
                _marcar_erro(db, numero, f"Ubuntu {versao} não suportado. Mínimo: 22.04.")
                return
            log(f"Ubuntu {versao} ✓")
        except ValueError:
            log(f"Versão não identificada: {versao}")

        log("Verificando espaço em disco...")
        cod, saida = _run(["df", "-h", "/"])
        log(saida)

        log("Verificando Python 3...")
        cod, saida = _run(["python3", "--version"])
        log(f"Python: {saida} ✓" if cod == 0 else f"Python ausente: {saida}")
        if cod != 0:
            _marcar_erro(db, numero, "Python 3 não encontrado. Instale com: apt-get install python3")
            return

        log("Verificando diretório do projeto...")
        projeto = Path(config.projeto_path)
        if not projeto.exists():
            log(f"AVISO: {projeto} não existe (será criado na etapa Código).")
        else:
            log(f"{projeto} ✓")

        _marcar_concluido(db, numero)
        log("Verificação concluída com sucesso.")


# ---------------------------------------------------------------------------
# Passo 2 — Dependências
# ---------------------------------------------------------------------------

def _passo_2_dependencias(numero: int):
    with obter_sessao_sincrona() as db:
        log = lambda msg: _atualizar_log(db, numero, msg)

        log("Instalando pacotes do sistema (pode levar alguns minutos)...")
        pacotes = [
            "git", "python3", "python3-venv", "python3-pip",
            "nginx", "postgresql", "postgresql-contrib",
            "curl", "ca-certificates", "gnupg", "openssl",
        ]
        cod, saida = _run(
            ["sudo", "apt-get", "install", "-y", "-q"] + pacotes,
            env={"DEBIAN_FRONTEND": "noninteractive", "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"},
        )
        for linha in saida.split("\n"):
            if linha.strip():
                log(linha)
        if cod != 0:
            _marcar_erro(db, numero, "Falha ao instalar pacotes. Verifique a conexão com a internet.")
            return
        log("Pacotes do sistema ✓")

        log("Verificando Node 22...")
        cod, versao = _run(["node", "-v"])
        versao_atual = versao.lstrip("v").split(".")[0] if cod == 0 else "0"
        if cod != 0 or int(versao_atual) < 22:
            log("Instalando Node 22 (NodeSource)...")
            cod2, saida2 = _run(
                ["sudo", "bash", "-c",
                 "curl -fsSL https://deb.nodesource.com/setup_22.x | bash - && apt-get install -y nodejs"],
            )
            for linha in saida2.split("\n"):
                if linha.strip():
                    log(linha)
            if cod2 != 0:
                _marcar_erro(db, numero, "Falha ao instalar Node 22.")
                return
            log("Node 22 instalado ✓")
        else:
            log(f"Node {versao} ✓ (versão suficiente)")

        _marcar_concluido(db, numero)
        log("Dependências instaladas com sucesso.")


# ---------------------------------------------------------------------------
# Passo 3 — Código
# ---------------------------------------------------------------------------

def _passo_3_codigo(numero: int):
    config = obter_configuracao()
    with obter_sessao_sincrona() as db:
        passo = db.get(PassoWizard, numero)
        cfg = json.loads(passo.configuracao or "{}") if passo else {}
        log = lambda msg: _atualizar_log(db, numero, msg)

        projeto = Path(config.projeto_path)
        modo = cfg.get("modo", "producao")

        if modo == "homologacao":
            # Copia código, banco e Vault diretamente do servidor de produção via SSH
            ok = _passo_3_homologacao(db, numero, cfg, projeto, log, config)
            if not ok:
                return
        else:
            # Produção: clonar ou atualizar do GitHub
            if projeto.is_dir() and (projeto / ".git").exists():
                log(f"Repositório já presente em {projeto} — atualizando...")
                cod, saida = _run(["git", "-C", str(projeto), "pull", "--ff-only"])
                for linha in saida.split("\n"):
                    if linha.strip():
                        log(linha)
                if cod != 0:
                    log(f"Aviso: git pull falhou ({saida.strip()[:200]}); continuando com código local.")
                cod, saida = _run(["git", "-C", str(projeto), "log", "--oneline", "-3"])
                log(f"Commits recentes:\n{saida}")
            else:
                repositorio = cfg.get("repositorio", "https://github.com/joseeduardosm/sgi-spi-v2.git")
                ramo = cfg.get("ramo", "estado-atual-servidor")
                log(f"Clonando {repositorio} (ramo {ramo})...")
                projeto.parent.mkdir(parents=True, exist_ok=True)
                cod, saida = _run(["git", "clone", "--branch", ramo, repositorio, str(projeto)])
                for linha in saida.split("\n"):
                    if linha.strip():
                        log(linha)
                if cod != 0:
                    _marcar_erro(db, numero, f"Falha ao clonar o repositório: {saida}")
                    return
                log("Repositório clonado ✓")

        log("Instalando dependências Python do backend...")
        venv = projeto / "backend" / ".venv"
        if not venv.exists():
            cod, saida = _run(["python3", "-m", "venv", str(venv)])
            log(saida or "Virtualenv criado ✓")
        cod, saida = _run([str(venv / "bin" / "pip"), "install", "-q", "--upgrade", "pip"])
        cod, saida = _run([
            str(venv / "bin" / "pip"), "install", "-q",
            "-r", str(projeto / "backend" / "requirements-dev.txt"),
        ])
        log(saida[-500:] if len(saida) > 500 else saida or "Dependências Python instaladas ✓")
        if cod != 0:
            _marcar_erro(db, numero, "Falha ao instalar dependências Python.")
            return

        _marcar_concluido(db, numero)
        log("Código pronto.")


def _passo_3_homologacao(db, numero: int, cfg: dict, projeto: Path, log, config) -> bool:
    """Copia código, banco e Vault do servidor de produção via SSH/rsync.
    Retorna True em caso de sucesso, False em caso de falha."""
    import paramiko, io, os, stat

    prod_ip = cfg.get("prod_ip", "")
    prod_usuario = cfg.get("prod_usuario", "")
    prod_senha = cfg.get("prod_senha", "")
    prod_db_usuario = cfg.get("prod_db_usuario", "")
    prod_db_senha = cfg.get("prod_db_senha", "")
    prod_db_nome = cfg.get("prod_db_nome", "")

    if not all([prod_ip, prod_usuario, prod_senha, prod_db_usuario, prod_db_senha, prod_db_nome]):
        _marcar_erro(db, numero, "Configure as credenciais de produção antes de executar.")
        return False

    log(f"Conectando ao servidor de produção {prod_ip}...")
    try:
        ssh = paramiko.SSHClient()
        ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        ssh.connect(prod_ip, username=prod_usuario, password=prod_senha, timeout=30)
        log("Conexão SSH estabelecida ✓")
    except Exception as e:
        _marcar_erro(db, numero, f"Falha ao conectar via SSH: {e}")
        return False

    # Descobre o diretório do projeto em produção
    _, stdout, _ = ssh.exec_command("echo $HOME/projeto")
    prod_projeto = stdout.read().decode().strip()
    log(f"Diretório do projeto em produção: {prod_projeto}")

    # Descobre o diretório do vault em produção
    _, stdout, _ = ssh.exec_command("echo $HOME/vault")
    prod_vault = stdout.read().decode().strip()

    ssh.close()

    # Verifica se sshpass está disponível para rsync; se não, instala
    import shutil
    if not shutil.which("sshpass"):
        log("Instalando sshpass para rsync...")
        cod, saida = _run(["sudo", "apt-get", "install", "-y", "-q", "sshpass"])
        if cod != 0:
            _marcar_erro(db, numero, "Falha ao instalar sshpass.")
            return False

    # Rsync do código (exclui .venv, node_modules, dist para economizar tempo)
    log("Copiando código do projeto via rsync...")
    projeto.parent.mkdir(parents=True, exist_ok=True)
    rsync_env = {**os.environ, "SSHPASS": prod_senha}
    cod, saida = _run([
        "sshpass", "-e", "rsync", "-az", "--delete",
        "--exclude=.venv", "--exclude=node_modules", "--exclude=dist",
        "--exclude=__pycache__", "--exclude=*.pyc",
        "--exclude=setup_agent/data/",  # banco do wizard — não copiar de produção
        "-e", "ssh -o StrictHostKeyChecking=no",
        f"{prod_usuario}@{prod_ip}:{prod_projeto}/",
        str(projeto) + "/",
    ], env=rsync_env)
    if cod != 0:
        _marcar_erro(db, numero, f"Falha no rsync do código: {saida[-300:]}")
        return False
    log("Código copiado ✓")

    # Dump do banco de dados em produção e restauração local
    log("Copiando banco de dados de produção...")
    dump_remoto = f"/tmp/sgi_dump_{prod_db_nome}.dump"
    ssh2 = paramiko.SSHClient()
    ssh2.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh2.connect(prod_ip, username=prod_usuario, password=prod_senha, timeout=30)
    cmd_dump = f"PGPASSWORD={prod_db_senha} pg_dump -U {prod_db_usuario} -h localhost -Fc {prod_db_nome} -f {dump_remoto}"
    _, stdout, stderr = ssh2.exec_command(cmd_dump)
    exit_status = stdout.channel.recv_exit_status()
    if exit_status != 0:
        err = stderr.read().decode()
        ssh2.close()
        _marcar_erro(db, numero, f"Falha no pg_dump de produção: {err[:300]}")
        return False
    log("pg_dump de produção concluído ✓")

    # Baixa o dump para o servidor local
    dump_local = Path("/tmp") / f"sgi_dump_{prod_db_nome}.dump"
    sftp = ssh2.open_sftp()
    sftp.get(dump_remoto, str(dump_local))
    sftp.close()
    # Remove o dump do servidor de produção
    ssh2.exec_command(f"rm -f {dump_remoto}")
    ssh2.close()
    log(f"Dump baixado para {dump_local} ({dump_local.stat().st_size // 1024} KB) ✓")

    # Cria banco local e restaura
    # Usuário e banco locais: herdados do .env gerado no passo 4 (ou usa o mesmo nome)
    db_local_usuario = "sgi_spi"
    db_local_nome = "sgi_spi"
    # pg_restore: cria papel e banco se não existirem (passo 5 vai recriar com alembic)
    # Aqui só restauramos a cópia — passo 5 rodará alembic upgrade head por cima
    log("Restaurando banco local (pode demorar)...")
    # Cria role se não existe
    _run(["sudo", "-n", "-u", "postgres", "psql", "-tc",
          f"SELECT 1 FROM pg_roles WHERE rolname='{db_local_usuario}'",
          ], env={**os.environ})
    _run(["sudo", "-n", "-u", "postgres", "psql", "-c",
          f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='{db_local_usuario}') THEN CREATE ROLE {db_local_usuario} LOGIN PASSWORD 'temporaria'; END IF; END $$;"])
    _run(["sudo", "-n", "-u", "postgres", "psql", "-c",
          f"DROP DATABASE IF EXISTS {db_local_nome}"])
    cod, saida = _run(["sudo", "-n", "-u", "postgres", "psql", "-c",
          f"CREATE DATABASE {db_local_nome} OWNER {db_local_usuario}"])
    if cod != 0:
        _marcar_erro(db, numero, f"Falha ao criar banco local: {saida}")
        return False
    cod, saida = _run(["sudo", "-n", "-u", "postgres", "pg_restore", "-d", db_local_nome, "-U", "postgres",
                       "--no-owner", str(dump_local)], timeout=3600)
    if cod not in (0, 1):  # código 1 = avisos não-fatais do pg_restore
        _marcar_erro(db, numero, f"Falha no pg_restore: {saida[-300:]}")
        return False
    dump_local.unlink(missing_ok=True)
    log("Banco de dados restaurado ✓")

    # Rsync do vault
    log("Copiando Vault de produção...")
    vault_local = Path(config.projeto_path).parent / "vault"
    vault_local.mkdir(parents=True, exist_ok=True)
    cod, saida = _run([
        "sshpass", "-e", "rsync", "-az", "--delete",
        "-e", "ssh -o StrictHostKeyChecking=no",
        f"{prod_usuario}@{prod_ip}:{prod_vault}/",
        str(vault_local) + "/",
    ], env=rsync_env)
    if cod != 0:
        log(f"Aviso: rsync do vault falhou ({saida[-200:]}); continuando sem vault.")
    else:
        log("Vault copiado ✓")

    # Guarda credenciais do banco local no cfg para o passo 5
    # Remove o .env copiado da produção — o passo 4 vai gerar um novo .env local
    env_path_copiado = projeto / "backend" / ".env"
    if env_path_copiado.exists():
        env_path_copiado.unlink()
        log(".env de produção removido — passo 4 irá gerar um .env local ✓")

    # (não grava a senha de produção — apenas indica que veio de homologacao)
    passo_obj = db.get(PassoWizard, numero)
    cfg_salvo = json.loads(passo_obj.configuracao or "{}") if passo_obj else {}
    cfg_salvo["_banco_restaurado"] = True
    cfg_salvo["_db_local_usuario"] = db_local_usuario
    cfg_salvo["_db_local_nome"] = db_local_nome
    # Remove credenciais SSH do registro permanente
    for k in ["prod_senha", "prod_db_senha"]:
        cfg_salvo.pop(k, None)
    passo_obj.configuracao = json.dumps(cfg_salvo, ensure_ascii=False)
    db.commit()

    return True


# ---------------------------------------------------------------------------
# Passo 4 — Ambiente
# ---------------------------------------------------------------------------

def _passo_4_ambiente(numero: int):
    config = obter_configuracao()
    with obter_sessao_sincrona() as db:
        passo = db.get(PassoWizard, numero)
        cfg = json.loads(passo.configuracao or "{}") if passo else {}
        log = lambda msg: _atualizar_log(db, numero, msg)

        # modo vem do passo 3 (onde o usuário escolheu prod/homolog)
        passo3 = db.get(PassoWizard, 3)
        cfg3 = json.loads(passo3.configuracao or "{}") if passo3 else {}
        modo = cfg3.get("modo", cfg.get("modo", "producao"))

        env_path = Path(config.projeto_path) / "backend" / ".env"
        if env_path.exists() and modo != "homologacao":
            # Produção: preserva .env existente (pode ser uma reinstalação)
            log(f".env já existe em {env_path} — mantendo (não será sobrescrito).")
            _marcar_concluido(db, numero)
            return
        # Homologação: sempre regenera o .env — o rsync copiou o .env de produção
        # que aponta para appuser/appdb; aqui precisamos de sgi_spi/sgi_spi local

        dominio = cfg.get("dominio", "")
        senha_admin = cfg.get("senha_admin", "")
        if not dominio or not senha_admin:
            _marcar_erro(db, numero, "Configure domínio e senha do admin antes de executar.")
            return

        log("Gerando chaves e criando .env...")
        venv = Path(config.projeto_path) / "backend" / ".venv"
        import os, bcrypt
        hash_admin = bcrypt.hashpw(senha_admin.encode(), bcrypt.gensalt()).decode()

        cod, chave_jwt = _run([
            str(venv / "bin" / "python"), "-c",
            "import secrets; print(secrets.token_urlsafe(48))"
        ])
        chave_jwt = chave_jwt.strip()

        cod, chave_ldap = _run([
            str(venv / "bin" / "python"), "-c",
            "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
        ])
        chave_ldap = chave_ldap.strip()

        cod, senha_banco = _run([
            str(venv / "bin" / "python"), "-c",
            "import secrets; print(secrets.token_hex(24))"
        ])
        senha_banco = senha_banco.strip()

        db_url = f"postgresql+psycopg://sgi_spi:{senha_banco}@localhost:5432/sgi_spi"
        conteudo = (
            f"# Gerado pelo Setup Wizard. Não versionar.\n"
            f"AMBIENTE={modo}\n"
            f"CHAVE_SECRETA_JWT={chave_jwt}\n"
            f"URL_BANCO_DADOS={db_url}\n"
            f"CHAVE_CIFRA_LDAP={chave_ldap}\n"
            f"LOGIN_ADMIN=root\n"
            f"HASH_SENHA_ADMIN={hash_admin}\n"
            f"NOME_ADMIN=Administrador\n"
            f"URL_PUBLICA=https://{dominio}\n"
        )
        if modo == "homologacao":
            conteudo += "MODO_HOMOLOGACAO=true\n"

        env_path.write_text(conteudo)
        env_path.chmod(0o600)
        log(f".env criado em {env_path} ✓")

        # Salva a senha do banco para o passo 5
        passo = db.get(PassoWizard, numero)
        cfg["_senha_banco_gerada"] = senha_banco
        passo.configuracao = json.dumps(cfg, ensure_ascii=False)
        db.commit()

        _marcar_concluido(db, numero)
        log("Ambiente configurado.")


# ---------------------------------------------------------------------------
# Passo 5 — Banco de dados
# ---------------------------------------------------------------------------

def _passo_5_banco(numero: int):
    config = obter_configuracao()
    with obter_sessao_sincrona() as db:
        passo_env = db.get(PassoWizard, 4)
        cfg_env = json.loads(passo_env.configuracao or "{}") if passo_env else {}
        log = lambda msg: _atualizar_log(db, numero, msg)

        log("Iniciando PostgreSQL...")
        cod, saida = _run(["sudo", "systemctl", "enable", "--now", "postgresql"])
        log(saida or "PostgreSQL iniciado ✓")

        senha_banco = cfg_env.get("_senha_banco_gerada", "")
        if not senha_banco:
            # Lê do .env existente
            env_path = Path(config.projeto_path) / "backend" / ".env"
            if env_path.exists():
                for linha in env_path.read_text().splitlines():
                    if linha.startswith("URL_BANCO_DADOS="):
                        # postgresql+psycopg://user:senha@host:port/db
                        import urllib.parse
                        url = linha.split("=", 1)[1]
                        parsed = urllib.parse.urlparse(url)
                        senha_banco = parsed.password or ""

        # Em homologação, o banco já foi restaurado pelo passo 3 (pg_restore)
        # Só precisamos garantir que o usuário sgi_spi tem a senha correta do .env local
        passo3 = db.get(PassoWizard, 3)
        cfg3 = json.loads(passo3.configuracao or "{}") if passo3 else {}
        banco_ja_restaurado = cfg3.get("_banco_restaurado", False)

        log("Criando usuário e banco do SGI...")
        cod1, resultado_role = _run([
            "sudo", "-n", "-u", "postgres", "psql", "-tAc",
            f"SELECT 1 FROM pg_roles WHERE rolname='sgi_spi'"
        ])
        if "1" not in resultado_role:
            cod, saida = _run([
                "sudo", "-n", "-u", "postgres", "psql", "-c",
                f"CREATE ROLE sgi_spi WITH LOGIN PASSWORD '{senha_banco}'"
            ])
            log(saida or "Usuário sgi_spi criado ✓")
        else:
            cod, saida = _run([
                "sudo", "-n", "-u", "postgres", "psql", "-c",
                f"ALTER ROLE sgi_spi WITH LOGIN PASSWORD '{senha_banco}'"
            ])
            log("Usuário sgi_spi já existe — senha atualizada ✓")

        if banco_ja_restaurado:
            log("Banco de dados já restaurado no passo 3 — pulando criação ✓")
        else:
            cod, saida = _run([
                "sudo", "-n", "-u", "postgres", "psql", "-tAc",
                "SELECT 1 FROM pg_database WHERE datname='sgi_spi'"
            ])
            if "1" not in saida:
                cod, saida = _run([
                    "sudo", "-n", "-u", "postgres", "psql", "-c",
                    "CREATE DATABASE sgi_spi OWNER sgi_spi;"
                ])
                if cod != 0:
                    _marcar_erro(db, numero, f"Falha ao criar banco sgi_spi: {saida.strip()[:300]}")
                    return
                log(saida.strip() or "Banco sgi_spi criado ✓")
            else:
                log("Banco sgi_spi já existe ✓")

        log("Executando migrações (alembic upgrade head)...")
        venv = Path(config.projeto_path) / "backend" / ".venv"
        backend_path = str(Path(config.projeto_path) / "backend")
        # Valida a cadeia antes de migrar: detecta arquivos ausentes ou múltiplos heads
        cod_check, saida_check = _run(
            [str(venv / "bin" / "alembic"), "check"],
            cwd=backend_path,
        )
        if cod_check != 0 and "Target database is not up to date" not in saida_check:
            _marcar_erro(db, numero, f"Cadeia de migrations inconsistente — verifique se o repositório está atualizado (git pull). Detalhe: {saida_check[-300:]}")
            return
        cod, saida = _run(
            [str(venv / "bin" / "alembic"), "upgrade", "head"],
            cwd=backend_path,
        )
        for linha in saida.split("\n"):
            if linha.strip():
                log(linha)
        if cod != 0:
            _marcar_erro(db, numero, f"Falha nas migrações: {saida[-200:]}")
            return

        _marcar_concluido(db, numero)
        log("Banco de dados pronto.")


# ---------------------------------------------------------------------------
# Passo 6 — Nginx
# ---------------------------------------------------------------------------

def _passo_6_nginx(numero: int):
    config = obter_configuracao()
    with obter_sessao_sincrona() as db:
        passo_env = db.get(PassoWizard, 4)
        cfg_env = json.loads(passo_env.configuracao or "{}") if passo_env else {}
        log = lambda msg: _atualizar_log(db, numero, msg)

        dominio = cfg_env.get("dominio", "localhost")
        projeto = Path(config.projeto_path)
        cert = f"/etc/ssl/certs/{dominio}.fullchain.crt"
        chave = f"/etc/ssl/private/{dominio}.key"

        if not Path(cert).exists() or not Path(chave).exists():
            log(f"Gerando certificado autoassinado para {dominio}...")
            if dominio.replace(".", "").isdigit():
                nome_cert = f"IP:{dominio}"
            else:
                nome_cert = f"DNS:{dominio}"
            cod, saida = _run([
                "sudo", "openssl", "req", "-x509", "-nodes",
                "-newkey", "rsa:2048", "-days", "825",
                "-subj", f"/CN={dominio}",
                "-addext", f"subjectAltName={nome_cert}",
                "-keyout", chave, "-out", cert,
            ])
            if cod == 0:
                _run(["sudo", "bash", "-c", f"chmod 600 {chave}"])
                log(f"Certificado criado em {cert} ✓")
            else:
                log(f"AVISO: falha ao gerar certificado: {saida}")
        else:
            log(f"Certificado já existe: {cert} ✓")

        log("Configurando Nginx...")
        nginx_conf_src = projeto / "nginx" / "sgi-spi.conf"
        nginx_conf_dest = "/etc/nginx/sites-available/sgi-spi"
        if nginx_conf_src.exists():
            conf = nginx_conf_src.read_text()
            conf = conf.replace("__PORTA__", "80").replace(" __DEFAULT__", " default_server")
            conf = conf.replace(f"|__PROJETO__|", str(projeto)).replace("__PROJETO__", str(projeto))
            conf = conf.replace("__DOMINIO__", dominio)
            Path("/tmp/sgi-spi-nginx.conf").write_text(conf)
            _run(["sudo", "bash", "-c",
                  f"cp /tmp/sgi-spi-nginx.conf {nginx_conf_dest} && "
                  f"ln -sfn {nginx_conf_dest} /etc/nginx/sites-enabled/sgi-spi && "
                  "rm -f /etc/nginx/sites-enabled/default"])
        else:
            log("AVISO: nginx/sgi-spi.conf não encontrado. Configure o Nginx manualmente.")

        cod, saida = _run(["sudo", "nginx", "-t"])
        log(saida or "nginx -t OK ✓")
        if cod != 0:
            _marcar_erro(db, numero, f"Configuração do Nginx inválida: {saida}")
            return

        _run(["sudo", "systemctl", "enable", "--now", "nginx"])
        _run(["sudo", "systemctl", "reload", "nginx"])
        log("Nginx configurado e recarregado ✓")

        _marcar_concluido(db, numero)
        log("Nginx pronto.")


# ---------------------------------------------------------------------------
# Passo 7 — Systemd
# ---------------------------------------------------------------------------

def _passo_7_systemd(numero: int):
    config = obter_configuracao()
    usuario = config.projeto_path.parent.name  # /home/<usuario>/projeto → <usuario>
    # Tenta obter o usuário real do projeto
    import pwd
    try:
        # O projeto pertence ao usuário dono do diretório
        stat = Path(config.projeto_path).stat()
        usuario = pwd.getpwuid(stat.st_uid).pw_name
    except Exception:
        pass

    projeto = Path(config.projeto_path)
    home = Path(f"/home/{usuario}")

    with obter_sessao_sincrona() as db:
        log = lambda msg: _atualizar_log(db, numero, msg)

        log(f"Instalando serviços systemd (usuário: {usuario})...")

        # Diretório permanente para os arquivos gerados (sem sudo, dentro do projeto)
        # sudo systemctl link <caminho-absoluto> cria o symlink em /etc/systemd/system/
        # e está coberto por NOPASSWD: /usr/bin/systemctl *
        gerados = projeto / "systemd" / "gerados"
        gerados.mkdir(exist_ok=True)

        def _instalar_unidade(nome: str, conteudo: str) -> None:
            dest = gerados / nome
            dest.write_text(conteudo)
            # Limpa link antigo para evitar conflito (ignora erro se não existia)
            _run(["sudo", "systemctl", "disable", nome.replace(".service", "").replace(".timer", "")])
            cod, saida = _run(["sudo", "systemctl", "link", str(dest.resolve())])
            if cod != 0:
                log(f"  AVISO ao linkar {nome}: {saida.strip()[:200]}")

        servicos = ["sgi-spi-api"]
        for unidade in servicos:
            src = projeto / "systemd" / f"{unidade}.service"
            if src.exists():
                conteudo = src.read_text()
                conteudo = conteudo.replace("__USUARIO__", usuario)
                conteudo = conteudo.replace("__PROJETO__", str(projeto))
                conteudo = conteudo.replace("__HOME__", str(home))
                _instalar_unidade(f"{unidade}.service", conteudo)
                log(f"  {unidade}.service instalado ✓")
            else:
                log(f"  AVISO: {src} não encontrado")

        # Instala o Setup Agent como serviço permanente
        setup_src = projeto / "setup_agent" / "systemd" / "sgi-setup-agent.service"
        if setup_src.exists():
            conteudo = setup_src.read_text()
            conteudo = conteudo.replace("__USUARIO__", usuario).replace("__PROJETO__", str(projeto)).replace("__HOME__", str(home))
            _instalar_unidade("sgi-setup-agent.service", conteudo)
            log("  sgi-setup-agent.service instalado ✓")

        # Instala serviços de atualização e timers
        for unidade in ["sgi-spi-atualizar"]:
            src = projeto / "systemd" / f"{unidade}.service"
            if src.exists():
                conteudo = src.read_text()
                conteudo = conteudo.replace("__USUARIO__", usuario)
                conteudo = conteudo.replace("__PROJETO__", str(projeto))
                conteudo = conteudo.replace("__HOME__", str(home))
                _instalar_unidade(f"{unidade}.service", conteudo)
                log(f"  {unidade}.service instalado ✓")

        timers = [
            "sgi-spi-notificacoes-despachar",
            "sgi-spi-notificacoes-lembretes",
            "sgi-spi-sigeo-ob",
            "sgi-spi-chamados-minuto",
            "sgi-spi-chamados-vigia",
            "sgi-spi-rede-ping",
        ]
        for unidade in timers:
            for tipo in ["service", "timer"]:
                src = projeto / "systemd" / f"{unidade}.{tipo}"
                if src.exists():
                    conteudo = src.read_text()
                    conteudo = conteudo.replace("__USUARIO__", usuario).replace("__PROJETO__", str(projeto)).replace("__HOME__", str(home))
                    _instalar_unidade(f"{unidade}.{tipo}", conteudo)

        _run(["sudo", "systemctl", "daemon-reload"])
        log("daemon-reload ✓")

        _run(["sudo", "systemctl", "enable", "--now", "sgi-spi-api"])
        log("sgi-spi-api habilitado e iniciado ✓")
        _run(["sudo", "systemctl", "enable", "sgi-setup-agent"])
        log("sgi-setup-agent habilitado ✓")

        for timer in timers:
            _run(["sudo", "systemctl", "enable", "--now", f"{timer}.timer"])
        log("Timers habilitados ✓")

        _marcar_concluido(db, numero)
        log("Serviços systemd configurados.")


# ---------------------------------------------------------------------------
# Passo 8 — Integrações
# ---------------------------------------------------------------------------

def _passo_8_integracoes(numero: int):
    """Passo facultativo: testa conectividade das integrações configuradas."""
    with obter_sessao_sincrona() as db:
        passo = db.get(PassoWizard, numero)
        cfg = json.loads(passo.configuracao or "{}") if passo else {}
        log = lambda msg: _atualizar_log(db, numero, msg)

        log("Verificando integrações (passo facultativo — pode pular)...")
        integracoes_ok = True

        smtp_host = cfg.get("smtp_host", "")
        smtp_porta = int(cfg.get("smtp_porta", 587))
        if smtp_host:
            log(f"Testando SMTP {smtp_host}:{smtp_porta}...")
            import socket
            try:
                with socket.create_connection((smtp_host, smtp_porta), timeout=5):
                    log(f"SMTP {smtp_host}:{smtp_porta} acessível ✓")
            except OSError as e:
                log(f"SMTP {smtp_host}:{smtp_porta} inacessível: {e}")
                integracoes_ok = False

        glpi_url = cfg.get("glpi_url", "")
        if glpi_url:
            log(f"Testando GLPI {glpi_url}...")
            cod, saida = _run(["curl", "-fsS", "-o", "/dev/null", "-w", "%{http_code}", "--max-time", "5", glpi_url])
            if cod == 0 and saida.strip() in ("200", "301", "302"):
                log(f"GLPI {glpi_url} acessível ✓")
            else:
                log(f"GLPI {glpi_url} inacessível (código {saida}) — configure depois")

        # Avança mesmo com falhas (integrações são opcionais)
        _marcar_concluido(db, numero)
        log("Integrações verificadas (configure os detalhes em Administração › Setup Agent).")


# ---------------------------------------------------------------------------
# Passo 9 — Finalizar
# ---------------------------------------------------------------------------

def _passo_9_finalizar(numero: int):
    config = obter_configuracao()
    projeto = Path(config.projeto_path)

    with obter_sessao_sincrona() as db:
        passo_env = db.get(PassoWizard, 4)
        cfg_env = json.loads(passo_env.configuracao or "{}") if passo_env else {}
        log = lambda msg: _atualizar_log(db, numero, msg)

        log("Compilando o frontend Angular (pode demorar alguns minutos)...")
        import shutil
        npm = shutil.which("npm") or "/usr/bin/npm"
        ng = str(projeto / "frontend" / "node_modules" / ".bin" / "ng")

        # Instala dependências — usa o PATH completo para evitar problema de ambiente
        cod, saida = _run(
            [npm, "install", "--legacy-peer-deps"],
            cwd=str(projeto / "frontend"),
        )
        log(saida[-500:] if len(saida) > 500 else saida or "npm install OK")
        if cod != 0:
            _marcar_erro(db, numero, "Falha no npm install. Verifique o log.")
            return
        log("npm install OK ✓")

        # Build Angular — usa o binário local do ng para evitar dependência de PATH global
        # NODE_OPTIONS aumenta o heap para evitar OOM em servidores com pouca RAM
        import os
        env_build = {**os.environ, "NODE_OPTIONS": "--max-old-space-size=4096"}
        cod, saida = _run(
            [ng, "build", "--configuration", "production"],
            cwd=str(projeto / "frontend"),
            env=env_build,
        )
        for linha in saida.split("\n")[-30:]:
            if linha.strip():
                log(linha)
        if cod != 0:
            _marcar_erro(db, numero, "Falha no build Angular. Verifique o log.")
            return
        log("Build Angular concluído ✓")

        # Nginx (www-data) precisa traversar o home para servir o frontend
        import os, stat
        home = Path(config.projeto_path).parent
        current = home.stat().st_mode
        if not (current & stat.S_IXOTH):
            os.chmod(home, current | stat.S_IXOTH)
            log(f"Permissão o+x aplicada em {home} ✓")

        # Reseta o estado do serviço de atualização para evitar falso "failed"
        # (o serviço só é acionado manualmente pela tela Administração › Versões)
        _run(["sudo", "systemctl", "reset-failed", "sgi-spi-atualizar.service"])

        log("Reiniciando SGI SPI...")
        _run(["sudo", "systemctl", "restart", "sgi-spi-api"])

        log("Aguardando SGI responder...")
        import time
        ok = False
        for _ in range(30):
            cod, saida = _run(["curl", "-fsS", "-o", "/dev/null", "http://127.0.0.1:8000/api/saude"])
            if cod == 0:
                ok = True
                break
            time.sleep(2)

        if ok:
            log("SGI SPI respondendo ✓")
        else:
            log("AVISO: SGI SPI não respondeu em 60s. Verifique: systemctl status sgi-spi-api")

        dominio = cfg_env.get("dominio", "")
        log(f"\n{'='*50}")
        log("Instalação concluída!")
        if dominio:
            log(f"Acesse: https://{dominio}/")
        log("Login: root com a senha configurada no passo Ambiente.")
        log(f"{'='*50}")

        _marcar_concluido(db, numero)
