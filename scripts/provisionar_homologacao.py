"""
===============================================================================
ARQUIVO: provisionar_homologacao.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Provisiona o servidor de homologação com código e banco de dados copiados
diretamente do servidor de produção. Totalmente automático — sem interação
com o usuário.

RESUMO TÉCNICO:
1.  Lê credenciais de /etc/sgi-holog/config (não versionado no git).
2.  Instala dependências de sistema (apt, Node.js 22).
3.  Lê .env de produção via SSH para descobrir credenciais do banco.
4.  Copia código via rsync (exclui .venv, node_modules, dist, .env, uploads).
5.  Faz pg_dump no servidor remoto e pg_restore localmente.
6.  Gera .env de homologação (secrets novos, admin hash copiado de produção).
7.  Cria venv do backend + pip install + alembic upgrade head.
8.  Configura nginx com certificado autoassinado.
9.  Instala units do systemd.
10. npm install + ng build.
11. Ajusta permissões e ownership.
12. Reinicia sgi-spi-api + verifica saúde da API.

NEGÓCIO:
O ambiente de homologação deve ter exatamente o mesmo código e dados de
produção no momento da sincronização. Permite testar mudanças em condições
realistas antes de um deploy em produção.

CONTEXTO NO SISTEMA:
Executado pelo provisionar-homologacao.sh. Requer root no servidor destino.
Não altera NADA no servidor de produção.
Credenciais ficam em /etc/sgi-holog/config (chmod 600, não versionado).
===============================================================================
"""

import os
import re
import sys
import base64
import secrets
import subprocess
import time
import urllib.request
from pathlib import Path

# ===========================================================================
# Configurações fixas (não-sensíveis)
# ===========================================================================
CONFIG_FILE    = "/etc/sgi-holog/config"
HOLOG_DOMAIN   = "10.23.0.253"
HOLOG_PROJ     = "/home/administrador/projeto"
HOLOG_PG_BANCO = "sgi_spi"
HOLOG_PG_ROLE  = "sgi_spi"
DIR_ESTADO     = "/var/lib/sgi-holog"
DUMP_PATH      = f"{DIR_ESTADO}/dump_producao.dump"
API_SAUDE_URL  = "http://127.0.0.1:8000/api/saude"


# ===========================================================================
# Leitura do arquivo de configuração (credenciais fora do git)
# ===========================================================================
def _carregar_config() -> tuple[str, str, str, str]:
    """
    Lê /etc/sgi-holog/config e retorna (prod_host, prod_user, prod_pass, prod_proj).
    Formato: KEY=valor, uma variável por linha.
    """
    if not os.path.exists(CONFIG_FILE):
        print(f"""
  ✗ Arquivo de configuração não encontrado: {CONFIG_FILE}

  Crie-o com:
    sudo mkdir -p /etc/sgi-holog
    sudo tee {CONFIG_FILE} <<'EOF'
PROD_HOST=10.23.0.254
PROD_USER=administrador
PROD_PASS=SUA_SENHA_AQUI
PROD_PROJ=/home/administrador/projeto
EOF
    sudo chmod 600 {CONFIG_FILE}
""", file=sys.stderr)
        sys.exit(1)

    cfg: dict[str, str] = {}
    for linha in Path(CONFIG_FILE).read_text().splitlines():
        linha = linha.strip()
        if "=" in linha and not linha.startswith("#"):
            k, _, v = linha.partition("=")
            cfg[k.strip()] = v.strip()

    prod_host = cfg.get("PROD_HOST", "")
    prod_user = cfg.get("PROD_USER", "")
    prod_pass = cfg.get("PROD_PASS", "")
    prod_proj = cfg.get("PROD_PROJ", "/home/administrador/projeto")

    if not all([prod_host, prod_user, prod_pass]):
        print(f"  ✗ {CONFIG_FILE} incompleto: PROD_HOST, PROD_USER e PROD_PASS obrigatórios",
              file=sys.stderr)
        sys.exit(1)

    return prod_host, prod_user, prod_pass, prod_proj


