"""
===============================================================================
ARQUIVO: services/svc_banco.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Sincronização do banco de dados de produção para a homologação (Fase 7).

RESUMO TÉCNICO:
Executa em background thread com 7 etapas, log acumulado em SincronizacaoBanco
(sobrevive à reinicialização). Disponível SOMENTE em ambiente de homologação
(MODO_HOMOLOGACAO=true no .env do SGI). Nunca sobrescreve setup.db.

Etapas:
  1. verificar_ambiente   — rejeita se não for homologação
  2. ler_config_remota    — obtém a URL do banco do servidor parceiro via SSH cat
  3. dump_remoto          — pg_dump no servidor de prod transmitido via pipe SSH
  4. backup_local         — pg_dump do banco atual do homolog (ponto de rollback)
  5. restore              — pg_restore no banco do homolog
  6. limpar_pos_restore   — zera tokens/sessões voláteis; garante MODO_HOMOLOGACAO=true
  7. reiniciar_sgi        — systemctl restart sgi-spi-api para carregar dados novos

Garantias:
  - setup.db nunca é tocado (banco separado)
  - Apenas um sync roda por vez (_lock_sync threading.Lock)
  - Rejeitado se o parceiro encontrado não tiver modo='producao'
  - Logs persistem em SincronizacaoBanco mesmo se o servidor reiniciar

CONTEXTO NO SISTEMA:
Chamado por routes/banco.py. Não pode ser acionado de prod (verificação de MODO).
===============================================================================
"""

import subprocess
import threading
from datetime import datetime
from pathlib import Path

from setup_agent.banco import obter_sessao_sincrona
from setup_agent.configuracao import obter_configuracao
from setup_agent.models.banco import SincronizacaoBanco
from setup_agent.models.ambiente import ServidorParceiro

_lock_sync = threading.Lock()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _log(sync_id: int, mensagem: str) -> None:
    """Acumula uma linha de log em SincronizacaoBanco."""
    with obter_sessao_sincrona() as s:
        sync = s.get(SincronizacaoBanco, sync_id)
        if sync:
            sync.log = (sync.log or "") + mensagem + "\n"
            s.commit()


def _estado(sync_id: int, estado: str) -> None:
    with obter_sessao_sincrona() as s:
        sync = s.get(SincronizacaoBanco, sync_id)
        if sync:
            sync.estado = estado
            if estado in ("concluida", "falhou"):
                sync.concluida_em = datetime.utcnow()
            s.commit()


def _run(cmd: list[str], timeout: int = 60) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr).strip()
    except subprocess.TimeoutExpired:
        return 1, "Timeout"
    except Exception as e:
        return 1, str(e)


def _run_piped(cmd_ssh: list[str], dest_path: Path, timeout: int = 600) -> tuple[int, str]:
    """Executa comando SSH e redireciona stdout para um arquivo local (pg_dump remoto)."""
    try:
        with open(dest_path, "wb") as f:
            r = subprocess.run(cmd_ssh, stdout=f, stderr=subprocess.PIPE, timeout=timeout)
        return r.returncode, r.stderr.decode(errors="replace").strip()
    except subprocess.TimeoutExpired:
        return 1, "Timeout no dump remoto"
    except Exception as e:
        return 1, str(e)


def _ssh_cat(ip: str, usuario: str, remote_path: str) -> str | None:
    """Lê um arquivo remoto via SSH (somente leitura — servidor 10.23.1.220 nunca tocado)."""
    code, out = _run([
        "ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
        "-o", "StrictHostKeyChecking=accept-new",
        f"{usuario}@{ip}",
        f"cat {remote_path}",
    ])
    return out if code == 0 else None


def _extrair_url_banco(env_conteudo: str) -> str | None:
    for linha in env_conteudo.splitlines():
        if linha.startswith("URL_BANCO_DADOS="):
            return linha.split("=", 1)[1].strip().strip('"').strip("'")
    return None


def _url_para_pgdump_args(db_url: str) -> dict:
    from urllib.parse import urlparse
    u = urlparse(db_url)
    return {
        "host": u.hostname or "localhost",
        "port": str(u.port or 5432),
        "user": u.username or "",
        "dbname": u.path.lstrip("/"),
        "password": u.password or "",
    }


