"""
===============================================================================
ARQUIVO: servico_ob_sigeo.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Conferir todo dia no SIGEO se as competências que só esperam a ordem bancária
(OB) já foram pagas e, quando a conferência é exata, concluir a etapa sozinho.
SIGEO é o sistema de execução orçamentária e financeira do Estado; OB é o
documento que efetiva o pagamento à contratada.

RESUMO TÉCNICO:
Para cada competência na etapa "ordem_bancaria" (sem OB juntada) de contrato
com Processo Financeiro preenchido:
1. pega as OBs do mesmo processo (COD_PROCESSO; o contrato pode ter mais de
   um, separados por vírgula), lançadas a partir do início do período e ainda
   não usadas por outra competência;
2. lê o mês pago no texto livre DESCRICAO_DOCUMENTO ("REF NOV/25", "JUL26",
   "SETEMBRO/2026", "REF. 09/2026"...; ver competencia_do_texto). Sem mês
   legível, tenta o número da nota fiscal citado no texto ("NF 1101",
   "NF:4947", "NOTA FISCAL: 1914"; ver notas_do_texto): vale se a nota for de
   uma única competência do contrato (ver _obs_pela_nota);
3. soma as OBs do mês (o pagamento pode vir em partes) e compara com o
   líquido a pagar: notas brutas + despesas variáveis menos as retenções
   conferidas (a OB paga o líquido; os tributos saem em outros documentos).
Igual ao centavo: gera o PDF "Comprovante de pagamento (SIGEO)" no lugar do
PDF da OB, debita as NEs como no lançamento manual e manda o e-mail de
pagamento. Qualquer dúvida (sem mês, valor parcial ou acima, duas
competências do mesmo mês) não conclui e grava o motivo em
ob_sigeo_pendencia, que aparece na etapa, e as OBs candidatas em
ob_sigeo_sugestoes: a equipe junta uma delas com um clique (juntar_sugerida),
sem baixar o PDF. Também cadastra os empenhos do
SIGEO (servico_empenho_sigeo) e sugere processo para contratos sem ele.

FINALIDADE DE NEGÓCIO:
Tira da equipe do contrato o trabalho repetitivo de baixar a OB e juntá-la à
competência, sem risco de concluir errado: sem mês legível no texto nunca
conclui pelo valor, porque contratos de valor fixo repetem o mesmo valor todo
mês; o número da nota fiscal é o que distingue um mês do outro. A
pendência gravada explica ao usuário por que a etapa não andou sozinha.

CONTEXTO NO SISTEMA:
Chamado pela rotina agendada (executar) e pelo botão da tela da execução
(buscar_da_competencia); juntar_sugerida pelo botão "Juntar esta OB". Usa servico_integracao_sigeo (download das análises
OBIEE), servico_competencias (valor_a_pagar, concluir_ordem_bancaria),
servico_anexos (guarda o PDF), documentos.pdf (DocumentoPdf),
servico_notificacoes (e-mail da OB) e os modelos Competencia e Contrato.

===============================================================================
"""

import logging
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.banco import agora_utc, hoje_sao_paulo
from app.models.contratos import Competencia, Contrato
from app.services import servico_anexos
from app.services.contratos.erros import ErroRegraContrato

# Logger próprio da integração: as falhas da rotina aparecem no log do servidor com o nome "sgi_spi.sigeo"
log = logging.getLogger("sgi_spi.sigeo")
ZERO = Decimal(0)
# Tributos retidos na nota fiscal; cada um vira a coluna `retencao_<sigla>` da nota (ver servico_retencao)
TRIBUTOS = ("ir", "inss", "iss", "pis", "cofins", "csll")
# Nomes e siglas dos meses já sem acento (o texto da OB passa por _normalizar antes da busca)
MESES = {"JANEIRO": 1, "FEVEREIRO": 2, "MARCO": 3, "ABRIL": 4, "MAIO": 5, "JUNHO": 6, "JULHO": 7, "AGOSTO": 8, "SETEMBRO": 9, "OUTUBRO": 10,
         "NOVEMBRO": 11, "DEZEMBRO": 12, "JAN": 1, "FEV": 2, "MAR": 3, "ABR": 4, "MAI": 5, "JUN": 6, "JUL": 7, "AGO": 8, "SET": 9, "OUT": 10, "NOV": 11, "DEZ": 12}
