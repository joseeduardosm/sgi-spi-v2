"""
===============================================================================
ARQUIVO: main.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Ponto de entrada do SGI Setup Agent — aplicação FastAPI independente.

RESUMO TÉCNICO:
Cria a aplicação FastAPI, registra os roteadores, inicializa o banco SQLite
no lifespan e disponibiliza a interface de recuperação HTML como arquivos
estáticos. Roda na porta configurada em SETUP_PORTA (padrão 8080).

Para iniciar:
  cd /home/administrador/projeto
  .venv/bin/pip install -r setup_agent/requirements.txt  # primeira vez
  SETUP_ADMIN_HASH="$HASH" .venv/bin/uvicorn setup_agent.main:app --host 0.0.0.0 --port 8080

FINALIDADE DE NEGÓCIO:
É o agente administrativo do SGI. Deve ser o primeiro serviço a subir e o último
a cair. Continua funcionando quando o SGI principal está indisponível, permitindo
diagnóstico e recuperação do sistema.

CONTEXTO NO SISTEMA:
Independente do backend do SGI. Importa somente módulos do próprio setup_agent/.
Gerenciado pelo systemd como sgi-setup-agent.service.
===============================================================================
"""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from setup_agent.banco import inicializar_banco
from setup_agent.routes import ambiente as rota_ambiente
from setup_agent.routes import autenticacao as rota_auth
from setup_agent.routes import git as rota_git
from setup_agent.routes import infraestrutura as rota_infra
from setup_agent.routes import banco as rota_banco
from setup_agent.routes import deploy as rota_deploy
from setup_agent.routes import releases as rota_releases
from setup_agent.routes import manutencao as rota_manutencao
from setup_agent.routes import wizard as rota_wizard

# Diretório da interface de recuperação HTML
_UI_DIR = Path(__file__).parent / "ui"


@asynccontextmanager
async def lifespan(aplicacao: FastAPI):
    """Inicialização e encerramento do Setup Agent.

    Na subida: inicializa o banco SQLite (cria tabelas se não existirem)
    e verifica se há operação interrompida por reinicialização do servidor.
    """
    # Cria as tabelas do SQLite (seguro chamar várias vezes — não recria se já existem)
    inicializar_banco()

    # Verifica se havia operação em andamento antes da reinicialização
    _verificar_operacao_interrompida()

    yield  # a aplicação fica em execução aqui

    # Encerramento gracioso (nada especial por enquanto)


def _verificar_operacao_interrompida():
    """Verifica se o lock de manutenção ficou ativo de um deploy interrompido.

    Se manutencao.lock existir na subida, registra um aviso no banco para
    que o admin resolva manualmente (Fase 6 implementará a recuperação automática).
    """
    from setup_agent.configuracao import obter_configuracao
    config = obter_configuracao()
    lock = config.projeto_path / "dados" / "setup" / "manutencao.lock"
    if lock.exists():
        # Log de aviso (Fase 6 implementará recuperação automática)
        import logging
        logging.warning("AVISO: manutencao.lock encontrado na subida do Setup Agent. "
                        "Um deploy pode ter sido interrompido. Verifique /status.")


app = FastAPI(
    title="SGI Setup Agent",
    description=(
        "Camada administrativa independente do SGI SPI. "
        "Funciona mesmo quando o SGI principal está indisponível. "
        "Acesso em :8080 ou via /api/setup/ no SGI."
    ),
    version="0.1.0",
    lifespan=lifespan,
    # Sem prefixo de versão — as rotas são diretas (/auth, /infra, /status)
)

# CORS: permite acesso do Angular do SGI quando rodando em dev
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Será restringido a origens conhecidas em Fase 1
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Registra roteadores
app.include_router(rota_manutencao.roteador)      # /status e /saude (sem autenticação)
app.include_router(rota_wizard.roteador)           # /wizard/* (sem auth enquanto em andamento)
app.include_router(rota_auth.roteador)             # /auth/login, /auth/sgi, /auth/eu
app.include_router(rota_infra.roteador)            # /infra/* (autenticado)
app.include_router(rota_ambiente.roteador)         # /ambiente/* (autenticado)
app.include_router(rota_git.roteador)              # /git/* (autenticado)
app.include_router(rota_releases.roteador)         # /releases/* (autenticado)
app.include_router(rota_deploy.roteador)           # /deploy/* (autenticado)
app.include_router(rota_banco.roteador)            # /banco/* (autenticado)

# Serve a interface de recuperação HTML como arquivos estáticos
# /ui/* → setup_agent/ui/*
if _UI_DIR.exists():
    app.mount("/ui", StaticFiles(directory=str(_UI_DIR)), name="ui")


@app.get("/", include_in_schema=False)
def raiz():
    """Redireciona a raiz para a interface de recuperação HTML."""
    index = _UI_DIR / "index.html"
    if index.exists():
        return FileResponse(str(index))
    return {"agente": "SGI Setup Agent", "ui": "/ui/index.html", "docs": "/docs"}


@app.get("/wizard", include_in_schema=False)
def pagina_wizard():
    """Interface web do wizard de instalação."""
    wizard_html = _UI_DIR / "wizard.html"
    if wizard_html.exists():
        return FileResponse(str(wizard_html))
    return {"mensagem": "Wizard não disponível. Acesse /docs para a API."}
