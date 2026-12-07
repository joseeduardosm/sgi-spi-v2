# Criado por José Eduardo Santana Martins
# Este arquivo serve para definir o formato dos dados do cadastro, da carteira e do detalhe do contrato.
"""Schemas do contrato: cadastro, carteira, detalhe, documentos e histórico por campo.

Convenção de nomes: `Gravacao*` = o que o frontend envia; `Leitura*`, `Resumo*` e `Detalhe*` =
o que a API devolve.
"""

import re
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, Field, model_validator

from app.schemas.contratos.empresas import Texto, TextoObrigatorio
from app.schemas.contratos.tipos import ValorMonetario, ValorQuantidade, ValorUnitario
from app.schemas.contratos.empresas import OpcaoEmpresa as EmpresaDoContrato

# Valores aceitos em campos de escolha (o Pydantic recusa qualquer outro com erro 422)
TipoItem = Literal["continuo", "sob_demanda"]
Situacao = Literal["ativo", "a_vencer", "encerrado", "suspenso"]
Papel = Literal[
    "gestor",
    "gestor_suplente",
    "fiscal_administrativo",
    "fiscal_administrativo_suplente",
    "fiscal_tecnico",
    "fiscal_tecnico_suplente",
]
# Números decimais de entrada: não negativos, com limite de dígitos e de casas decimais
Quantidade = Annotated[Decimal, Field(ge=0, max_digits=18, decimal_places=4)]
Dinheiro = Annotated[Decimal, Field(ge=0, max_digits=18, decimal_places=2)]
# Preço unitário: até 9 casas decimais (ex.: 0,075 ou 0,000075), como contratos_itens.valor_unitario (NUMERIC 18,9)
PrecoUnitario = Annotated[Decimal, Field(ge=0, max_digits=18, decimal_places=9)]


def _link(valor: str) -> str:
    """Exige que os links dos processos SEI sejam URLs http(s) sem espaços."""
    if not re.match(r"^https?://\S+$", valor):
        raise ValueError("informe um link começando com http:// ou https://")
    return valor


Link = Annotated[str, AfterValidator(_link)]


class GravacaoItem(BaseModel):
    """Um item do contrato no cadastro/edição."""
    id: uuid.UUID | None = Field(None, description="Nulo = item novo. Itens existentes omitidos da lista são excluídos.")
    descricao: TextoObrigatorio = Field(..., max_length=1000, description="Nome do item. Não muda depois de salvo.")
    tipo: TipoItem = Field(..., description="Não muda depois de salvo.")
    calcula_pro_rata: bool = Field(..., description="Faturamento: `true` com pró-rata, `false` sempre integral. Não muda depois de salvo.")
    unidade_fornecimento: Texto = Field("", max_length=50, description="Unidade de Fornecimento (UF), ex.: `posto`, `hora`, `unidade`.")
    codigo_classe: TextoObrigatorio = Field(..., max_length=80)
    codigo_natureza_despesa: TextoObrigatorio = Field(..., max_length=80)
    codigo_siafisico: TextoObrigatorio = Field(..., max_length=80)
    codigo_catmat_catser: TextoObrigatorio = Field(..., max_length=80)
    quantidade_mensal: Quantidade = Field(..., description="Contínuo: > 0. Sob demanda: estimativa mensal (pode ser 0).")
    quantidade_total: Quantidade = Field(Decimal(0), description="Só sob demanda: teto da vigência (> 0).")
    valor_unitario: PrecoUnitario = Field(..., description="Preço unitário, até 9 casas decimais (ex.: 0.075 ou 0.000075).")

    @model_validator(mode="after")
    def _quantidades(self) -> "GravacaoItem":
        """Confere as quantidades conforme o tipo do item."""
        if self.tipo == "continuo" and self.quantidade_mensal <= 0:
            raise ValueError("item contínuo exige quantidade mensal maior que zero")
        if self.tipo == "sob_demanda" and self.quantidade_total <= 0:
            raise ValueError("item sob demanda exige quantidade total da vigência maior que zero")
        # Contínuo não usa quantidade total (ela é calculada: mensal × meses), então zera
        if self.tipo == "continuo":
            self.quantidade_total = Decimal(0)
        return self