# Nome do mês (completo antes da sigla) sem letra colada antes ou depois; ano opcional logo depois (2 ou 4 dígitos). Colado num dia antes
# ("10SET26", "30JAN26") é a data da nota fiscal, não a competência: fica de fora
_MES_NOME = re.compile(r"(?<![A-Z0-9])(" + "|".join(sorted(MESES, key=len, reverse=True)) + r")(?![A-Z])\s*(?:DE\s*)?[/\-. ]?\s*(\d{4}|\d{2})?(?!\d)")
# Sem nome de mês: só número depois de REF/COMP (ex.: "REF. 09/2026", "COMP 9-26"), para não confundir com a data da nota fiscal
_MES_NUMERO = re.compile(r"(?:REF|COMP|COMPET\w*)[^0-9A-Z]{0,4}(\d{1,2})\s*[/\-.]\s*(\d{4}|\d{2})(?!\d)")
# Número da nota fiscal no texto da OB, do jeito que o Financeiro costuma escrever: "NF 1101", "NF:4947", "NF40887", "NF. 2214416",
# "NF- 2.175.970" (com pontos de milhar), "NOTA FISCAL: 1914", "NFCOM 189717", "NFS-E 12". O prefixo não pode estar colado em outra
# palavra (ex.: "CONF 12"); o número com pontos só vale em grupos de 3 dígitos, para não engolir uma data como "05.10.26"
_NOTA_FISCAL = re.compile(r"(?<![A-Z])(?:NOTA\s*FISCAL|NFCOM|NFS-?E|NF-?E|NFS|NF)(?![A-Z])\s*[:.\-]*\s*(?:N[O\u00ba\u00b0]?\s*[:.]?\s*)?"
                          r"(\d{1,3}(?:\.\d{3})+(?![\d.])|\d+)")


def _normalizar(texto: str) -> str:
    """Tira os acentos (NFD + descarta o que não é ASCII) e passa para maiúsculas, para comparar "MARÇO" com "MARCO"."""
    return unicodedata.normalize("NFD", texto or "").encode("ascii", "ignore").decode().upper()


def competencia_do_texto(texto: str, lancamento: date) -> date | None:
    """Mês/ano pago lido do texto livre da OB, ou None (sem mês ou com meses diferentes).

    Ano ausente ou fora de propósito (mais de 1 ano de distância do lançamento, ex.: "AGO/16" lançado em 2026) vira o ano da última ocorrência
    daquele mês até o lançamento ("REF JUL" lançado em agosto/2026 = julho/2026; "REF DEZ" lançado em janeiro/2027 = dezembro/2026).
    """
    t = _normalizar(texto)
    # Primeiro tenta o nome do mês; só se não achar nenhum usa o formato numérico depois de REF/COMP
    achados = [(MESES[m.group(1)], m.group(2)) for m in _MES_NOME.finditer(t)] or [(int(m.group(1)), m.group(2)) for m in _MES_NUMERO.finditer(t)]
    meses = set()
    for mes, ano_texto in achados:
        if not 1 <= mes <= 12:
            continue
        # Ano de 2 dígitos vira 20xx; ano ausente ou distante demais do lançamento é deduzido pelo próprio lançamento
        ano = int(ano_texto) + (2000 if ano_texto and len(ano_texto) == 2 else 0) if ano_texto else None
        if ano is None or abs(ano - lancamento.year) > 1:
            ano = lancamento.year if mes <= lancamento.month else lancamento.year - 1
        meses.add(date(ano, mes, 1))
    # Mais de um mês diferente no texto é ambíguo: devolve None para não concluir errado
    return meses.pop() if len(meses) == 1 else None


def numero_nota(numero: str | None) -> str:
    """Número da nota só com dígitos e sem zeros à esquerda, para comparar "00001133" (cadastro) com "1133" ou "1.133" (texto da OB)."""
    return re.sub(r"\D", "", numero or "").lstrip("0")


def notas_do_texto(texto: str) -> frozenset[str]:
    """Números de nota fiscal citados no texto livre da OB (já normalizados por `numero_nota`); vazio se não houver nenhum."""
    return frozenset(n for n in (numero_nota(m.group(1)) for m in _NOTA_FISCAL.finditer(_normalizar(texto))) if n)


def processo_normalizado(valor: str | None) -> str:
    """Só os dígitos do processo financeiro (o SIGEO usa `20240605988`; o cadastro pode ter pontos ou barras)."""
    return re.sub(r"\D", "", valor or "")


def processos_do_contrato(valor: str | None) -> set[str]:
    """Um contrato pode ter mais de um processo financeiro (ex.: um por exercício): no campo, separados por vírgula, ponto e vírgula ou espaço."""
    return {p for p in (processo_normalizado(parte) for parte in re.split(r"[,;\s]+", valor or "")) if p}


