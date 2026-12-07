# Criado por José Eduardo Santana Martins
# Testes da esteira de releases: estados de falha, trava de uma operação por vez e execução em segundo plano.

import asyncio
import uuid

import pytest

from app.core.banco import FabricaSessao
from app.models.release import (
    TESTES_APROVADOS,
    TESTES_FALHARAM,
    TESTES_NAO_EXECUTADOS,
    ESTADO_APROVADA,
    ESTADO_CONCLUIDA,
    ESTADO_EM_HOLOG,
    ESTADO_FALHA_HOLOG,
    ESTADO_FALHA_PRODUCAO,
    Release,
)
from app.services.releases import executor, servico_releases
from app.services.releases.servico_releases import ErroRelease


def _criar_release(estado: str = "desenvolvimento", testes: str | None = None) -> uuid.UUID:
    with FabricaSessao() as sessao:
        release = Release(nome="Teste", ramo=f"feat/teste-{uuid.uuid4().hex[:6]}", estado=estado,
                          testes_situacao=testes, testes_commit="abc1234" if testes else None)
        sessao.add(release)
        sessao.commit()
        return release.id


def _estado(release_id: uuid.UUID) -> str:
    with FabricaSessao() as sessao:
        return sessao.get(Release, release_id).estado


@pytest.fixture
def logs(tmp_path, monkeypatch):
    """Logs e trava num diretório temporário."""
    monkeypatch.setattr(executor, "DIR_LOGS", tmp_path)
    monkeypatch.setattr(executor, "ARQUIVO_TRAVA", tmp_path / "trava.json")
    return tmp_path


# ------------------------------------------------------------------ estados
def test_falha_holog_permite_provisionar_de_novo():
    rid = _criar_release(ESTADO_EM_HOLOG)
    with FabricaSessao() as sessao:
        servico_releases.registrar_resultado(sessao, rid, "holog", sucesso=False)
        sessao.commit()
    assert _estado(rid) == ESTADO_FALHA_HOLOG
    with FabricaSessao() as sessao:
        servico_releases.marcar_em_holog(sessao, rid)
        sessao.commit()
    assert _estado(rid) == ESTADO_EM_HOLOG


def test_falha_holog_nao_permite_aprovar():
    """Aprovação agora é dos aprovadores da rodada (decisão de 2026-12-07); com a holog em falha, ninguém responde."""
    from app.services.releases import aprovacao

    rid = _criar_release(ESTADO_FALHA_HOLOG)
    with FabricaSessao() as sessao, pytest.raises(ErroRelease):
        aprovacao.aprovar(sessao, rid, usuario=type("U", (), {"id": 1})())


def test_falha_producao_permite_novo_deploy():
    rid = _criar_release(ESTADO_APROVADA, TESTES_APROVADOS)
    with FabricaSessao() as sessao:
        servico_releases.marcar_em_producao(sessao, rid)
        servico_releases.registrar_resultado(sessao, rid, "prod", sucesso=False)
        sessao.commit()
    assert _estado(rid) == ESTADO_FALHA_PRODUCAO
    with FabricaSessao() as sessao:
        servico_releases.marcar_em_producao(sessao, rid)
        servico_releases.registrar_resultado(sessao, rid, "prod", sucesso=True)
        sessao.commit()
    assert _estado(rid) == ESTADO_CONCLUIDA


def test_deploy_exige_aprovacao():
    rid = _criar_release(ESTADO_FALHA_HOLOG)
    with FabricaSessao() as sessao, pytest.raises(ErroRelease):
        servico_releases.marcar_em_producao(sessao, rid)


# ------------------------------------------------------------------ trava
def test_uma_operacao_por_vez(logs):
    a, b = uuid.uuid4(), uuid.uuid4()
    executor._adquirir_trava(a, "holog")
    assert executor.operacao_em_andamento()["release_id"] == str(a)
    with pytest.raises(executor.OperacaoEmAndamento):
        executor._adquirir_trava(b, "prod")
    executor._liberar_trava()
    executor._adquirir_trava(b, "prod")
    assert executor.operacao_em_andamento()["operacao"] == "prod"


def test_trava_orfa_e_removida(logs):
    # Trava de um processo que não existe mais (API reiniciada no meio)
    (logs / "trava.json").write_text('{"release_id": "x", "operacao": "holog", "pid": 999999999, "inicio": 0}')
    assert executor.operacao_em_andamento() is None
    executor._adquirir_trava(uuid.uuid4(), "holog")


# ------------------------------------------------------------------ execução em segundo plano
def _simular_ssh(monkeypatch, linhas: list[str], codigo: int, comandos: list[str]):
    def falso(host, usuario, comando, arquivo):
        comandos.append(comando)
        for linha in linhas:
            arquivo.write(linha + "\n")
        return codigo

    monkeypatch.setattr(executor, "_executar_ssh", falso)