# ===========================================================================
# Helpers
# ===========================================================================
def _run(cmd, *, timeout=120, env=None, cwd=None):
    """Executa um comando, retorna (código, output combinado). Nunca lança exceção."""
    try:
        result = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            env=env,
            cwd=str(cwd) if cwd else None,
        )
        return result.returncode, result.stdout.decode(errors="replace")
    except subprocess.TimeoutExpired:
        return 124, f"Timeout após {timeout}s: {' '.join(str(x) for x in cmd)}"
    except Exception as e:
        return 1, str(e)


def _chk(cod, out, ctx):
    """Lança RuntimeError se cod != 0."""
    if cod != 0:
        raise RuntimeError(f"{ctx}:\n{out[-1000:]}")


def _psql(sql, *, timeout=30):
    return _run(["sudo", "-n", "-u", "postgres", "psql", "-c", sql], timeout=timeout)


def _psql_q(sql, *, timeout=30):
    return _run([
        "sudo", "-n", "-u", "postgres", "psql",
        "--tuples-only", "--no-align", "-c", sql,
    ], timeout=timeout)


def _ok(msg):   print(f"  \033[32m✓\033[0m {msg}")
def _log(msg):  print(f"  → {msg}")
def _warn(msg): print(f"  \033[33m⚠\033[0m  {msg}")


def _mascarar(texto):
    """Remove senhas e tokens de logs."""
    return re.sub(r"(password|pass|senha|secret|key|token)(\s*[:=]\s*)\S+",
                  r"\1\2***", texto, flags=re.IGNORECASE)


# ===========================================================================
# Passos
# ===========================================================================

def passo01_prereqs():
    """Instala pacotes de sistema necessários."""
    _log("Instalando pré-requisitos de sistema...")

    _chk(*_run([
        "apt-get", "install", "-y", "-q",
        "sshpass", "rsync", "git",
        "python3-venv", "python3-pip",
        "nginx",
        "postgresql", "postgresql-contrib",
        "curl", "ca-certificates", "openssl",
    ], timeout=180), "apt-get install base")

    # Node.js 22 via NodeSource (ng build requer >= 18)
    try:
        cod, out = _run(["node", "--version"], timeout=10)
        node_ok = cod == 0 and bool(re.search(r"v(2[2-9]|[3-9]\d)\.", out))
    except (FileNotFoundError, OSError):
        node_ok = False
    if not node_ok:
        _log("Instalando Node.js 22 via NodeSource...")
        _chk(*_run([
            "bash", "-c",
            "curl -fsSL https://deb.nodesource.com/setup_22.x | bash -",
        ], timeout=120), "NodeSource setup")
        _chk(*_run(["apt-get", "install", "-y", "-q", "nodejs"], timeout=120),
             "apt-get install nodejs")

    _ok("Pré-requisitos instalados")


def passo02_credenciais_banco(prod_host, prod_user, prod_pass, prod_proj):
    """
    Lê o .env de produção via SSH para descobrir credenciais do banco.
    Retorna (creds_dict, db_user, db_pass, db_nome).
    """
    _log(f"Lendo credenciais do servidor de produção ({prod_host})...")

    env = {**os.environ, "SSHPASS": prod_pass}
    cod, env_txt = _run([
        "sshpass", "-e",
        "ssh", "-o", "StrictHostKeyChecking=no", "-o", "BatchMode=no",
        f"{prod_user}@{prod_host}",
        f"cat {prod_proj}/backend/.env",
    ], timeout=15, env=env)
    _chk(cod, env_txt, "Leitura do .env de produção")

    creds: dict[str, str] = {}
    for linha in env_txt.splitlines():
        linha = linha.strip()
        if "=" in linha and not linha.startswith("#"):
            k, _, v = linha.partition("=")
            creds[k.strip()] = v.strip()

    # Extrai user:password@host:port/dbname da URL_BANCO_DADOS
    url = creds.get("URL_BANCO_DADOS", "")
    m = re.search(r"://([^:]+):([^@]+)@[^/]+/(.+)", url)
    if not m:
        raise RuntimeError("Não consegui parsear URL_BANCO_DADOS de produção")

    db_user, db_pass, db_nome = m.group(1), m.group(2), m.group(3)
    _ok(f"Credenciais obtidas: DB={db_nome}, user={db_user}")
    return creds, db_user, db_pass, db_nome


