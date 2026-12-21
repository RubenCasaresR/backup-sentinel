#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
STATE="${BS_PREVIEW_STATE:-$ROOT/.lab/preview}"
LOGS="$STATE/logs"
DB="$STATE/admin.sqlite3"
HOLD="$ROOT/.lab/phase21/RESOURCE-HOLD"
VENV_PY="$ROOT/.lab/venv/bin/python"
ALEMBIC="$ROOT/.lab/venv/bin/alembic"
UVICORN="$ROOT/.lab/venv/bin/uvicorn"
VITE_BIN="$ROOT/frontend/node_modules/.bin/vite"
BACKEND_PID="$STATE/backend.pid"
FRONTEND_PID="$STATE/frontend.pid"
BACKEND_LOG="$LOGS/backend.log"
FRONTEND_LOG="$LOGS/frontend.log"
BACKEND_PORT=8000
FRONTEND_PORT=5173
MOCK_URL="http://127.0.0.1:$FRONTEND_PORT/?mode=mock"
DEMO_URL="http://127.0.0.1:$FRONTEND_PORT/?mode=local"

usage() {
  cat <<'EOF'
Uso: scripts/preview.sh <comando>

Comandos:
  status         Estado del hold, procesos, puertos, base y logs. No inicia nada.
  prepare        Crea la base SQLite demostrativa y carga el dataset ficticio.
  create-admin   Crea el primer administrador por CLI interactiva.
  start mock     Inicia solo Vite en 127.0.0.1:5173 en modo MOCK.
  start demo     Inicia FastAPI en 127.0.0.1:8000 y Vite en modo LOCAL DEMO.
  stop           Detiene únicamente los procesos iniciados por este lanzador.
  logs           Muestra las últimas líneas de los logs locales.
  help           Muestra esta ayuda.

El arranque se bloquea mientras exista .lab/phase21/RESOURCE-HOLD.
Tras autorización explícita del usuario: BS_PREVIEW_AUTHORIZED=1 scripts/preview.sh start mock
EOF
}

say() {
  printf '%s\n' "$*"
}

die() {
  printf 'ERROR: %s\n' "$*" >&2
  exit 1
}

hold_active() {
  [[ -f "$HOLD" ]]
}

ensure_state() {
  mkdir -p "$LOGS" "$STATE/storage/primary" "$STATE/storage/secondary"
}

export_preview_env() {
  ensure_state
  export SENTINEL_ENV=development
  export SENTINEL_AUTH_MODE=enabled
  export SENTINEL_LOCAL_ONLY=1
  export SENTINEL_ALLOW_SIMULATIONS=1
  export SENTINEL_SECURE_COOKIES=0
  export SENTINEL_ADMIN_DATABASE_URL="sqlite+pysqlite:///$DB"
  export SENTINEL_CORS_ORIGINS="http://127.0.0.1:$FRONTEND_PORT,http://localhost:$FRONTEND_PORT"
  export SENTINEL_STORAGE_ROOTS="primary=$STATE/storage/primary;secondary=$STATE/storage/secondary"
}

authorize_start() {
  if ! hold_active; then
    return 0
  fi
  if [[ "${BS_PREVIEW_AUTHORIZED:-0}" != "1" ]]; then
    printf 'BLOQUEADO: RESOURCE-HOLD está activo en %s\n' "$HOLD" >&2
    printf 'No se inicia ningún servicio. El usuario debe autorizar la previsualización local explícitamente.\n' >&2
    exit 3
  fi
  say "RESOURCE-HOLD activo; arranque autorizado explícitamente para esta ejecución."
}

load_node() {
  if command -v node >/dev/null 2>&1 && command -v npm >/dev/null 2>&1; then
    return 0
  fi
  local nvm_sh="${NVM_DIR:-$HOME/.nvm}/nvm.sh"
  if [[ -s "$nvm_sh" ]]; then
    set +u
    . "$nvm_sh" >/dev/null 2>&1
    set -u
  fi
  command -v node >/dev/null 2>&1 || die "node no está disponible; carga NVM antes de iniciar Vite."
  command -v npm >/dev/null 2>&1 || die "npm no está disponible; carga NVM antes de iniciar Vite."
}

check_backend_runtime() {
  [[ -x "$VENV_PY" ]] || die "No existe $VENV_PY. Usa el venv local .lab/venv; no se instala nada automáticamente."
  [[ -x "$ALEMBIC" ]] || die "No existe $ALEMBIC."
  [[ -x "$UVICORN" ]] || die "No existe $UVICORN."
}

check_frontend_runtime() {
  load_node
  [[ -x "$VITE_BIN" ]] || die "No existe $VITE_BIN. Ejecuta 'npm ci' en frontend de forma autorizada."
}

port_open() {
  (exec 3<>"/dev/tcp/127.0.0.1/$1") >/dev/null 2>&1
}

read_pid() {
  local file="$1"
  [[ -s "$file" ]] || return 1
  tr -dc '0-9' < "$file"
}

pid_alive() {
  kill -0 "$1" 2>/dev/null
}

