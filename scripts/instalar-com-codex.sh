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
# Script bash mínimo que garante Python 3.10+, cria um venv em /opt/sgi-codex/
# (separado do venv do SGI), instala as dependências do instalador e executa
# scripts/codex/principal.py com todos os argumentos recebidos.
#
# NEGÓCIO:
# Permite instalar o SGI-SPI do zero num servidor Ubuntu limpo com um único
# comando, sem depender de nenhum componente do SGI já instalado.
#
# CONTEXTO NO SISTEMA:
# Deve ser executado como root (sudo) no servidor de destino.
# O SGI ainda não existe nesse servidor — o instalador não pode depender dele.
# =============================================================================
set -euo pipefail

VENV_DIR=/opt/sgi-codex/.venv
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CODEX_DIR="$SCRIPT_DIR/codex"
REQS="$CODEX_DIR/requirements.txt"

# ----------------------------------------------------------------------------
# Verifica Python 3.10+
# ----------------------------------------------------------------------------
if ! command -v python3 &>/dev/null; then
    echo "ERRO: python3 não encontrado. Instale com: apt-get install -y python3"
    exit 1
fi

PY_VER=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
PY_OK=$(python3 -c "import sys; print('ok' if sys.version_info >= (3,10) else 'nok')")
if [ "$PY_OK" != "ok" ]; then
    echo "ERRO: Python $PY_VER encontrado; necessário 3.10 ou superior."
    exit 1
fi

# ----------------------------------------------------------------------------
# Cria venv isolado na primeira execução (ou se foi removido)
# O venv fica em /opt para sobreviver rsync e reinstalações do projeto
# ----------------------------------------------------------------------------
if [ ! -f "$VENV_DIR/bin/python" ]; then
    echo "Criando ambiente Python isolado em $VENV_DIR ..."
    mkdir -p "$(dirname "$VENV_DIR")"
    python3 -m venv "$VENV_DIR"
    "$VENV_DIR/bin/pip" install -q --upgrade pip
fi

# Instala/atualiza dependências sempre que requirements.txt mudar
# Comparamos o hash para evitar reinstalar desnecessariamente
REQS_HASH_FILE="$VENV_DIR/.reqs_hash"
REQS_HASH_NOW=$(md5sum "$REQS" 2>/dev/null | cut -d' ' -f1 || echo "")
REQS_HASH_OLD=$(cat "$REQS_HASH_FILE" 2>/dev/null || echo "")

if [ "$REQS_HASH_NOW" != "$REQS_HASH_OLD" ]; then
    echo "Instalando dependências do instalador..."
    "$VENV_DIR/bin/pip" install -q -r "$REQS"
    echo "$REQS_HASH_NOW" > "$REQS_HASH_FILE"
fi

# ----------------------------------------------------------------------------
# Executa o instalador Python
# O exec substitui este processo para que sinais (Ctrl-C) cheguem ao Python
# ----------------------------------------------------------------------------
exec "$VENV_DIR/bin/python" "$CODEX_DIR/principal.py" "$@"