class GravacaoEquipe(BaseModel):
    """Um usuário do portal por papel (id em `usuarios`). Nulo = sem responsável."""

    gestor: int | None = None
    gestor_suplente: int | None = None
    fiscal_administrativo: int | None = None
    fiscal_administrativo_suplente: int | None = None
    fiscal_tecnico: int | None = None
    fiscal_tecnico_suplente: int | None = None


class GravacaoContrato(BaseModel):
    """Corpo do `POST /api/contratos` e do `PUT /api/contratos/{id}`."""
    numero: TextoObrigatorio = Field(
        ..., max_length=60, description="Formato livre (ex.: 012/2026, CT-45/2025). Único, sem diferenciar maiúsculas.", examples=["012/2026"]
    )
    empresa_id: uuid.UUID = Field(..., description="Empresa ativa.")
    apelido: Texto = Field("", max_length=200)
    autoridade_despacho_id: int | None = Field(None, description="Usuário ativo que autoriza o pagamento no despacho do consolidado (nome, cargo e setor saem do cadastro dele).")
    objeto: TextoObrigatorio = Field(..., max_length=4000)
    data_inicio: date
    vigencia_inicial_meses: int = Field(..., ge=1, le=600)
    vigencia_maxima_meses: int = Field(..., ge=1, le=600, description="≥ vigência inicial.")
    periodicidade_meses: Literal[1, 2, 3, 6, 12] = Field(..., description="1 mensal, 2 bimestral, 3 trimestral, 6 semestral, 12 anual.")
    mes_reajuste: int = Field(..., ge=1, le=12)
    liberar_todas_competencias: bool = Field(False, description="Tira a trava que só libera a medição de uma competência depois do fim do período.")
    permite_medicao_adicional: bool = Field(False, description="Permite incluir, em qualquer competência, medições adicionais (outra medição e outro pagamento no mesmo mês).")
    alertas_a_partir_de: date | None = Field(
        None, description="Competências anteriores a esta data não geram alertas, pendências nem avisos de atraso (vale a maior entre esta data e o corte global de 09/2026). Nulo = só o corte global."
    )
    sei_gestao_numero: TextoObrigatorio = Field(..., max_length=100)
    sei_gestao_link: Link = Field(..., max_length=1000)
    sei_execucao_numero: TextoObrigatorio = Field(..., max_length=100)
    sei_execucao_link: Link = Field(..., max_length=1000)
    processo_financeiro: str = Field("", max_length=60, description="Processo(s) financeiro(s) (opcional; ex.: `20240605988`, ou `20250139231, 20260315789` quando há mais de um). "
                                     "É o `COD_PROCESSO` das ordens bancárias no SIGEO: com ele a conferência diária conclui sozinha a etapa da OB.")
    modalidade_contratacao: Literal["", "licitacao", "dispensa", "inexigibilidade"] = Field("", description="Origem da contratação (vazio = não informada): define a Declaração de Atendimento da prorrogação (licitação: Anexo II; dispensa ou inexigibilidade: Anexo III).")
    exige_garantia: bool = Field(False, description="O contrato exige garantia contratual.")
    garantia_modalidade: Literal["", "caucao_dinheiro", "titulos_divida_publica", "fianca_bancaria", "seguro_garantia", "titulo_capitalizacao"] = Field("", description="Modalidade da garantia (I a V do art. 96 da Lei 14.133).")
    garantia_percentual: Decimal | None = Field(None, ge=0, le=100, max_digits=7, decimal_places=4, description="Percentual da garantia sobre o valor do contrato.")
    garantia_valor: Decimal | None = Field(None, ge=0, max_digits=18, decimal_places=2, description="Valor da garantia, em reais.")
    garantia_emissor: str = Field("", max_length=250, description="Seguradora ou instituição financeira (apólice ou fiança).")
    garantia_cnpj_emissor: str = Field("", max_length=18, description="CNPJ da seguradora ou da instituição financeira (só dígitos são gravados).")
    garantia_apolice: str = Field("", max_length=100, description="Número da apólice, da fiança ou do documento da garantia.")
    situacao_forcada: Situacao | None = Field(None, description="Nulo = situação calculada pelas datas.")
    equipe: GravacaoEquipe = Field(default_factory=GravacaoEquipe)
    itens: list[GravacaoItem] = Field(default_factory=list, description="Lista completa, na ordem de exibição.")
    versao: int | None = Field(None, description="Na alteração, a `versao` lida. Diferente da atual → 409.")

    @model_validator(mode="after")
    def _vigencias(self) -> "GravacaoContrato":
        """A vigência máxima (com prorrogações) não pode ser menor que a inicial."""
        if self.vigencia_maxima_meses < self.vigencia_inicial_meses:
            raise ValueError("a vigência máxima deve ser maior ou igual à vigência inicial")
        return self


