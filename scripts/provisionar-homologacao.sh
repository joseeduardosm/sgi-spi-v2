#!/usr/bin/env bash
# =============================================================================
# ARQUIVO: provisionar-homologacao.sh
# AUTOR: José Eduardo Santana Martins
#
# FINALIDADE:
# Provisiona o servidor de homologação (10.23.0.253) com o código e banco
# de dados mais recentes do servidor de produção (10.23.0.254).
#
# RESUMO TÉCNICO:
# Bootstrap bash mínimo que verifica Python 3.10+ e executa o script
# provisionar_homologacao.py no mesmo diretório. Sem prompts.
#
# NEGÓCIO:
# Permite sincronizar o ambiente de homologação com produção com um único
# comando, sem intervenção humana. Ideal para testes antes de deploy.
#
# CONTEXTO NO SISTEMA:
# Deve ser executado como root (sudo) no servidor de homologação 10.23.0.253.
# =============================================================================
set -euo pipefail

# Cores
VERDE='\033[0;32m'
VERMELHO='\033[0;31m'
RESET='\033[0m'

info()  { echo -e "  ${VERDE}→${RESET} $*"; }
erro()  { echo -e "  ${VERMELHO}✗${RESET} $*" >&2; exit 1; }

if [ "$(id -u)" -ne 0 ]; then
    erro "Execute como root: sudo bash provisionar-homologacao.sh"
fi

echo ""
echo "  SGI-SPI — Provisionamento de Homologação"
echo "  ========================================="
echo ""

# Instala dependências mínimas do bootstrap
PRECISAM=()
command -v python3 >/dev/null 2>&1 || PRECISAM+=("python3")
command -v sshpass >/dev/null 2>&1 || PRECISAM+=("sshpass")

if [ ${#PRECISAM[@]} -gt 0 ]; then
    info "Instalando dependências mínimas: ${PRECISAM[*]}"
    DEBIAN_FRONTEND=noninteractive apt-get install -y -q "${PRECISAM[@]}" >/dev/null 2>&1
fi

# Verifica Python 3.10+
PY_OK=$(python3 -c "import sys; print('ok' if sys.version_info >= (3,10) else 'nok')" 2>/dev/null || echo "nok")
if [ "$PY_OK" != "ok" ]; then
    erro "Python 3.10+ necessário."
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "$SCRIPT_DIR/provisionar_homologacao.py" "$@"
