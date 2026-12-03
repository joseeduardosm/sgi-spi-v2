"""
===============================================================================
ARQUIVO: principal.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Orquestrador do instalador Codex — ponto de entrada Python após o bootstrap.

RESUMO TÉCNICO:
Lê o estado persistido em /var/lib/sgi-codex/estado.json, determina o modo
(produção/homologação), instancia as 9 etapas em ordem e executa cada uma.
Etapas já concluídas são puladas. Em caso de falha, exibe a mensagem e sai
com código 1 (para o bash bootstrap registrar o erro).

NEGÓCIO:
Interface de linha de comando do instalador. Aceita os argumentos:
  --reset         : Reseta o estado inteiro (força reinstalação completa)
  --reset-etapa N : Reseta uma etapa específica para re-executar
  --status        : Exibe o status atual de todas as etapas e sai
  --producao      : Força modo produção sem perguntar
  --homologacao   : Força modo homologação sem perguntar

CONTEXTO NO SISTEMA:
Executado pelo instalar-com-codex.sh via exec "$VENV/bin/python" principal.py.
Nunca deve ser executado diretamente pelo usuário sem o script bash.
===============================================================================
"""

import sys
import argparse
from pathlib import Path

# Ajuste do path para importações relativas funcionarem quando executado diretamente
sys.path.insert(0, str(Path(__file__).parent.parent))

from codex.estado import Estado
from codex.configuracao import DIR_PROJETO_PADRAO, GIT_REPO_PADRAO, GIT_RAMO_PADRAO
from codex.lib import terminal as ui

from codex.etapas.e01_verificacao import E01Verificacao
from codex.etapas.e02_dependencias import E02Dependencias
from codex.etapas.e03_codigo import E03Codigo
from codex.etapas.e04_ambiente import E04Ambiente
from codex.etapas.e05_banco import E05Banco
from codex.etapas.e06_nginx import E06Nginx
from codex.etapas.e07_servicos import E07Servicos
from codex.etapas.e08_integracoes import E08Integracoes
from codex.etapas.e09_finalizar import E09Finalizar


def main() -> int:
    args = _parse_args()
    estado = Estado()

    ui.exibir_cabecalho()

    # ---------------------------------------------------------------------------
    # Comandos de manutenção (não instalam nada)
    # ---------------------------------------------------------------------------

    if args.status:
        _exibir_status(estado)
        return 0

    if args.reset:
        if ui.confirmar("Isso apagará todo o estado da instalação. Confirma?", padrao=False):
            estado.resetar_tudo()
            ui.ok("Estado resetado. Execute novamente para instalar do zero.")
        return 0

    if args.reset_etapa is not None:
        nome_etapa = f"e0{args.reset_etapa}_" + _nome_etapa(args.reset_etapa)
        estado.resetar_etapa(nome_etapa)
        ui.ok(f"Etapa {args.reset_etapa} resetada.")
        return 0

    # ---------------------------------------------------------------------------
    # Configuração inicial (na primeira execução)
    # ---------------------------------------------------------------------------

    if estado.modo is None:
        if args.producao:
            modo = "producao"
        elif args.homologacao:
            modo = "homologacao"
        else:
            modo = ui.escolher_modo()
        estado.modo = modo

        # Em produção, coleta repo/ramo se diferentes do padrão
        if modo == "producao":
            repo = ui.perguntar("Repositório Git", padrao=GIT_REPO_PADRAO, obrigatorio=False)
            ramo = ui.perguntar("Branch", padrao=GIT_RAMO_PADRAO, obrigatorio=False)
            dir_projeto = ui.perguntar("Diretório de instalação", padrao=str(DIR_PROJETO_PADRAO), obrigatorio=False)
            estado.definir_configs({
                "git_repo": repo or GIT_REPO_PADRAO,
                "git_ramo": ramo or GIT_RAMO_PADRAO,
                "dir_projeto": dir_projeto or str(DIR_PROJETO_PADRAO),
            })
        else:
            # Em homologação, o dir_projeto é o mesmo padrão
            estado.definir_config("dir_projeto", str(DIR_PROJETO_PADRAO))

    ui.info(f"Modo: {'Homologação' if estado.modo_homologacao else 'Produção'}")
    ui.info(f"Projeto: {estado.obter_config('dir_projeto') or DIR_PROJETO_PADRAO}")
    ui.nova_linha()

    # ---------------------------------------------------------------------------
    # Execução das etapas em ordem
    # ---------------------------------------------------------------------------

    etapas = [
        E01Verificacao(estado),
        E02Dependencias(estado),
        E03Codigo(estado),
        E04Ambiente(estado),
        E05Banco(estado),
        E06Nginx(estado),
        E07Servicos(estado),
        E08Integracoes(estado),
        E09Finalizar(estado),
    ]

    _exibir_status(estado, etapas)

    for etapa in etapas:
        try:
            etapa.rodar()
        except RuntimeError:
            # A etapa já exibiu o erro — apenas sai com código de falha
            ui.nova_linha()
            ui.info("Execute novamente o instalador para retomar a partir desta etapa.")
            return 1

    # ---------------------------------------------------------------------------
    # Instalação concluída
    # ---------------------------------------------------------------------------

    ui.nova_linha()
    url_publica = estado.obter_config("url_publica") or "https://SERVIDOR"
    ui.console.print(
        f"\n  [bold green]✓ Instalação concluída![/bold green]\n\n"
        f"  Acesse: [bold blue]{url_publica}/portal[/bold blue]\n"
    )

    return 0