@pytest.mark.parametrize(("codigo", "esperado"), [(0, ESTADO_EM_HOLOG), (1, ESTADO_FALHA_HOLOG)])
def test_holog_grava_resultado_pelo_codigo_de_saida(logs, monkeypatch, codigo, esperado):
    rid = _criar_release(ESTADO_EM_HOLOG)
    comandos: list[str] = []
    _simular_ssh(monkeypatch, ["==> Ativando modo de manutenção", "✓ ok"], codigo, comandos)

    async def cenario():
        executor.iniciar_operacao(rid, "holog", "feat/x")
        recebidas = [linha async for linha in executor.acompanhar_log(rid, "holog")]
        await asyncio.gather(*executor._tarefas)
        return recebidas

    recebidas = asyncio.run(cenario())
    assert "==> Ativando modo de manutenção" in recebidas
    assert _estado(rid) == esperado
    assert executor.operacao_em_andamento() is None  # trava liberada
    assert executor.ler_log(rid, "holog")["codigo_saida"] == codigo
    assert "--copiar-banco-producao" in comandos[0] and "--backup-rollback" not in comandos[0]
    # Só os argumentos do sgi-atualizar-servidor: o servidor busca o branch e roda o script dessa versão
    assert comandos[0].startswith("--ramo feat/x ") and "--descartar-alteracoes-locais" in comandos[0]


def _simular_github(monkeypatch, erro: Exception | None = None) -> list[str]:
    """Troca o avanço da branch base no GitHub por um registro (ou pelo `erro`)."""
    avancos: list[str] = []

    async def falso(sha: str) -> None:
        if erro:
            raise erro
        avancos.append(sha)

    monkeypatch.setattr(executor.github, "avancar_ramo_base", falso)
    return avancos


def test_prod_usa_backup_e_rollback_sem_testes_e_o_commit_testado(logs, monkeypatch):
    rid = _criar_release(ESTADO_APROVADA, TESTES_APROVADOS)
    comandos: list[str] = []
    _simular_ssh(monkeypatch, [], 0, comandos)
    avancos = _simular_github(monkeypatch)

    async def cenario():
        executor.iniciar_operacao(rid, "prod", "feat/x", "abc1234")
        await asyncio.gather(*executor._tarefas)

    asyncio.run(cenario())
    assert "--backup-rollback" in comandos[0] and "--sem-testes" in comandos[0]
    # Instala exatamente o commit testado na homologação, com o script dessa mesma versão
    assert "--commit abc1234" in comandos[0]
    # Fica igual ao git; as alterações locais vão para o backup (e voltam no rollback)
    assert "--descartar-alteracoes-locais" in comandos[0]
    assert _estado(rid) == ESTADO_CONCLUIDA
    # A branch base das releases avança até o commit instalado: a próxima release nasce do código da produção
    assert avancos == ["abc1234"]


def test_prod_que_falha_nao_avanca_a_branch_base(logs, monkeypatch):
    rid = _criar_release(ESTADO_APROVADA, TESTES_APROVADOS)
    _simular_ssh(monkeypatch, [], 1, [])
    avancos = _simular_github(monkeypatch)

    async def cenario():
        executor.iniciar_operacao(rid, "prod", "feat/x", "abc1234")
        await asyncio.gather(*executor._tarefas)

    asyncio.run(cenario())
    assert _estado(rid) == ESTADO_FALHA_PRODUCAO and avancos == []


def test_erro_ao_avancar_a_branch_base_so_vira_aviso(logs, monkeypatch):
    rid = _criar_release(ESTADO_APROVADA, TESTES_APROVADOS)
    _simular_ssh(monkeypatch, [], 0, [])
    _simular_github(monkeypatch, RuntimeError("422 não é avanço"))

    async def cenario():
        executor.iniciar_operacao(rid, "prod", "feat/x", "abc1234")
        await asyncio.gather(*executor._tarefas)

    asyncio.run(cenario())
    log = executor.ler_log(rid, "prod")
    assert _estado(rid) == ESTADO_CONCLUIDA and log["codigo_saida"] == 0
    assert any("[AVISO] Não consegui avançar a branch base" in linha for linha in log["linhas"])


def test_erro_de_ssh_vira_falha(logs, monkeypatch, tmp_path):
    """Sem a chave da esteira a conexão nem é tentada; a falha fica no log e na release."""
    rid = _criar_release(ESTADO_EM_HOLOG)
    monkeypatch.setattr(executor.obter_configuracao(), "esteira_chave_ssh", str(tmp_path / "nao_existe"))

    async def cenario():
        executor.iniciar_operacao(rid, "holog", "feat/x")
        await asyncio.gather(*executor._tarefas)

    asyncio.run(cenario())
    assert _estado(rid) == ESTADO_FALHA_HOLOG
    assert any("Chave SSH da esteira não encontrada" in linha for linha in executor.ler_log(rid, "holog")["linhas"])


@pytest.mark.parametrize(("ramo", "commit"), [("feat/x; rm -rf /", None), ("feat/x --sem-testes", None),
                                              ("feat/../x", None), ("feat/x", "abc1234; id")])