def passo03_rsync(prod_host, prod_user, prod_pass, prod_proj):
    """Copia o código de produção via rsync, sem .env, .venv, node_modules."""
    _log("Copiando código de produção via rsync...")
    Path(HOLOG_PROJ).mkdir(parents=True, exist_ok=True)

    env = {**os.environ, "SSHPASS": prod_pass}
    _chk(*_run([
        "sshpass", "-e", "rsync", "-az", "--delete",
        "--exclude=.venv/",
        "--exclude=node_modules/",
        "--exclude=dist/",
        "--exclude=__pycache__/",
        "--exclude=*.pyc",
        "--exclude=backend/.env",
        "--exclude=setup_agent/data/",
        "--exclude=uploads/",
        "-e", "ssh -o StrictHostKeyChecking=no",
        f"{prod_user}@{prod_host}:{prod_proj}/",
        f"{HOLOG_PROJ}/",
    ], timeout=600, env=env), "rsync código de produção")
    _ok("Código copiado de produção")


def passo04_banco(prod_host, prod_user, prod_pass, db_user, db_pass, db_nome):
    """
    pg_dump do banco de produção via SSH pipe → pg_restore local.
    Retorna a senha gerada para o role local (isolada de produção).
    """
    Path(DIR_ESTADO).mkdir(parents=True, exist_ok=True)
    # 750 = root rwx, postgres r-x — postgres precisa entrar para ler o dump
    import grp as _grp
    try:
        os.chown(DIR_ESTADO, 0, _grp.getgrnam("postgres").gr_gid)
        os.chmod(DIR_ESTADO, 0o750)
    except KeyError:
        os.chmod(DIR_ESTADO, 0o700)

    # pg_dump via SSH pipe (nenhum arquivo temporário fica em produção)
    _log(f"pg_dump de produção ({db_nome}) via SSH...")
    env = {**os.environ, "SSHPASS": prod_pass}
    with open(DUMP_PATH, "wb") as f:
        proc = subprocess.run(
            [
                "sshpass", "-p", prod_pass,
                "ssh", "-o", "StrictHostKeyChecking=no",
                f"{prod_user}@{prod_host}",
                f"PGPASSWORD='{db_pass}' pg_dump -U {db_user} -h localhost -Fc {db_nome}",
            ],
            stdin=subprocess.DEVNULL,
            stdout=f,
            stderr=subprocess.PIPE,
            timeout=600,
            env=env,
        )
    if proc.returncode != 0:
        raise RuntimeError(f"pg_dump falhou: {proc.stderr.decode()[:500]}")

    # 640 = root lê/escreve, postgres (grupo) só lê — necessário para pg_restore via sudo -u postgres
    os.chmod(DUMP_PATH, 0o640)
    import grp
    try:
        pg_gid = grp.getgrnam("postgres").gr_gid
        os.chown(DUMP_PATH, 0, pg_gid)
    except KeyError:
        pass
    dump_mb = os.path.getsize(DUMP_PATH) / (1024 * 1024)
    _ok(f"Dump salvo: {DUMP_PATH} ({dump_mb:.1f} MB)")

    # Garante PostgreSQL local rodando
    _run(["systemctl", "enable", "--now", "postgresql"], timeout=30)

    # Senha nova e isolada para o role local
    db_local_pass = secrets.token_hex(24)

    cod, out = _psql_q(f"SELECT 1 FROM pg_roles WHERE rolname='{HOLOG_PG_ROLE}';")
    if "1" in out:
        _psql(f"ALTER ROLE {HOLOG_PG_ROLE} WITH PASSWORD '{db_local_pass}';")
        _ok(f"Role '{HOLOG_PG_ROLE}' atualizado")
    else:
        _chk(*_psql(
            f"CREATE ROLE {HOLOG_PG_ROLE} WITH LOGIN CREATEDB PASSWORD '{db_local_pass}';"
        ), f"CREATE ROLE {HOLOG_PG_ROLE}")
        _ok(f"Role '{HOLOG_PG_ROLE}' criado")

    # Para a API antes de dropar o banco (conexões ativas impedem DROP DATABASE)
    _run(["systemctl", "stop", "sgi-spi-api"], timeout=15)

    # Encerra conexões remanescentes ao banco (timers/workers podem ter ficado)
    _psql(
        f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
        f"WHERE datname = '{HOLOG_PG_BANCO}' AND pid <> pg_backend_pid();"
    )

    # Recria o banco do zero (garante estado limpo)
    _psql(f"DROP DATABASE IF EXISTS {HOLOG_PG_BANCO};")
    _psql(f"CREATE DATABASE {HOLOG_PG_BANCO} OWNER {HOLOG_PG_ROLE};")
    _ok(f"Banco '{HOLOG_PG_BANCO}' recriado")

    _log("Restaurando banco (pode levar alguns minutos)...")
    cod, out = _run([
        "sudo", "-n", "-u", "postgres",
        "pg_restore", "-d", HOLOG_PG_BANCO, "-U", "postgres",
        "--no-owner", DUMP_PATH,
    ], timeout=3600)
    # pg_restore retorna 1 com avisos não-críticos ("already exists")
    if cod != 0 and "ERROR:" in out and "already exists" not in out:
        raise RuntimeError(f"pg_restore: {out[-500:]}")

    _ok("Banco restaurado de produção")

    # pg_restore --no-owner cria os objetos como postgres. O role da aplicação precisa ser o DONO (como o
    # appuser na produção), não só ter GRANT: sem isso toda migração que altera uma tabela existente falha
    # com "must be owner". O SQL vai pelo stdin porque o postgres não lê a pasta do projeto.
    sql = (Path(__file__).resolve().parent / "sql" / "transferir_dono_do_banco.sql").read_text()
    try:
        r = subprocess.run(["sudo", "-n", "-u", "postgres", "psql", "-X", "-q", "-d", HOLOG_PG_BANCO,
                            "-v", f"papel={HOLOG_PG_ROLE}", "-f", "-"],
                           input=sql.encode(), capture_output=True, timeout=300)
        cod, out = r.returncode, (r.stdout + r.stderr).decode(errors="replace")
    except subprocess.TimeoutExpired:
        cod, out = 124, "Timeout ao transferir o dono dos objetos"
    _chk(cod, out, f"transferir o dono dos objetos para '{HOLOG_PG_ROLE}'")
    _ok(f"Objetos do banco agora pertencem ao role '{HOLOG_PG_ROLE}' (como na produção)")
    return db_local_pass