class LeituraItem(BaseModel):
    """Item como aparece no detalhe do contrato, já com saldos calculados."""
    id: uuid.UUID
    ordem: int
    descricao: str
    tipo: TipoItem
    calcula_pro_rata: bool
    versao: int = 1
    unidade_fornecimento: str = Field("", description="Unidade de Fornecimento (UF).")
    codigo_classe: str
    codigo_natureza_despesa: str
    codigo_siafisico: str
    codigo_catmat_catser: str
    quantidade_mensal: ValorQuantidade
    quantidade_total: ValorQuantidade = Field(..., description="Contínuo: mensal × meses da vigência atual. Sob demanda: teto da vigência.")
    quantidade_original: ValorQuantidade = Field(..., description="Sob demanda: teto da vigência inicial (o valor editável no cadastro).")
    quantidade_executada: ValorQuantidade
    quantidade_disponivel: ValorQuantidade
    valor_unitario: ValorUnitario
    subtotal_mensal: ValorMonetario = Field(..., description="Quantidade mensal × valor unitário.")
    vigencia_meses: int


class AutoridadeDespacho(BaseModel):
    """Usuário que autoriza o pagamento no despacho do consolidado."""
    id: int
    nome: str
    cargo: str
    departamento: str


class MembroEquipe(BaseModel):
    """Integrante vigente da equipe em um papel."""
    papel: Papel
    usuario_id: int
    nome: str
    login: str
    desde: datetime | None


class LeituraVigencia(BaseModel):
    """Uma vigência do contrato (a original ou uma prorrogação)."""
    sequencia: int = Field(..., description="1 = inicial; 2, 3… = prorrogações.")
    inicio: date
    fim: date
    meses: int


class PermissoesContrato(BaseModel):
    """O que o usuário logado pode fazer neste contrato (a tela mostra ou esconde botões com isso)."""
    pode_editar: bool = Field(..., description="SuperRoot, controle total em Contratos, criador ou integrante vigente da equipe, com ACL ≥ MODIFICACAO.")
    pode_excluir: bool = Field(..., description="Controle total em Contratos (qualquer contrato) ou criador/integrante da equipe vigente do contrato com ACL ≥ MODIFICACAO.")
    pode_administrar: bool = Field(False, description="SuperRoot ou controle total em Contratos: faz tudo sobre qualquer contrato.")
    pode_gerir_autoridades: bool = Field(False, description="Pode cadastrar as autoridades das portarias: SuperRoot, controle total ou gestor/gestor suplente deste contrato.")
    pode_editar_processo_financeiro: bool = Field(False, description="Pode alterar só o Processo Financeiro: quem edita o contrato ou o Financeiro (DOF, recurso ACL `financeiro`).")


class CompetenciaAtualCarteira(BaseModel):
    """Competência em aberto mostrada como marcadores na carteira."""
    identificador: str = Field(..., description="Identificador da competência na URL da execução (`AAAA-MM`, `-1`/`-2`, `-dif`).")
    rotulo: str = Field(..., description="Rótulo, ex.: `01/2027 · 1ª parte`.")
    situacao: Literal["pendente", "disponivel", "em_andamento"] = Field(..., description="`pendente`: o período ainda não terminou; `disponivel`: liberada, sem medição iniciada.")
    etapas: list[str] = Field(..., description="Etapas abertas agora (até três depois da nota fiscal: retenção, CADIN e checklist).")
    atrasada: bool = Field(..., description="Medição não concluída há mais de 30 dias do fim do período (mesmo critério dos alertas).")


class ObParaConferirCarteira(BaseModel):
    """Competência com OB do SIGEO esperando a conferência da equipe (marcador "OB para conferir" na carteira)."""
    identificador: str = Field(..., description="Identificador da competência na URL da execução (`AAAA-MM`, `-1`/`-2`, `-dif`).")
    rotulo: str = Field(..., description="Rótulo da competência, ex.: `09/2026`.")


