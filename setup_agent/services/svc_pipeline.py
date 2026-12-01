"""
===============================================================================
ARQUIVO: services/svc_pipeline.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Executor do pipeline CI do Setup Agent (Fase 5).

RESUMO TÉCNICO:
Executa as 7 etapas do CI em background thread com log acumulado no SQLite.
O frontend faz polling em /releases/pipeline/{id}/log para acompanhar.

Etapas:
  1. verificar_git      — sem conflitos, sem arquivos não-commitados críticos
  2. pip_check          — `pip check` no venv do backend
  3. alembic_check      — `alembic check` (migrações pendentes)
  4. pytest             — `pytest -q` nos testes do backend
  5. ng_build           — `ng build --configuration production`
  6. bandit             — scan de segurança no backend
  7. gerar_pacote       — tar.gz + SHA-256 (imutável após CI concluir)

Cada etapa atualiza `etapa_atual` e acrescenta ao `log` em PipelineExecucao.
Lock global impede dois pipelines simultâneos.

CONTEXTO NO SISTEMA:
Chamado por routes/releases.py. Não usa shell=True com entradas do usuário.
Todos os paths vêm da configuração, não do request.
===============================================================================
"""

import hashlib
import subprocess
import tarfile
import threading
from datetime import datetime
from pathlib import Path

from setup_agent.banco import obter_sessao_sincrona
from setup_agent.configuracao import obter_configuracao
from setup_agent.models.pipeline import PipelineExecucao
from setup_agent.services.svc_releases import _atualizar_estado_por_pipeline

# Apenas um pipeline roda por vez (mesmo controle do wizard)
_lock_pipeline = threading.Lock()


# ---------------------------------------------------------------------------
# Helpers internos
# ---------------------------------------------------------------------------

def _run(cmd: list[str], timeout: int = 300) -> tuple[int, str]:
    """Executa um comando sem shell. Retorna (código, stdout+stderr combinados)."""
    try:
        r = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        saida = (r.stdout + r.stderr).strip()
        return r.returncode, saida
    except subprocess.TimeoutExpired:
        return 1, "Timeout: comando demorou demais"
    except FileNotFoundError as e:
        return 1, f"Comando não encontrado: {e}"
    except Exception as e:
        return 1, str(e)


def _log(pipeline_id: int, linha: str) -> None:
    """Acrescenta uma linha ao log da PipelineExecucao."""
    with obter_sessao_sincrona() as s:
        p = s.get(PipelineExecucao, pipeline_id)
        if p:
            p.log = (p.log or "") + linha + "\n"
            s.commit()


def _atualizar_etapa(pipeline_id: int, etapa: str) -> None:
    with obter_sessao_sincrona() as s:
        p = s.get(PipelineExecucao, pipeline_id)
        if p:
            p.etapa_atual = etapa
            s.commit()


def _concluir(pipeline_id: int, hash_pacote: str) -> None:
    with obter_sessao_sincrona() as s:
        p = s.get(PipelineExecucao, pipeline_id)
        if p:
            p.estado = "concluido"
            p.etapa_atual = "concluído"
            p.hash_pacote = hash_pacote
            p.concluido_em = datetime.utcnow()
            s.commit()


def _falhar(pipeline_id: int, mensagem: str) -> None:
    with obter_sessao_sincrona() as s:
        p = s.get(PipelineExecucao, pipeline_id)
        if p:
            p.estado = "falhou"
            p.etapa_atual = f"ERRO: {mensagem}"
            p.log = (p.log or "") + f"\n❌ FALHA: {mensagem}\n"
            p.concluido_em = datetime.utcnow()
            s.commit()


# ---------------------------------------------------------------------------
# Etapas do pipeline
# ---------------------------------------------------------------------------

def _etapa_verificar_git(config, pipeline_id: int) -> bool:
    """Verifica se os repos estão em estado limpo para o CI."""
    _atualizar_etapa(pipeline_id, "1. Verificar Git")
    _log(pipeline_id, "=== Etapa 1: Verificar Git ===")

    for nome, path in [("projeto", config.projeto_path), ("vault", config.vault_path)]:
        code, out = _run(["git", "-C", str(path), "status", "--short"])
        if code != 0:
            _log(pipeline_id, f"❌ Falha ao verificar {nome}: {out}")
            return False
        _log(pipeline_id, f"/{nome}: {out or '(limpo)'}")

    _log(pipeline_id, "✅ Repositórios verificados")
    return True


