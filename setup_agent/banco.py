"""
===============================================================================
ARQUIVO: banco.py
AUTOR: José Eduardo Santana Martins

FINALIDADE:
Inicializa e fornece sessões para o banco SQLite do Setup Agent (setup.db).

RESUMO TÉCNICO:
Usa SQLAlchemy síncrono com SQLite. O banco fica em setup_agent/data/setup.db —
separado do PostgreSQL do SGI, nunca sobrescrito por syncs de banco de produção.
A função `inicializar_banco()` cria as tabelas na subida do agente; `obter_sessao()`
é a dependência FastAPI padrão.

FINALIDADE DE NEGÓCIO:
Armazena releases, aprovações, pipelines, implantações e configurações do agente
com durabilidade garantida mesmo quando o PostgreSQL está indisponível.

CONTEXTO NO SISTEMA:
Importado por main.py (na inicialização) e pelas rotas/services que precisam
persistir dados.
===============================================================================
"""

from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from setup_agent.configuracao import obter_configuracao


class Base(DeclarativeBase):
    """Classe base de todos os modelos ORM do Setup Agent."""
    pass


# Engine criada na primeira importação; recriada em testes com path diferente
_engine = None
_SessionLocal = None


def _montar_engine():
    """Cria o engine SQLite e garante que o diretório data/ existe."""
    config = obter_configuracao()
    data_path: Path = config.data_path
    data_path.mkdir(parents=True, exist_ok=True)
    db_path = data_path / "setup.db"

    # check_same_thread=False porque FastAPI pode usar threads diferentes entre requests
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})

    # WAL mode: leituras não bloqueiam escritas (importante para o SSE de logs)
    with engine.connect() as conn:
        conn.execute(text("PRAGMA journal_mode=WAL"))
        conn.execute(text("PRAGMA foreign_keys=ON"))
        conn.commit()

    return engine


def obter_engine():
    """Engine SQLite do Setup Agent (singleton)."""
    global _engine
    if _engine is None:
        _engine = _montar_engine()
    return _engine


def inicializar_banco():
    """Cria todas as tabelas do Setup Agent (chamado no lifespan do FastAPI).

    Importa todos os modelos para que o SQLAlchemy os conheça antes de criar as tabelas.
    Se uma tabela já existe, o SQLAlchemy a mantém (não destrói dados).
    """
    # Importa os modelos para registrá-los no metadata da Base
    import setup_agent.models.admin  # noqa: F401
    import setup_agent.models.release  # noqa: F401
    import setup_agent.models.pipeline  # noqa: F401
    import setup_agent.models.wizard  # noqa: F401
    import setup_agent.models.ambiente  # noqa: F401
    import setup_agent.models.banco  # noqa: F401

    Base.metadata.create_all(bind=obter_engine())


def obter_sessao():
    """Dependência FastAPI: entrega uma sessão SQLite e fecha ao terminar o request."""
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=obter_engine())

    sessao: Session = _SessionLocal()
    try:
        yield sessao
    finally:
        sessao.close()


from contextlib import contextmanager


@contextmanager
def obter_sessao_sincrona():
    """Context manager para uso fora de requests FastAPI (services, threads de background)."""
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=obter_engine())

    sessao: Session = _SessionLocal()
    try:
        yield sessao
    finally:
        sessao.close()