# ---------------------------------------------------------------------------
# Verificações públicas
# ---------------------------------------------------------------------------

def ambiente_e_homologacao() -> bool:
    """Verifica se o SGI local está configurado como homologação."""
    config = obter_configuracao()
    env_path = config.projeto_path / "backend" / ".env"
    if not env_path.exists():
        return False
    for linha in env_path.read_text().splitlines():
        if linha.startswith("MODO_HOMOLOGACAO="):
            valor = linha.split("=", 1)[1].strip().strip('"').strip("'")
            return valor.lower() in ("true", "1", "yes")
    return False


def listar_sincronizacoes(limite: int = 20) -> list[dict]:
    with obter_sessao_sincrona() as s:
        rows = (
            s.query(SincronizacaoBanco)
            .order_by(SincronizacaoBanco.id.desc())
            .limit(limite)
            .all()
        )
        return [
            {
                "id": r.id,
                "parceiro_id": r.parceiro_id,
                "parceiro_nome": r.parceiro_nome,
                "estado": r.estado,
                "iniciada_em": r.iniciada_em.isoformat() if r.iniciada_em else None,
                "concluida_em": r.concluida_em.isoformat() if r.concluida_em else None,
                "iniciada_por": r.iniciada_por,
            }
            for r in rows
        ]


def obter_sincronizacao(sync_id: int) -> dict | None:
    with obter_sessao_sincrona() as s:
        r = s.get(SincronizacaoBanco, sync_id)
        if not r:
            return None
        return {
            "id": r.id,
            "parceiro_id": r.parceiro_id,
            "parceiro_nome": r.parceiro_nome,
            "estado": r.estado,
            "log": r.log,
            "iniciada_em": r.iniciada_em.isoformat() if r.iniciada_em else None,
            "concluida_em": r.concluida_em.isoformat() if r.concluida_em else None,
            "iniciada_por": r.iniciada_por,
        }


# ---------------------------------------------------------------------------
# Sincronização
# ---------------------------------------------------------------------------

def iniciar_sincronizacao(parceiro_id: int, iniciada_por: str) -> int:
    """Cria o registro e inicia a sync em background. Retorna sync_id para polling."""
    if _lock_sync.locked():
        raise RuntimeError("Já existe uma sincronização em andamento.")

    if not ambiente_e_homologacao():
        raise PermissionError(
            "Sincronização só pode ser iniciada em ambiente de homologação "
            "(MODO_HOMOLOGACAO=true). Esta instância parece ser de produção."
        )

    with obter_sessao_sincrona() as s:
        parceiro = s.get(ServidorParceiro, parceiro_id)
        if not parceiro:
            raise ValueError(f"Parceiro {parceiro_id} não encontrado.")
        if not parceiro.ativo:
            raise ValueError("Parceiro inativo.")
        if parceiro.modo != "producao":
            raise ValueError(
                f"O parceiro '{parceiro.nome}' não está configurado como produção "
                f"(modo atual: {parceiro.modo}). Apenas servidores de produção podem ser fonte."
            )
        sync = SincronizacaoBanco(
            parceiro_id=parceiro_id,
            parceiro_nome=parceiro.nome,
            estado="em_andamento",
            iniciada_por=iniciada_por,
        )
        s.add(sync)
        s.commit()
        sync_id = sync.id

    t = threading.Thread(target=_executar_sync, args=(sync_id, parceiro_id), daemon=True)
    t.start()
    return sync_id


