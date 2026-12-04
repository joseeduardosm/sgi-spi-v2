#!/usr/bin/env bash
# =============================================================================
# ARQUIVO: instalar-com-codex.sh
# AUTOR: José Eduardo Santana Martins
#
# FINALIDADE:
# Ponto de entrada único do novo instalador SGI-SPI (Codex).
# Faz o bootstrap do ambiente Python isolado e delega tudo ao principal.py.
#
# RESUMO TÉCNICO:
# Script bash mínimo que:
# 1. Instala git e python3-venv se necessário (apt-get)
# 2. Baixa o pacote codex/ do GitHub se não estiver no mesmo diretório
# 3. Cria venv em /opt/sgi-codex/.venv (isolado do venv do SGI)
# 4. Instala as dependências do instalador
# 5. Executa scripts/codex/principal.py
#
# NEGÓCIO:
# Permite instalar o SGI-SPI do zero num servidor Ubuntu limpo com um único
# arquivo .sh, sem precisar copiar nada mais.
#
# CONTEXTO NO SISTEMA:
# Deve ser executado como root (sudo) no servidor de destino.
# O SGI ainda não existe nesse servidor.
# =============================================================================
set -euo pipefail

# ---------------------------------------------------------------------------
# Configurações
# ---------------------------------------------------------------------------
GIT_REPO="https://github.com/joseeduardosm/sgi-spi-v2.git"
GIT_RAMO="estado-atual-servidor"
VENV_DIR=/opt/sgi-codex/.venv
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CODEX_DIR="$SCRIPT_DIR/codex"
CODEX_TMP="/tmp/sgi-codex-bootstrap"

# ---------------------------------------------------------------------------
# Cores para output (sem depender de Rich ainda)
# ---------------------------------------------------------------------------
VERDE='\033[0;32m'
AMARELO='\033[1;33m'
VERMELHO='\033[0;31m'
RESET='\033[0m'

info()  { echo -e "  ${VERDE}→${RESET} $*"; }
aviso() { echo -e "  ${AMARELO}⚠${RESET}  $*"; }
erro()  { echo -e "  ${VERMELHO}✗${RESET} $*" >&2; exit 1; }

# ---------------------------------------------------------------------------
# Passo 0: Garante root
# ---------------------------------------------------------------------------
if [ "$(id -u)" -ne 0 ]; then
    erro "Execute como root: sudo bash instalar-com-codex.sh"
fi

echo ""
echo "  SGI-SPI Installer (Codex)"
echo "  ========================="
echo ""

# ---------------------------------------------------------------------------
# Passo 1: Instala dependências mínimas do bootstrap (git + python3-venv)
# ---------------------------------------------------------------------------
PRECISAM_APT=()
command -v python3 >/dev/null 2>&1 || PRECISAM_APT+=("python3")
command -v git     >/dev/null 2>&1 || PRECISAM_APT+=("git")

# Verifica python3-venv + ensurepip (venv importável não garante que ensurepip existe)
PY_VER=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>/dev/null || echo "3")
if ! python3 -c "import venv, ensurepip" >/dev/null 2>&1; then
    # pacote correto é python3.12-venv (não python33.12-venv)
    PRECISAM_APT+=("python3-venv" "python${PY_VER}-venv")
fi

if [ ${#PRECISAM_APT[@]} -gt 0 ]; then
    info "Instalando dependências mínimas: ${PRECISAM_APT[*]}"
    DEBIAN_FRONTEND=noninteractive apt-get install -y -q "${PRECISAM_APT[@]}" >/dev/null 2>&1 \
        || aviso "Algumas instalações falharam — pode ser que já estejam instaladas"
fi

# ---------------------------------------------------------------------------
# Passo 2: Verifica Python 3.10+
# ---------------------------------------------------------------------------
PY_OK=$(python3 -c "import sys; print('ok' if sys.version_info >= (3,10) else 'nok')" 2>/dev/null || echo "nok")
if [ "$PY_OK" != "ok" ]; then
    PY_VER=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>/dev/null || echo "?")
    erro "Python $PY_VER encontrado; necessário 3.10+."
fi

# ---------------------------------------------------------------------------
# Passo 3: Baixa o pacote codex/ do GitHub se não estiver aqui
# ---------------------------------------------------------------------------
if [ ! -f "$CODEX_DIR/principal.py" ]; then
    info "Pacote codex/ não encontrado localmente — clonando do GitHub..."

    # Remove clone antigo se existir
    rm -rf "$CODEX_TMP"

    # Clona apenas os commits mais recentes (--depth=1) para ser rápido
    git clone --depth=1 --branch "$GIT_RAMO" "$GIT_REPO" "$CODEX_TMP" \
        || erro "Falha ao clonar o repositório. Verifique conectividade com o GitHub."

    # Copia apenas o diretório codex para o mesmo local do script
    cp -r "$CODEX_TMP/scripts/codex" "$SCRIPT_DIR/"

    # Limpa o clone temporário
    rm -rf "$CODEX_TMP"
    info "Pacote codex/ obtido do GitHub ✓"
fi

# Verifica se o codex está completo agora
if [ ! -f "$CODEX_DIR/principal.py" ]; then
    erro "Pacote codex/ ainda não encontrado em $CODEX_DIR. Verifique o repositório."
fi

REQS="$CODEX_DIR/requirements.txt"

# ---------------------------------------------------------------------------
# Passo 4: Cria o venv isolado do instalador (se necessário)
# ---------------------------------------------------------------------------
if [ ! -f "$VENV_DIR/bin/pip" ]; then
    info "Criando ambiente Python isolado em $VENV_DIR ..."
    mkdir -p "$(dirname "$VENV_DIR")"
    rm -rf "$VENV_DIR"  # remove venv quebrado se existir
    python3 -m venv "$VENV_DIR" \
        || erro "Falha ao criar venv. Verifique: apt-get install python${PY_VER}-venv"
    "$VENV_DIR/bin/pip" install -q --upgrade pip
fi

# ---------------------------------------------------------------------------
# Passo 5: Instala/atualiza dependências do instalador
# ---------------------------------------------------------------------------
REQS_HASH_FILE="$VENV_DIR/.reqs_hash"
REQS_HASH_NOW=$(md5sum "$REQS" 2>/dev/null | cut -d' ' -f1 || echo "")
REQS_HASH_OLD=$(cat "$REQS_HASH_FILE" 2>/dev/null || echo "")

if [ "$REQS_HASH_NOW" != "$REQS_HASH_OLD" ]; then
    info "Instalando dependências do instalador..."
    "$VENV_DIR/bin/pip" install -q -r "$REQS" \
        || erro "Falha ao instalar dependências do instalador."
    echo "$REQS_HASH_NOW" > "$REQS_HASH_FILE"
    info "Dependências instaladas ✓"
fi

# ---------------------------------------------------------------------------
# Passo 6: Executa o instalador Python
# O exec substitui este processo para sinais (Ctrl-C) chegarem ao Python
# ---------------------------------------------------------------------------
exec "$VENV_DIR/bin/python" "$CODEX_DIR/principal.py" "$@"