def numero_ob(codigo: str) -> str:
    """`390001000012026OB01893` → `2026OB01893` (forma curta usada nas telas e no e-mail)."""
    m = re.search(r"(\d{4}OB\d+)$", codigo or "")
    return m.group(1) if m else (codigo or "")


# @dataclass gera sozinho o __init__ e o __repr__ a partir dos campos anotados abaixo
@dataclass
class Pagamento:
    """Uma OB do SIGEO já interpretada: código, processo (só dígitos), data, valor, texto livre e o mês pago lido do texto."""
    codigo: str
    processo: str
    lancamento: date
    valor: Decimal
    descricao: str
    competencia: date | None
    # Números de nota fiscal citados no texto (ver notas_do_texto); usados quando o texto não traz o mês
    notas: frozenset[str] = frozenset()

    def como_sugestao(self) -> dict:
        """Forma gravada em `Competencia.ob_sigeo_sugestoes` (só texto, para caber no JSON) e devolvida à tela."""
        return {"codigo": self.codigo, "numero": numero_ob(self.codigo), "lancamento": self.lancamento.isoformat(), "valor": str(self.valor),
                "descricao": self.descricao, "processo": self.processo}

    @classmethod
    def da_sugestao(cls, dados: dict) -> "Pagamento":
        """Reconstrói a OB a partir do que foi gravado em `ob_sigeo_sugestoes`."""
        return cls(dados["codigo"], dados.get("processo", ""), date.fromisoformat(dados["lancamento"]), Decimal(dados["valor"]), dados.get("descricao", ""),
                   None, notas_do_texto(dados.get("descricao", "")))


@dataclass
class Resultado:
    """Resumo de uma rodada de conferência: contagens, competências concluídas, pendências, sugestões e erros.

    `field(default_factory=list)` cria uma lista nova para cada instância (uma lista como valor padrão seria compartilhada).
    """
    verificadas: int = 0
    # Sem OB do mês no SIGEO ainda: é o normal até o pagamento sair (não é pendência)
    aguardando: int = 0
    concluidas: list[dict] = field(default_factory=list)
    pendencias: list[dict] = field(default_factory=list)
    # Contratos com competência esperando OB e sem processo financeiro: o processo que o SIGEO tem para o CNPJ da contratada
    sugestoes_processo: list[dict] = field(default_factory=list)
    erros: list[str] = field(default_factory=list)
    # Resultado do cadastro de empenhos desta rodada (ver `servico_empenho_sigeo.Resultado`)
    empenhos: dict | None = None
    # Competências cuja equipe recebeu agora um aviso de OB nova para conferir (o resumo diário não repete essas)
    avisadas: set = field(default_factory=set)

    def como_dict(self) -> dict:
        """Versão em dicionário, gravada em `ultimo_resultado` da configuração do SIGEO e devolvida pela API."""
        return {"verificadas": self.verificadas, "aguardando": self.aguardando, "concluidas": self.concluidas, "pendencias": self.pendencias,
                "sugestoes_processo": self.sugestoes_processo, "erros": self.erros, "empenhos": self.empenhos}


def pagamentos(linhas: list[dict[str, str]]) -> list[Pagamento]:
    """Converte as linhas da análise em OBs (ignora as que não são OB ou que vêm sem processo, data ou valor)."""
    resultado = []
    for linha in linhas:
        # A análise pode trazer outros documentos; sem a coluna, assume que é OB
        if (linha.get("TIPO_DOCUMENTO") or "OB") != "OB":
            continue
        try:
            lancamento = date.fromisoformat((linha.get("DATA_LANCAMENTO") or "")[:10])
            valor = Decimal(linha.get("VALOR_DOCUMENTO") or "")
        except (ValueError, InvalidOperation):
            continue
        processo = processo_normalizado(linha.get("COD_PROCESSO"))
        if not processo or not linha.get("COD_DOCUMENTO"):
            continue
        descricao = linha.get("DESCRICAO_DOCUMENTO") or ""
        resultado.append(Pagamento(linha["COD_DOCUMENTO"], processo, lancamento, valor, descricao, competencia_do_texto(descricao, lancamento),
                                   notas_do_texto(descricao)))
    return resultado