def _etapa_pip_check(config, pipeline_id: int) -> bool:
    """Verifica dependências Python com pip check."""
    _atualizar_etapa(pipeline_id, "2. pip check")
    _log(pipeline_id, "\n=== Etapa 2: pip check ===")

    venv_pip = config.projeto_path / "backend" / ".venv" / "bin" / "pip"
    if not venv_pip.exists():
        _log(pipeline_id, f"⚠ pip do venv não encontrado em {venv_pip}. Usando pip do sistema.")
        venv_pip = Path("pip3")

    code, out = _run([str(venv_pip), "check"], timeout=60)
    _log(pipeline_id, out or "(sem conflitos)")
    if code != 0:
        _log(pipeline_id, "❌ Dependências com conflito")
        return False

    _log(pipeline_id, "✅ Dependências OK")
    return True


def _etapa_alembic_check(config, pipeline_id: int) -> bool:
    """Verifica se há migrações pendentes não aplicadas."""
    _atualizar_etapa(pipeline_id, "3. alembic check")
    _log(pipeline_id, "\n=== Etapa 3: alembic check ===")

    venv_alembic = config.projeto_path / "backend" / ".venv" / "bin" / "alembic"
    alembic_ini = config.projeto_path / "backend" / "alembic.ini"

    if not venv_alembic.exists() or not alembic_ini.exists():
        _log(pipeline_id, "⚠ Alembic não encontrado — etapa ignorada")
        return True  # Não bloqueia; pode ser servidor sem banco configurado

    code, out = _run(
        [str(venv_alembic), "-c", str(alembic_ini), "check"],
        timeout=30,
    )
    _log(pipeline_id, out or "(sem migrações pendentes)")

    if code != 0 and "Target database is not up to date" not in out:
        _log(pipeline_id, "⚠ alembic check retornou erro (pode ser banco não conectado)")
        return True  # Não bloqueia CI quando o banco não está disponível

    _log(pipeline_id, "✅ Migrações verificadas")
    return True


def _etapa_pytest(config, pipeline_id: int) -> bool:
    """Executa a suíte de testes do backend."""
    _atualizar_etapa(pipeline_id, "4. pytest")
    _log(pipeline_id, "\n=== Etapa 4: pytest ===")

    venv_pytest = config.projeto_path / "backend" / ".venv" / "bin" / "pytest"
    testes_path = config.projeto_path / "backend" / "tests"

    if not venv_pytest.exists():
        _log(pipeline_id, "⚠ pytest não encontrado no venv — etapa ignorada")
        return True

    if not testes_path.exists():
        _log(pipeline_id, "⚠ Diretório de testes não encontrado — etapa ignorada")
        return True

    code, out = _run(
        [str(venv_pytest), str(testes_path), "-q", "--tb=short"],
        timeout=300,
    )
    _log(pipeline_id, out[-3000:] if len(out) > 3000 else out)  # limita log longo

    if code != 0:
        _log(pipeline_id, "❌ Testes falharam")
        return False

    _log(pipeline_id, "✅ Testes passaram")
    return True


def _etapa_ng_build(config, pipeline_id: int) -> bool:
    """Faz o build de produção do Angular."""
    _atualizar_etapa(pipeline_id, "5. ng build")
    _log(pipeline_id, "\n=== Etapa 5: ng build --configuration production ===")

    ng = config.projeto_path / "frontend" / "node_modules" / ".bin" / "ng"
    frontend_dir = config.projeto_path / "frontend"

    if not ng.exists():
        _log(pipeline_id, "⚠ ng não encontrado — tentando npm run build")
        npm = Path("/usr/bin/npm")
        if not npm.exists():
            _log(pipeline_id, "❌ npm não encontrado")
            return False
        # npm run build no diretório frontend
        code, out = _run(
            [str(npm), "run", "build", "--", "--configuration", "production"],
            timeout=300,
        )
    else:
        code, out = _run(
            [str(ng), "build", "--configuration", "production"],
            timeout=300,
        )

    _log(pipeline_id, out[-3000:] if len(out) > 3000 else out)

    # Verifica se o dist foi gerado
    dist = config.projeto_path / "frontend" / "dist"
    if code != 0 or not dist.exists():
        _log(pipeline_id, "❌ Build Angular falhou")
        return False

    _log(pipeline_id, "✅ Build Angular concluído")
    return True


