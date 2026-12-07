"""
===============================================================================
ARQUIVO: conftest.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Configuração compartilhada dos testes: o pytest carrega este arquivo
automaticamente e prepara banco temporário, LDAP (AD) simulado e usuários.

RESUMO TÉCNICO:
Define as variáveis de ambiente de teste ANTES de importar a aplicação, para
ela usar um PostgreSQL temporário (tests/postgres_temporario.py, mesmo motor da
produção) e chaves falsas, sem tocar nos bancos nem no .env reais. Fixtures (@pytest.fixture) são recursos que os testes pedem pelo
nome do parâmetro: _esquema (cria tabelas uma vez), _banco (limpa as linhas a
cada teste), ad (Active Directory simulado com ldap3 MOCK_SYNC), cliente
(TestClient), token e admin (root). Funções: entrar, cabecalho,
dados_diretorio e criar_usuario.

FINALIDADE DE NEGÓCIO:
Garante que cada teste rode isolado e repetível, com a conta root
(SuperRoot, papel administrativo) e usuários com perfil institucional em dia,
para que as regras do SGI SPI sejam verificadas sem dados reais do órgão.

CONTEXTO NO SISTEMA:
Usa app.main (a API FastAPI), app.core.banco (motor, Base, FabricaSessao),
app.core.seguranca, o modelo Usuario, o cliente_ldap e o serviço de
parâmetros de contratos. Base de todos os test_*.py de backend/tests.

===============================================================================
"""
import atexit
import os
import tempfile
import uuid

import bcrypt
import pytest
from cryptography.fernet import Fernet

from app.core.configuracao import Configuracao  # noqa: E402
from tests import postgres_temporario  # noqa: E402

# Os testes não leem o backend/.env do servidor: só valem os padrões do código e as variáveis abaixo.
# Sem isso o resultado dependia da máquina (ex.: MODO_HOMOLOGACAO=true na dev e na homologação
# simulava todos os e-mails) e as credenciais reais do .env ficavam ao alcance dos testes.
Configuracao.model_config["env_file"] = None

# Configuração isolada: os testes não dependem do backend/.env real nem dos bancos do SGI.
# Pasta temporária exclusiva desta execução (anexos)
_diretorio_temporario = tempfile.mkdtemp(prefix="sgi-spi-testes-")

# Banco: PostgreSQL temporário, o mesmo motor da produção. O processo principal sobe o servidor
# (socket Unix numa pasta temporária, sem porta de rede); os processos do pytest-xdist herdam o
# socket e cada um usa o seu próprio banco.
if postgres_temporario.VARIAVEL_SOCKET not in os.environ:
    os.environ[postgres_temporario.VARIAVEL_SOCKET] = postgres_temporario.iniciar()
    atexit.register(postgres_temporario.parar)
os.environ["URL_BANCO_DADOS"] = postgres_temporario.criar_banco(
    os.environ[postgres_temporario.VARIAVEL_SOCKET], f"teste_{os.environ.get('PYTEST_XDIST_WORKER', 'principal')}"
)
os.environ["CHAVE_SECRETA_JWT"] = "chave-de-teste-com-pelo-menos-32-caracteres"
os.environ["LOGIN_ADMIN"] = "root"
# Hash com rounds=4: bcrypt mais rápido, suficiente para testes
os.environ["HASH_SENHA_ADMIN"] = bcrypt.hashpw(b"senha-teste", bcrypt.gensalt(rounds=4)).decode()
os.environ["MINUTOS_EXPIRACAO_TOKEN"] = "60"
# Chave Fernet nova a cada execução: cifra as senhas de bind LDAP gravadas no banco de teste.
os.environ["CHAVE_CIFRA_LDAP"] = Fernet.generate_key().decode()
os.environ["INTERVALO_SINCRONIZACAO_LDAP_MINUTOS"] = "0"
os.environ["ANEXOS_DIRETORIO"] = f"{_diretorio_temporario}/anexos"
# Notificações: nenhum despacho automático nos testes (cada teste liga o modo ou chama `despachar_pendentes` quando quer enviar)
os.environ["NOTIFICACOES_DESPACHO"] = "desligado"