def passo05_env(creds_prod, db_local_pass, modo: str = "homologacao"):
    """
    Gera o .env de homologação ou desenvolvimento.
    Secrets novos (isolados de produção) + admin login/hash de produção.
    modo: 'homologacao' ou 'desenvolvimento'
    """
    _log(f"Gerando .env de {modo}...")

    # Fernet key válida sem dependência da lib cryptography
    jwt_secret = secrets.token_urlsafe(48)
    fernet_key = base64.urlsafe_b64encode(os.urandom(32)).decode()
    url_banco   = (
        f"postgresql+psycopg://{HOLOG_PG_ROLE}:{db_local_pass}"
        f"@localhost:5432/{HOLOG_PG_BANCO}"
    )

    # Reutiliza do .env de produção para manter o login do admin funcional
    login_admin = creds_prod.get("LOGIN_ADMIN", "root")
    hash_admin  = creds_prod.get("HASH_SENHA_ADMIN", "")
    nome_admin  = creds_prod.get("NOME_ADMIN", "Administrador do Sistema")

    # URL pública: detecta IP local do servidor destino
    import socket
    try:
        ip_local = socket.gethostbyname(socket.gethostname())
        if ip_local.startswith("127.") or not ip_local:
            ip_local = HOLOG_DOMAIN
    except Exception:
        ip_local = HOLOG_DOMAIN
    # Holog usa HTTPS (certificado autoassinado já configurado); dev usa HTTP simples
    url_publica = f"https://{ip_local}" if modo == "homologacao" else f"http://{ip_local}"

    conteudo = "\n".join([
        f"AMBIENTE={modo}",
        f"CHAVE_SECRETA_JWT={jwt_secret}",
        "ALGORITMO_JWT=HS256",
        "MINUTOS_EXPIRACAO_TOKEN=480",
        f"LOGIN_ADMIN={login_admin}",
        f"HASH_SENHA_ADMIN={hash_admin}",
        f"NOME_ADMIN={nome_admin}",
        "ORIGENS_CORS=[]",
        f"URL_BANCO_DADOS={url_banco}",
        f"CHAVE_CIFRA_LDAP={fernet_key}",
        "INTERVALO_SINCRONIZACAO_LDAP_MINUTOS=60",
        "TEMPO_LIMITE_LDAP_SEGUNDOS=10",
        "ANEXOS_TAMANHO_MAXIMO_MB=50",
        "MIGRACAO_LOCAL_HOST=1",
        f"URL_PUBLICA={url_publica}",
        "MODO_HOMOLOGACAO=true",
    ]) + "\n"

    env_path = Path(HOLOG_PROJ) / "backend" / ".env"
    env_path.write_text(conteudo, encoding="utf-8")

    # 640 root:administrador — o serviço sgi-spi-api (User=administrador) precisa ler
    import grp
    try:
        gid = grp.getgrnam("administrador").gr_gid
        os.chown(env_path, 0, gid)
        os.chmod(env_path, 0o640)
    except KeyError:
        os.chmod(env_path, 0o600)

    _ok(f".env gerado em {env_path} (640 root:administrador)")