class ResumoContrato(BaseModel):
    """Contrato como aparece na carteira."""
    id: uuid.UUID
    numero: str
    apelido: str
    empresa_razao_social: str
    objeto: str
    criador_id: int | None = Field(None, description="Quem cadastrou o contrato (pode excluí-lo com ACL ≥ MODIFICACAO).")
    data_inicio: date
    data_fim: date = Field(..., description="Fim da vigência atual.")
    situacao: Situacao
    base_mensal: ValorMonetario = Field(..., description="Soma dos subtotais mensais dos itens contínuos.")
    valor_global: ValorMonetario = Field(..., description="Valor da vigência atual (ou o valor reajustado).")
    competencia_atual: CompetenciaAtualCarteira | None = Field(None, description="Competência mais antiga ainda não concluída (regular ou diferença de reajuste, de agosto/2026 em diante); `null` se não há.")
    competencias_em_andamento: list[CompetenciaAtualCarteira] = Field(default_factory=list, description="Todas as competências já iniciadas (medição iniciada ou etapa além da medição; de agosto/2026 em diante), da mais antiga à mais nova: cada uma é uma linha de marcador `(MM/AAAA - etapa)` na carteira.")
    sem_competencias: bool = Field(False, description="A execução do contrato ainda não foi gerada (nenhuma competência).")
    obs_para_conferir: list[ObParaConferirCarteira] = Field(default_factory=list, description="Competências esperando a OB em que a conferência do SIGEO achou uma OB mas não pôde juntá-la sozinha (sem mês no texto, valor parcial...): a equipe confere e junta com um clique. Cada uma vira o marcador \"OB para conferir\" na carteira.")


class VizinhosContrato(BaseModel):
    """Contrato anterior e próximo na lista que o usuário estava vendo (para os botões ‹ › do detalhe)."""
    anterior_id: uuid.UUID | None = None
    proximo_id: uuid.UUID | None = None
    posicao: int | None = Field(None, description="Posição do contrato na lista (1 = primeiro); nulo se ele não está na lista.")
    total: int = Field(0, description="Total de contratos da lista.")


class PaginaContratos(BaseModel):
    """Uma página da carteira de contratos."""
    itens: list[ResumoContrato]
    total: int
    pagina: int
    tamanho_pagina: int


class MarcoLinhaTempo(BaseModel):
    """Um marco da linha do tempo exibida na aba Principal."""
    data: date
    tipo: Literal["inicio", "prazo_inicial", "termo_aditivo", "reajuste", "aditamento", "supressao", "vigencia_atual", "maximo"]
    rotulo: str


class DetalheContrato(ResumoContrato):
    """Detalhe completo do contrato (herda os campos do resumo e acrescenta os demais)."""
    sequencial: int | None = Field(..., description="Parte do número quando ele segue NNN/AAAA; nulo nos demais formatos.")
    ano: int | None = Field(..., description="Parte do número quando ele segue NNN/AAAA; nulo nos demais formatos.")
    empresa: EmpresaDoContrato
    data_fim_prazo_inicial: date = Field(..., description="Início + vigência inicial − 1 dia.")
    data_limite_maxima: date = Field(..., description="Início + vigência máxima − 1 dia.")
    vigencia_inicial_meses: int
    vigencia_maxima_meses: int
    autoridade_despacho: "AutoridadeDespacho | None" = Field(None, description="Autoridade do despacho de pagamento (nulo = não cadastrada).")
    periodicidade_meses: int
    mes_reajuste: int
    liberar_todas_competencias: bool
    permite_medicao_adicional: bool
    alertas_a_partir_de: date | None = Field(None, description="Competências anteriores a esta data não geram alertas (maior entre ela e o corte global).")
    sei_gestao_numero: str
    sei_gestao_link: str
    sei_execucao_numero: str
    sei_execucao_link: str
    processo_financeiro: str = ""
    processo_financeiro_pedido_em: datetime | None = Field(None, description="Quando a equipe pediu o processo financeiro ao DOF pela última vez.")
    processo_financeiro_pedido_por: str | None = Field(None, description="Quem fez o último pedido ao DOF.")
    modalidade_contratacao: str = ""
    exige_garantia: bool = False
    garantia_modalidade: str = ""
    garantia_percentual: Decimal | None = None
    garantia_valor: Decimal | None = None
    garantia_emissor: str = ""
    garantia_cnpj_emissor: str = ""
    garantia_apolice: str = ""
    situacao_forcada: Situacao | None
    vigencias: list[LeituraVigencia]
    marcos: list[MarcoLinhaTempo] = Field(..., description="Marcos da linha do tempo, em ordem de data.")
    aditamento_acumulado_percentual: ValorMonetario = Field(..., description="Aditamentos concluídos na vigência atual (%).")
    supressao_acumulada_percentual: ValorMonetario = Field(..., description="Supressões concluídas na vigência atual (%).")
    itens: list[LeituraItem]
    equipe: list[MembroEquipe] = Field(..., description="Designações vigentes, uma por papel.")
    criador_nome: str | None
    permissoes: PermissoesContrato
    versao: int
    criado_em: datetime
    atualizado_em: datetime


