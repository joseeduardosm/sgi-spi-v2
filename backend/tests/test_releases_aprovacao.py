# Criado por José Eduardo Santana Martins
# Testes da aprovação de releases: envio com aprovadores, convites só com a holog no ar, todos aprovam,
# reprovação com justificativa, novas rodadas, ações do root, lembretes e o dev fechado para quem não é root.

import asyncio
import uuid
from datetime import timedelta

import pytest

from app.core.banco import FabricaSessao, agora_utc
from app.core.configuracao import obter_configuracao
from app.models.release import ESTADO_APROVADA, ESTADO_EM_HOLOG, ESTADO_REPROVADA, Release, ReleaseHistorico
from app.services import cliente_smtp
from app.services.releases import aprovacao, executor
from app.services.releases.servico_releases import ErroRelease
from tests.conftest import cabecalho, criar_usuario

INSTRUCOES = "<p>Teste a <strong>medição</strong></p><script>alert(1)</script>"


@pytest.fixture
def emails(monkeypatch):
    """Troca o envio pelo servidor SMTP por um registro das mensagens (aceitas)."""
    enviadas: list = []

    def falso(_sessao, mensagem):
        enviadas.append(mensagem)
        return cliente_smtp.ResultadoSmtp(True, 1, "ok")

    monkeypatch.setattr(aprovacao.servico_smtp, "enviar_email", falso)
    return enviadas


@pytest.fixture
def cenario(cliente, admin, emails):
    """Release em desenvolvimento e dois aprovadores com e-mail."""
    ana = criar_usuario("ana", email="ana@exemplo.gov.br", nome_completo="Ana Aprovadora")
    beto = criar_usuario("beto", email="beto@exemplo.gov.br", nome_completo="Beto Aprovador")
    with FabricaSessao() as sessao:
        release = Release(nome="Correções", ramo=f"feat/x-{uuid.uuid4().hex[:6]}")
        sessao.add(release)
        sessao.commit()
        return release.id, ana, beto


def _enviar(release_id, aprovadores, prazo=None):
    """Envia para a homologação como o root e simula o fim da atualização."""
    with FabricaSessao() as sessao:
        root = sessao.query(__import__("app.models.usuario", fromlist=["Usuario"]).Usuario).filter_by(login="root").one()
        aprovacao.enviar_para_homologacao(sessao, release_id, root, aprovadores, INSTRUCOES, prazo or agora_utc() + timedelta(days=3))
        sessao.commit()


def _holog(release_id, sucesso=True):
    with FabricaSessao() as sessao:
        aprovacao.holog_concluida(sessao, release_id, sucesso)
        sessao.commit()


def _release(release_id) -> Release:
    with FabricaSessao() as sessao:
        release = sessao.get(Release, release_id)
        sessao.expunge_all()
        return release


def _eventos(release_id) -> list[str]:
    with FabricaSessao() as sessao:
        return [h.evento for h in sessao.query(ReleaseHistorico).filter_by(release_id=release_id).order_by(ReleaseHistorico.em)]


def _url(release_id, acao=""):
    return f"/api/aprovacoes/releases/{release_id}{acao}"


def test_envio_exige_aprovador_instrucoes_e_prazo_futuro(cenario):
    rid, ana, _ = cenario
    with FabricaSessao() as sessao:
        from app.models.usuario import Usuario
        root = sessao.query(Usuario).filter_by(login="root").one()
        with pytest.raises(ErroRelease, match="ao menos um aprovador"):
            aprovacao.enviar_para_homologacao(sessao, rid, root, [], INSTRUCOES, agora_utc() + timedelta(days=1))
        with pytest.raises(ErroRelease, match="o que os aprovadores devem testar"):
            aprovacao.enviar_para_homologacao(sessao, rid, root, [ana], "<p> </p>", agora_utc() + timedelta(days=1))
        with pytest.raises(ErroRelease, match="data e hora futura"):
            aprovacao.enviar_para_homologacao(sessao, rid, root, [ana], INSTRUCOES, agora_utc() - timedelta(minutes=1))


