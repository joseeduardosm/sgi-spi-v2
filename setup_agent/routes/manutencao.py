"""
===============================================================================
ARQUIVO: routes/manutencao.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Endpoint público de status de manutenção — acessível sem autenticação.

RESUMO TÉCNICO:
GET /status — retorna se o sistema está em manutenção e o progresso (%).
Este endpoint é chamado pela página nginx/manutencao.html via polling enquanto
o SGI está indisponível. Não exige autenticação pois é a única forma do usuário
final saber quando o sistema volta.

FINALIDADE DE NEGÓCIO:
Durante um deploy ou rollback, os usuários veem a página de manutenção do nginx.
Essa página faz polling neste endpoint para exibir o progresso e anunciar
automaticamente quando o sistema voltou.

CONTEXTO NO SISTEMA:
Registrado em main.py sem autenticação. Lê apenas arquivos locais (lock file e
o banco SQLite para progresso). Não aceita entrada do usuário.
===============================================================================
"""

from pathlib import Path

from fastapi import APIRouter

from setup_agent.configuracao import obter_configuracao
from setup_agent.services.svc_ops import Operacao, executar

roteador = APIRouter(prefix="", tags=["Status público"])


@roteador.get("/status")
def status_manutencao():
    """Estado atual do sistema para a página de manutenção.

    Retorna:
    - em_manutencao: bool — se o lock file existe
    - progresso: int (0–100) — percentual de conclusão do deploy em andamento
    - mensagem: str — descrição legível do que está acontecendo
    """
    resultado = executar(Operacao.STATUS_MANUTENCAO)
    em_manutencao = resultado.dados.get("em_manutencao", False) if resultado.dados else False

    # Progresso é lido do arquivo de progresso (criado pelo Release Engine)
    config = obter_configuracao()
    progresso_path = config.projeto_path / "dados" / "setup" / "progresso.txt"
    progresso = 0
    mensagem = "Sistema em manutenção para atualização"

    if progresso_path.exists():
        try:
            conteudo = progresso_path.read_text().strip().split("\n")
            # Formato: primeira linha = número (0-100), segunda linha = mensagem
            progresso = int(conteudo[0]) if conteudo else 0
            mensagem = conteudo[1] if len(conteudo) > 1 else mensagem
        except (ValueError, IndexError, OSError):
            pass

    return {
        "em_manutencao": em_manutencao,
        "progresso": progresso,
        "mensagem": mensagem,
        "sistema": "SGI SPI",
    }


@roteador.get("/saude")
def saude():
    """Health check do Setup Agent (sempre retorna 200 se o agente estiver up)."""
    return {"status": "ok", "agente": "sgi-setup-agent"}