def liquido_a_pagar(competencia: Competencia) -> Decimal:
    """O que a OB paga: valor a pagar (notas brutas + despesas variáveis) menos as retenções conferidas."""
    # Import dentro da função para evitar import circular entre os serviços de contratos
    from app.services.contratos.servico_competencias import valor_a_pagar

    # Soma, em todas as notas da competência, os seis tributos retidos (campo vazio conta como zero)
    retencoes = sum((getattr(n, f"retencao_{t}") or ZERO for n in competencia.notas_fiscais for t in TRIBUTOS), ZERO)
    return valor_a_pagar(competencia) - retencoes


def _moeda(valor: Decimal) -> str:
    """Formata em reais no padrão brasileiro (R$ 1.234,56), trocando os separadores do formato americano."""
    return "R$ " + f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


# Como a OB foi ligada à competência: entra no parágrafo final do comprovante em PDF
CRITERIOS = {
    "mes": "Etapa concluída automaticamente pela conferência diária do SIGEO: processo financeiro igual ao do contrato, competência lida na descrição "
           "da OB igual à desta competência e soma das OBs igual ao líquido a pagar.",
    "nota": "Etapa concluída automaticamente pela conferência diária do SIGEO: processo financeiro igual ao do contrato, número da nota fiscal citado na "
            "descrição da OB igual ao da nota desta competência (e de nenhuma outra) e soma das OBs igual ao líquido a pagar.",
}


def _comprovante(contrato: Contrato, competencia: Competencia, obs: list[Pagamento], liquido: Decimal, criterio: str = "mes",
                 confirmado_por: str | None = None) -> bytes:
    """PDF "Comprovante de pagamento (SIGEO)": guarda no SGI de onde veio a conclusão da etapa.

    `confirmado_por` (nome de quem clicou em "Juntar esta OB") troca o parágrafo automático pela confirmação dessa pessoa."""
    from app.services.documentos.pdf import DocumentoPdf

    documento = DocumentoPdf("Comprovante de pagamento (SIGEO)", f"Contrato {contrato.numero} · Competência {competencia.numero_competencia}", autor="Rotina SIGEO")
    documento.secao("Contrato").campos([
        ("Contrato", contrato.numero), ("Contratada", contrato.empresa.razao_social), ("Processo financeiro", contrato.processo_financeiro),
        ("Competência", competencia.numero_competencia), ("Líquido a pagar (notas − retenções)", _moeda(liquido)),
    ], colunas=1)
    documento.secao("Ordens bancárias encontradas no SIGEO").tabela(
        ["OB", "Lançamento", "Valor", "Descrição no SIGEO"],
        [[numero_ob(o.codigo), f"{o.lancamento:%d/%m/%Y}", _moeda(o.valor), o.descricao] for o in obs],
        larguras=[1.6, 1.1, 1.3, 4.5], alinhar_direita=[2], rodape=["Total", "", _moeda(sum((o.valor for o in obs), ZERO)), ""],
    )
    if confirmado_por:
        documento.paragrafo(f"OB indicada pela conferência do SIGEO (mesmo processo financeiro do contrato) e juntada a esta competência por {confirmado_por}, "
                            "que conferiu que o pagamento é desta competência.")
    else:
        documento.paragrafo(CRITERIOS[criterio])
    return documento.gerar()


def _ja_usadas(sessao: Session) -> set[str]:
    """Códigos de OB já gravados em alguma competência (`ob_numero` guarda vários separados por vírgula).

    Serve para que a mesma OB nunca conclua duas competências. Devolve a forma curta (`2026OB01893`, ver numero_ob), a mesma gravada na competência:
    quem consulta compara com `numero_ob(p.codigo)`, e não com o código longo do SIGEO.
    """
    usadas: set[str] = set()
    for numeros in sessao.scalars(select(Competencia.ob_numero).where(Competencia.ob_numero.is_not(None))):
        usadas |= {n.strip() for n in numeros.split(",") if n.strip()}
    return usadas


def _obs_pela_nota(contrato: Contrato, competencia: Competencia, sem_mes: list[Pagamento]) -> list[Pagamento]:
    """OBs sem mês legível que citam a nota fiscal desta competência; lista vazia quando não dá para ter certeza.

    Vale só se cada OB escolhida citar apenas notas desta competência e se nenhuma dessas notas aparecer em outra competência do contrato
    (ex.: a mesma nota juntada numa regular e numa complementar). Exemplo real: OB "NF 1101 DE 06/10/26" e a nota 1101 só na competência
    09/2026. Contratos de valor fixo pagam o mesmo líquido todo mês, então é a nota, e não o valor, que diz de qual mês é a OB.
    """
    minhas = {numero_nota(n.numero) for n in competencia.notas_fiscais} - {""}
    if not minhas:
        return []
    # Notas das outras competências do mesmo contrato: se alguma coincidir, a nota não identifica o mês com certeza
    das_outras = {numero_nota(n.numero) for c in contrato.competencias if c.id != competencia.id for n in c.notas_fiscais} - {""}
    if minhas & das_outras:
        return []
    # A OB precisa citar ao menos uma nota desta competência e nenhuma nota que não seja dela
    return [p for p in sem_mes if p.notas and p.notas <= minhas]


