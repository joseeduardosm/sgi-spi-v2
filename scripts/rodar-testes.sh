#!/usr/bin/env bash
# =============================================================================
# ARQUIVO: rodar-testes.sh
# AUTOR: José Eduardo Santana Martins
#
# FINALIDADE:
# Rodar os testes automáticos obrigatórios do SGI (backend e frontend) e
# resumir o resultado numa linha que a esteira de releases consegue ler.
#
# RESUMO TÉCNICO:
#  - Backend: pytest em paralelo (-n 8) num PostgreSQL temporário e isolado
#    (tests/postgres_temporario.py), sem ler o backend/.env do servidor.
#  - Frontend: ng test --watch=false.
#  - Cada suíte roda até o fim mesmo se a anterior falhar, para o resumo trazer as duas.
#  - Última linha: __testes__:aprovados|falharam:<resumo>. Saída 0 = todos
#    passaram; 1 = alguma falha.
#
# FINALIDADE DE NEGÓCIO:
# Na homologação os testes rodam depois que o sistema já subiu: a equipe valida
# pelo frontend mesmo com falhas, que ficam registradas na release. A produção
# só recebe o commit com todos os testes obrigatórios aprovados.
#
# CONTEXTO NO SISTEMA:
# Chamado por scripts/atualizar-servidor.sh (como o dono do projeto, nunca
# root) e lido por backend/app/services/releases/executor.py. Também serve
# para rodar tudo à mão: bash scripts/rodar-testes.sh
# =============================================================================
set -uo pipefail
PROJ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SAIDA="$(mktemp -d)"
trap 'rm -rf "$SAIDA"' EXIT

echo "==> Testes do backend (pytest, PostgreSQL temporário)"
( cd "$PROJ/backend" && .venv/bin/pytest -q -n 8 -p no:cacheprovider ) 2>&1 | tee "$SAIDA/backend.txt"
COD_BACK=${PIPESTATUS[0]}
# Última linha do pytest: "N failed, M passed, ... in Xs" (sem os segundos, que não interessam ao resumo)
RES_BACK="$(grep -E '[0-9]+ (passed|failed|error)' "$SAIDA/backend.txt" | tail -1 | sed -E 's/=+//g; s/ in [0-9.]+s.*//; s/^ +| +$//g')"

echo; echo "==> Testes do frontend (ng test)"
( cd "$PROJ/frontend" && npx ng test --watch=false ) 2>&1 | tee "$SAIDA/frontend.txt"
COD_FRONT=${PIPESTATUS[0]}
RES_FRONT="$(sed -E 's/\x1b\[[0-9;]*m//g' "$SAIDA/frontend.txt" | grep -E '^ *Tests +[0-9]' | tail -1 | sed -E 's/^ *Tests +//; s/ +\(.*//; s/ +$//')"

RESUMO="backend: ${RES_BACK:-sem resumo (código $COD_BACK)}; frontend: ${RES_FRONT:-sem resumo (código $COD_FRONT)}"
echo
if [[ $COD_BACK -eq 0 && $COD_FRONT -eq 0 ]]; then
  echo "✓ Todos os testes passaram ($RESUMO)"
  echo "__testes__:aprovados:$RESUMO"
  exit 0
fi
echo "✗ Há testes falhando ($RESUMO)"
echo "__testes__:falharam:$RESUMO"
exit 1
