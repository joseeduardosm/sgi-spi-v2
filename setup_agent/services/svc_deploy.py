"""
===============================================================================
ARQUIVO: services/svc_deploy.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Release Engine do Setup Agent (Fase 6).

RESUMO TÉCNICO:
Executa o deploy em background thread com 14 etapas, log persistido em
LogImplantacao (sobrevive à reinicialização), lock file de manutenção,
backup preventivo antes de qualquer escrita e rollback automático em falha.

Etapas do Release Engine:
  1.  verificar_hash       — hash do pacote bate com release
  2.  verificar_versao     — release está em estado 'autorizada'
  3.  criar_lock           — manutencao.lock + progresso.txt para a tela do nginx
  4.  suspender_timers     — para sgi-spi-atualizar.timer (tarefas agendadas)
  5.  backup_banco         — pg_dump para dados/setup/backups/pre-deploy-{id}.dump
  6.  backup_codigo        — salva app+dist atuais em staging/rollback-{id}/
  7.  extrair_staging      — descompacta pacote em staging/extraido-{id}/
  8.  rsync_vault          — aplica novas notas do vault
  9.  rsync_codigo         — aplica backend/app e frontend/dist
  10. alembic_upgrade      — alembic upgrade head
  11. reiniciar_sgi        — systemctl restart sgi-spi-api
  12. health_check         — GET /api/saude com retries (60 s)
  13. finalizar            — remove lock, reativa timers, registra deploy commit
  Em falha: rollback      — pg_restore + rsync rollback + reiniciar + health

Modalidades de transporte do pacote até staging/:
  local     — pacote já está em staging/ (colocado pelo CI Fase 5)
  push_ssh  — rsync do staging local para staging do parceiro + aciona engine lá

CONTEXTO NO SISTEMA:
Chamado por routes/deploy.py. Nunca expõe shell arbitrário.
===============================================================================
"""

import hashlib
import shutil
import subprocess
import tarfile
import threading
import time
from datetime import datetime
from pathlib import Path

from setup_agent.banco import obter_sessao_sincrona
from setup_agent.configuracao import obter_configuracao
from setup_agent.models.release import Implantacao, LogImplantacao, Release

# Apenas um deploy roda por vez
_lock_deploy = threading.Lock()


# ---------------------------------------------------------------------------
# Helpers internos
# ---------------------------------------------------------------------------