# Os imports abaixo precisam vir depois das variáveis de ambiente (por isso o `noqa: E402`)
from fastapi.testclient import TestClient  # noqa: E402
from ldap3 import MOCK_SYNC, NONE, Connection, Server  # noqa: E402
from ldap3.core.exceptions import LDAPSocketOpenError  # noqa: E402

import app.models  # noqa: E402,F401
from app.core.banco import Base, FabricaSessao, agora_utc, motor  # noqa: E402
from app.core.seguranca import gerar_hash_senha  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Usuario  # noqa: E402
from app.services import cliente_ldap  # noqa: E402

# Dados do AD simulado: base de busca e conta técnica
BASE_DN = "dc=spi,dc=local"
DN_CONTA_TECNICA = "cn=svc,ou=servicos,dc=spi,dc=local"
SENHA_CONTA_TECNICA = "svc-senha"

# Perfil que satisfaz todos os campos obrigatórios (usuário "em dia", sem restrição)
PERFIL_COMPLETO = {
    "nome_completo": "Pessoa Teste",
    "email": "pessoa@spi.local",
    "ramal": "1234",
    "cargo": "Analista",
    "departamento": "Contratos",
    "andar": "5",
    "predio": "A",
}


class AdSimulado:
    """Active Directory simulado (ldap3 MOCK_SYNC). servidor='fora-do-ar' simula servidor indisponível."""

    def __init__(self) -> None:
        # Servidor em memória: nenhuma conexão de rede é feita
        self.servidor = Server("ad-simulado", get_info=NONE)
        self._conexao = Connection(self.servidor, client_strategy=MOCK_SYNC)
        # Entradas mínimas: a raiz do domínio e a conta técnica de bind
        self._conexao.strategy.add_entry(BASE_DN, {"objectClass": ["top", "domain"], "dc": "spi"})
        self._conexao.strategy.add_entry(
            DN_CONTA_TECNICA, {"objectClass": ["top", "person"], "userPassword": SENHA_CONTA_TECNICA, "cn": "svc"}
        )

    def adicionar_usuario(
        self, login: str, senha: str, nome: str, email: str = "", desativado: bool = False, guid: uuid.UUID | None = None
    ) -> uuid.UUID:
        """Cadastra uma pessoa no AD simulado; devolve o objectGUID gerado."""
        guid = guid or uuid.uuid4()
        self._conexao.strategy.add_entry(
            f"cn={nome},ou=pessoas,{BASE_DN}",
            {
                "objectClass": ["top", "person", "user"],
                "objectCategory": "person",
                "sAMAccountName": login,
                "userPrincipalName": f"{login}@spi.local",
                "displayName": nome,
                "mail": email,
                # 512 = conta normal; 514 = conta desativada (bit ACCOUNTDISABLE)
                "userAccountControl": "514" if desativado else "512",
                "objectGUID": guid.bytes_le,
                "userPassword": senha,
            },
        )
        return guid

    def remover_usuario(self, nome: str) -> None:
        """Remove a pessoa do AD simulado (para testar a desativação na sincronização)."""
        self._conexao.strategy.remove_entry(f"cn={nome},ou=pessoas,{BASE_DN}")

    def fabrica(self, parametros, usuario, senha):
        """Substitui a fábrica de conexões do `cliente_ldap`; o servidor "fora-do-ar" simula falha de rede."""
        if parametros.servidor == "fora-do-ar":
            raise LDAPSocketOpenError("servidor fora do ar")
        # Conexão simulada: o bind confere usuário e senha contra as entradas adicionadas acima.
        return Connection(self.servidor, user=usuario, password=senha, client_strategy=MOCK_SYNC, raise_exceptions=False)


@pytest.fixture(scope="session", autouse=True)
def _esquema():
    """Cria as tabelas uma única vez por processo de teste (recriar a cada teste era o gargalo da suíte)."""
    Base.metadata.create_all(motor)
    yield


