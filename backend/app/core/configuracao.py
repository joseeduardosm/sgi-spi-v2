# Criado por José Eduardo Santana Martins
# Este arquivo serve para ler a configuração da aplicação das variáveis de ambiente e do backend/.env.
"""Configuração da aplicação, lida de variáveis de ambiente e do arquivo backend/.env.

Cada atributo de `Configuracao` corresponde a uma variável de ambiente com o mesmo nome em
maiúsculas (ex.: `url_banco_dados` ↔ `URL_BANCO_DADOS`). Variáveis do sistema têm prioridade
sobre o arquivo `.env`. Os valores sem padrão são obrigatórios: a API não sobe sem eles.
"""

import subprocess
from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# Pasta `backend/` (dois níveis acima deste arquivo: app/core/ → app/ → backend/)
DIRETORIO_BACKEND = Path(__file__).resolve().parents[2]


def versao_do_git() -> str:
    """Versão em execução pelo Git: a tag aprovada (ex.: "v2026.11.06") ou "tag-N-gcommit" se houver commits depois dela.

    Sem tag nenhuma, o commit curto; sem Git (ex.: cópia sem .git), "0.1.0". A tela de Versões e o `/api/saude` mostram este valor,
    e a atualização pelo SGI confere por ele que a versão nova subiu."""
    try:
        r = subprocess.run(["git", "-C", str(DIRETORIO_BACKEND.parent), "describe", "--tags", "--always"], capture_output=True, text=True, timeout=10)
        return (r.stdout.strip() or "0.1.0") if r.returncode == 0 else "0.1.0"
    except (OSError, subprocess.SubprocessError):
        return "0.1.0"