def test_convite_so_sai_com_a_holog_no_ar_e_todos_precisam_aprovar(cliente, cenario, emails):
    rid, ana, beto = cenario
    _enviar(rid, [ana, beto])
    r = _release(rid)
    assert (r.estado, r.rodada) == (ESTADO_EM_HOLOG, 1)
    assert "<script>" not in r.instrucoes_teste and "<strong>medição</strong>" in r.instrucoes_teste
    # Antes da holog subir: nenhum e-mail e ninguém responde
    assert emails == []
    assert cliente.post(_url(rid, "/aprovar"), headers=cabecalho(cliente, "ana")).status_code == 409
    _holog(rid)
    assert sorted(m.para[0] for m in emails) == ["ana@exemplo.gov.br", "beto@exemplo.gov.br"]
    convite = emails[0]
    assert convite.envio_real is True and "http://10.23.0.253" in convite.texto and f"/aprovacoes/{rid}" in convite.texto
    assert "medição" in convite.html and "<script>" not in convite.html
    # O aprovador vê a release, o que testar e o prazo
    ana_h = cabecalho(cliente, "ana")
    lida = cliente.get(_url(rid), headers=ana_h).json()
    assert lida["pode_responder"] is True and lida["minha_situacao"] == "pendente" and lida["link_homologacao"] == "http://10.23.0.253"
    assert [a["nome"] for a in lida["aprovadores"]] == ["Ana Aprovadora", "Beto Aprovador"]
    # Quem não é aprovador não vê nem responde
    criar_usuario("carla")
    assert cliente.get(_url(rid), headers=cabecalho(cliente, "carla")).status_code == 404
    assert cliente.post(_url(rid, "/aprovar"), headers=cabecalho(cliente, "carla")).status_code == 403
    # Um aprova: ainda em homologação; responder de novo não vale
    assert cliente.post(_url(rid, "/aprovar"), headers=ana_h).json()["minha_situacao"] == "aprovado"
    assert cliente.post(_url(rid, "/aprovar"), headers=ana_h).status_code == 409
    assert _release(rid).estado == ESTADO_EM_HOLOG
    # Todos aprovaram: a release fica aprovada
    assert cliente.post(_url(rid, "/aprovar"), headers=cabecalho(cliente, "beto")).status_code == 200
    assert _release(rid).estado == ESTADO_APROVADA
    assert _eventos(rid) == ["enviada", "convites_enviados", "aprovado", "aprovado", "release_aprovada"]


def test_holog_que_falha_nao_avisa_ninguem(cenario, emails):
    rid, ana, _ = cenario
    _enviar(rid, [ana])
    _holog(rid, sucesso=False)
    assert emails == [] and _eventos(rid) == ["enviada", "holog_falhou"]


def test_reprovacao_exige_justificativa_reprova_na_hora_e_nova_rodada_recomeca(cliente, cenario, emails):
    rid, ana, beto = cenario
    _enviar(rid, [ana, beto])
    _holog(rid)
    beto_h = cabecalho(cliente, "beto")
    assert cliente.post(_url(rid, "/reprovar"), json={"justificativa": "ruim"}, headers=beto_h).status_code == 422
    r = cliente.post(_url(rid, "/reprovar"), json={"justificativa": "O total da medição não bate"}, headers=beto_h)
    assert r.status_code == 200 and r.json()["minha_situacao"] == "reprovado"
    release = _release(rid)
    assert (release.estado, release.comentario) == (ESTADO_REPROVADA, "O total da medição não bate")
    # Ana não respondeu: a rodada terminou sem a resposta dela
    ana_h = cabecalho(cliente, "ana")
    assert cliente.get(_url(rid), headers=ana_h).json()["minha_situacao"] == "encerrado"
    assert cliente.post(_url(rid, "/aprovar"), headers=ana_h).status_code == 409
    # O dev corrige e envia de novo (só para a Ana): nova rodada, novo convite; Beto sai da lista dele
    emails.clear()
    _enviar(rid, [ana])
    _holog(rid)
    assert [m.para[0] for m in emails] == ["ana@exemplo.gov.br"]
    assert cliente.get(_url(rid), headers=beto_h).status_code == 404
    assert cliente.get("/api/aprovacoes/releases", headers=beto_h).json() == []
    assert cliente.post(_url(rid, "/aprovar"), headers=ana_h).status_code == 200
    assert _release(rid).estado == ESTADO_APROVADA and _release(rid).rodada == 2
    assert _eventos(rid) == ["enviada", "convites_enviados", "reprovado", "enviada", "convites_enviados", "aprovado", "release_aprovada"]