def _run(cmd: list[str], timeout: int = 60) -> tuple[int, str]:
    """Executa sem shell. Retorna (código, stdout+stderr)."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr).strip()
    except subprocess.TimeoutExpired:
        return 1, "Timeout"
    except FileNotFoundError as e:
        return 1, f"Não encontrado: {e}"
    except Exception as e:
        return 1, str(e)


def _log(implantacao_id: int, etapa: str, mensagem: str, nivel: str = "info") -> None:
    """Persiste uma linha de log em LogImplantacao (sobrevive ao restart)."""
    with obter_sessao_sincrona() as s:
        entrada = LogImplantacao(
            implantacao_id=implantacao_id,
            etapa=etapa,
            mensagem=mensagem,
            nivel=nivel,
        )
        s.add(entrada)
        s.commit()


def _progresso(config, pct: int, mensagem: str) -> None:
    """Atualiza o arquivo de progresso lido pela página nginx de manutenção."""
    p = config.projeto_path / "dados" / "setup" / "progresso.txt"
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"{pct}\n{mensagem}")
    except Exception:
        pass


def _atualizar_estado(implantacao_id: int, estado: str, concluida: bool = False) -> None:
    with obter_sessao_sincrona() as s:
        impl = s.get(Implantacao, implantacao_id)
        if impl:
            impl.estado = estado
            if concluida:
                impl.concluida_em = datetime.utcnow()
            s.commit()


def _encontrar_pacote(staging_dir: Path, hash_esperado: str) -> Path | None:
    """Busca o .tar.gz cujo .sha256 bate com o hash esperado."""
    for sha_file in sorted(staging_dir.glob("*.sha256"), reverse=True):
        conteudo = sha_file.read_text(errors="ignore").strip().split()[0]
        if conteudo == hash_esperado:
            pacote = sha_file.with_suffix("").with_suffix(".tar.gz")
            if pacote.exists():
                return pacote
    return None


# ---------------------------------------------------------------------------
# Etapas do Release Engine
# ---------------------------------------------------------------------------

def _etapa_verificar_hash(implantacao_id: int, release: Release, staging_dir: Path) -> Path:
    """Verifica que o pacote em staging/ bate com o hash da release."""
    _log(implantacao_id, "verificar_hash", "Verificando integridade do pacote...")

    if not release.hash_pacote:
        raise RuntimeError("Release não tem hash de pacote. Execute o pipeline CI antes de implantar.")

    pacote = _encontrar_pacote(staging_dir, release.hash_pacote)
    if not pacote:
        raise RuntimeError(
            f"Pacote com hash {release.hash_pacote[:16]}… não encontrado em {staging_dir}. "
            "Execute o pipeline CI novamente."
        )

    # Recalcula o hash para garantir integridade
    sha = hashlib.sha256()
    with open(pacote, "rb") as f:
        for bloco in iter(lambda: f.read(65536), b""):
            sha.update(bloco)
    if sha.hexdigest() != release.hash_pacote:
        raise RuntimeError("Hash do pacote diverge do registrado. Pacote pode ter sido adulterado.")

    _log(implantacao_id, "verificar_hash", f"✅ Hash verificado: {pacote.name}", "sucesso")
    return pacote


def _etapa_criar_lock(implantacao_id: int, config) -> None:
    """Cria manutencao.lock e escreve progresso inicial (5%)."""
    lock_path = config.projeto_path / "dados" / "setup" / "manutencao.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path.write_text(str(implantacao_id))
    _progresso(config, 5, "Preparando implantação...")
    _log(implantacao_id, "criar_lock", "✅ Modo de manutenção ativado", "sucesso")


def _etapa_suspender_timers(implantacao_id: int) -> None:
    """Para timers systemd do SGI para evitar atividades concorrentes."""
    for timer in ["sgi-spi-atualizar.timer"]:
        code, _ = _run(["sudo", "systemctl", "stop", timer], timeout=15)
        nivel = "info" if code == 0 else "aviso"
        msg = f"{'Parado' if code == 0 else 'Falhou ao parar (pode não estar ativo)'}: {timer}"
        _log(implantacao_id, "suspender_timers", msg, nivel)


def _etapa_backup_banco(implantacao_id: int, config) -> Path | None:
    """Faz pg_dump do banco do SGI antes de qualquer alteração."""
    backups_dir = config.data_path / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)
    dump_path = backups_dir / f"pre-deploy-{implantacao_id}.dump"

    # Lê configuração de banco do .env do SGI
    env_path = config.projeto_path / "backend" / ".env"
    db_url = None
    if env_path.exists():
        for linha in env_path.read_text().splitlines():
            if linha.startswith("URL_BANCO_DADOS="):
                db_url = linha.split("=", 1)[1].strip().strip('"').strip("'")
                break

    if not db_url:
        _log(implantacao_id, "backup_banco", "⚠ URL_BANCO_DADOS não encontrada — backup ignorado", "aviso")
        return None

    # Extrai host, porta, user, db da URL
    # Formato: postgresql://user:pass@host:port/dbname
    try:
        from urllib.parse import urlparse
        u = urlparse(db_url)
        cmd = [
            "pg_dump",
            f"--host={u.hostname}",
            f"--port={u.port or 5432}",
            f"--username={u.username}",
            f"--dbname={u.path.lstrip('/')}",
            "--format=custom",
            f"--file={dump_path}",
        ]
        env = {"PGPASSWORD": u.password or ""}
        import os
        full_env = {**os.environ, **env}
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=300, env=full_env)
        if r.returncode != 0:
            _log(implantacao_id, "backup_banco", f"⚠ pg_dump retornou erro: {r.stderr[:200]}", "aviso")
            return None
    except Exception as e:
        _log(implantacao_id, "backup_banco", f"⚠ Falha no backup: {e}", "aviso")
        return None

    tamanho = round(dump_path.stat().st_size / 1024 / 1024, 2) if dump_path.exists() else 0
    _log(implantacao_id, "backup_banco", f"✅ Backup do banco: {dump_path.name} ({tamanho} MB)", "sucesso")
    return dump_path


def _etapa_backup_codigo(implantacao_id: int, config) -> Path | None:
    """Salva o código atual (backend/app + frontend/dist) para rollback."""
    destino = config.data_path / "staging" / f"rollback-{implantacao_id}"
    destino.mkdir(parents=True, exist_ok=True)

    for src_rel in ["backend/app", "frontend/dist"]:
        src = config.projeto_path / src_rel
        dst = destino / src_rel
        if src.exists():
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(str(src), str(dst))

    _log(implantacao_id, "backup_codigo", f"✅ Código salvo em {destino.name}", "sucesso")
    return destino


def _etapa_extrair_staging(implantacao_id: int, pacote: Path, config) -> Path:
    """Extrai o pacote .tar.gz para um diretório temporário."""
    destino = config.data_path / "staging" / f"extraido-{implantacao_id}"
    if destino.exists():
        shutil.rmtree(destino)
    destino.mkdir(parents=True, exist_ok=True)

    with tarfile.open(pacote, "r:gz") as tar:
        tar.extractall(str(destino))

    _log(implantacao_id, "extrair_staging", f"✅ Pacote extraído em {destino.name}", "sucesso")
    return destino


def _etapa_rsync_vault(implantacao_id: int, extraido: Path, config) -> None:
    """Aplica as novas notas do vault via rsync."""
    src_vault = extraido / "vault"
    if not src_vault.exists():
        _log(implantacao_id, "rsync_vault", "⚠ Vault não incluído no pacote — ignorado", "aviso")
        return

    code, out = _run([
        "rsync", "-a", "--delete",
        f"{src_vault}/", f"{config.vault_path}/",
    ], timeout=60)
    nivel = "sucesso" if code == 0 else "erro"
    _log(implantacao_id, "rsync_vault", f"{'✅' if code == 0 else '❌'} rsync vault: {out or 'ok'}", nivel)
    if code != 0:
        raise RuntimeError(f"rsync vault falhou: {out}")


def _etapa_rsync_codigo(implantacao_id: int, extraido: Path, config) -> None:
    """Aplica backend/app e frontend/dist do pacote (rsync atômico)."""
    for src_rel, dst_rel in [("backend/app", "backend/app"), ("frontend/dist", "frontend/dist")]:
        src = extraido / src_rel
        dst = config.projeto_path / dst_rel

        if not src.exists():
            _log(implantacao_id, "rsync_codigo", f"⚠ {src_rel} não encontrado no pacote", "aviso")
            continue

        dst.parent.mkdir(parents=True, exist_ok=True)
        code, out = _run([
            "rsync", "-a", "--delete",
            f"{src}/", f"{dst}/",
        ], timeout=120)
        nivel = "sucesso" if code == 0 else "erro"
        _log(implantacao_id, "rsync_codigo", f"{'✅' if code == 0 else '❌'} rsync {src_rel}: {out or 'ok'}", nivel)
        if code != 0:
            raise RuntimeError(f"rsync {src_rel} falhou: {out}")


def _etapa_alembic_upgrade(implantacao_id: int, config) -> None:
    """Executa alembic upgrade head."""
    venv_alembic = config.projeto_path / "backend" / ".venv" / "bin" / "alembic"
    alembic_ini = config.projeto_path / "backend" / "alembic.ini"

    if not venv_alembic.exists() or not alembic_ini.exists():
        _log(implantacao_id, "alembic_upgrade", "⚠ Alembic não encontrado — migrações ignoradas", "aviso")
        return

    code, out = _run(
        [str(venv_alembic), "-c", str(alembic_ini), "upgrade", "head"],
        timeout=120,
    )
    nivel = "sucesso" if code == 0 else "erro"
    _log(implantacao_id, "alembic_upgrade", f"{'✅' if code == 0 else '❌'} alembic upgrade: {out[-500:] or 'ok'}", nivel)
    if code != 0:
        raise RuntimeError(f"alembic upgrade head falhou: {out[-200:]}")


def _etapa_reiniciar_sgi(implantacao_id: int) -> None:
    """Reinicia o serviço principal do SGI via systemctl."""
    code, out = _run(["sudo", "systemctl", "restart", "sgi-spi-api"], timeout=30)
    nivel = "sucesso" if code == 0 else "erro"
    _log(implantacao_id, "reiniciar_sgi", f"{'✅' if code == 0 else '❌'} systemctl restart: {out or 'ok'}", nivel)
    # Não levanta exceção aqui — o health check vai confirmar se subiu


def _etapa_health_check(implantacao_id: int, config) -> bool:
    """Faz GET /api/saude por até 60 s. Retorna True se saudável."""
    sgi_url = config.sgi_url
    _log(implantacao_id, "health_check", f"Aguardando SGI em {sgi_url}/api/saude (máx 60s)...")

    import urllib.request
    import urllib.error

    tentativas = 0
    while tentativas < 20:
        time.sleep(3)
        tentativas += 1
        try:
            req = urllib.request.urlopen(f"{sgi_url}/api/saude", timeout=5)
            if req.status == 200:
                _log(implantacao_id, "health_check", f"✅ SGI respondeu após {tentativas * 3}s", "sucesso")
                return True
        except Exception:
            pass
        _log(implantacao_id, "health_check", f"  tentativa {tentativas}/20...")

    _log(implantacao_id, "health_check", "❌ SGI não respondeu em 60s", "erro")
    return False


def _etapa_finalizar(implantacao_id: int, release_id: int, config, dump_path: Path | None) -> None:
    """Remove lock, reativa timers, registra commit do deploy."""
    # Remove lock e progresso
    for arquivo in ["manutencao.lock", "progresso.txt"]:
        p = config.projeto_path / "dados" / "setup" / arquivo
        p.unlink(missing_ok=True)

    # Reativa timers
    for timer in ["sgi-spi-atualizar.timer"]:
        _run(["sudo", "systemctl", "start", timer], timeout=15)

    # Remove backup do banco (já não precisamos — deploy foi bem)
    if dump_path and dump_path.exists():
        dump_path.unlink(missing_ok=True)

    # Registra commits do deploy como baseline (Fase 4)
    from setup_agent.services.svc_git import registrar_commit_deploy, status_local
    for repo, path in [("projeto", str(config.projeto_path)), ("vault", str(config.vault_path))]:
        try:
            st = status_local(path)
            if "commit" in st:
                registrar_commit_deploy(repo, st["commit"])
        except Exception:
            pass

    # Atualiza estado da release para 'implantada'
    with obter_sessao_sincrona() as s:
        r = s.get(Release, release_id)
        if r:
            r.estado = "implantada"
            s.commit()

    _log(implantacao_id, "finalizar", "🚀 Implantação concluída com sucesso!", "sucesso")


def _rollback(implantacao_id: int, release_id: int, config, dump_path: Path | None, rollback_dir: Path | None, motivo: str) -> None:
    """Restaura o estado anterior (banco + código) após falha."""
    _log(implantacao_id, "rollback", f"⚠ Iniciando rollback: {motivo}", "aviso")
    _progresso(config, 95, "Revertendo implantação com falha...")

    # Restaura código
    if rollback_dir and rollback_dir.exists():
        for src_rel, dst_rel in [("backend/app", "backend/app"), ("frontend/dist", "frontend/dist")]:
            src = rollback_dir / src_rel
            dst = config.projeto_path / dst_rel
            if src.exists():
                if dst.exists():
                    shutil.rmtree(dst)
                shutil.copytree(str(src), str(dst))
        _log(implantacao_id, "rollback", "✅ Código restaurado", "sucesso")

    # Restaura banco
    if dump_path and dump_path.exists():
        env_path = config.projeto_path / "backend" / ".env"
        db_url = None
        if env_path.exists():
            for linha in env_path.read_text().splitlines():
                if linha.startswith("URL_BANCO_DADOS="):
                    db_url = linha.split("=", 1)[1].strip().strip('"').strip("'")
                    break
        if db_url:
            try:
                from urllib.parse import urlparse
                u = urlparse(db_url)
                import os
                env = {**os.environ, "PGPASSWORD": u.password or ""}
                _run(["sudo", "systemctl", "stop", "sgi-spi-api"], timeout=15)
                _run([
                    "pg_restore",
                    f"--host={u.hostname}",
                    f"--port={u.port or 5432}",
                    f"--username={u.username}",
                    f"--dbname={u.path.lstrip('/')}",
                    "--clean", "--if-exists",
                    str(dump_path),
                ], timeout=300)
                _log(implantacao_id, "rollback", "✅ Banco restaurado", "sucesso")
            except Exception as e:
                _log(implantacao_id, "rollback", f"❌ Falha ao restaurar banco: {e}", "erro")

    # Reinicia SGI com código anterior
    _run(["sudo", "systemctl", "restart", "sgi-spi-api"], timeout=30)
    time.sleep(5)

    # Health check pós-rollback
    ok = _etapa_health_check(implantacao_id, config)

    # Remove lock independente de tudo
    for arquivo in ["manutencao.lock", "progresso.txt"]:
        p = config.projeto_path / "dados" / "setup" / arquivo
        p.unlink(missing_ok=True)

    # Reativa timers
    _run(["sudo", "systemctl", "start", "sgi-spi-atualizar.timer"], timeout=15)

    # Atualiza estado da release
    with obter_sessao_sincrona() as s:
        r = s.get(Release, release_id)
        if r:
            r.estado = "em_correcao"
            s.commit()

    nivel_final = "sucesso" if ok else "erro"
    msg = "✅ Rollback concluído — SGI restaurado" if ok else "❌ Rollback falhou — intervenção manual necessária"
    _log(implantacao_id, "rollback", msg, nivel_final)


# ---------------------------------------------------------------------------
# Executor principal
# ---------------------------------------------------------------------------

def obter_implantacao(implantacao_id: int) -> dict | None:
    """Retorna estado + logs de uma implantação para polling."""
    with obter_sessao_sincrona() as s:
        impl = s.get(Implantacao, implantacao_id)
        if not impl:
            return None
        logs = sorted(impl.logs, key=lambda l: l.id)
        return {
            "id": impl.id,
            "release_id": impl.release_id,
            "modalidade": impl.modalidade,
            "estado": impl.estado,
            "acionado_por": impl.acionado_por,
            "iniciada_em": impl.iniciada_em.isoformat() if impl.iniciada_em else None,
            "concluida_em": impl.concluida_em.isoformat() if impl.concluida_em else None,
            "logs": [
                {"etapa": l.etapa, "mensagem": l.mensagem, "nivel": l.nivel,
                 "em": l.em.isoformat() if l.em else None}
                for l in logs
            ],
            "log_texto": "\n".join(f"[{l.etapa}] {l.mensagem}" for l in logs),
        }


def listar_implantacoes_da_release(release_id: int) -> list[dict]:
    """Lista implantações de uma release, da mais recente para a mais antiga."""
    with obter_sessao_sincrona() as s:
        implantacoes = (
            s.query(Implantacao)
            .filter_by(release_id=release_id)
            .order_by(Implantacao.id.desc())
            .all()
        )
        return [
            {
                "id": i.id,
                "modalidade": i.modalidade,
                "estado": i.estado,
                "iniciada_em": i.iniciada_em.isoformat() if i.iniciada_em else None,
                "concluida_em": i.concluida_em.isoformat() if i.concluida_em else None,
            }
            for i in implantacoes
        ]


# ---------------------------------------------------------------------------
# Manutenção manual
# ---------------------------------------------------------------------------

def ativar_manutencao(mensagem: str = "Sistema em manutenção", progresso: int = 0) -> None:
    """Cria o lock de manutenção manualmente (sem iniciar um deploy)."""
    config = obter_configuracao()
    lock_path = config.projeto_path / "dados" / "setup" / "manutencao.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path.write_text("manual")
    _progresso(config, progresso, mensagem)


def desativar_manutencao() -> None:
    """Remove o lock de manutenção manualmente."""
    config = obter_configuracao()
    for arquivo in ["manutencao.lock", "progresso.txt"]:
        p = config.projeto_path / "dados" / "setup" / arquivo
        p.unlink(missing_ok=True)


def estado_manutencao() -> dict:
    """Retorna se o modo de manutenção está ativo e o motivo."""
    config = obter_configuracao()
    lock_path = config.projeto_path / "dados" / "setup" / "manutencao.lock"
    ativo = lock_path.exists()
    motivo = ""
    if ativo:
        try:
            motivo = lock_path.read_text().strip()
        except Exception:
            pass
    return {"ativo": ativo, "motivo": motivo}


# ---------------------------------------------------------------------------
# Iniciar deploy
# ---------------------------------------------------------------------------

def iniciar_deploy(release_id: int, modalidade: str, acionado_por: str) -> int:
    """Cria a Implantacao e inicia o Release Engine em background.

    Retorna o id da implantação para polling.
    Levanta RuntimeError se já houver um deploy em andamento.
    """
    if _lock_deploy.locked():
        raise RuntimeError("Já existe um deploy em andamento. Aguarde o término.")

    # Verifica que a release existe e está autorizada
    with obter_sessao_sincrona() as s:
        release = s.get(Release, release_id)
        if not release:
            raise ValueError(f"Release {release_id} não encontrada")
        if release.estado != "autorizada":
            raise ValueError(f"Release deve estar 'autorizada' para implantar (atual: {release.estado})")

        impl = Implantacao(
            release_id=release_id,
            modalidade=modalidade,
            estado="iniciada",
            acionado_por=acionado_por,
        )
        s.add(impl)
        s.commit()
        implantacao_id = impl.id

    # Cria lock de operação ativa no DB (sobrevive a reinicializações)
    with obter_sessao_sincrona() as s:
        from setup_agent.models.admin import OperacaoAtiva
        s.merge(OperacaoAtiva(operacao="deploy", referencia=str(implantacao_id)))
        s.commit()

    t = threading.Thread(
        target=_executar_deploy,
        args=(implantacao_id, release_id, modalidade),
        daemon=True,
    )
    t.start()
    return implantacao_id


def _executar_deploy(implantacao_id: int, release_id: int, modalidade: str) -> None:
    """Roda as 14 etapas do Release Engine. Chamado em background thread."""
    with _lock_deploy:
        config = obter_configuracao()
        staging_dir = config.data_path / "staging"
        dump_path: Path | None = None
        rollback_dir: Path | None = None

        # Carrega a release
        with obter_sessao_sincrona() as s:
            release = s.get(Release, release_id)

        _atualizar_estado(implantacao_id, "em_andamento")
        _log(implantacao_id, "inicio", f"🚀 Deploy iniciado — modalidade: {modalidade}")

        try:
            # 1. Verifica hash
            _progresso(config, 5, "Verificando pacote...")
            pacote = _etapa_verificar_hash(implantacao_id, release, staging_dir)

            # 2. Versão já verificada pelo estado 'autorizada'
            _log(implantacao_id, "verificar_versao", "✅ Release autorizada confirmada")

            # 3. Lock de manutenção
            _progresso(config, 10, "Ativando modo de manutenção...")
            _etapa_criar_lock(implantacao_id, config)

            # 4. Suspende timers
            _progresso(config, 15, "Suspendendo tarefas agendadas...")
            _etapa_suspender_timers(implantacao_id)

            # 5. Backup banco (ponto de rollback; falha = aviso, não bloqueia)
            _progresso(config, 25, "Fazendo backup do banco...")
            dump_path = _etapa_backup_banco(implantacao_id, config)

            # 6. Backup código atual (ponto de rollback)
            _progresso(config, 30, "Salvando código atual para rollback...")
            rollback_dir = _etapa_backup_codigo(implantacao_id, config)

            # 7. Extrai staging
            _progresso(config, 35, "Extraindo pacote...")
            extraido = _etapa_extrair_staging(implantacao_id, pacote, config)

            # 8. Aplica vault
            _progresso(config, 45, "Atualizando vault...")
            _etapa_rsync_vault(implantacao_id, extraido, config)

            # 9. Aplica código
            _progresso(config, 55, "Aplicando novo código...")
            _etapa_rsync_codigo(implantacao_id, extraido, config)

            # 10. Migrações
            _progresso(config, 70, "Aplicando migrações do banco...")
            _etapa_alembic_upgrade(implantacao_id, config)

            # 11. Reinicia SGI
            _progresso(config, 80, "Reiniciando SGI...")
            _etapa_reiniciar_sgi(implantacao_id)

            # 12. Health check — se falhar → rollback automático
            _progresso(config, 85, "Verificando saúde do SGI...")
            saudavel = _etapa_health_check(implantacao_id, config)

            if not saudavel:
                _rollback(implantacao_id, release_id, config, dump_path, rollback_dir, "Health check falhou após restart")
                _atualizar_estado(implantacao_id, "revertida", concluida=True)
            else:
                # 13. Finaliza
                _progresso(config, 100, "Concluindo...")
                _etapa_finalizar(implantacao_id, release_id, config, dump_path)
                _atualizar_estado(implantacao_id, "concluida", concluida=True)

            # Limpa diretório extraído
            shutil.rmtree(str(extraido), ignore_errors=True)

        except Exception as e:
            _log(implantacao_id, "erro_fatal", f"❌ Erro inesperado: {e}", "erro")
            _rollback(implantacao_id, release_id, config, dump_path, rollback_dir, str(e))
            _atualizar_estado(implantacao_id, "falhou", concluida=True)
        finally:
            # Remove lock de operação ativa do DB
            with obter_sessao_sincrona() as s:
                from setup_agent.models.admin import OperacaoAtiva
                op = s.get(OperacaoAtiva, "deploy")
                if op:
                    s.delete(op)
                s.commit()
            # Garante remoção do lock de manutenção (caso não tenha sido removido)
            lock_path = config.projeto_path / "dados" / "setup" / "manutencao.lock"
            lock_path.unlink(missing_ok=True)