class ProximoNumero(BaseModel):
    """Sugestão de número para um contrato novo."""
    numero: str = Field(..., examples=["013/2026"])
    sequencial: int
    ano: int


class LeituraDocumento(BaseModel):
    """Um documento do catálogo de documentos importantes, anexado ou não."""
    codigo: int
    numero: str = Field(..., description="Código com 3 dígitos (001…).")
    titulo: str
    anexado: bool
    nome_arquivo: str = Field(..., description="Nome padronizado do download: PREFIXO_SPI_NNN_AAAA.pdf.")
    tamanho: int | None = Field(None, description="Bytes.")
    enviado_em: datetime | None
    enviado_por_nome: str | None


class ArquivoPagamento(BaseModel):
    """Arquivo de um pagamento (OB/PD ou consolidado)."""
    anexo_id: uuid.UUID
    nome: str
    tamanho: int


class LeituraPagamento(BaseModel):
    """Um pagamento em "Documentos Importantes": o documento consolidado da competência e a OB/PD juntada na última etapa."""
    competencia_id: uuid.UUID
    titulo: str = Field(..., description="`Pagamento MM/AAAA` (mês da competência).")
    juntado_em: datetime = Field(..., description="Data em que a OB/PD foi juntada.")
    consolidado: ArquivoPagamento | None = Field(None, description="Documento consolidado da competência; ausente em competências antigas sem consolidado gerado.")
    ob: ArquivoPagamento


class AlteracaoCampo(BaseModel):
    """Uma alteração de campo registrada na auditoria (de → para)."""
    campo: str = Field(..., description="Nome do campo (ex.: `apelido`, `equipe.gestor`).")
    de: Any
    para: Any
    autor: str
    ocorrido_em: datetime


class GravacaoProcessoFinanceiro(BaseModel):
    """Corpo do `PUT /contratos/{id}/processo-financeiro`."""
    processo_financeiro: str = Field("", max_length=60, description="Número do processo financeiro (vazio apaga).")


class ResultadoPedidoProcesso(BaseModel):
    """Resultado do pedido do processo financeiro ao DOF."""
    pedido_em: datetime = Field(..., description="Instante do pedido (fica gravado no contrato).")
    pedido_por: str = Field(..., description="Nome de quem pediu.")
    destinatarios: int = Field(..., description="Quantas pessoas do Financeiro receberam o pedido (e-mail e sino).")



class LinhaItemMesParcial(BaseModel):
    """Uma célula da grade de meses parciais: item × mês."""
    item_id: uuid.UUID
    descricao: str
    competencia: date = Field(..., description="Dia 1 do mês parcial.")
    fator: Decimal = Field(..., description="Fração de dias do mês (ex.: 0.2333 para 7/30 dias).")
    quantidade_automatica: Decimal = Field(..., description="Quantidade calculada automaticamente (pro-rata ou integral).")
    quantidade_manual: Decimal | None = Field(None, description="Override do fiscal; None = usar o cálculo automático.")


class GradeMesParcial(BaseModel):
    """Grade de meses parciais do contrato (itens contínuos × meses parciais)."""
    meses: list[date] = Field(..., description="Lista de competências parciais do contrato.")
    linhas: list[LinhaItemMesParcial]


class GravacaoMesParcial(BaseModel):
    """Corpo do PUT /contratos/{id}/meses-parciais."""
    linhas: list[LinhaItemMesParcial]