def test_root_cobra_troca_e_so_aprova_no_lugar_depois_do_prazo(cliente, admin, cenario, emails):
    rid, ana, beto = cenario
    _enviar(rid, [ana, beto])
    _holog(rid)
    aprovadores = {a["usuario"]["id"]: a["id"] for a in cliente.get(f"/api/releases/{rid}", headers=admin).json()["aprovadores_atuais"]}
    # Cobrar: reenvia o convite
    emails.clear()
    assert cliente.post(f"/api/releases/{rid}/aprovadores/{aprovadores[ana]}/cobrar", headers=admin).status_code == 200
    assert [m.para[0] for m in emails] == ["ana@exemplo.gov.br"]
    # Trocar: Ana sai, Carla entra e é convidada
    carla = criar_usuario("carla", email="carla@exemplo.gov.br")
    r = cliente.post(f"/api/releases/{rid}/aprovadores/{aprovadores[ana]}/trocar", json={"usuario_id": carla}, headers=admin)
    assert r.status_code == 200 and sorted(a["usuario"]["id"] for a in r.json()["aprovadores_atuais"]) == sorted([beto, carla])
    assert emails[-1].para == ["carla@exemplo.gov.br"]
    assert cliente.get(_url(rid), headers=cabecalho(cliente, "ana")).status_code == 404
    # Aprovar no lugar: antes do prazo, não
    url = f"/api/releases/{rid}/aprovadores/{aprovadores[beto]}/aprovar-em-nome"
    assert cliente.post(url, json={"justificativa": "Testado por telefone"}, headers=admin).status_code == 409
    with FabricaSessao() as sessao:
        sessao.get(Release, rid).prazo_teste = agora_utc() - timedelta(minutes=1)
        sessao.commit()
    assert cliente.post(url, json={"justificativa": "Testado por telefone"}, headers=admin).status_code == 200
    assert cliente.post(_url(rid, "/aprovar"), headers=cabecalho(cliente, "carla")).status_code == 200
    assert _release(rid).estado == ESTADO_APROVADA
    historico = cliente.get(f"/api/releases/{rid}/historico", headers=admin).json()
    assert [h["evento"] for h in historico] == ["enviada", "convites_enviados", "cobranca", "aprovador_trocado", "aprovado_em_nome",
                                                 "aprovado", "release_aprovada"]
    # Aprovadores só respondem pela tela própria: as rotas do root continuam exigindo o root
    assert cliente.get(f"/api/releases/{rid}", headers=cabecalho(cliente, "carla")).status_code == 403


def test_smtp_que_falha_libera_a_rodada_registra_o_motivo_e_cobrar_reenvia_o_convite(cliente, admin, cenario, monkeypatch):
    """SMTP fora (ex.: senha que o dev não decifra): ninguém é dado como avisado, o motivo fica no histórico, os aprovadores
    respondem pela tela e "Cobrar", com o SMTP de volta, manda o convite completo (não o lembrete)."""
    rid, ana, beto = cenario
    monkeypatch.setattr(aprovacao.servico_smtp, "enviar_email", lambda _s, _m: cliente_smtp.ResultadoSmtp(False, 0, "senha não decifrada"))
    _enviar(rid, [ana, beto])
    _holog(rid)
    detalhe = cliente.get(f"/api/releases/{rid}", headers=admin).json()
    assert detalhe["rodada_liberada"] is True
    assert all(a["email_enviado_em"] is None for a in detalhe["aprovadores_atuais"])
    convites = cliente.get(f"/api/releases/{rid}/historico", headers=admin).json()[-1]
    assert convites["evento"] == "convites_enviados" and convites["dados"]["enviados"] == []
    assert sorted(convites["dados"]["falharam"]) == ["Ana Aprovadora", "Beto Aprovador"] and convites["dados"]["erros"] == ["senha não decifrada"]
    # O aprovador já responde pela tela
    assert cliente.get(_url(rid), headers=cabecalho(cliente, "beto")).json()["pode_responder"] is True
    # SMTP de volta: "Cobrar" manda o convite completo e marca o envio
    enviadas = []
    monkeypatch.setattr(aprovacao.servico_smtp, "enviar_email", lambda _s, m: enviadas.append(m) or cliente_smtp.ResultadoSmtp(True, 1, "ok"))
    aprovador_ana = next(a["id"] for a in detalhe["aprovadores_atuais"] if a["usuario"]["id"] == ana)
    assert cliente.post(f"/api/releases/{rid}/aprovadores/{aprovador_ana}/cobrar", headers=admin).status_code == 200
    assert [m.assunto for m in enviadas] == ["Aprovação da release Correções"]
    depois = cliente.get(f"/api/releases/{rid}", headers=admin).json()["aprovadores_atuais"]
    assert [a["email_enviado_em"] is not None for a in sorted(depois, key=lambda a: a["usuario"]["id"] != ana)] == [True, False]


