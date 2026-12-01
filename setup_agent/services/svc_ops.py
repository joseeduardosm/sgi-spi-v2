"""
===============================================================================
ARQUIVO: services/svc_ops.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Catálogo tipado de operações que o Setup Agent pode executar.

RESUMO TÉCNICO:
Cada operação é uma função Python nomeada registrada aqui. Nenhuma operação
aceita comandos arbitrários de shell: os parâmetros são tipados, validados e
passados como argumentos para funções predefinidas. O enum Operacao lista
exatamente o que é permitido.

Padrão de execução:
1. A rota recebe a requisição com o nome da operação e os parâmetros
2. Chama `executar(operacao, params)` que valida e despacha
3. O resultado é retornado ao cliente (ou streamado via SSE)

FINALIDADE DE NEGÓCIO:
Garante que o Setup Agent não seja usado como um terminal remoto arbitrário.
Cada operação tem documentação de negócio, permissão e timeout explícitos.

CONTEXTO NO SISTEMA:
Importado pelas rotas de infraestrutura e pelo Release Engine.
===============================================================================
"""

import subprocess
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from setup_agent.configuracao import obter_configuracao


class Operacao(StrEnum):
    """Operações permitidas no Setup Agent.

    Cada valor corresponde a uma função implementada neste módulo.
    Não existe "executar shell arbitrário" — cada operação é explícita.
    """
    # --- Infraestrutura ---
    STATUS_SERVICOS = "status_servicos"          # Lista estado dos serviços systemd do SGI
    REINICIAR_SERVICO = "reiniciar_servico"      # Reinicia um serviço específico
    PARAR_SERVICO = "parar_servico"              # Para um serviço específico
    INICIAR_SERVICO = "iniciar_servico"          # Inicia um serviço específico

    # --- Nginx ---
    LER_CONFIG_NGINX = "ler_config_nginx"        # Lê o arquivo de configuração do nginx
    VALIDAR_CONFIG_NGINX = "validar_config_nginx" # Executa nginx -t
    RECARREGAR_NGINX = "recarregar_nginx"        # Executa systemctl reload nginx

    # --- Git ---
    STATUS_GIT = "status_git"                   # git status nos dois repos
    LOG_GIT = "log_git"                         # Commits recentes

    # --- Banco ---
    CRIAR_BACKUP_BANCO = "criar_backup_banco"   # pg_dump do banco do SGI
    LISTAR_BACKUPS = "listar_backups"           # Lista backups disponíveis

    # --- Setup Agent ---
    VERSAO_AGENTE = "versao_agente"             # Versão atual do agente
    STATUS_MANUTENCAO = "status_manutencao"     # Verifica se manutencao.lock existe


@dataclass
class ResultadoOperacao:
    """Resultado padronizado de uma operação."""
    sucesso: bool
    dados: Any = None          # dados retornados (dict, list, str)
    mensagem: str = ""         # mensagem de sucesso ou erro legível


# ---------------------------------------------------------------------------
# Operações implementadas
# ---------------------------------------------------------------------------

# Serviços systemd pertencentes ao SGI (lista fixa, sem interpolação de entrada do usuário)
SERVICOS_SGI = [
    "sgi-spi-api",
    "sgi-spi-atualizar",
    "nginx",
    "postgresql",
]


def _run(cmd: list[str], timeout: int = 10) -> tuple[int, str, str]:
    """Executa um comando com lista de argumentos (nunca shell=True).

    Retorna (código de saída, stdout, stderr).
    Os comandos são montados internamente — parâmetros do usuário jamais são passados aqui.
    """
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout.strip(), r.stderr.strip()
    except subprocess.TimeoutExpired:
        return 1, "", "Timeout ao executar o comando"
    except FileNotFoundError:
        return 1, "", f"Comando não encontrado: {cmd[0]}"