pid_group() {
  ps -o pgid= -p "$1" 2>/dev/null | tr -d ' '
}

pid_matches() {
  local kind="$1" pid="$2" cmdline
  cmdline="$(tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null || true)"
  case "$kind" in
    backend)
      [[ "$cmdline" == *"uvicorn"* && "$cmdline" == *"backend.app.main:app"* ]]
      ;;
    frontend)
      [[ "$cmdline" == *"vite"* ]]
      ;;
    *)
      return 1
      ;;
  esac
}

service_pid() {
  local kind="$1" file="$2" pid group
  pid="$(read_pid "$file")" || return 1
  pid_alive "$pid" || return 1
  group="$(pid_group "$pid")"
  [[ "$group" == "$pid" ]] || return 1
  pid_matches "$kind" "$pid"
}

service_status() {
  local name="$1" kind="$2" file="$3" port="$4" pid
  if service_pid "$kind" "$file"; then
    pid="$(read_pid "$file")"
    say "$name: activo (PID $pid, grupo $pid, puerto $port)"
    return 0
  fi
  if [[ -e "$file" ]]; then
    say "$name: PID obsoleto en $file; no se tocará automáticamente"
  else
    say "$name: detenido"
  fi
  if port_open "$port"; then
    say "$name: advertencia, puerto $port ocupado por un proceso ajeno al lanzador"
  fi
  return 1
}

wait_for_pid() {
  local file="$1" pid=""
  for _ in {1..50}; do
    pid="$(read_pid "$file" 2>/dev/null || true)"
    if [[ -n "$pid" ]] && pid_alive "$pid"; then
      return 0
    fi
    sleep 0.05
  done
  return 1
}

wait_for_port() {
  local port="$1" pidfile="$2" pid
  pid="$(read_pid "$pidfile" 2>/dev/null || true)"
  for _ in {1..150}; do
    if [[ -n "$pid" ]] && ! pid_alive "$pid"; then
      return 1
    fi
    if port_open "$port"; then
      return 0
    fi
    sleep 0.1
  done
  return 1
}

tail_log() {
  local file="$1"
  [[ -f "$file" ]] || return 0
  printf '%s\n' "--- últimas 60 líneas de $file ---" >&2
  tail -n 60 "$file" >&2 || true
}

start_process() {
  local name="$1" kind="$2" pidfile="$3" logfile="$4" port="$5" workdir="$6"
  shift 6
  local pid=""

  command -v setsid >/dev/null 2>&1 || die "setsid no está disponible; no se inicia nada."
  ensure_state
  if service_pid "$kind" "$pidfile"; then
    say "$name ya está activo; no se duplica."
    return 0
  fi
  if port_open "$port"; then
    die "El puerto $port ya está ocupado. Detén el proceso ajeno o elige otro puerto en configuración."
  fi

  : > "$logfile"
  setsid bash -c 'echo $$ > "$1"; cd "$2"; shift 2; exec "$@"' _ "$pidfile" "$workdir" "$@" >>"$logfile" 2>&1 < /dev/null &
  if ! wait_for_pid "$pidfile"; then
    say "$name no registró un PID válido." >&2
    tail_log "$logfile"
    return 1
  fi
  if ! wait_for_port "$port" "$pidfile"; then
    say "$name no abrió el puerto $port." >&2
    tail_log "$logfile"
    stop_process "$name" "$kind" "$pidfile" || true
    return 1
  fi
  pid="$(read_pid "$pidfile")"
  say "$name iniciado (PID $pid, grupo $pid, puerto $port)."
  return 0
}

stop_process() {
  local name="$1" kind="$2" pidfile="$3" pid group
  if ! service_pid "$kind" "$pidfile"; then
    if [[ -e "$pidfile" ]]; then
      say "$name: PID obsoleto retirado sin enviar señales."
      rm -f "$pidfile"
    else
      say "$name ya está detenido."
    fi
    return 0
  fi
  pid="$(read_pid "$pidfile")"
  group="$(pid_group "$pid")"
  if [[ "$group" != "$pid" ]]; then
    die "$name: el PID $pid no lidera su grupo; no se enviarán señales."
  fi
  say "Deteniendo $name (grupo $pid)..."
  kill -TERM -- "-$pid" 2>/dev/null || true
  for _ in {1..100}; do
    if ! pid_alive "$pid"; then
      rm -f "$pidfile"
      say "$name detenido."
      return 0
    fi
    sleep 0.1
  done
  kill -KILL -- "-$pid" 2>/dev/null || true
  for _ in {1..20}; do
    if ! pid_alive "$pid"; then
      rm -f "$pidfile"
      say "$name detenido con SIGKILL tras el timeout."
      return 0
    fi
    sleep 0.1
  done
  say "$name no pudo detenerse; se conserva $pidfile para revisión manual." >&2
  return 1
}

admin_count() {
  "$VENV_PY" - "$DB" <<'PY'
import sqlite3
import sys

try:
    connection = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
    count = connection.execute(
        "select count(*) from users u "
        "join user_roles ur on ur.user_id = u.id "
        "join roles r on r.id = ur.role_id "
        "where r.name = 'ADMIN' and u.status in ('ACTIVE', 'PENDING_PASSWORD_CHANGE')"
    ).fetchone()[0]
    print(count)
except Exception:
    print(0)
PY
}

