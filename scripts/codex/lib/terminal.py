"""
===============================================================================
ARQUIVO: terminal.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Interface de usuário do instalador no terminal, usando a biblioteca Rich.

RESUMO TÉCNICO:
Funções para exibir o cabeçalho, status das etapas, progresso, logs e erros
no terminal de forma visualmente clara. Usa Rich para formatação rica.
Também fornece funções para coletar inputs do usuário com validação.

NEGÓCIO:
Dá ao técnico que roda o instalador uma experiência clara e informativa,
mostrando exatamente o que está acontecendo e o que precisa ser configurado.

CONTEXTO NO SISTEMA:
Importado pelo orquestrador (principal.py) e pelas etapas que precisam
exibir progresso ou coletar configurações do usuário.
===============================================================================
"""

from typing import Optional

from rich.console import Console
from rich.panel import Panel
from rich.prompt import Confirm, Prompt
from rich.style import Style
from rich.table import Table
from rich.text import Text

from ..configuracao import VERSAO
from .seguranca import mascarar

# Console único — toda saída passa por aqui
console = Console()


# ---------------------------------------------------------------------------
# Cabeçalho
# ---------------------------------------------------------------------------

def exibir_cabecalho() -> None:
    """Exibe o cabeçalho do instalador."""
    console.print()
    console.print(Panel(
        f"[bold blue]SGI-SPI Installer[/bold blue] [dim](Codex v{VERSAO})[/dim]\n"
        "[dim]Sistema de Gestão Integrado — SPI/SP[/dim]",
        style="blue",
        expand=False,
    ))
    console.print()


# ---------------------------------------------------------------------------
# Status das etapas
# ---------------------------------------------------------------------------

def exibir_status_etapas(etapas: list[tuple[int, str, str, str]]) -> None:
    """
    Exibe a tabela de status das etapas.
    Recebe lista de (numero, nome_interno, titulo, estado).
    """
    tabela = Table(show_header=False, box=None, padding=(0, 1))
    tabela.add_column(width=4)
    tabela.add_column(width=30)
    tabela.add_column()

    for num, _nome, titulo, estado in etapas:
        icone, cor = _icone_estado(estado)
        tabela.add_row(
            f"[dim][{num}/9][/dim]",
            titulo,
            f"[{cor}]{icone}[/{cor}]",
        )

    console.print(tabela)
    console.print()


def _icone_estado(estado: str) -> tuple[str, str]:
    """Retorna (ícone, cor) para cada estado."""
    return {
        "pendente":      ("○ pendente",        "dim"),
        "em_andamento":  ("◌ executando...",   "yellow"),
        "concluido":     ("✓ concluído",        "green"),
        "erro":          ("✗ erro",             "red bold"),
    }.get(estado, ("? desconhecido", "dim"))


# ---------------------------------------------------------------------------
# Mensagens durante execução
# ---------------------------------------------------------------------------

def etapa_inicio(numero: int, titulo: str) -> None:
    console.rule(f"[bold][{numero}/9] {titulo}[/bold]")


def etapa_concluida(titulo: str) -> None:
    console.print(f"  [green]✓[/green] {titulo} concluído")
    console.print()


def etapa_ja_concluida(titulo: str) -> None:
    console.print(f"  [dim]✓ {titulo} — já concluído, pulando[/dim]")


def etapa_erro(titulo: str, mensagem: str) -> None:
    console.print()
    console.print(Panel(
        f"[bold red]✗ Falha em:[/bold red] {titulo}\n\n"
        f"[red]{mascarar(mensagem[:500])}[/red]\n\n"
        "[dim]Corrija o problema e execute o instalador novamente.[/dim]",
        title="[red]ERRO[/red]",
        style="red",
    ))


def log(mensagem: str) -> None:
    """Exibe uma linha de log (mascarando credenciais)."""
    console.print(f"  [dim]{mascarar(mensagem)}[/dim]")


def ok(mensagem: str) -> None:
    """Exibe uma linha de sucesso."""
    console.print(f"  [green]✓[/green] {mensagem}")


def aviso(mensagem: str) -> None:
    """Exibe um aviso amarelo."""
    console.print(f"  [yellow]⚠[/yellow]  {mensagem}")


def info(mensagem: str) -> None:
    """Exibe uma informação."""
    console.print(f"  [blue]ℹ[/blue] {mensagem}")


# ---------------------------------------------------------------------------
# Coleta de configuração do usuário
# ---------------------------------------------------------------------------

def perguntar(
    pergunta: str,
    *,
    padrao: Optional[str] = None,
    obrigatorio: bool = True,
    senha: bool = False,
) -> str:
    """
    Coleta uma resposta do usuário no terminal.
    Se senha=True, oculta a digitação.
    Quando stdin não é TTY (modo não-interativo), retorna o padrão sem prompt.
    """
    import sys

    # Modo não-interativo: retorna padrão sem prompt
    if not sys.stdin.isatty():
        if padrao is not None:
            return padrao
        if not obrigatorio:
            return ""
        raise RuntimeError(
            f"Campo obrigatório '{pergunta}' sem valor padrão em modo não-interativo. "
            "Pré-seede o estado em /var/lib/sgi-codex/estado.json."
        )

    while True:
        if senha:
            import getpass
            valor = getpass.getpass(f"  {pergunta}: ")
        else:
            dica = f" [dim](padrão: {padrao})[/dim]" if padrao else ""
            valor = Prompt.ask(f"  {pergunta}{dica}", console=console, default=padrao or "")

        if valor:
            return valor
        if not obrigatorio and padrao is not None:
            return padrao
        console.print("  [red]Valor obrigatório. Tente novamente.[/red]")


def confirmar(pergunta: str, padrao: bool = False) -> bool:
    """Pede confirmação sim/não. Em modo não-interativo, usa o padrão."""
    import sys
    if not sys.stdin.isatty():
        return padrao
    return Confirm.ask(f"  {pergunta}", default=padrao, console=console)


def escolher_modo() -> str:
    """
    Pede ao usuário para escolher entre produção e homologação.
    Retorna 'producao' ou 'homologacao'.
    Em modo não-interativo, retorna 'producao' por padrão.
    """
    import sys
    if not sys.stdin.isatty():
        return "producao"

    console.print()
    console.print("  Qual é o tipo de ambiente?")
    console.print("  [bold]1[/bold] — Produção  [dim](clona o código do GitHub)[/dim]")
    console.print("  [bold]2[/bold] — Homologação  [dim](copia código e banco do servidor de produção)[/dim]")
    console.print()

    while True:
        resp = Prompt.ask("  Opção", choices=["1", "2"], console=console)
        if resp == "1":
            return "producao"
        return "homologacao"


def separador(titulo: str = "") -> None:
    if titulo:
        console.rule(f"[dim]{titulo}[/dim]")
    else:
        console.rule()


def nova_linha() -> None:
    console.print()