def conferir(sessao: Session, linhas: list[dict[str, str]], ensaio: bool = False, hoje: date | None = None, competencia_id=None) -> Resultado:
    """Confere as competências que esperam OB contra as linhas do SIGEO. Em `ensaio` só relata (nada é gravado).

    Com `competencia_id`, confere só essa competência (a busca pedida na tela da execução)."""
    from app.services.contratos import servico_competencias, servico_tarefas_contratos
    from app.services.contratos.servico_contratos import obter_contrato

    hoje = hoje or hoje_sao_paulo()
    resultado = Resultado()
    # Prepara: OBs válidas da análise, OBs já usadas e o usuário "sistema" que assina as conclusões automáticas
    todas = pagamentos(linhas)
    usadas = _ja_usadas(sessao)
    autor = servico_tarefas_contratos.usuario_sistema(sessao)
    candidatas = list(sessao.scalars(
        select(Competencia).join(Contrato, Contrato.id == Competencia.contrato_id)
        .where(Competencia.etapa_atual == "ordem_bancaria", Competencia.ob_anexo_id.is_(None), Contrato.processo_financeiro != "")
        .order_by(Competencia.periodo_inicio)))
    if competencia_id is not None:
        candidatas = [c for c in candidatas if c.id == competencia_id]
    # Guarda (contrato, competência) concluídos para mandar os e-mails só depois do commit final
    concluir: list[tuple] = []
    for competencia in candidatas:
        contrato = obter_contrato(sessao, competencia.contrato_id)
        competencia = next(c for c in contrato.competencias if c.id == competencia.id)
        resultado.verificadas += 1
        # Filtra as OBs: mesmo processo, ainda não usadas, lançadas a partir do início do período; depois só as do mês da competência
        processos = processos_do_contrato(contrato.processo_financeiro)
        rotulo = f"{contrato.numero} · {competencia.numero_competencia}"
        do_processo = [p for p in todas if p.processo in processos and numero_ob(p.codigo) not in usadas and p.lancamento >= competencia.periodo_inicio]
        do_mes = [p for p in do_processo if p.competencia == competencia.competencia.replace(day=1)]
        # OBs sem mês legível; fica de fora a que cita só notas de OUTRA competência do contrato (ex.: OB de julho vista em setembro)
        notas_outras = {numero_nota(n.numero) for c in contrato.competencias if c.id != competencia.id for n in c.notas_fiscais} - {""}
        notas_minhas = {numero_nota(n.numero) for n in competencia.notas_fiscais} - {""}
        sem_mes = [p for p in do_processo if p.competencia is None and not (p.notas and p.notas <= notas_outras and not p.notas & notas_minhas)]
        # Sem OB com o mês no texto: tenta pelo número da nota fiscal citado nas OBs sem mês legível
        criterio = "mes"
        if not do_mes and sem_mes:
            pela_nota = _obs_pela_nota(contrato, competencia, sem_mes)
            if pela_nota:
                do_mes, criterio = pela_nota, "nota"
        irmas = [c for c in contrato.competencias if c.competencia == competencia.competencia and c.id != competencia.id and c.etapa_atual == "ordem_bancaria"]
        liquido = liquido_a_pagar(competencia)
        soma = sum((p.valor for p in do_mes), ZERO)
        # Decide entre: pendência (motivo preenchido), "aguardando" (nada do mês ainda) ou conclusão (soma igual ao líquido).
        # Na pendência, `sugeridas` são as OBs que a tela oferece para juntar com um clique
        motivo, sugeridas = None, []
        if irmas:
            motivo = "Há mais de uma competência deste mês esperando OB: confira e junte a OB manualmente."
            sugeridas = do_mes
        elif not do_mes and not sem_mes:
            resultado.aguardando += 1
            if not ensaio:
                competencia.ob_sigeo_pendencia, competencia.ob_sigeo_sugestoes, competencia.ob_sigeo_verificado_em = None, None, agora_utc()
            continue
        elif not do_mes:
            motivo = ("Nenhuma OB com este mês ou com a nota fiscal desta competência no texto; há OB do processo sem mês legível: "
                      + "; ".join(f"{numero_ob(p.codigo)} ({_moeda(p.valor)}, \"{p.descricao[:60]}\")" for p in sem_mes[:3]) + ". Se for dela, junte-a abaixo.")
            sugeridas = sem_mes[:3]
        elif soma != liquido:
            pela = " (achadas pela nota fiscal)" if criterio == "nota" else ""
            motivo = (f"OB(s) {', '.join(numero_ob(p.codigo) for p in do_mes)}{pela} somam {_moeda(soma)}, " +
                      (f"faltam {_moeda(liquido - soma)} para o líquido de {_moeda(liquido)} (pagamento parcial?)." if soma < liquido else
                       f"acima do líquido de {_moeda(liquido)}: confira e junte a OB manualmente."))
            sugeridas = do_mes
        if motivo:
            resultado.pendencias.append({"competencia": rotulo, "contrato_id": str(contrato.id), "motivo": motivo})
            if not ensaio:
                competencia.ob_sigeo_pendencia, competencia.ob_sigeo_verificado_em = motivo, agora_utc()
                competencia.ob_sigeo_sugestoes = [p.como_sugestao() for p in sugeridas] or None
                # Avisa a equipe de cada OB sugerida nova (a mesma OB não avisa duas vezes: a chave do aviso leva o código dela)
                from app.services.contratos import avisos

                if avisos.ob_para_conferir(sessao, contrato, competencia, competencia.ob_sigeo_sugestoes or []):
                    resultado.avisadas.add(competencia.id)
            continue
        # Chegou aqui: soma igual ao líquido ao centavo. Marca as OBs como usadas para não servirem a outra competência
        numeros = ", ".join(numero_ob(p.codigo) for p in do_mes)
        resultado.concluidas.append({"competencia": rotulo, "contrato_id": str(contrato.id), "ob": numeros, "valor": str(soma), "criterio": criterio})
        usadas |= {numero_ob(p.codigo) for p in do_mes}
        if ensaio:
            continue
        # Cada conclusão tem o seu commit: se uma falhar (rollback), as anteriores continuam gravadas
        try:
            conteudo = _comprovante(contrato, competencia, do_mes, liquido, criterio)
            anexo = servico_anexos.guardar_pdf_gerado(sessao, conteudo, f"comprovante-sigeo-{contrato.numero_arquivo}-{competencia.competencia:%Y-%m}.pdf",
                                                      "contrato-execucao-ob", autor.id if autor else None, contrato_id=contrato.id)
            servico_competencias.concluir_ordem_bancaria(
                sessao, contrato, competencia, anexo, autor, origem="sigeo", numero=numeros, data=max(p.lancamento for p in do_mes), valor=soma,
                descricao=" | ".join(p.descricao for p in do_mes), ciente_falta_saldo=True)  # rotina: o pagamento já saiu; a falta de saldo vai para a auditoria
            competencia.ob_sigeo_verificado_em = agora_utc()
            sessao.commit()
            concluir.append((contrato.id, competencia.id))
        except ErroRegraContrato as erro:
            sessao.rollback()
            resultado.concluidas.pop()
            resultado.pendencias.append({"competencia": rotulo, "contrato_id": str(contrato.id), "motivo": f"OB {numeros} achada, mas não deu para concluir: {erro}"})
    if competencia_id is None:
        resultado.sugestoes_processo = _sugestoes_processo(sessao, linhas)
    if not ensaio:
        # Grava as pendências/verificações e só então envia os e-mails de pagamento
        sessao.commit()
        from app.services.contratos.servico_notificacoes import notificar_ob

        for contrato_id, competencia_id in concluir:
            try:
                notificar_ob(contrato_id, competencia_id, respeitar_corte=True)
            except Exception:  # noqa: BLE001 - o e-mail nunca desfaz a conclusão; o resultado fica gravado na competência
                log.exception("Falha no e-mail de pagamento da competência %s", competencia_id)
    return resultado