command_status() {
  say "Backup Sentinel v0.7.0 — Local Development Preview"
  say "Raíz: $ROOT"
  say "Estado: $STATE"
  say "Base SQLite: $DB"
  if hold_active; then
    say "RESOURCE-HOLD: activo ($HOLD)"
  else
    say "RESOURCE-HOLD: ausente"
  fi
  if [[ -x "$VENV_PY" ]]; then
    say "Python: $("$VENV_PY" --version 2>&1)"
  else
    say "Python: venv no disponible ($VENV_PY)"
  fi
  if load_node >/dev/null 2>&1; then
    say "Node: $(node --version) / npm $(npm --version)"
  else
    say "Node: no disponible en PATH"
  fi
  service_status "Backend" backend "$BACKEND_PID" "$BACKEND_PORT" || true
  service_status "Frontend" frontend "$FRONTEND_PID" "$FRONTEND_PORT" || true
  if [[ -f "$DB" ]]; then
    say "Administradores activos: $(admin_count)"
  else
    say "Administradores activos: base aún no preparada"
  fi
  if service_pid frontend "$FRONTEND_PID"; then
    say "MOCK: $MOCK_URL"
    say "LOCAL DEMO: $DEMO_URL"
  fi
  say "Logs: $BACKEND_LOG | $FRONTEND_LOG"
}

command_prepare() {
  check_backend_runtime
  export_preview_env
  say "Aplicando migraciones en $DB..."
  (cd "$ROOT" && "$ALEMBIC" -c backend/alembic.ini upgrade head)
  say "Cargando dataset ficticio demo-v1..."
  (cd "$ROOT" && "$VENV_PY" -m backend.app.cli seed-demo)
  say "Base demostrativa preparada. Siguiente paso: scripts/preview.sh create-admin"
}

command_create_admin() {
  check_backend_runtime
  export_preview_env
  (cd "$ROOT" && "$VENV_PY" -m backend.app.cli create-admin)
}

command_start_mock() {
  authorize_start
  check_frontend_runtime
  start_process "Frontend" frontend "$FRONTEND_PID" "$FRONTEND_LOG" "$FRONTEND_PORT" "$ROOT/frontend" \
    "$VITE_BIN" --host 127.0.0.1 --port "$FRONTEND_PORT" --strictPort
  say "MOCK listo: $MOCK_URL"
  say "Log: $FRONTEND_LOG"
}

command_start_demo() {
  authorize_start
  check_backend_runtime
  check_frontend_runtime
  export_preview_env
  [[ -f "$DB" ]] || die "La base no existe. Ejecuta primero: scripts/preview.sh prepare"
  [[ "$(admin_count)" -gt 0 ]] || die "No hay administradores activos. Ejecuta: scripts/preview.sh create-admin"
  start_process "Backend" backend "$BACKEND_PID" "$BACKEND_LOG" "$BACKEND_PORT" "$ROOT" \
    "$UVICORN" backend.app.main:app --host 127.0.0.1 --port "$BACKEND_PORT" --log-level info
  if ! start_process "Frontend" frontend "$FRONTEND_PID" "$FRONTEND_LOG" "$FRONTEND_PORT" "$ROOT/frontend" \
    "$VITE_BIN" --host 127.0.0.1 --port "$FRONTEND_PORT" --strictPort; then
    stop_process "Backend" backend "$BACKEND_PID" || true
    exit 1
  fi
  say "LOCAL DEMO listo: $DEMO_URL"
  say "API: http://127.0.0.1:$BACKEND_PORT/health"
  say "Logs: $BACKEND_LOG | $FRONTEND_LOG"
}

command_stop() {
  local rc=0
  stop_process "Frontend" frontend "$FRONTEND_PID" || rc=1
  stop_process "Backend" backend "$BACKEND_PID" || rc=1
  return "$rc"
}

command_logs() {
  if [[ -f "$FRONTEND_LOG" ]]; then
    say "=== Frontend ==="
    tail -n 80 "$FRONTEND_LOG" || true
  else
    say "Frontend: sin log"
  fi
  if [[ -f "$BACKEND_LOG" ]]; then
    say "=== Backend ==="
    tail -n 80 "$BACKEND_LOG" || true
  else
    say "Backend: sin log"
  fi
}

main() {
  local command="${1:-help}"
  case "$command" in
    help|-h|--help)
      usage
      ;;
    status)
      command_status
      ;;
    prepare)
      command_prepare
      ;;
    create-admin)
      command_create_admin
      ;;
    start)
      case "${2:-}" in
        mock|--mock)
          command_start_mock
          ;;
        demo|--demo|local|--local)
          command_start_demo
          ;;
        *)
          die "Uso: scripts/preview.sh start <mock|demo>"
          ;;
      esac
      ;;
    stop)
      command_stop
      ;;
    logs)
      command_logs
      ;;
    *)
      usage >&2
      exit 2
      ;;
  esac
}

main "$@"
