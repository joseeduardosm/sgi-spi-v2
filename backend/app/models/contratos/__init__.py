# Criado por José Eduardo Santana Martins
# Este arquivo serve para reunir os modelos (tabelas) do módulo de contratos.
"""Modelos do módulo de contratos (tabelas com prefixo `contratos`).

Organização dos arquivos:
- `empresa.py`: empresas contratadas e prepostos;
- `contrato.py`: contrato, itens, equipe de gestão/fiscalização e documentos importantes;
- `orcamento.py`: previsão orçamentária e Notas de Empenho;
- `execucao.py`: checklists, formulários, competências e tudo o que é registrado nas etapas;
- `alteracoes.py`: prorrogação, reajuste e aditamento/supressão;
- `diario.py`: diário de bordo (ocorrências) e glosas.

Este arquivo reexporta as classes para que o restante do código importe de um lugar só.
"""

from app.models.contratos.absorcao import AbsorcaoContrato
from app.models.contratos.autenticacao import DocumentoAutenticado
from app.models.contratos.alteracoes import (
    AbatimentoReajuste,
    DiferencaManual,
    DocumentoRepactuacao,
    ItemRepactuacao,
    LinhaRepactuacao,
    MemoriaRepactuacao,
    Repactuacao,
    VinculoLinhaRepactuacao,
    AlteracaoQuantidade,
    CienciaAlteracao,
    CienciaProrrogacao,
    ItemAlteracao,
    ItemReajuste,
    MemoriaProrrogacao,
    MemoriaReajuste,
    DocumentoProrrogacao,
    ProcessoProrrogacao,
    Prorrogacao,
    Reajuste,
    VigenciaRetroativa,
)
from app.models.contratos.contrato import (
    PAPEIS_EQUIPE,
    Contrato,
    DesignacaoEquipe,
    DocumentoContrato,
    ItemContrato,
)
from app.models.contratos.correcoes import CorrecaoItens, HistoricoItemContrato, VotoCorrecaoItens
from app.models.contratos.parametros import PADROES as PADROES_PARAMETROS, ParametrosContratos
from app.models.contratos.rascunho import RascunhoContrato
from app.models.contratos.diario import AnexoOcorrencia, EmailSalvoDiario, GlosaOcorrencia, ItemAvaliacaoOcorrencia, OcorrenciaDiario
from app.models.contratos.empresa import EmpresaContratada, PrepostoEmpresa
from app.models.contratos.execucao import (
    ETAPAS,
    AvaliacaoCompetencia,
    Checklist,
    CienciaMedicao,
    Competencia,
    ConsultaCadin,
    DocumentoMensal,
    NotaFiscalCompetencia,
    DespesaVariavel,
    RecusaNota,
    FormularioAvaliacao,
    ItemChecklist,
    ItemMedicao,
    MemoriaMedicao,
    ModeloGlobal,
    SelecaoNotaEmpenho,
)
from app.models.contratos.portaria import AutoridadePortaria, NomeacaoPortaria, PortariaContrato
from app.models.contratos.orcamento import (
    ApontamentoPrevisao,
    LimitePrevisao,
    CancelamentoNotaEmpenho,
    MovimentoNotaEmpenho,
    NotaEmpenho,
    PrevisaoVigencia,
)

__all__ = [
    "AbsorcaoContrato",
    "AbatimentoReajuste",
    "DiferencaManual",
    "DocumentoRepactuacao",
    "ItemRepactuacao",
    "LinhaRepactuacao",
    "MemoriaRepactuacao",
    "Repactuacao",
    "VinculoLinhaRepactuacao",
    "AutoridadePortaria",
    "PortariaContrato",
    "NomeacaoPortaria",
    "AnexoOcorrencia",
    "EmailSalvoDiario",
    "ItemAvaliacaoOcorrencia",
    "ETAPAS",
    "PAPEIS_EQUIPE",
    "AlteracaoQuantidade",
    "ApontamentoPrevisao",
    "AvaliacaoCompetencia",
    "Checklist",
    "CienciaAlteracao",
    "CienciaMedicao",
    "CienciaProrrogacao",
    "Competencia",
    "ConsultaCadin",
    "Contrato",
    "CorrecaoItens",
    "HistoricoItemContrato",
    "VotoCorrecaoItens",
    "DesignacaoEquipe",
    "DocumentoContrato",
    "DocumentoMensal",
    "NotaFiscalCompetencia",
    "DespesaVariavel",
    "DocumentoAutenticado",
    "RecusaNota",
    "EmpresaContratada",
    "FormularioAvaliacao",
    "GlosaOcorrencia",
    "ItemAlteracao",
    "ItemChecklist",
    "ItemContrato",
    "ItemMedicao",
    "ItemReajuste",
    "LimitePrevisao",
    "MemoriaMedicao",
    "MemoriaProrrogacao",
    "MemoriaReajuste",
    "DocumentoProrrogacao",
    "ModeloGlobal",
    "CancelamentoNotaEmpenho",
    "MovimentoNotaEmpenho",
    "NotaEmpenho",
    "OcorrenciaDiario",
    "PADROES_PARAMETROS",
    "ParametrosContratos",
    "RascunhoContrato",
    "PrepostoEmpresa",
    "PrevisaoVigencia",
    "ProcessoProrrogacao",
    "Prorrogacao",
    "VigenciaRetroativa",
    "Reajuste",
    "SelecaoNotaEmpenho",
]