def _sugestoes_processo(sessao: Session, linhas: list[dict[str, str]]) -> list[dict]:
    """Contratos sem processo financeiro com competência esperando OB: o(s) processo(s) que o SIGEO usa para o CNPJ da contratada."""
    from collections import Counter

    # Conta, para cada CNPJ (CGC_CPF), quantas OBs usam cada processo; o mais frequente vem primeiro na sugestão
    por_cnpj: dict[str, Counter] = {}
    for linha in linhas:
        cnpj = re.sub(r"\D", "", linha.get("CGC_CPF") or "")
        if cnpj and linha.get("COD_PROCESSO"):
            por_cnpj.setdefault(cnpj, Counter())[processo_normalizado(linha["COD_PROCESSO"])] += 1
    contratos = sessao.scalars(select(Contrato).join(Competencia, Competencia.contrato_id == Contrato.id)
                               .where(Contrato.processo_financeiro == "", Competencia.etapa_atual == "ordem_bancaria").distinct())
    sugestoes = []
    for contrato in contratos:
        processos = por_cnpj.get(re.sub(r"\D", "", contrato.empresa.cnpj or ""))
        if processos:
            sugestoes.append({"contrato_id": str(contrato.id), "contrato": contrato.numero, "empresa": contrato.empresa.razao_social,
                              "processos": [p for p, _ in processos.most_common(3)]})
    return sorted(sugestoes, key=lambda s: s["contrato"])


