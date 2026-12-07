#!/usr/bin/env bash
# =============================================================================
# ARQUIVO: atualizar-servidor.sh
# AUTOR: José Eduardo Santana Martins
#
# FINALIDADE:
# Atualiza um servidor do SGI (homologação 0.253 ou produção 0.254) com o código
# de um branch do GitHub, com o sistema em modo de manutenção durante a troca.
#
# RESUMO TÉCNICO:
#  1. Ativa a manutenção (dados/setup/manutencao.lock → nginx mostra manutencao.html)
#     e para os timers sgi-spi-*.timer.
#  2. --backup-rollback: guarda o commit atual e faz pg_dump do banco.
#  3. git fetch + checkout + pull --ff-only do branch (como o dono do projeto).
#  4. --copiar-banco-producao: substitui o banco pela cópia da produção
#     (provisionar_homologacao.py --somente-banco).
#  5. scripts/deploy.sh (pip, alembic, npm ci, ng build) como o dono do projeto;
#     o restart e a verificação de saúde são feitos aqui, como root.
#  6. Sucesso: remove o lock e religa os timers (a página de manutenção sai sozinha).
#  7. Falha com --backup-rollback: volta commit e banco, recompila e reinicia.
#     Se nem o rollback funcionar, a manutenção continua no ar.
#
# Saída: 0 = atualizado; 1 = falhou sem alterar nada ou falhou e o rollback
# funcionou; 2 = falhou e o sistema ficou em manutenção (precisa de intervenção).
#
# CONTEXTO NO SISTEMA:
# Disparado por SSH pela tela de Releases (backend/app/services/releases/executor.py).
# Executar como root:  sudo bash scripts/atualizar-servidor.sh --ramo feat/x [opções]
# =============================================================================
set -uo pipefail
export PYTHONUNBUFFERED=1  # log do provisionador em tempo real (sem TTY o Python bufferiza)

PROJ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIR_SETUP="$PROJ/dados/setup"
LOCK="$DIR_SETUP/manutencao.lock"
PROGRESSO="$DIR_SETUP/progresso.txt"
DIR_BACKUP="/var/lib/sgi-releases"
SAUDE="http://127.0.0.1:8000/api/saude"

RAMO=""
COPIAR_BANCO=0
BACKUP=0
TESTES=1
DESCARTAR=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --ramo) RAMO="${2:-}"; shift 2 ;;
    --copiar-banco-producao) COPIAR_BANCO=1; shift ;;
    --backup-rollback) BACKUP=1; shift ;;
    --sem-testes) TESTES=0; shift ;;
    --descartar-alteracoes-locais) DESCARTAR=1; shift ;;
    *) echo "✗ Opção desconhecida: $1" >&2; exit 1 ;;
  esac
done

[[ "$(id -u)" -eq 0 ]] || { echo "✗ Execute como root (sudo)." >&2; exit 1; }
[[ -n "$RAMO" ]] || { echo "✗ Informe --ramo <branch>." >&2; exit 1; }
# Mesma regra do formulário de nova release: só minúsculas, números, hífens e barras
[[ "$RAMO" =~ ^[a-z0-9][a-z0-9/_.-]*$ ]] || { echo "✗ Nome de branch inválido: $RAMO" >&2; exit 1; }

# Dono do projeto: git, pip e npm rodam como ele (não como root)
DONO="$(stat -c %U "$PROJ")"
como_dono() { sudo -u "$DONO" -H "$@"; }

etapa()    { echo; echo "==> $*"; echo "$*" > "$PROGRESSO" 2>/dev/null || true; }
ok()       { echo "  ✓ $*"; }
erro()     { echo "  ✗ $*" >&2; }

TIMERS=()
ativar_manutencao() {
  mkdir -p "$DIR_SETUP"
  echo "release $RAMO" > "$LOCK"
  # Timers ativos agora (para religar só os que estavam ligados)
  mapfile -t TIMERS < <(systemctl list-units --type=timer --state=active --no-legend 'sgi-spi-*.timer' 2>/dev/null | awk '{print $1}')
  for t in "${TIMERS[@]}"; do systemctl stop "$t" 2>/dev/null || true; done
  ok "Modo de manutenção ativado (${#TIMERS[@]} timers suspensos)"
}