def passo06_venv_e_alembic():
    """Cria venv do backend (se necessário) e roda alembic upgrade head."""
    dir_backend = Path(HOLOG_PROJ) / "backend"
    dir_venv    = dir_backend / ".venv"
    alembic     = dir_venv / "bin" / "alembic"

    if not alembic.exists():
        _log("Criando venv do backend...")
        _chk(*_run(["python3", "-m", "venv", str(dir_venv)], timeout=30),
             "python3 -m venv")
        _log("Instalando dependências do backend...")
        _chk(*_run(
            [str(dir_venv / "bin" / "pip"), "install", "-q", "-r",
             str(dir_backend / "requirements.txt")],
            cwd=dir_backend,
            timeout=300,
        ), "pip install -r requirements.txt")
        _ok("Venv do backend criado")
    else:
        _ok("Venv do backend já existe")

    _log("alembic upgrade head...")
    _chk(*_run([str(alembic), "upgrade", "head"], cwd=dir_backend, timeout=120),
         "alembic upgrade head")
    _ok("Migrations aplicadas")


def passo07_nginx():
    """Configura nginx: certificado autoassinado + template sgi-spi.conf."""
    _log("Configurando nginx...")

    SSL_CERTS = Path("/etc/ssl/certs")
    SSL_PRIV  = Path("/etc/ssl/private")
    cert = SSL_CERTS / f"{HOLOG_DOMAIN}.fullchain.crt"
    key  = SSL_PRIV  / f"{HOLOG_DOMAIN}.key"

    if not cert.exists():
        _log(f"Gerando certificado autoassinado para {HOLOG_DOMAIN}...")
        _chk(*_run([
            "openssl", "req", "-x509", "-newkey", "rsa:2048",
            "-keyout", str(key), "-out", str(cert),
            "-days", "3650", "-nodes",
            "-subj", f"/CN={HOLOG_DOMAIN}",
            "-addext", f"subjectAltName=IP:{HOLOG_DOMAIN}",
        ], timeout=30), "openssl req")
        os.chmod(key, 0o600)
        _ok("Certificado autoassinado gerado (10 anos)")

    # Renderiza o template nginx do projeto
    template_path = Path(HOLOG_PROJ) / "nginx" / "sgi-spi.conf"
    conf_txt = template_path.read_text(encoding="utf-8")
    conf_txt = (conf_txt
        .replace("__PORTA__",   "80")
        .replace("__PROJETO__", HOLOG_PROJ)
        .replace("__DOMINIO__", HOLOG_DOMAIN)
        .replace("__DEFAULT__", "default_server")
        .replace("__CERT__",    str(cert))
        .replace("__KEY__",     str(key)))

    # Atualiza os paths do certificado se o template usa paths fixos
    linhas = []
    for l in conf_txt.splitlines():
        if l.strip().startswith("ssl_certificate ") and "_key" not in l:
            l = f"    ssl_certificate {cert};"
        elif l.strip().startswith("ssl_certificate_key "):
            l = f"    ssl_certificate_key {key};"
        linhas.append(l)
    conf_txt = "\n".join(linhas)

    with open("/etc/nginx/sites-available/sgi-spi", "w") as f:
        f.write(conf_txt)

    sle = Path("/etc/nginx/sites-enabled/sgi-spi")
    if not sle.exists():
        sle.symlink_to("/etc/nginx/sites-available/sgi-spi")

    default = Path("/etc/nginx/sites-enabled/default")
    if default.exists():
        default.unlink()

    _chk(*_run(["nginx", "-t"], timeout=10), "nginx -t")
    _run(["systemctl", "enable", "nginx"], timeout=10)
    _run(["systemctl", "reload", "nginx"], timeout=15)
    _ok("Nginx configurado e recarregado")