def executar(sessao: Session, ensaio: bool = False) -> Resultado:
    """Baixa a análise do SIGEO e confere; grava o resumo na configuração (fora do ensaio)."""
    from app.services import servico_integracao_sigeo
    from app.services.sigeo.cliente_obiee import ErroSigeo

    config = servico_integracao_sigeo.obter(sessao)
    # Falha de acesso ao SIGEO não derruba a rotina: vira erro no resultado
    try:
        linhas = servico_integracao_sigeo.baixar_pagamentos(config)
        resultado = conferir(sessao, linhas, ensaio=ensaio)
    except ErroSigeo as erro:
        resultado = Resultado(erros=[erro.mensagem])
    # Empenhos: contratos com Processo Financeiro e sem NE ganham as NEs e cancelamentos do SIGEO (uma falha aqui não desfaz a conferência das OBs)
    empenhos = None
    try:
        from app.services.contratos import servico_empenho_sigeo
        from app.services.contratos.servico_tarefas_contratos import usuario_sistema

        empenhos = servico_empenho_sigeo.cadastrar(sessao, servico_integracao_sigeo.baixar_empenhos(config), usuario_sistema(sessao), ensaio=ensaio).como_dict()
    except ErroSigeo as erro:
        resultado.erros.append(f"Empenhos: {erro.mensagem}")
    except Exception:  # noqa: BLE001 - nunca derruba a rotina das OBs
        log.exception("Falha ao cadastrar empenhos do SIGEO")
        sessao.rollback()
        resultado.erros.append("Empenhos: erro inesperado (veja o log do servidor).")
    resultado.empenhos = empenhos
    if not ensaio:
        # Resumo diário à equipe das OBs que continuam para conferir (uma falha aqui não desfaz a conferência)
        try:
            _resumo_diario(sessao, resultado.avisadas)
            sessao.commit()
        except Exception:  # noqa: BLE001 - o resumo é só um lembrete
            log.exception("Falha no resumo diário das OBs para conferir")
            sessao.rollback()
            resultado.erros.append("Resumo das OBs para conferir: erro inesperado (veja o log do servidor).")
        # Relê a configuração (pode ter havido rollback acima) e guarda o resumo da rodada para a tela de integração
        config = servico_integracao_sigeo.obter(sessao)
        config.ultima_execucao_em, config.ultimo_resultado = agora_utc(), resultado.como_dict()
        sessao.commit()
    return resultado


def _resumo_diario(sessao: Session, avisadas: set) -> None:
    """Depois da conferência diária: um resumo por contrato com as competências que continuam com OB do SIGEO para conferir.

    Encerra os resumos anteriores (de qualquer contrato) e pula as competências que acabaram de receber o aviso imediato nesta rodada,
    para a equipe não receber o mesmo assunto duas vezes no mesmo dia.
    """
    from app.services import notificacoes
    from app.services.contratos import avisos
    from app.services.contratos.servico_contratos import _criterio_ob_para_conferir

    notificacoes.encerrar(sessao, prefixo="ob-sigeo-resumo:")
    por_contrato: dict = {}
    for competencia in sessao.scalars(select(Competencia).where(*_criterio_ob_para_conferir()).order_by(Competencia.periodo_inicio)):
        if competencia.id not in avisadas:
            por_contrato.setdefault(competencia.contrato_id, []).append(competencia)
    for contrato_id, competencias in por_contrato.items():
        avisos.resumo_obs_para_conferir(sessao, sessao.get(Contrato, contrato_id), competencias, hoje_sao_paulo())


