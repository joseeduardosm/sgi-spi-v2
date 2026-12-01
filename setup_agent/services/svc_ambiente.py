"""
===============================================================================
ARQUIVO: services/svc_ambiente.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Gestão de ambientes (prod ↔ homolog): registro de servidores parceiros,
teste de conectividade SSH e alteração de parâmetros no backend/.env com
reinício automático do SGI.

RESUMO TÉCNICO:
- Lê e escreve campos seguros do backend/.env (nunca expõe senhas/chaves)
- Campos permitidos: MODO_HOMOLOGACAO, ATUALIZACAO_RAMO, URL_PUBLICA, AMBIENTE
- Reinicia sgi-spi-api via sudo systemctl após qualquer alteração no .env
- Teste SSH: ssh -o BatchMode=yes -o ConnectTimeout=5 (sem shell arbitrário)
- Servidores parceiros persistidos em setup.db (ServidorParceiro)

CONTEXTO NO SISTEMA:
Chamado por routes/ambiente.py. Requer que o usuário do Setup Agent tenha
permissão sudo para "systemctl restart sgi-spi-api" (já configurado no sudoers).
===============================================================================
"""

import subprocess
from datetime import datetime, timezone
from pathlib import Path

from setup_agent.banco import obter_sessao_sincrona
from setup_agent.configuracao import obter_configuracao
from setup_agent.models.ambiente import ServidorParceiro

# Apenas esses campos podem ser lidos/escritos via API (nunca senhas ou chaves)
_CAMPOS_PERMITIDOS = {
    "MODO_HOMOLOGACAO",
    "ATUALIZACAO_RAMO",
    "URL_PUBLICA",
    "AMBIENTE",
}


# ---------------------------------------------------------------------------
# Leitura e escrita do backend/.env
# ---------------------------------------------------------------------------

def _env_path() -> Path:
    return Path(obter_configuracao().projeto_path) / "backend" / ".env"


def ler_configuracao_sgi() -> dict[str, str]:
    """Lê os campos permitidos do backend/.env. Nunca retorna senhas ou chaves."""
    env = _env_path()
    if not env.exists():
        return {}
    resultado: dict[str, str] = {}
    for linha in env.read_text().splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#"):
            continue
        if "=" not in linha:
            continue
        chave, _, valor = linha.partition("=")
        if chave in _CAMPOS_PERMITIDOS:
            resultado[chave] = valor
    return resultado


def salvar_campo_env(chave: str, valor: str):
    """Atualiza um campo no backend/.env e reinicia o SGI.

    Lança ValueError se o campo não for permitido.
    Lança FileNotFoundError se .env não existir.
    """
    if chave not in _CAMPOS_PERMITIDOS:
        raise ValueError(f"Campo não permitido: {chave}. Permitidos: {sorted(_CAMPOS_PERMITIDOS)}")

    env = _env_path()
    if not env.exists():
        raise FileNotFoundError(f"backend/.env não encontrado em {env}")

    linhas = env.read_text().splitlines(keepends=True)
    encontrado = False
    novas: list[str] = []
    for linha in linhas:
        if linha.startswith(f"{chave}=") or linha.startswith(f"{chave} ="):
            novas.append(f"{chave}={valor}\n")
            encontrado = True
        else:
            novas.append(linha)
    if not encontrado:
        novas.append(f"{chave}={valor}\n")

    env.write_text("".join(novas))
    _reiniciar_sgi()


def _reiniciar_sgi():
    """Reinicia o serviço sgi-spi-api via sudo systemctl."""
    subprocess.run(
        ["sudo", "systemctl", "restart", "sgi-spi-api"],
        capture_output=True,
        timeout=30,
    )


# ---------------------------------------------------------------------------
# Servidores parceiros (setup.db)
# ---------------------------------------------------------------------------

def listar_servidores() -> list[dict]:
    with obter_sessao_sincrona() as db:
        servidores = db.query(ServidorParceiro).filter_by(ativo=True).all()
        return [_serializar(s) for s in servidores]


def registrar_servidor(dados: dict) -> dict:
    with obter_sessao_sincrona() as db:
        novo = ServidorParceiro(
            nome=dados["nome"],
            ip=dados["ip"],
            usuario_ssh=dados["usuario_ssh"],
            path_projeto=dados.get("path_projeto", "/home/administrador/projeto"),
            path_vault=dados.get("path_vault", "/home/administrador/vault"),
            modo=dados.get("modo", "homologacao"),
        )
        db.add(novo)
        db.commit()
        db.refresh(novo)
        return _serializar(novo)


def remover_servidor(id: int):
    with obter_sessao_sincrona() as db:
        s = db.get(ServidorParceiro, id)
        if not s:
            raise ValueError(f"Servidor {id} não encontrado")
        s.ativo = False
        db.commit()


def verificar_ssh(id: int) -> dict:
    """Testa conectividade SSH com o servidor parceiro.

    Usa ssh -o BatchMode=yes para nunca pedir senha interativa.
    Requer que a chave SSH do usuário já esteja no authorized_keys do parceiro.
    """
    with obter_sessao_sincrona() as db:
        s = db.get(ServidorParceiro, id)
        if not s:
            raise ValueError(f"Servidor {id} não encontrado")

        resultado = subprocess.run(
            [
                "ssh",
                "-o", "BatchMode=yes",
                "-o", "ConnectTimeout=5",
                "-o", "StrictHostKeyChecking=accept-new",
                f"{s.usuario_ssh}@{s.ip}",
                "echo ok",
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )

        ok = resultado.returncode == 0 and "ok" in resultado.stdout
        s.estado_ssh = "ok" if ok else "erro"
        s.mensagem_ssh = (resultado.stdout + resultado.stderr).strip()[:512]
        s.verificado_em = datetime.now(timezone.utc)
        db.commit()
        return {"ok": ok, "mensagem": s.mensagem_ssh, "verificado_em": s.verificado_em.isoformat()}


def _serializar(s: ServidorParceiro) -> dict:
    return {
        "id": s.id,
        "nome": s.nome,
        "ip": s.ip,
        "usuario_ssh": s.usuario_ssh,
        "path_projeto": s.path_projeto,
        "path_vault": s.path_vault,
        "modo": s.modo,
        "estado_ssh": s.estado_ssh,
        "mensagem_ssh": s.mensagem_ssh,
        "verificado_em": s.verificado_em.isoformat() if s.verificado_em else None,
    }