def _executar_sync(sync_id: int, parceiro_id: int) -> None:
    """7 etapas de sincronização. Roda em background thread."""
    with _lock_sync:
        config = obter_configuracao()
        backups_dir = config.data_path / "backups"
        backups_dir.mkdir(parents=True, exist_ok=True)

        dump_remoto_path = backups_dir / f"sync-{sync_id}-remoto.dump"
        dump_local_path = backups_dir / f"sync-{sync_id}-local-pre.dump"

        try:
            # 1. Verificar ambiente
            _log(sync_id, "=== ETAPA 1: Verificar ambiente ===")
            if not ambiente_e_homologacao():
                raise PermissionError("MODO_HOMOLOGACAO não está ativo. Abortando.")
            _log(sync_id, "✅ Ambiente de homologação confirmado")

            # 2. Ler configuração remota via SSH (somente leitura)
            _log(sync_id, "\n=== ETAPA 2: Ler configuração remota ===")
            with obter_sessao_sincrona() as s:
                parceiro = s.get(ServidorParceiro, parceiro_id)
                ip = parceiro.ip
                usuario = parceiro.usuario_ssh
                path_remoto = parceiro.path_projeto

            env_remoto = _ssh_cat(ip, usuario, f"{path_remoto}/backend/.env")
            if not env_remoto:
                raise RuntimeError(f"Não foi possível ler o .env remoto de {ip}. Verifique SSH.")

            db_url_remota = _extrair_url_banco(env_remoto)
            if not db_url_remota:
                raise RuntimeError("URL_BANCO_DADOS não encontrada no .env remoto.")
            pg = _url_para_pgdump_args(db_url_remota)
            _log(sync_id, f"✅ DB remoto: {pg['dbname']} em {pg['host']}:{pg['port']}")

            # 3. pg_dump remoto (via pipe SSH → arquivo local)
            _log(sync_id, "\n=== ETAPA 3: Dump remoto (prod) ===")
            cmd_dump = [
                "ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15",
                "-o", "StrictHostKeyChecking=accept-new",
                f"{usuario}@{ip}",
                (
                    f"PGPASSWORD='{pg['password']}' pg_dump "
                    f"-h {pg['host']} -p {pg['port']} -U {pg['user']} "
                    f"-d {pg['dbname']} --format=custom --no-password"
                ),
            ]
            code, err = _run_piped(cmd_dump, dump_remoto_path, timeout=600)
            if code != 0 or not dump_remoto_path.exists() or dump_remoto_path.stat().st_size < 1024:
                raise RuntimeError(f"pg_dump remoto falhou: {err[:300]}")
            tamanho_mb = round(dump_remoto_path.stat().st_size / 1024 / 1024, 2)
            _log(sync_id, f"✅ Dump recebido: {tamanho_mb} MB")

            # 4. Backup do banco local (ponto de rollback)
            _log(sync_id, "\n=== ETAPA 4: Backup local (homolog antes do restore) ===")
            env_local_path = config.projeto_path / "backend" / ".env"
            db_url_local = None
            if env_local_path.exists():
                db_url_local = _extrair_url_banco(env_local_path.read_text())
            if db_url_local:
                pg_local = _url_para_pgdump_args(db_url_local)
                import os
                env_pg = {**os.environ, "PGPASSWORD": pg_local["password"]}
                r = subprocess.run([
                    "pg_dump",
                    f"--host={pg_local['host']}", f"--port={pg_local['port']}",
                    f"--username={pg_local['user']}", f"--dbname={pg_local['dbname']}",
                    "--format=custom", f"--file={dump_local_path}",
                ], capture_output=True, text=True, timeout=300, env=env_pg)
                if r.returncode == 0:
                    _log(sync_id, f"✅ Backup local salvo: {dump_local_path.name}")
                else:
                    _log(sync_id, f"⚠ Backup local falhou: {r.stderr[:200]} — continuando")
            else:
                _log(sync_id, "⚠ URL_BANCO_DADOS local não encontrada — backup ignorado")

            # 5. pg_restore no banco do homolog
            _log(sync_id, "\n=== ETAPA 5: Restore no homolog ===")
            if not db_url_local:
                raise RuntimeError("Sem URL do banco local — não posso fazer o restore.")
            pg_local = _url_para_pgdump_args(db_url_local)
            import os
            env_pg = {**os.environ, "PGPASSWORD": pg_local["password"]}

            # Para o SGI antes do restore para evitar conexões abertas
            _run(["sudo", "systemctl", "stop", "sgi-spi-api"], timeout=30)
            _log(sync_id, "  SGI parado para evitar conexões ativas")

            r = subprocess.run([
                "pg_restore",
                f"--host={pg_local['host']}", f"--port={pg_local['port']}",
                f"--username={pg_local['user']}", f"--dbname={pg_local['dbname']}",
                "--clean", "--if-exists",
                str(dump_remoto_path),
            ], capture_output=True, text=True, timeout=600, env=env_pg)
            if r.returncode != 0:
                _log(sync_id, f"  ⚠ pg_restore: {r.stderr[:300]}")
                # pg_restore retorna 1 mesmo com avisos menores — verificamos se há erros fatais
                if "FATAL" in r.stderr or "ERROR:" in r.stderr.upper():
                    raise RuntimeError(f"pg_restore com erros fatais: {r.stderr[:200]}")
            _log(sync_id, "✅ Restore concluído")

            # 6. Limpeza pós-restore
            _log(sync_id, "\n=== ETAPA 6: Limpeza pós-restore ===")
            _limpar_pos_restore(sync_id, pg_local, env_pg, config)

            # 7. Reinicia o SGI
            _log(sync_id, "\n=== ETAPA 7: Reiniciar SGI ===")
            code_restart, out_restart = _run(["sudo", "systemctl", "restart", "sgi-spi-api"], timeout=30)
            if code_restart == 0:
                _log(sync_id, "✅ SGI reiniciado com dados de produção")
            else:
                _log(sync_id, f"⚠ Falha no restart: {out_restart}")

            # Limpa dump remoto (já aplicado)
            dump_remoto_path.unlink(missing_ok=True)

            _log(sync_id, "\n🎉 Sincronização concluída. Banco do homolog atualizado com dados de produção.")
            _estado(sync_id, "concluida")

        except Exception as e:
            _log(sync_id, f"\n❌ Erro: {e}")
            # Tenta garantir que o SGI suba de volta mesmo após erro
            _run(["sudo", "systemctl", "start", "sgi-spi-api"], timeout=30)
            _estado(sync_id, "falhou")