def test_lembretes_na_vespera_e_no_prazo_uma_vez_cada(cenario, emails):
    rid, ana, beto = cenario
    prazo = agora_utc() + timedelta(days=3)
    _enviar(rid, [ana, beto], prazo)
    _holog(rid)
    with FabricaSessao() as sessao:
        aprovacao.aprovar(sessao, rid, sessao.get(__import__("app.models.usuario", fromlist=["Usuario"]).Usuario, beto))
        sessao.commit()
    emails.clear()
    with FabricaSessao() as sessao:
        assert aprovacao.enviar_lembretes(sessao, prazo - timedelta(days=2)) == 0  # longe do prazo
    with FabricaSessao() as sessao:
        assert aprovacao.enviar_lembretes(sessao, prazo - timedelta(hours=5)) == 1  # véspera: só a Ana (Beto já aprovou)
    with FabricaSessao() as sessao:
        assert aprovacao.enviar_lembretes(sessao, prazo - timedelta(hours=4)) == 0  # não repete
    with FabricaSessao() as sessao:
        assert aprovacao.enviar_lembretes(sessao, prazo + timedelta(minutes=1)) == 1  # venceu
    with FabricaSessao() as sessao:
        assert aprovacao.enviar_lembretes(sessao, prazo + timedelta(hours=1)) == 0
    assert [m.para[0] for m in emails] == ["ana@exemplo.gov.br", "ana@exemplo.gov.br"]
    assert "venceu" in emails[1].texto


def test_dev_fechado_para_quem_nao_e_root(cliente, admin, cenario, monkeypatch):
    rid, ana, _ = cenario
    monkeypatch.setattr(obter_configuracao(), "ambiente", "desenvolvimento")
    ana_h = cabecalho(cliente, "ana")
    sessao_ana = cliente.get("/api/autenticacao/sessao", headers=ana_h)
    assert sessao_ana.status_code == 200 and sessao_ana.json()["somente_aprovacao_release"] is True
    r = cliente.get("/api/contratos", headers=ana_h)
    assert r.status_code == 403 and r.json()["codigo"] == "somente_aprovacao_release"
    assert cliente.get("/api/aprovacoes/releases", headers=ana_h).status_code == 200
    # O root continua com tudo
    assert cliente.get("/api/autenticacao/sessao", headers=admin).json()["somente_aprovacao_release"] is False
    assert cliente.get("/api/releases", headers=admin).status_code == 200


def test_fora_do_dev_nada_muda(cliente, cenario):
    ana_h = cabecalho(cliente, "ana")
    assert cliente.get("/api/autenticacao/sessao", headers=ana_h).json()["somente_aprovacao_release"] is False


def test_envio_real_sai_mesmo_em_modo_homologacao(monkeypatch):
    monkeypatch.setattr(obter_configuracao(), "modo_homologacao", True)
    parametros = cliente_smtp.ParametrosSmtp(servidor="smtp.invalid", porta=25, seguranca="nenhuma", usuario="", senha="",
                                             remetente_email="sgi@exemplo.gov.br", remetente_nome="SGI")
    tentativas = []

    def conectar(_p):
        tentativas.append(1)
        raise OSError("sem rede")

    monkeypatch.setattr(cliente_smtp, "_conectar", conectar)
    simulado = cliente_smtp.enviar(parametros, cliente_smtp.Mensagem(para=["a@b.c"], assunto="x", texto="x"))
    assert simulado.simulado and tentativas == []
    real = cliente_smtp.enviar(parametros, cliente_smtp.Mensagem(para=["a@b.c"], assunto="x", texto="x", envio_real=True))
    assert not real.sucesso and tentativas == [1]


def test_provisionar_holog_exige_os_aprovadores(cliente, admin, cenario, monkeypatch):
    rid, ana, _ = cenario
    iniciadas = []
    monkeypatch.setattr(executor, "iniciar_operacao", lambda *a, **k: iniciadas.append(a))
    monkeypatch.setattr(executor, "acompanhar_log", lambda *a: _vazio())
    assert cliente.post(f"/api/releases/{rid}/provisionar-holog", headers=admin).status_code == 422
    prazo = (agora_utc() + timedelta(days=2)).isoformat()
    r = cliente.post(f"/api/releases/{rid}/provisionar-holog", json={"aprovadores_ids": [ana], "instrucoes": INSTRUCOES, "prazo": prazo}, headers=admin)
    assert r.status_code == 200 and iniciadas and iniciadas[0][1] == "holog"
    assert _release(rid).rodada == 1


async def _vazio():
    if False:
        yield ""


# ---------------------------------------------------------------------------
# Subida direta para a produção (exceção do root, decisão de 2026-12-08)
# ---------------------------------------------------------------------------

SHA_TOPO = "abc1234def5678abc1234def5678abc1234def56"