class Configuracao(BaseSettings):
    """Todas as configurações da API, validadas pelo Pydantic na inicialização.

    Campos `SecretStr` (chaves e hashes) não aparecem em logs nem em mensagens de erro: o valor
    real só é lido com `.get_secret_value()`.
    """

    model_config = SettingsConfigDict(
        # Arquivo .env ao lado do código do backend
        env_file=DIRETORIO_BACKEND / ".env",
        env_file_encoding="utf-8",
        # Variáveis desconhecidas no .env são ignoradas em vez de derrubar a inicialização
        extra="ignore",
    )

    # Identificação da aplicação e prefixo comum de todas as rotas (/api/...)
    nome_aplicacao: str = "sgi-spi"
    # Vem do Git na subida da API (`versao_do_git`); a variável VERSAO_APLICACAO no .env ainda pode fixar outro valor
    versao_aplicacao: str = Field(default_factory=versao_do_git)
    ambiente: str = "producao"
    prefixo_api: str = "/api"

    # JWT
    # Chave que assina os tokens de acesso; trocá-la invalida todas as sessões abertas
    chave_secreta_jwt: SecretStr = Field(..., min_length=32)
    algoritmo_jwt: str = "HS256"
    # Validade do token de acesso (depois disso o usuário precisa entrar de novo)
    minutos_expiracao_token: int = Field(60, gt=0)
    # Renovação deslizante: quem usa o sistema recebe um token novo quando faltam menos de N minutos para vencer
    # (a sessão só cai depois de `minutos_expiracao_token` de inatividade). `horas_sessao_maxima` > 0 limita a duração
    # total da sessão mesmo com uso contínuo (0 = sem limite).
    minutos_renovacao_token: int = Field(30, ge=1)
    horas_sessao_maxima: int = Field(0, ge=0)

    # Banco de dados (PostgreSQL). Ex.: postgresql+psycopg://usuario:senha@localhost:5432/banco
    url_banco_dados: str

    # Chave Fernet usada para cifrar a senha de bind dos diretórios LDAP.
    # Trocar a chave torna ilegíveis as senhas já gravadas (será preciso informá-las de novo).
    chave_cifra_ldap: SecretStr
    # Intervalo da sincronização automática do diretório ativo. 0 desativa a rotina.
    intervalo_sincronizacao_ldap_minutos: int = Field(15, ge=0, le=1440)
    # Hora (0 a 23) em que o parabéns automático de aniversário é enviado. -1 desativa a rotina.
    hora_parabens_aniversario: int = Field(8, ge=-1, le=23)
    # Tempo máximo de espera por uma resposta do servidor LDAP
    tempo_limite_ldap_segundos: int = Field(5, gt=0, le=60)

    # Conta administrativa principal (SuperRoot local). A senha é armazenada somente como hash
    # bcrypt e é aplicada ao usuário no banco a cada inicialização da API.
    login_admin: str = "root"
    hash_senha_admin: SecretStr
    nome_admin: str = "Administrador"

    # Anexos (PDFs) guardados fora do banco. O banco guarda só os metadados e a chave relativa
    # do arquivo neste diretório (AAAA/MM/<uuid>.pdf).
    anexos_diretorio: Path = DIRETORIO_BACKEND.parent / "dados" / "anexos"
    # Backups gerais (banco + anexos em .zip), gerados e importados pela tela Administração › Backup (só SuperRoot)
    backups_diretorio: Path = DIRETORIO_BACKEND.parent / "dados" / "backups"
    # Atualização do sistema pela tela Administração › Versões: pedido, andamento e log (lidos pela unidade sgi-spi-atualizar)
    atualizacao_diretorio: Path = DIRETORIO_BACKEND.parent / "dados" / "atualizacao"
    # Ramo do GitHub que a homologação acompanha ("Atualizar homologação" leva ao último commit dele); a produção só instala tags aprovadas
    atualizacao_ramo: str = "estado-atual-servidor"
    # Tamanho máximo de cada PDF enviado; o Nginx precisa aceitar um pouco mais que isso
    anexos_tamanho_maximo_mb: int = Field(25, gt=0, le=200)

    # Notificações do navegador (Web Push, chaves VAPID geradas por `scripts/gerar-chaves-vapid.py`). Sem as três, o canal fica indisponível.
    chave_publica_vapid: str = ""
    chave_privada_vapid: SecretStr = SecretStr("")
    # Contato do servidor para os serviços de push, no formato `mailto:alguem@sp.gov.br`
    contato_vapid: str = ""
    # Como as notificações saem depois do commit: `thread` (padrão, em segundo plano), `sincrono` (na hora, usado nos testes) ou
    # `desligado` (só o timer `despachar` envia)
    notificacoes_despacho: str = Field("thread", pattern="^(thread|sincrono|desligado)$")
    # Notificações cientes ou encerradas há mais de N meses saem da caixa e da busca (continuam no banco, para auditoria)
    notificacoes_meses_na_caixa: int = Field(6, ge=1, le=120)

    # Ambiente de homologação: nada sai do servidor. E-mails e pop-ups do navegador são **simulados** (ficam registrados
    # como enviados, com a nota "Simulado (homologação)"), a conferência do SIGEO, a sincronização com o LDAP e o
    # parabéns de aniversário não rodam, e a tela mostra a faixa "HOMOLOGAÇÃO"
    modo_homologacao: bool = False

    # Endereço do sistema usado nos links dos e-mails (ex.: link direto para a etapa da competência)
    url_publica: str = "https://portal.spi.sp.gov.br"
    # Tomador que deve constar nas notas fiscais (SPI) e setor do Financeiro, que confere as retenções
    tomador_cnpj: str = "96480850000103"
    setor_financeiro: str = "Diretoria de Orçamento e Finanças"
    # Setor da CGP (Coordenadoria de Gestão de Pessoas): administra o Módulo RH (inclui os setores filhos)
    setor_cgp: str = "Coordenadoria de Gestão de Pessoas"
    # Setor da Coordenadoria de Gestão e Infraestrutura (CGI): dá andamento nos números "Reservado CGI" do Protocolo (inclui os setores filhos)
    setor_reserva_protocolo: str = "Coordenadoria de Gestão e Infraestrutura"
    # Serviço de Apoio Administrativo (SAA): vê os tipos de documento do Protocolo restritos a um setor (inclui os setores filhos)
    setor_apoio_administrativo: str = "Serviço de Apoio Administrativo"

    # Contratações (ETP e TR): versões guardadas por documento, minutos sem edição que abrem uma "sessão" nova (a versão automática
    # guarda o estado de antes da primeira edição) e dias de revisão parada até o aviso ao criador
    contratacoes_limite_versoes: int = Field(100, ge=10)
    contratacoes_sessao_minutos: int = Field(30, ge=1)
    contratacoes_dias_aviso: int = Field(5, ge=1)

    # Protocolo: dias de reserva sem documento anexado até o aviso ao responsável (e de novo ao dobro)
    protocolo_dias_aviso: int = Field(5, ge=1)

    # Assinatura de e-mail institucional (imagem e HTML): textos fixos e prefixo do telefone (ramal = últimos dígitos)
    assinatura_secretaria: str = "Secretaria de Parcerias em Investimentos – SPI"
    assinatura_endereco: str = "Rua Iaiá, 126 - Itaim Bibi"
    assinatura_cidade: str = "São Paulo/SP – CEP 04542-906"
    assinatura_telefone_prefixo: str = "(11) 3702-"

    # Importação do Módulo de Contratos do SGI SPI (botão do SuperRoot em /contratos). As senhas são
    # digitadas na tela a cada execução e nunca gravadas.
    migracao_sgi_host: str = "10.23.1.220"
    migracao_sgi_usuario: str = "administrador"
    migracao_local_host: str = "127.0.0.1"
    migracao_local_usuario: str = "administrador"
    # Pasta onde os dados extraídos do SGI ficam guardados durante a importação
    migracao_diretorio: Path = DIRETORIO_BACKEND.parent / "dados" / "migracao-sgi"

    # Origens liberadas para CORS (apenas quando o frontend não é servido pelo mesmo Nginx)
    origens_cors: list[str] = []

    # Módulo Releases — esteira dev → holog → produção
    # Token do GitHub com permissão `repo` para criar e mesclar branches
    github_token: SecretStr = SecretStr("")
    # Repositório no formato "dono/repo" (ex.: joseeduardosm/sgi-spi-v2)
    github_repo: str = "joseeduardosm/sgi-spi-v2"
    # Branch principal (base para novas features e destino do merge)
    github_ramo_base: str = "estado-atual-servidor"
    # Esteira de releases: SSH por chave para a homologação e a produção. Em cada servidor a chave só
    # executa /usr/local/sbin/sgi-atualizar-servidor (command= no authorized_keys); nenhuma senha fica aqui.
    # Instalação: docs/manuais/releases-servidores.md
    esteira_chave_ssh: str = "/home/administrador/.ssh/sgi_esteira"
    holog_host: str = "10.23.0.253"
    # Endereço da homologação no e-mail dos aprovadores da release
    url_homologacao: str = "http://10.23.0.253"
    holog_user: str = "administrador"
    prod_host: str = "10.23.0.254"
    prod_user: str = "administrador"
    # Pasta do projeto no srvdev (o Commit & Push roda aqui mesmo, sem SSH)
    dev_proj: str = "/home/administrador/projeto"


@lru_cache
def obter_configuracao() -> Configuracao:
    """Configuração única da aplicação.

    O `lru_cache` faz o arquivo .env ser lido uma só vez: as chamadas seguintes devolvem o mesmo
    objeto, sem custo. Os testes alteram atributos desse objeto para simular outras configurações.
    """
    return Configuracao()