def passo08_systemd():
    """Instala e habilita todas as units do systemd (exceto setup agent)."""
    _log("Instalando serviços systemd...")

    systemd_dir = Path(HOLOG_PROJ) / "systemd"
    if not systemd_dir.is_dir():
        _warn("Diretório systemd/ não encontrado — pulando")
        return

    EXCLUIR = {"sgi-setup-agent.service", "sgi-spi-wizard.service"}
    n = 0
    for src in sorted(systemd_dir.iterdir()):
        if src.name in EXCLUIR:
            continue
        conteudo = (src.read_text(encoding="utf-8")
            .replace("__USUARIO__", "administrador")
            .replace("__PROJETO__", HOLOG_PROJ)
            .replace("__HOME__", "/home/administrador"))
        (Path("/etc/systemd/system") / src.name).write_text(conteudo, encoding="utf-8")
        n += 1

    _chk(*_run(["systemctl", "daemon-reload"], timeout=15), "daemon-reload")

    for src in sorted(systemd_dir.iterdir()):
        if src.name in EXCLUIR:
            continue
        _run(["systemctl", "enable", src.name], timeout=10)
        _run(["systemctl", "start",  src.name], timeout=15)

    _ok(f"{n} units instaladas")


def passo09_frontend():
    """npm install --legacy-peer-deps + ng build --configuration production."""
    dir_frontend = Path(HOLOG_PROJ) / "frontend"

    _log("npm install --legacy-peer-deps...")
    _chk(*_run(
        ["npm", "install", "--legacy-peer-deps"],
        cwd=dir_frontend,
        timeout=600,
    ), "npm install")
    _ok("Dependências do frontend instaladas")

    _log("ng build (pode levar 20-30 min)...")
    env = {**os.environ, "NODE_OPTIONS": "--max-old-space-size=4096"}
    _chk(*_run(
        ["node_modules/.bin/ng", "build", "--configuration", "production"],
        cwd=dir_frontend,
        timeout=1800,
        env=env,
    ), "ng build")

    if not any((dir_frontend / "dist").rglob("index.html")):
        raise RuntimeError("ng build terminou mas não gerou index.html")

    _ok("Frontend compilado com sucesso")


