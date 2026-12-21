# Guía operativa: automatización local ligera

## 1. Condiciones previas

- `RESOURCE-HOLD` activo.
- No usar Docker, PostgreSQL/MariaDB, NEUBOX, discos reales ni credenciales.
- No dejar servidores o procesos en segundo plano.
- No instalar dependencias nuevas.
- Todas las operaciones de esta guía son simuladas.

Usar exclusivamente WSL Ubuntu 24.04 y el entorno local:

```bash
cd /ruta/al/proyecto/backup-sentinel
source /home/<USER>/.nvm/nvm.sh
```

## 2. Backend

### Inicializar y sembrar

```bash
.lab/venv/bin/python -m backend.app.cli init
.lab/venv/bin/python -m backend.app.cli seed-demo
.lab/venv/bin/python -m backend.app.cli status
```

`seed-demo` es idempotente. En bases nuevas crea, además del catálogo demo:

- 4 schedules;
- 3 ocurrencias de ejemplo;
- 1 trabajo de cola cancelado.

Las notificaciones no se siembran: se generan al ejecutar una comprobación que
crea alertas.

En una base `demo-v1` existente sin schedules, `seed-demo` añade el bloque de
Fase 6 sin reemplazar schedules creados por el usuario. Si ya existe cualquier
schedule, no inserta el bloque.

### Iniciar la API

```bash
SENTINEL_ENV=development .lab/venv/bin/uvicorn backend.app.main:app \
  --host 127.0.0.1 --port 8000
```

No usar `0.0.0.0`. Detener con `Ctrl+C`.

### Ejecutar un tick manual

```bash
curl -s -X POST http://127.0.0.1:8000/api/v1/automation/run
```

El tick:

1. recupera leases vencidos;
2. evalúa schedules vencidos;
3. marca ocurrencias fuera de ventana como perdidas;
4. procesa como máximo un trabajo simulado.

Repetir el tick no duplica una ocurrencia ya registrada. Un schedule se evalúa
solo en el tick; no existe daemon.

### Consultar automatización

```bash
curl -s http://127.0.0.1:8000/api/v1/automation/summary
curl -s http://127.0.0.1:8000/api/v1/automation/history
curl -s http://127.0.0.1:8000/api/v1/automation/jobs
curl -s http://127.0.0.1:8000/api/v1/schedules/upcoming
```

### Crear un schedule

```bash
curl -s -X POST http://127.0.0.1:8000/api/v1/schedules \
  -H 'Content-Type: application/json' \
  -d '{
    "system_id": "UUID_DE_SISTEMA_ACTIVO",
    "name": "Respaldo local de prueba",
    "kind": "DAILY",
    "timezone": "Europe/Madrid",
    "local_time": "02:30",
    "task_type": "BACKUP_FULL",
    "priority": 50,
    "enabled": true
  }'
```

No usar datos reales. Un `409` indica conflicto de nombre para el sistema o un
cambio de `kind` no permitido.

### Monitorización

```bash
curl -s http://127.0.0.1:8000/api/v1/monitoring/summary
curl -s -X POST http://127.0.0.1:8000/api/v1/monitoring/check
curl -s http://127.0.0.1:8000/api/v1/monitoring/rpo
```

`POST /monitoring/check` solo ejecuta comprobaciones locales y reglas simuladas.
No contacta NEUBOX ni discos.

### Notificaciones

```bash
curl -s 'http://127.0.0.1:8000/api/v1/notifications?unread_only=true'
curl -s -X PATCH http://127.0.0.1:8000/api/v1/notifications/UUID/read
```

## 3. Frontend

```bash
cd frontend
npm run typecheck
npm run lint
npm test
npm run build
npm run dev
```

Abrir solo `http://127.0.0.1:5173`. Pantallas nuevas:

- `/automation`: schedules, próximas ejecuciones, historial, cola, alta de
  schedule y tick manual.
- `/monitoring`: salud de componentes, RPO, métricas y comprobación manual.
- `/notifications`: bandeja local, filtros y marcar como leída.
- `/alerts/:alertId`: reconocer y resolver con evidencia.

El modo LOCAL DEMO requiere la API local. No hay fallback automático a MOCK.

## 4. Pruebas

Backend:

```bash
.lab/venv/bin/pytest -q backend/tests
.lab/venv/bin/ruff check backend/app backend/tests backend/migrations/versions
```

Frontend:

```bash
cd frontend
npm run typecheck
npm run lint
npm test
npm run build
```

No ejecutar pruebas en paralelo ni dejar Vitest en modo watch durante la pausa.

## 5. Parada y limpieza

- Detener uvicorn y Vite con `Ctrl+C`.
- No borrar `.lab`, bases, evidencias ni artefactos históricos.
- No eliminar la base administrativa para “arreglar” un conflicto de seed.
- No usar `seed-demo` sobre datos que no sean ficticios.
- Mantener `RESOURCE-HOLD` intacto.

## 6. Problemas frecuentes

### `409 duplicate_schedule_name`

Ya existe un schedule con ese nombre para el sistema. Elegir otro nombre; no
borrar datos.

### `409 invalid_schedule`

El cambio de `kind` no está permitido sobre un schedule existente. Crear uno
nuevo.

### `stale_lease`

Un trabajo intentó completarse con un token vencido. La recuperación ya emitió
otro token; no forzar el éxito.

### `database_unavailable`

Revisar la ruta SQLite y los logs locales. No cambiar a PostgreSQL ni Docker
durante el hold.

### La cola no avanza

No hay daemon. Ejecutar el tick manual o llamar al servicio; comprobar que el
trabajo esté `QUEUED` y `available_at <= now`.