@pytest.fixture
def direta(monkeypatch):
    """Simula o GitHub (topo do branch) e o executor; devolve as operações iniciadas."""
    from app.services.releases import github
    iniciadas: list = []

    async def topo(_ramo):
        return SHA_TOPO

    monkeypatch.setattr(github, "obter_sha_ramo", topo)
    monkeypatch.setattr(executor, "iniciar_operacao", lambda *a, **k: iniciadas.append(a))
    monkeypatch.setattr(executor, "acompanhar_log", lambda *a: _vazio())
    return iniciadas


def _direta(cliente, h, rid, nome="Correções", justificativa="Correção urgente aprovada pela chefia."):
    return cliente.post(f"/api/releases/{rid}/producao-direta", json={"justificativa": justificativa, "nome_confirmado": nome}, headers=h)


def test_producao_direta_confere_nome_justificativa_e_so_root(cliente, admin, cenario, direta):
    rid, ana, _ = cenario
    r = _direta(cliente, cabecalho(cliente, "ana"), rid)
    assert r.status_code == 403
    r = _direta(cliente, admin, rid, nome="correções")
    assert r.status_code == 400 and r.json()["codigo"] == "confirmacao_invalida"
    r = _direta(cliente, admin, rid, justificativa="urgente")
    assert r.status_code == 400 and r.json()["codigo"] == "justificativa_curta"
    assert not direta and _release(rid).estado == "desenvolvimento"


def test_producao_direta_encerra_rodada_sem_aviso_e_instala_o_topo(cliente, admin, cenario, emails, direta):
    rid, ana, beto = cenario
    _enviar(rid, [ana, beto])
    _holog(rid)
    emails.clear()
    r = _direta(cliente, admin, rid)
    assert r.status_code == 200, r.text
    assert direta == [(rid, "prod_direta", _release(rid).ramo, SHA_TOPO)]
    release = _release(rid)
    assert release.estado == "em_producao" and release.testes_commit == SHA_TOPO
    with FabricaSessao() as sessao:
        situacoes = {a.situacao for a in sessao.get(Release, rid).aprovadores}
        evento = sessao.query(ReleaseHistorico).filter_by(release_id=rid, evento="producao_direta").one()
        assert evento.texto == "Correção urgente aprovada pela chefia."
        assert evento.dados["commit"] == SHA_TOPO and evento.dados["estado_anterior"] == ESTADO_EM_HOLOG
    assert situacoes == {"encerrado"}
    assert emails == []  # encerra sem avisar
    # Já em produção: recusa
    assert _direta(cliente, admin, rid).status_code == 409


def test_producao_direta_usa_o_comando_sem_testes(monkeypatch):
    comandos, tarefas = [], []

    class Tarefa:
        def add_done_callback(self, _f):
            pass

    monkeypatch.setattr(executor, "_comando_atualizar", lambda ramo, commit, opcoes: comandos.append((ramo, commit, opcoes)) or "cmd")
    monkeypatch.setattr(executor, "_adquirir_trava", lambda *a: None)
    monkeypatch.setattr(executor, "_novo_log", lambda *a: None)
    monkeypatch.setattr(executor, "_rodar", lambda *a: tarefas.append(a))
    monkeypatch.setattr(executor.asyncio, "create_task", lambda _c: Tarefa())
    monkeypatch.setattr(executor, "_tarefas", set())
    executor.iniciar_operacao(uuid.uuid4(), "prod_direta", "feat/x", SHA_TOPO)
    assert comandos == [("feat/x", SHA_TOPO, "--backup-rollback --sem-testes --descartar-alteracoes-locais")]
    assert tarefas[0][1] == "prod_direta" and tarefas[0][-1] == SHA_TOPO  # o commit segue para o avanço da base


@pytest.mark.parametrize("codigo,estado,avancou", [(0, "concluida", True), (1, "falha_producao", False)])
def test_producao_direta_termina_como_o_deploy(cenario, monkeypatch, tmp_path, codigo, estado, avancou):
    from app.services.releases import github
    rid, _, _ = cenario
    with FabricaSessao() as sessao:
        sessao.get(Release, rid).estado = "em_producao"
        sessao.commit()
    avancos = []

    async def avancar(sha):
        avancos.append(sha)

    monkeypatch.setattr(executor, "DIR_LOGS", tmp_path)
    monkeypatch.setattr(executor, "_executar_ssh", lambda *a: codigo)
    monkeypatch.setattr(github, "avancar_ramo_base", avancar)
    asyncio.run(executor._rodar(rid, "prod_direta", "h", "u", "cmd", False, SHA_TOPO))
    assert _release(rid).estado == estado
    assert avancos == ([SHA_TOPO] if avancou else [])