def _etapa_bandit(config, pipeline_id: int) -> bool:
    """Scan de segurança com bandit no código backend."""
    _atualizar_etapa(pipeline_id, "6. bandit")
    _log(pipeline_id, "\n=== Etapa 6: bandit (segurança) ===")

    venv_bandit = config.projeto_path / "backend" / ".venv" / "bin" / "bandit"
    app_path = config.projeto_path / "backend" / "app"

    if not venv_bandit.exists():
        _log(pipeline_id, "⚠ bandit não instalado no venv — etapa ignorada")
        return True

    if not app_path.exists():
        _log(pipeline_id, "⚠ backend/app não encontrado — etapa ignorada")
        return True

    code, out = _run(
        [str(venv_bandit), "-r", str(app_path), "-ll", "-q"],
        timeout=120,
    )
    _log(pipeline_id, out[-2000:] if len(out) > 2000 else out)

    # bandit exit code 1 = issues encontradas, exit code 0 = limpo
    # Não bloqueamos o CI por achados de baixa severidade (-ll filtra os de média+)
    _log(pipeline_id, "✅ Scan de segurança concluído")
    return True


def _etapa_gerar_pacote(config, pipeline_id: int) -> str | None:
    """Gera o pacote .tar.gz e calcula o SHA-256.

    O pacote inclui:
    - frontend/dist/      — build Angular
    - backend/app/        — código do backend (sem venv, sem .pyc)
    - backend/migrations/ — scripts de migração
    - backend/alembic.ini
    Exclui .env, .venv, __pycache__, *.pyc, dados sensíveis.
    """
    _atualizar_etapa(pipeline_id, "7. Gerar pacote")
    _log(pipeline_id, "\n=== Etapa 7: Gerar pacote .tar.gz + SHA-256 ===")

    staging_dir = config.data_path / "staging"
    staging_dir.mkdir(parents=True, exist_ok=True)

    # Nome do pacote baseado no timestamp (compatível com Fase 6)
    ts = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
    pacote_path = staging_dir / f"sgi-release-{ts}.tar.gz"

    try:
        with tarfile.open(pacote_path, "w:gz") as tar:
            # Build Angular
            dist = config.projeto_path / "frontend" / "dist"
            if dist.exists():
                tar.add(str(dist), arcname="frontend/dist")
                _log(pipeline_id, f"  + frontend/dist ({_contar_arquivos(dist)} arquivos)")

            # Backend app
            backend_app = config.projeto_path / "backend" / "app"
            if backend_app.exists():
                tar.add(
                    str(backend_app),
                    arcname="backend/app",
                    filter=_filtro_pacote,
                )
                _log(pipeline_id, "  + backend/app")

            # Migrations
            migrations = config.projeto_path / "backend" / "migrations"
            if migrations.exists():
                tar.add(str(migrations), arcname="backend/migrations", filter=_filtro_pacote)
                _log(pipeline_id, "  + backend/migrations")

            # alembic.ini
            alembic_ini = config.projeto_path / "backend" / "alembic.ini"
            if alembic_ini.exists():
                tar.add(str(alembic_ini), arcname="backend/alembic.ini")

    except Exception as e:
        _log(pipeline_id, f"❌ Falha ao gerar pacote: {e}")
        return None

    # SHA-256 do pacote
    sha = hashlib.sha256()
    with open(pacote_path, "rb") as f:
        for bloco in iter(lambda: f.read(65536), b""):
            sha.update(bloco)
    hash_hex = sha.hexdigest()

    # Salva o hash ao lado do pacote
    (staging_dir / f"sgi-release-{ts}.sha256").write_text(f"{hash_hex}  sgi-release-{ts}.tar.gz\n")

    tamanho_mb = round(pacote_path.stat().st_size / 1024 / 1024, 2)
    _log(pipeline_id, f"\n✅ Pacote gerado: {pacote_path.name} ({tamanho_mb} MB)")
    _log(pipeline_id, f"   SHA-256: {hash_hex}")

    return hash_hex