def _exibir_status(estado: Estado, etapas: list | None = None) -> None:
    """Exibe a tabela de status das etapas."""
    _mapa_titulos = {
        "e01_verificacao":   "Verificação do sistema",
        "e02_dependencias":  "Dependências do sistema",
        "e03_codigo":        "Código-fonte",
        "e04_ambiente":      "Arquivo de ambiente (.env)",
        "e05_banco":         "Banco de dados (PostgreSQL)",
        "e06_nginx":         "Nginx (proxy reverso + TLS)",
        "e07_servicos":      "Serviços systemd",
        "e08_integracoes":   "Integrações (verificação opcional)",
        "e09_finalizar":     "Build do frontend e verificação final",
    }

    if etapas:
        linhas = [
            (e.numero, e.nome, e.titulo, estado.estado_etapa(e.nome))
            for e in etapas
        ]
    else:
        linhas = [
            (i + 1, nome, _mapa_titulos.get(nome, nome), estado_val)
            for i, (nome, estado_val) in enumerate(estado.resumo().items())
        ]
        if not linhas:
            # Sem estado ainda — mostra todas como pendentes
            linhas = [
                (i + 1, nome, titulo, "pendente")
                for i, (nome, titulo) in enumerate(_mapa_titulos.items())
            ]

    ui.exibir_status_etapas(linhas)


def _nome_etapa(numero: int) -> str:
    """Retorna a parte do nome depois do 'e0N_' para o --reset-etapa."""
    nomes = {
        1: "verificacao",
        2: "dependencias",
        3: "codigo",
        4: "ambiente",
        5: "banco",
        6: "nginx",
        7: "servicos",
        8: "integracoes",
        9: "finalizar",
    }
    return nomes.get(numero, str(numero))


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="SGI-SPI Installer (Codex)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--status", action="store_true", help="Exibe o status das etapas e sai")
    p.add_argument("--reset", action="store_true", help="Reseta todo o estado da instalação")
    p.add_argument("--reset-etapa", type=int, metavar="N", help="Reseta a etapa N para re-executar")
    p.add_argument("--producao", action="store_true", help="Força modo produção")
    p.add_argument("--homologacao", action="store_true", help="Força modo homologação")
    return p.parse_args()


if __name__ == "__main__":
    sys.exit(main())