def passo10_permissoes():
    """Ajusta permissions e ownership do projeto."""
    _log("Ajustando permissões...")

    home = Path("/home/administrador")
    if home.exists():
        os.chmod(home, 0o755)  # nginx precisa traversar

    cod, out = _run(
        ["chown", "-R", "administrador:administrador", HOLOG_PROJ],
        timeout=120,
    )
    if cod != 0:
        _warn(f"chown parcial: {out[:80]}")
    else:
        _ok("Ownership corrigida: administrador:administrador")

    # Recorre .env (chown sobrescreveu o 640 root:administrador)
    env_path = Path(HOLOG_PROJ) / "backend" / ".env"
    if env_path.exists():
        import grp
        try:
            gid = grp.getgrnam("administrador").gr_gid
            os.chown(env_path, 0, gid)
            os.chmod(env_path, 0o640)
        except KeyError:
            os.chmod(env_path, 0o600)
        _ok(".env re-ajustado para 640 root:administrador")


def passo11_reiniciar_e_verificar():
    """Reinicia sgi-spi-api e aguarda a API responder."""
    _log("Reiniciando sgi-spi-api...")
    _chk(*_run(["systemctl", "restart", "sgi-spi-api"], timeout=30),
         "systemctl restart sgi-spi-api")
    _ok("sgi-spi-api reiniciado")

    _log(f"Aguardando API em {API_SAUDE_URL} (até 120s)...")
    for _ in range(60):
        try:
            resp = urllib.request.urlopen(API_SAUDE_URL, timeout=3)
            body = resp.read().decode()
            if '"situacao":"ok"' in body or '"situacao": "ok"' in body:
                _ok(f"API respondendo: {body.strip()}")
                return
        except Exception:
            pass
        time.sleep(2)

    raise RuntimeError(
        "API não respondeu após 120s. "
        "Verifique: journalctl -u sgi-spi-api --no-pager -n 20"
    )


# ===========================================================================
# Main
# ===========================================================================
def _parse_args():
    import argparse
    p = argparse.ArgumentParser(description="Provisiona o servidor de homologação/desenvolvimento do SGI-SPI.")
    p.add_argument("--ramo", default=None, metavar="BRANCH",
                   help="Branch git a usar após o rsync (ex: feat/melhoria-x). "
                        "Padrão: mantém o branch que estava em produção.")
    p.add_argument("--modo", default="homologacao", choices=["homologacao", "desenvolvimento"],
                   help="Tipo de ambiente a provisionar. Padrão: homologacao.")
    p.add_argument("--somente-banco", action="store_true",
                   help="Só substitui o banco pela cópia da produção e ajusta a senha no .env "
                        "(usado pelo atualizar-servidor.sh na esteira de releases).")
    return p.parse_args()


def _atualizar_senha_banco_env(db_local_pass: str) -> None:
    """Troca só a URL_BANCO_DADOS do .env da homologação pela senha nova do role local."""
    env_path = Path(HOLOG_PROJ) / "backend" / ".env"
    url = f"postgresql+psycopg://{HOLOG_PG_ROLE}:{db_local_pass}@localhost:5432/{HOLOG_PG_BANCO}"
    linhas = env_path.read_text().splitlines()
    novas = [f"URL_BANCO_DADOS={url}" if l.startswith("URL_BANCO_DADOS=") else l for l in linhas]
    if novas == linhas:
        novas.append(f"URL_BANCO_DADOS={url}")
    env_path.write_text("\n".join(novas) + "\n")
    _ok("URL_BANCO_DADOS atualizada no .env")