desativar_manutencao() {
  rm -f "$LOCK" "$PROGRESSO"
  for t in "${TIMERS[@]}"; do systemctl start "$t" 2>/dev/null || true; done
  ok "Modo de manutenção desativado"
}

# Enquanto nada foi alterado, qualquer saída inesperada remove a manutenção
ALTEROU=0
ao_sair() {
  local cod=$?
  if [[ $ALTEROU -eq 0 && -f "$LOCK" ]]; then desativar_manutencao; fi
  exit $cod
}
trap ao_sair EXIT

esperar_saude() {
  for _ in $(seq 1 30); do
    curl -fsS -o /dev/null "$SAUDE" 2>/dev/null && return 0
    sleep 2
  done
  return 1
}

# Compila e sobe (deploy.sh sem restart, como o dono; restart e saúde aqui)
compilar_e_subir() {
  local args=()
  [[ ${1:-1} -eq 0 ]] && args+=(--sem-testes)
  como_dono env SGI_SEM_RESTART=1 bash "$PROJ/scripts/deploy.sh" "${args[@]}" || return 1
  systemctl restart sgi-spi-api || return 1
  esperar_saude
}

nome_banco() {
  grep -E '^URL_BANCO_DADOS=' "$PROJ/backend/.env" | sed -E 's#.*/([^/?]+).*#\1#'
}

echo "SGI-SPI — Atualização do servidor $(hostname) para o branch $RAMO"

etapa "Ativando modo de manutenção"
ativar_manutencao

COMMIT_ANTERIOR=""
DUMP=""
if [[ $BACKUP -eq 1 ]]; then
  etapa "Backup do código e do banco"
  COMMIT_ANTERIOR="$(como_dono git -C "$PROJ" rev-parse HEAD)" || { erro "Não consegui ler o commit atual"; exit 1; }
  RAMO_ANTERIOR="$(como_dono git -C "$PROJ" rev-parse --abbrev-ref HEAD)"
  ok "Commit atual: $COMMIT_ANTERIOR ($RAMO_ANTERIOR)"
  mkdir -p "$DIR_BACKUP"; chown postgres "$DIR_BACKUP"; chmod 700 "$DIR_BACKUP"
  BANCO="$(nome_banco)"
  DUMP="$DIR_BACKUP/backup-$(date +%Y%m%d-%H%M%S).dump"
  sudo -u postgres pg_dump -Fc -f "$DUMP" "$BANCO" || { erro "pg_dump falhou"; exit 1; }
  ok "Banco '$BANCO' salvo em $DUMP ($(du -h "$DUMP" | cut -f1))"
  # Mantém só os 5 backups mais recentes
  ls -1t "$DIR_BACKUP"/backup-*.dump 2>/dev/null | tail -n +6 | xargs -r rm -f
fi

etapa "Baixando o código do branch $RAMO"
como_dono git -C "$PROJ" fetch origin "+refs/heads/$RAMO:refs/remotes/origin/$RAMO" \
  || { erro "git fetch falhou (o branch existe no GitHub? a deploy key deste servidor está cadastrada?)"; exit 1; }

# Alterações locais (arquivos versionados modificados ou novos não ignorados)
PENDENTES="$(como_dono git -C "$PROJ" status --porcelain --untracked-files=normal -- . ':!uploads')"
if [[ -n "$PENDENTES" && $DESCARTAR -eq 0 ]]; then
  erro "O servidor tem $(echo "$PENDENTES" | wc -l) arquivo(s) alterado(s) fora do git. Nada foi alterado:"
  echo "$PENDENTES" | head -50
  exit 1
fi