def op_status_servicos() -> ResultadoOperacao:
    """Lista o estado (active/inactive/failed) de cada serviço do SGI."""
    resultado = {}
    for nome in SERVICOS_SGI:
        codigo, stdout, _ = _run(["systemctl", "is-active", nome])
        resultado[nome] = stdout or ("active" if codigo == 0 else "inactive")
    return ResultadoOperacao(sucesso=True, dados=resultado)


def op_reiniciar_servico(nome_servico: str) -> ResultadoOperacao:
    """Reinicia o serviço informado (apenas serviços da lista fixa permitida)."""
    if nome_servico not in SERVICOS_SGI:
        return ResultadoOperacao(sucesso=False, mensagem=f"Serviço '{nome_servico}' não está na lista de serviços gerenciados")
    codigo, _, stderr = _run(["sudo", "systemctl", "restart", nome_servico], timeout=30)
    if codigo == 0:
        return ResultadoOperacao(sucesso=True, mensagem=f"Serviço {nome_servico} reiniciado")
    return ResultadoOperacao(sucesso=False, mensagem=f"Falha ao reiniciar {nome_servico}: {stderr}")


def op_parar_servico(nome_servico: str) -> ResultadoOperacao:
    """Para o serviço informado (somente serviços da lista permitida, exceto nginx e postgresql)."""
    # Protege nginx e postgresql de serem parados sem confirmação explícita
    if nome_servico not in SERVICOS_SGI or nome_servico in ("nginx", "postgresql"):
        return ResultadoOperacao(sucesso=False, mensagem=f"Serviço '{nome_servico}' não pode ser parado por aqui")
    codigo, _, stderr = _run(["sudo", "systemctl", "stop", nome_servico], timeout=15)
    if codigo == 0:
        return ResultadoOperacao(sucesso=True, mensagem=f"Serviço {nome_servico} parado")
    return ResultadoOperacao(sucesso=False, mensagem=f"Falha ao parar {nome_servico}: {stderr}")


def op_iniciar_servico(nome_servico: str) -> ResultadoOperacao:
    """Inicia o serviço informado (apenas serviços da lista fixa permitida)."""
    if nome_servico not in SERVICOS_SGI:
        return ResultadoOperacao(sucesso=False, mensagem=f"Serviço '{nome_servico}' não está na lista de serviços gerenciados")
    codigo, _, stderr = _run(["sudo", "systemctl", "start", nome_servico], timeout=30)
    if codigo == 0:
        return ResultadoOperacao(sucesso=True, mensagem=f"Serviço {nome_servico} iniciado")
    return ResultadoOperacao(sucesso=False, mensagem=f"Falha ao iniciar {nome_servico}: {stderr}")


def op_validar_config_nginx() -> ResultadoOperacao:
    """Executa nginx -t para validar a configuração atual."""
    codigo, stdout, stderr = _run(["sudo", "nginx", "-t"])
    saida = (stdout + "\n" + stderr).strip()
    return ResultadoOperacao(sucesso=(codigo == 0), dados=saida, mensagem="Configuração válida" if codigo == 0 else "Configuração inválida")


def op_recarregar_nginx() -> ResultadoOperacao:
    """Recarrega a configuração do nginx (nginx -s reload)."""
    codigo, _, stderr = _run(["sudo", "systemctl", "reload", "nginx"], timeout=10)
    if codigo == 0:
        return ResultadoOperacao(sucesso=True, mensagem="Nginx recarregado")
    return ResultadoOperacao(sucesso=False, mensagem=f"Falha ao recarregar nginx: {stderr}")


def op_status_git() -> ResultadoOperacao:
    """Retorna o status git dos dois repositórios (projeto e vault)."""
    config = obter_configuracao()
    resultado = {}
    for nome, path in [("projeto", config.projeto_path), ("vault", config.vault_path)]:
        if Path(path).exists():
            codigo, stdout, _ = _run(["git", "-C", str(path), "status", "--short"])
            commit_code, commit_out, _ = _run(["git", "-C", str(path), "rev-parse", "--short", "HEAD"])
            resultado[nome] = {
                "commit": commit_out if commit_code == 0 else "?",
                "modificacoes": stdout or "(limpo)",
            }
        else:
            resultado[nome] = {"erro": f"Path não encontrado: {path}"}
    return ResultadoOperacao(sucesso=True, dados=resultado)