def somente_banco() -> int:
    """Substitui o banco da homologação pela cópia da produção, sem mexer no código."""
    prod_host, prod_user, prod_pass, prod_proj = _carregar_config()
    try:
        _, db_user, db_pass, db_nome = passo02_credenciais_banco(prod_host, prod_user, prod_pass, prod_proj)
        db_local_pass = passo04_banco(prod_host, prod_user, prod_pass, db_user, db_pass, db_nome)
        _atualizar_senha_banco_env(db_local_pass)
    except RuntimeError as e:
        print(f"  \033[31m✗ Falha: {_mascarar(str(e))}\033[0m", file=sys.stderr)
        return 1
    return 0


def passo03b_checkout_ramo(ramo: str):
    """Faz checkout do ramo solicitado no código já copiado via rsync."""
    _log(f"Fazendo checkout do ramo '{ramo}'...")
    _chk(*_run(["git", "-C", HOLOG_PROJ, "fetch", "origin", ramo], timeout=120),
         f"git fetch origin {ramo}")
    _chk(*_run(["git", "-C", HOLOG_PROJ, "checkout", ramo], timeout=30),
         f"git checkout {ramo}")
    _ok(f"Ramo '{ramo}' ativo")


def main() -> int:
    if os.geteuid() != 0:
        print("  ✗ Execute como root: sudo bash provisionar-homologacao.sh", file=sys.stderr)
        return 1

    args = _parse_args()
    if args.somente_banco:
        return somente_banco()

    # Lê credenciais ANTES de qualquer coisa
    prod_host, prod_user, prod_pass, prod_proj = _carregar_config()

    print()
    modo_label = "Desenvolvimento" if args.modo == "desenvolvimento" else "Homologação"
    print("  ╔════════════════════════════════════════════════════════╗")
    print(f"  ║  SGI-SPI — Provisionamento de {modo_label:<26}║")
    print(f"  ║  Destino  : {HOLOG_DOMAIN}                             ║")
    print(f"  ║  Fonte    : {prod_host}                             ║")
    if args.ramo:
        print(f"  ║  Ramo     : {args.ramo:<45}║")
    print("  ╚════════════════════════════════════════════════════════╝")
    print()

    try:
        passo01_prereqs()
        creds_prod, db_user, db_pass, db_nome = passo02_credenciais_banco(
            prod_host, prod_user, prod_pass, prod_proj
        )
        passo03_rsync(prod_host, prod_user, prod_pass, prod_proj)
        if args.ramo:
            passo03b_checkout_ramo(args.ramo)
        db_local_pass = passo04_banco(prod_host, prod_user, prod_pass, db_user, db_pass, db_nome)
        passo05_env(creds_prod, db_local_pass, modo=args.modo)
        passo06_venv_e_alembic()
        passo07_nginx()
        passo08_systemd()
        passo09_frontend()
        passo10_permissoes()
        passo11_reiniciar_e_verificar()

    except RuntimeError as e:
        msg = _mascarar(str(e))
        print(f"\n  \033[31m✗ Falha: {msg}\033[0m", file=sys.stderr)
        print("  → Corrija o problema e execute novamente.", file=sys.stderr)
        return 1

    print()
    print("  ╔════════════════════════════════════════════════════════╗")
    print("  ║  ✓ Homologação provisionada com sucesso!               ║")
    print(f"  ║  Acesse: https://{HOLOG_DOMAIN}/portal               ║")
    print("  ╚════════════════════════════════════════════════════════╝")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
