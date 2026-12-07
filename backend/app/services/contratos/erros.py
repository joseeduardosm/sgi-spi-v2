"""
===============================================================================
ARQUIVO: erros.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Definir as exceções de regra de negócio (domínio) do módulo de contratos.

RESUMO TÉCNICO:
Os serviços não conhecem HTTP: só levantam estas exceções com uma mensagem
pronta para o usuário. A função `traduzir_erros` (em
`api/routes/contratos/comum.py`) as transforma em 404 (`RegistroNaoEncontrado`),
400 ou 409 (`ErroRegraContrato`) e 403 (`SemPermissaoContrato`).

FINALIDADE DE NEGÓCIO:
Garante que toda regra violada (ex.: valor inválido, registro duplicado,
pessoa fora da equipe do contrato) chegue à tela com uma mensagem clara em
português, em vez de um erro técnico.

CONTEXTO NO SISTEMA:
Usado por todos os serviços em `services/contratos/` e traduzido pelas rotas
de `api/routes/contratos/`. A resposta de erro segue o padrão da API:
`{"detalhe", "codigo"}`.

===============================================================================
"""


class RegistroNaoEncontrado(Exception):
    """O registro pedido não existe (vira 404). `o_que` compõe a mensagem: "Contrato não encontrado."."""

    def __init__(self, o_que: str) -> None:
        """Guarda o nome do registro (ex.: "Contrato") para a rota montar a mensagem."""
        super().__init__(o_que)
        self.o_que = o_que


class ErroRegraContrato(Exception):
    """Regra de negócio violada: 409 quando `conflito` (duplicidade/concorrência), senão 400."""

    def __init__(self, mensagem: str, conflito: bool = False) -> None:
        """`mensagem` vai direto para o usuário; `conflito=True` faz a rota responder 409."""
        super().__init__(mensagem)
        self.conflito = conflito


class FaltaSaldoNotaEmpenho(ErroRegraContrato):
    """As NEs da competência não cobrem o valor e quem fez a ação ainda não deu ciência (vira 409 `saldo_ne_insuficiente`).

    Só na ciência da medição: a tela mostra o alerta, e a ciência repetida com `ciente_falta_saldo` segue (decisão de 2026-12-07).
    """

    def __init__(self, contrato: str, notas: list[str], necessario, disponivel, etapa: str) -> None:
        """Guarda os números do alerta; a mensagem já sai pronta para quem chama a API sem a tela."""
        falta = necessario - disponivel
        self.dados = {"contrato": contrato, "notas": notas, "necessario": f"{necessario:.2f}", "disponivel": f"{disponivel:.2f}",
                      "falta": f"{falta:.2f}", "etapa": etapa}
        super().__init__(
            f"A(s) NE(s) {', '.join(notas)} do contrato {contrato} não tem(êm) saldo livre suficiente para a etapa {etapa}: "
            f"disponível R$ {disponivel:.2f}, necessário R$ {necessario:.2f}, faltam R$ {falta:.2f}. "
            "Para registrar a ciência, assuma a falta de saldo (ciente_falta_saldo) e solicite o reforço do empenho, ou corrija antes.",
            conflito=True,
        )


class MedicaoAcimaDoObjeto(ErroRegraContrato):
    """A medição leva item(ns) acima do total do objeto na vigência e quem dá ciência ainda não assumiu (vira 409 `medicao_acima_do_objeto`).

    Só na ciência da medição; a ciência repetida com `ciente_acima_do_objeto` segue (decisão de 2026-12-07).
    """

    def __init__(self, contrato: str, itens: list[dict]) -> None:
        """Guarda os itens do alerta (item, total, executado, medicao, excesso); a mensagem sai pronta para quem chama a API sem a tela."""
        self.dados = {"contrato": contrato, "itens": itens}
        lista = "; ".join(f"{i['item']} (total {i['total']}, executado {i['executado']}, esta medição {i['medicao']}, excesso {i['excesso']})" for i in itens)
        super().__init__(
            f"A medição do contrato {contrato} passa do total do objeto na vigência: {lista}. "
            "Para registrar a ciência, assuma a responsabilidade (ciente_acima_do_objeto), ou corrija antes.",
            conflito=True,
        )


class SemPermissaoContrato(Exception):
    """Usuário com ACL suficiente, mas sem vínculo com o contrato (vira 403 `acesso_negado`).

    ACL é o controle de acesso por módulo (Leitura, Modificação, Controle total).
    Mesmo com ACL, quem não faz parte da equipe do contrato não pode mexer nele.
    """