def op_listar_backups() -> ResultadoOperacao:
    """Lista os backups disponíveis no diretório de dados do agente."""
    config = obter_configuracao()
    backups_dir = config.data_path / "backups"
    if not backups_dir.exists():
        return ResultadoOperacao(sucesso=True, dados=[], mensagem="Nenhum backup ainda")
    arquivos = sorted(backups_dir.glob("*.dump"), key=lambda p: p.stat().st_mtime, reverse=True)
    dados = [{"nome": p.name, "tamanho_mb": round(p.stat().st_size / 1024 / 1024, 2)} for p in arquivos[:20]]
    return ResultadoOperacao(sucesso=True, dados=dados)


def op_status_manutencao() -> ResultadoOperacao:
    """Verifica se o lock de manutenção está ativo."""
    config = obter_configuracao()
    lock = config.projeto_path / "dados" / "setup" / "manutencao.lock"
    ativo = lock.exists()
    return ResultadoOperacao(sucesso=True, dados={"em_manutencao": ativo, "lock_path": str(lock)})


def op_versao_agente() -> ResultadoOperacao:
    """Retorna a versão do Setup Agent (via git describe no repositório do projeto)."""
    config = obter_configuracao()
    codigo, stdout, _ = _run(["git", "-C", str(config.projeto_path), "describe", "--tags", "--always"])
    versao = stdout if codigo == 0 else "desconhecida"
    return ResultadoOperacao(sucesso=True, dados={"versao": versao})


# ---------------------------------------------------------------------------
# Despachante central
# ---------------------------------------------------------------------------

def executar(operacao: Operacao, params: dict[str, Any] | None = None) -> ResultadoOperacao:
    """Despacha a operação solicitada para a função correspondente.

    Recebe o enum da operação e um dicionário de parâmetros opcionais.
    Nunca passa parâmetros não-validados para subprocess.
    """
    params = params or {}

    mapa = {
        Operacao.STATUS_SERVICOS: lambda: op_status_servicos(),
        Operacao.REINICIAR_SERVICO: lambda: op_reiniciar_servico(params.get("nome_servico", "")),
        Operacao.PARAR_SERVICO: lambda: op_parar_servico(params.get("nome_servico", "")),
        Operacao.INICIAR_SERVICO: lambda: op_iniciar_servico(params.get("nome_servico", "")),
        Operacao.LER_CONFIG_NGINX: lambda: ResultadoOperacao(sucesso=False, mensagem="Não implementado na Fase 0"),
        Operacao.VALIDAR_CONFIG_NGINX: lambda: op_validar_config_nginx(),
        Operacao.RECARREGAR_NGINX: lambda: op_recarregar_nginx(),
        Operacao.STATUS_GIT: lambda: op_status_git(),
        Operacao.LOG_GIT: lambda: ResultadoOperacao(sucesso=False, mensagem="Não implementado na Fase 0"),
        Operacao.CRIAR_BACKUP_BANCO: lambda: ResultadoOperacao(sucesso=False, mensagem="Não implementado na Fase 0"),
        Operacao.LISTAR_BACKUPS: lambda: op_listar_backups(),
        Operacao.VERSAO_AGENTE: lambda: op_versao_agente(),
        Operacao.STATUS_MANUTENCAO: lambda: op_status_manutencao(),
    }

    fn = mapa.get(operacao)
    if fn is None:
        return ResultadoOperacao(sucesso=False, mensagem=f"Operação desconhecida: {operacao}")

    try:
        return fn()
    except Exception as exc:
        # Captura exceções inesperadas sem expor detalhes internos ao cliente
        return ResultadoOperacao(sucesso=False, mensagem=f"Erro ao executar operação: {type(exc).__name__}")