def test_ramo_ou_commit_invalido_nem_conecta(logs, monkeypatch, ramo, commit):
    """O servidor separa os argumentos por espaço: nome com espaço ou caractere estranho é recusado antes."""
    comandos: list[str] = []
    _simular_ssh(monkeypatch, [], 0, comandos)
    with pytest.raises(ValueError):
        executor.iniciar_operacao(uuid.uuid4(), "prod" if commit else "holog", ramo, commit)
    assert comandos == [] and executor.operacao_em_andamento() is None


# ------------------------------------------------------------------ commit & push local
def _git(cwd, *args):
    import subprocess
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


def test_commit_push_troca_para_o_branch_da_release_e_envia(tmp_path, monkeypatch):
    import io
    import os
    import subprocess

    monkeypatch.setattr(executor, "_ambiente_git_com_token", lambda: dict(os.environ))
    remoto, dev = tmp_path / "remoto.git", tmp_path / "dev"
    _git(tmp_path, "init", "-q", "--bare", str(remoto))
    _git(tmp_path, "clone", "-q", str(remoto), str(dev))
    _git(dev, "config", "user.email", "t@t"); _git(dev, "config", "user.name", "t")
    (dev / "a.txt").write_text("1")
    _git(dev, "add", "."); _git(dev, "commit", "-qm", "base"); _git(dev, "branch", "-M", "main")
    _git(dev, "push", "-q", "origin", "main")
    _git(dev, "push", "-q", "origin", "main:feat/release")      # branch criado no GitHub pela release
    _git(dev, "checkout", "-qb", "feat/outro")                  # srvdev em outro branch...
    (dev / "b.txt").write_text("pendente")                      # ...com alteração pendente

    log = io.StringIO()
    assert executor._commit_push_local(str(dev), "feat/release", "minha mensagem", log) == 0
    atual = subprocess.run(["git", "-C", str(dev), "branch", "--show-current"], capture_output=True, text=True).stdout.strip()
    assert atual == "feat/release"
    msg = subprocess.run(["git", "-C", str(remoto), "log", "-1", "--format=%s", "feat/release"], capture_output=True, text=True).stdout.strip()
    assert msg == "minha mensagem"


def test_commit_push_sem_token_falha_com_mensagem(monkeypatch):
    import io

    def sem_token():
        raise RuntimeError("GITHUB_TOKEN não configurado no backend/.env.")

    monkeypatch.setattr(executor, "_ambiente_git_com_token", sem_token)
    log = io.StringIO()
    try:
        executor._commit_push_local("/nao/existe", "feat/x", "m", log)
    except RuntimeError as exc:
        assert "GITHUB_TOKEN" in str(exc)


# ------------------------------------------------------------------ testes automáticos da homologação
@pytest.mark.parametrize(("linhas", "situacao", "resumo"), [
    (["__commit__:abc1234", "__testes__:aprovados:backend: 951 passed; frontend: 40 passed"], TESTES_APROVADOS,
     "backend: 951 passed; frontend: 40 passed"),
    (["__commit__:abc1234", "__testes__:falharam:backend: 3 failed, 948 passed; frontend: 40 passed"], TESTES_FALHARAM,
     "backend: 3 failed, 948 passed; frontend: 40 passed"),
    (["__commit__:abc1234"], TESTES_NAO_EXECUTADOS, "O provisionamento terminou sem o resultado dos testes."),
])
def test_holog_grava_o_resultado_dos_testes_sem_bloquear_a_homologacao(logs, monkeypatch, linhas, situacao, resumo):
    rid = _criar_release(ESTADO_EM_HOLOG)
    _simular_ssh(monkeypatch, linhas, 0, [])

    async def cenario():
        executor.iniciar_operacao(rid, "holog", "feat/x")
        await asyncio.gather(*executor._tarefas)

    asyncio.run(cenario())
    with FabricaSessao() as sessao:
        r = sessao.get(Release, rid)
        # A holog sobe mesmo com testes falhando: a release continua pronta para validar pelo frontend
        assert (r.estado, r.testes_situacao, r.testes_resumo, r.testes_commit) == (ESTADO_EM_HOLOG, situacao, resumo, "abc1234")


@pytest.mark.parametrize("testes", [None, TESTES_FALHARAM, TESTES_NAO_EXECUTADOS])
def test_producao_bloqueada_sem_os_testes_aprovados(testes):
    rid = _criar_release(ESTADO_APROVADA, testes)
    with FabricaSessao() as sessao, pytest.raises(ErroRelease) as erro:
        servico_releases.marcar_em_producao(sessao, rid)
    assert erro.value.codigo == "testes_pendentes" and erro.value.status_http == 409


def test_nova_homologacao_descarta_o_resultado_anterior():
    rid = _criar_release(ESTADO_FALHA_HOLOG, TESTES_APROVADOS)
    with FabricaSessao() as sessao:
        servico_releases.marcar_em_holog(sessao, rid)
        sessao.commit()
    with FabricaSessao() as sessao:
        r = sessao.get(Release, rid)
        assert (r.testes_situacao, r.testes_commit) == (None, None)


def test_prod_sem_commit_testado_nao_inicia(logs):
    with pytest.raises(ValueError):
        executor.iniciar_operacao(uuid.uuid4(), "prod", "feat/x")