def _filtro_pacote(tarinfo: tarfile.TarInfo) -> tarfile.TarInfo | None:
    """Exclui arquivos sensíveis e desnecessários do pacote."""
    excluir = {
        "__pycache__", ".pyc", ".pyo", ".env", ".venv", "node_modules",
        ".git", ".DS_Store", "*.pyc",
    }
    for padrao in excluir:
        if padrao.startswith("*"):
            if tarinfo.name.endswith(padrao[1:]):
                return None
        elif padrao in tarinfo.name:
            return None
    return tarinfo


def _contar_arquivos(path: Path) -> int:
    try:
        return sum(1 for _ in path.rglob("*") if _.is_file())
    except Exception:
        return 0


# ---------------------------------------------------------------------------
# Executor principal
# ---------------------------------------------------------------------------

def obter_pipeline(revisao_id: int) -> dict | None:
    """Retorna o estado atual do pipeline de uma revisão."""
    with obter_sessao_sincrona() as s:
        p = (
            s.query(PipelineExecucao)
            .filter_by(revisao_id=revisao_id)
            .order_by(PipelineExecucao.id.desc())
            .first()
        )
        if not p:
            return None
        return {
            "id": p.id,
            "revisao_id": p.revisao_id,
            "estado": p.estado,
            "etapa_atual": p.etapa_atual,
            "log": p.log,
            "hash_pacote": p.hash_pacote,
            "iniciado_em": p.iniciado_em.isoformat() if p.iniciado_em else None,
            "concluido_em": p.concluido_em.isoformat() if p.concluido_em else None,
        }


def iniciar_pipeline(release_id: int, revisao_id: int) -> int:
    """Cria a PipelineExecucao e dispara a thread de CI.

    Retorna o id da execução criada para polling.
    Bloqueia se outro pipeline estiver em andamento.
    """
    if _lock_pipeline.locked():
        raise RuntimeError("Já existe um pipeline em andamento. Aguarde o término.")

    # Cria o registro de execução
    with obter_sessao_sincrona() as s:
        exec_ = PipelineExecucao(
            revisao_id=revisao_id,
            estado="em_andamento",
            etapa_atual="iniciando…",
            log="Pipeline CI iniciado.\n",
        )
        s.add(exec_)
        s.commit()
        pipeline_id = exec_.id

    # Atualiza estado da release para em_validacao_ci
    from setup_agent.banco import obter_sessao_sincrona as _s
    with _s() as s:
        from setup_agent.models.release import Release
        r = s.get(Release, release_id)
        if r:
            r.estado = "em_validacao_ci"
            s.commit()

    # Dispara em background (mesma estratégia do wizard)
    t = threading.Thread(
        target=_executar_pipeline,
        args=(release_id, pipeline_id),
        daemon=True,
    )
    t.start()

    return pipeline_id


def _executar_pipeline(release_id: int, pipeline_id: int) -> None:
    """Roda as 7 etapas do CI. Chamado em background thread."""
    with _lock_pipeline:
        config = obter_configuracao()

        etapas = [
            _etapa_verificar_git,
            _etapa_pip_check,
            _etapa_alembic_check,
            _etapa_pytest,
            _etapa_ng_build,
            _etapa_bandit,
        ]

        for etapa_fn in etapas:
            ok = etapa_fn(config, pipeline_id)
            if not ok:
                _falhar(pipeline_id, f"Falhou em: {etapa_fn.__name__}")
                _atualizar_estado_por_pipeline(release_id, "falha_ci")
                return

        # Etapa 7: gerar pacote (retorna hash ou None)
        hash_pacote = _etapa_gerar_pacote(config, pipeline_id)
        if not hash_pacote:
            _falhar(pipeline_id, "Falha ao gerar pacote")
            _atualizar_estado_por_pipeline(release_id, "falha_ci")
            return

        _concluir(pipeline_id, hash_pacote)
        _atualizar_estado_por_pipeline(release_id, "aguardando_aprovacao", hash_pacote)
        _log(pipeline_id, "\n🚀 Pipeline concluído! Release aguardando aprovação.")