def buscar_da_competencia(sessao: Session, contrato, competencia) -> dict:
    """Busca agora no SIGEO a OB de uma competência (botão da tela da execução). Devolve `{"concluida": bool, "mensagem": str}`.

    Só vale com Processo Financeiro e a competência na etapa da OB. Se a OB do mês ainda não saiu (ou não dá para ter certeza), a competência
    segue esperando e a conferência geral do sistema tenta de novo no próximo ciclo."""
    from app.services import servico_integracao_sigeo
    from app.services.contratos.erros import ErroRegraContrato
    from app.services.sigeo.cliente_obiee import ErroSigeo

    if not (contrato.processo_financeiro or "").strip():
        # DOF = Diretoria de Orçamento e Finanças (o Financeiro), que cadastra o Processo Financeiro
        raise ErroRegraContrato("O contrato não tem Processo Financeiro: peça ao DOF para preenchê-lo ou junte a OB à mão.")
    if competencia.etapa_atual != "ordem_bancaria" or competencia.ob_anexo_id is not None:
        raise ErroRegraContrato("A competência não está esperando a OB.")
    config = servico_integracao_sigeo.obter(sessao)
    try:
        linhas = servico_integracao_sigeo.baixar_pagamentos(config)
    except ErroSigeo as erro:
        return {"concluida": False, "mensagem": f"Não foi possível consultar o SIGEO agora: {erro.mensagem} A conferência geral tenta de novo depois."}
    resultado = conferir(sessao, linhas, competencia_id=competencia.id)
    if resultado.concluidas:
        return {"concluida": True, "mensagem": f"OB {resultado.concluidas[0]['ob']} encontrada no SIGEO: competência concluída."}
    if resultado.pendencias:
        return {"concluida": False, "mensagem": resultado.pendencias[0]["motivo"]}
    return {"concluida": False, "mensagem": "Ainda não há OB deste mês no SIGEO para o processo financeiro do contrato. A conferência geral do sistema tenta de novo no próximo ciclo."}


def juntar_sugerida(sessao: Session, contrato: Contrato, competencia: Competencia, codigo: str, autor, ciente_falta_saldo: bool = False) -> Decimal:
    """Botão "Juntar esta OB": conclui a competência com uma OB que a conferência do SIGEO sugeriu na pendência.

    A pessoa já conferiu que o pagamento é desta competência; o sistema gera o comprovante em PDF (com o nome de quem confirmou), debita
    as NEs e conclui, como na OB achada sozinha. Sem `commit` (o chamador decide). `ErroRegraContrato` se a competência não espera mais a OB,
    se a OB não estiver entre as sugeridas ou se já tiver sido usada em outra competência. Devolve o valor debitado.
    """
    from app.services import servico_acl
    from app.services.acl_acoes import ACAO_LANCAR_OB
    from app.services.contratos import servico_competencias

    # Mesma permissão do PDF anexado: a ação "Lançar ordem bancária" no perfil ou poder editar este contrato
    if not servico_acl.tem_acao_no_perfil(sessao, autor, "contratos", ACAO_LANCAR_OB):
        servico_competencias.exigir_edicao(sessao, contrato, autor)
    if competencia.etapa_atual != "ordem_bancaria" or competencia.ob_anexo_id is not None:
        raise ErroRegraContrato("A competência não está esperando a OB.")
    dados = next((d for d in competencia.ob_sigeo_sugestoes or [] if d.get("codigo") == codigo), None)
    if dados is None:
        raise ErroRegraContrato("Esta OB não está entre as sugeridas pela conferência do SIGEO para esta competência. Busque a OB de novo ou anexe o PDF.")
    ob = Pagamento.da_sugestao(dados)
    if numero_ob(ob.codigo) in _ja_usadas(sessao):
        raise ErroRegraContrato(f"A OB {numero_ob(ob.codigo)} já foi juntada a outra competência.")
    liquido = liquido_a_pagar(competencia)
    conteudo = _comprovante(contrato, competencia, [ob], liquido, confirmado_por=autor.nome_completo or autor.login)
    anexo = servico_anexos.guardar_pdf_gerado(sessao, conteudo, f"comprovante-sigeo-{contrato.numero_arquivo}-{competencia.competencia:%Y-%m}.pdf",
                                              "contrato-execucao-ob", autor.id, contrato_id=contrato.id)
    debito = servico_competencias.concluir_ordem_bancaria(sessao, contrato, competencia, anexo, autor, origem="sigeo", numero=numero_ob(ob.codigo),
                                                          data=ob.lancamento, valor=ob.valor, descricao=ob.descricao, ciente_falta_saldo=ciente_falta_saldo)
    competencia.ob_sigeo_verificado_em = agora_utc()
    return debito