# A partir daqui o servidor foi alterado
ALTEROU=1
FALHOU=0
# O servidor fica exatamente igual ao branch do GitHub. O que o git ignora (.env, dados/,
# node_modules, .venv, dist) e a pasta uploads/ são preservados.
if [[ -n "$PENDENTES" ]]; then
  echo "  Descartando $(echo "$PENDENTES" | wc -l) alteração(ões) local(is) do servidor"
fi
if ! como_dono git -C "$PROJ" checkout -f -B "$RAMO" "origin/$RAMO" \
   || ! como_dono git -C "$PROJ" clean -fd -e uploads/; then
  erro "git checkout falhou"
  FALHOU=1
else
  ok "Código em $(como_dono git -C "$PROJ" log -1 --format='%h %s')"
fi

if [[ $FALHOU -eq 0 && $COPIAR_BANCO -eq 1 ]]; then
  etapa "Copiando o banco de produção"
  python3 "$PROJ/scripts/provisionar_homologacao.py" --somente-banco || { erro "Cópia do banco falhou"; FALHOU=1; }
fi

if [[ $FALHOU -eq 0 ]]; then
  etapa "Instalando dependências, migrando o banco e compilando"
  if compilar_e_subir $TESTES; then
    etapa "Concluído"
    desativar_manutencao
    echo; echo "✓ Servidor atualizado para $RAMO"
    exit 0
  fi
  erro "A atualização falhou ou a API não respondeu em 60 s (veja journalctl -u sgi-spi-api)"
fi

# ---------------------------------------------------------------- falha
if [[ $BACKUP -eq 0 ]]; then
  # Homologação: sem rollback; tenta só subir a API para não deixar o servidor fora do ar
  systemctl restart sgi-spi-api 2>/dev/null || true
  if esperar_saude; then
    desativar_manutencao
    echo "✗ Falhou. A API voltou, mas o servidor pode estar com o código novo pela metade."
    exit 1
  fi
  echo "Falha na atualização: o sistema continua em manutenção." > "$PROGRESSO"
  echo "✗ Falhou e a API não sobe: o servidor continua em manutenção."
  exit 2
fi

etapa "Desfazendo: voltando ao commit $COMMIT_ANTERIOR e restaurando o banco"
RB_OK=1
if [[ "$RAMO_ANTERIOR" != "HEAD" ]]; then
  como_dono git -C "$PROJ" checkout -f "$RAMO_ANTERIOR" && como_dono git -C "$PROJ" reset --hard "$COMMIT_ANTERIOR" || RB_OK=0
else
  como_dono git -C "$PROJ" checkout -f "$COMMIT_ANTERIOR" || RB_OK=0
fi
if [[ $RB_OK -eq 1 ]]; then
  systemctl stop sgi-spi-api || true
  # Recria o banco do zero: tabelas criadas pelas migrações novas não podem sobrar
  BANCO="$(nome_banco)"
  DONO_BANCO="$(sudo -u postgres psql -tAc "SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname='$BANCO'")"
  sudo -u postgres psql -qc "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='$BANCO' AND pid <> pg_backend_pid();" >/dev/null
  if sudo -u postgres dropdb "$BANCO" && sudo -u postgres createdb -O "$DONO_BANCO" "$BANCO"; then
    sudo -u postgres pg_restore -d "$BANCO" "$DUMP" || echo "  ⚠ pg_restore terminou com avisos"
    ok "Banco restaurado do backup"
    compilar_e_subir 0 || RB_OK=0
  else
    erro "Não consegui recriar o banco '$BANCO'"
    RB_OK=0
  fi
fi

if [[ $RB_OK -eq 1 ]]; then
  desativar_manutencao
  echo "✗ A atualização falhou e foi desfeita: o sistema voltou à versão anterior ($COMMIT_ANTERIOR)."
  exit 1
fi
echo "Falha na atualização e no rollback: o sistema continua em manutenção." > "$PROGRESSO"
echo "✗ O rollback também falhou. O sistema continua em manutenção. Backup do banco: $DUMP"
exit 2