def _limpar_pos_restore(sync_id: int, pg_local: dict, env_pg: dict, config) -> None:
    """Remove dados voláteis incompatíveis com homologação e garante os flags corretos."""
    import os

    # Conecta ao banco local via psql para executar limpeza
    def _psql(sql: str) -> tuple[int, str]:
        return _run([
            "psql",
            f"--host={pg_local['host']}", f"--port={pg_local['port']}",
            f"--username={pg_local['user']}", f"--dbname={pg_local['dbname']}",
            "--command", sql, "--tuples-only",
        ])

    # Invalida todos os tokens JWT existentes trocando o segredo
    # (os tokens são stateless — não há tabela de sessão; a troca do segredo invalida todos)
    env_path = config.projeto_path / "backend" / ".env"
    if env_path.exists():
        import secrets
        novo_segredo = secrets.token_hex(32)
        linhas = env_path.read_text().splitlines()
        novas = []
        trocou = False
        for linha in linhas:
            if linha.startswith("CHAVE_SECRETA_JWT="):
                novas.append(f"CHAVE_SECRETA_JWT={novo_segredo}")
                trocou = True
            else:
                novas.append(linha)
        if not trocou:
            novas.append(f"CHAVE_SECRETA_JWT={novo_segredo}")
        env_path.write_text("\n".join(novas) + "\n")
        _log(sync_id, "✅ CHAVE_SECRETA_JWT rotacionada — todos os tokens existentes invalidados")

    # Garante MODO_HOMOLOGACAO=true no .env
    if env_path.exists():
        linhas = env_path.read_text().splitlines()
        novas = []
        trocou = False
        for linha in linhas:
            if linha.startswith("MODO_HOMOLOGACAO="):
                novas.append("MODO_HOMOLOGACAO=true")
                trocou = True
            else:
                novas.append(linha)
        if not trocou:
            novas.append("MODO_HOMOLOGACAO=true")
        env_path.write_text("\n".join(novas) + "\n")
        _log(sync_id, "✅ MODO_HOMOLOGACAO=true garantido no .env")

    # Limpa tokens de redefinição de senha (se existir a tabela)
    code, _ = _psql("SELECT 1 FROM information_schema.tables WHERE table_name='token_redefinicao_senha'")
    if code == 0:
        _psql("DELETE FROM token_redefinicao_senha")
        _log(sync_id, "✅ Tokens de redefinição de senha removidos")

    _log(sync_id, "✅ Limpeza pós-restore concluída")
