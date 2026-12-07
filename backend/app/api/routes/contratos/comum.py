# Criado por José Eduardo Santana Martins
# Este arquivo serve para compartilhar dependências e a conversão de erros entre as rotas do módulo de contratos.
"""Peças compartilhadas pelas rotas do módulo de contratos.

- Dependências de ACL do recurso `contratos` nos três níveis (leitura, modificação e controle total).
- Descrições prontas de respostas de erro para a documentação OpenAPI.
- `traduzir_erros`: transforma as exceções de domínio dos serviços em respostas HTTP no padrão
  `{"detalhe", "codigo"}`, para que as rotas fiquem curtas e sem blocos try/except repetidos.
"""

from collections.abc import Iterator
from contextlib import contextmanager

import uuid

from fastapi import Depends, Request, UploadFile, status
from sqlalchemy.orm import Session

from app.api.dependencias import exigir_acl, obter_usuario_atual
from app.core.banco import obter_sessao
from app.api.respostas import erro_regra, nao_encontrado
from app.core.erros import ErroApi
from app.models.acl import NivelAcl
from app.models.contratos import Contrato
from app.models.usuario import Usuario
from app.schemas.comum import RespostaErro
from app.services.contratos.erros import ErroRegraContrato, FaltaSaldoNotaEmpenho, MedicaoAcimaDoObjeto, RegistroNaoEncontrado, SemPermissaoContrato
from app.services.servico_anexos import ErroAnexo

# Slug do recurso na ACL; todas as rotas do módulo conferem o nível do usuário nele
RECURSO = "contratos"
pode_ler = exigir_acl(RECURSO, NivelAcl.LEITURA)
_exige_modificacao = exigir_acl(RECURSO, NivelAcl.MODIFICACAO)


def pode_modificar(
    request: Request, usuario: Usuario = Depends(obter_usuario_atual), sessao: Session = Depends(obter_sessao)
) -> Usuario:
    """ACL ≥ MODIFICACAO; ou, nas rotas de um contrato (`{contrato_id}`), ser o criador ou integrante da equipe vigente dele.

    Estar na equipe já dá os poderes sobre o contrato, sem exigir nível de ACL. O serviço de cada rota ainda confere o vínculo (`exigir_edicao`).
    """
    from app.services.contratos import servico_contratos  # import tardio: evita ciclo

    try:
        contrato_id = uuid.UUID(str(request.path_params.get("contrato_id")))
    except ValueError:
        contrato_id = None
    if contrato_id is not None:
        contrato = sessao.get(Contrato, contrato_id)
        if contrato is not None and (contrato.criador_id == usuario.id or servico_contratos.integra_equipe(contrato, usuario)):
            return usuario
    return _exige_modificacao(usuario=usuario, sessao=sessao)
controle_total = exigir_acl(RECURSO, NivelAcl.CONTROLE_TOTAL)


def pode_lancar_ob(
    request: Request, usuario: Usuario = Depends(obter_usuario_atual), sessao: Session = Depends(obter_sessao)
) -> Usuario:
    """Quem pode anexar a OB: quem já edita o contrato (`pode_modificar`) **ou** quem tem a ação própria "Lançar ordem bancária" em algum perfil.

    A ação própria vale em qualquer contrato e **só** para a OB (não dá nenhum outro poder sobre o contrato).
    """
    from app.services import servico_acl
    from app.services.acl_acoes import ACAO_LANCAR_OB

    if servico_acl.tem_acao_no_perfil(sessao, usuario, RECURSO, ACAO_LANCAR_OB):
        return usuario
    return pode_modificar(request=request, usuario=usuario, sessao=sessao)

# Documentação do 403: além da ACL, o serviço confere se o usuário tem vínculo com o contrato
SEM_VINCULO = {
    status.HTTP_403_FORBIDDEN: {
        "model": RespostaErro,
        "description": "ACL insuficiente (`acl_negado`) ou usuário sem vínculo com o contrato (`acesso_negado`): "
        "só o criador, a equipe vigente ou o SuperRoot alteram o contrato.",
    }
}
# Documentação do 400 das rotas que recebem PDF
ARQUIVO_RECUSADO = {
    status.HTTP_400_BAD_REQUEST: {"model": RespostaErro, "description": "Regra violada ou arquivo recusado (não é PDF, vazio, grande demais) (`invalido`)."}
}


@contextmanager
def traduzir_erros(sessao: Session | None = None) -> Iterator[None]:
    """Converte as exceções de domínio no formato de erro da API, desfazendo a transação."""
    # Cada tipo de exceção de domínio vira um código HTTP. O rollback evita que uma gravação
    # parcial feita antes do erro seja confirmada no fim da requisição.
    try:
        yield
    # Registro inexistente (contrato, item, competência...) → 404
    except RegistroNaoEncontrado as erro:
        if sessao:
            sessao.rollback()
        raise nao_encontrado(erro.o_que) from erro
    # Falta de saldo nas NEs sem a ciência de quem fez a ação → 409 com os números do alerta (a tela pergunta e repete)
    except FaltaSaldoNotaEmpenho as erro:
        if sessao:
            sessao.rollback()
        raise ErroApi(status.HTTP_409_CONFLICT, str(erro), "saldo_ne_insuficiente", **erro.dados) from erro
    except MedicaoAcimaDoObjeto as erro:
        if sessao:
            sessao.rollback()
        raise ErroApi(status.HTTP_409_CONFLICT, str(erro), "medicao_acima_do_objeto", **erro.dados) from erro
    # Regra de negócio violada → 400, ou 409 quando for conflito (ex.: duplicidade)
    except ErroRegraContrato as erro:
        if sessao:
            sessao.rollback()
        raise erro_regra(str(erro), erro.conflito) from erro
    # Usuário sem vínculo com o contrato (não é criador, equipe nem SuperRoot) → 403
    except SemPermissaoContrato as erro:
        if sessao:
            sessao.rollback()
        raise ErroApi(status.HTTP_403_FORBIDDEN, str(erro), "acesso_negado") from erro
    # PDF recusado pelo serviço de anexos (vazio, grande demais, não é PDF) → 400
    except ErroAnexo as erro:
        if sessao:
            sessao.rollback()
        raise erro_regra(str(erro), False) from erro


def arquivo_pdf(arquivo: UploadFile) -> tuple:
    """(conteúdo, nome original) de um upload para o serviço de anexos."""
    # O serviço lê o arquivo como fluxo (sem carregar tudo na memória); sem nome, usa um padrão
    return arquivo.file, arquivo.filename or "documento.pdf"