@pytest.fixture(autouse=True)
def _banco(_esquema):
    """Banco limpo em todo teste (`autouse=True`): apaga as linhas de todas as tabelas, sem recriar o esquema."""
    with motor.connect() as conexao:
        # Um único TRUNCATE de todas as tabelas: o PostgreSQL resolve a ordem das chaves estrangeiras
        tabelas = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
        conexao.exec_driver_sql(f"TRUNCATE {tabelas} RESTART IDENTITY CASCADE")
        conexao.commit()
    # Os parâmetros de Contratos ficam em cache de memória: cada teste começa do zero. O corte de alertas nasce em 2000 (as competências dos testes
    # são de 2026-01 e seguem o fluxo completo); os testes do corte e das competências retroativas o definem de novo com `definir_parametros`
    from datetime import date

    from app.core.banco import FabricaSessao
    from app.services.contratos import servico_parametros

    servico_parametros.limpar_cache()
    # O desligamento da API (fim do `with TestClient`) avisa os fluxos SSE para encerrarem; em produção o processo
    # termina junto, aqui o próximo teste continua no mesmo processo e precisa do aviso desligado
    from app.services.chamados import tempo_real

    tempo_real._encerramento.clear()
    with FabricaSessao() as sessao:
        servico_parametros.parametros(sessao).corte_alertas_a_partir_de = date(2000, 1, 1)
        sessao.commit()
    yield


@pytest.fixture
def ad(monkeypatch) -> AdSimulado:
    """AD simulado ligado ao `cliente_ldap` só durante o teste (o monkeypatch desfaz no fim)."""
    simulado = AdSimulado()
    monkeypatch.setattr(cliente_ldap, "fabrica_conexao", simulado.fabrica)
    return simulado


@pytest.fixture
def cliente() -> TestClient:
    """Cliente HTTP que chama a API em memória, sem subir servidor."""
    with TestClient(app) as c:  # executa o ciclo de vida (cria a conta root)
        yield c


def entrar(cliente: TestClient, login: str, senha: str) -> str:
    """Faz login e devolve o token JWT (falha o teste se o login não der certo)."""
    r = cliente.post("/api/autenticacao/login", json={"login": login, "senha": senha})
    assert r.status_code == 200, r.text
    return r.json()["token_acesso"]


def cabecalho(cliente: TestClient, login: str, senha: str = "senha-local-1") -> dict[str, str]:
    """Cabeçalho `Authorization` pronto para o usuário informado."""
    return {"Authorization": f"Bearer {entrar(cliente, login, senha)}"}


@pytest.fixture
def token(cliente: TestClient) -> str:
    """Token do root, a conta administrativa criada na inicialização da API."""
    return entrar(cliente, "root", "senha-teste")


@pytest.fixture
def admin(token: str) -> dict[str, str]:
    """Cabeçalho de autorização do root (SuperRoot)."""
    return {"Authorization": f"Bearer {token}"}


def dados_diretorio(**alteracoes) -> dict:
    """Configuração válida de diretório para o AD simulado; os argumentos sobrescrevem campos."""
    dados = {
        "nome": "AD01",
        "servidor": "ad-simulado",
        "porta": 389,
        "usar_ssl": False,
        "base_dn": BASE_DN,
        "bind_dn": DN_CONTA_TECNICA,
        "senha_bind": SENHA_CONTA_TECNICA,
        "ativo": True,
    }
    dados.update(alteracoes)
    return dados


def criar_usuario(login: str, senha: str = "senha-local-1", superusuario: bool = False, completo: bool = True, **perfil) -> int:
    """Cria usuário local direto no banco. `completo` preenche e revalida o perfil."""
    # Perfil revisado agora = usuário "em dia" com a revalidação de 30 dias do perfil institucional.
    campos = {**(PERFIL_COMPLETO if completo else {}), **perfil}
    with FabricaSessao() as sessao:
        usuario = Usuario(login=login, hash_senha=gerar_hash_senha(senha), superusuario=superusuario, **campos)
        if completo:
            usuario.perfil_revisado_em = agora_utc()
        sessao.add(usuario)
        sessao.commit()
        return usuario.id
