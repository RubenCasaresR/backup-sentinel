# Backup Sentinel — Central Management API (Fases 3, 4, 6 y 7)

API administrativa local para el desarrollo de la interfaz de Backup Sentinel. Es un componente **provisional**, **solo simulado** y **no listo para producción**.

## Estado

- Versión de preview: `0.7.0`; el límite real sigue siendo desarrollo local con datos ficticios.
- Fase 7 con **aprobación provisional de desarrollo local**: **86 tests backend** históricos; **98/98** tras añadir cinco tests de integración local en Fase 7.2 y siete tests de creación del administrador inicial en Fase 7.2.1, lint limpio y migración reversible.
- La suite global histórica registra **161 passed, 8 skipped**; no se repitió en la validación 7.2. Los omitidos requieren Docker/MariaDB/benchmarks y están bloqueados por `RESOURCE-HOLD`.
- Incluye autenticación Argon2id, RBAC, sesiones, CSRF/CORS, auditoría, administración de usuarios y aprobaciones sensibles.
- Incluye automatización ligera: schedules, cola con leasing, reintentos, ticks manuales, monitorización, RPO, alertas y notificaciones locales.
- Incluye la regresión de Fases 3, 4 y 6.
- Base de datos administrativa independiente de las bases del receptor HTTPS.
- Operaciones reales de backup, transferencia, restauración y borrado deshabilitadas por código.
- Sin daemon ni scheduler en segundo plano: el avance requiere un tick manual explícito.
- Docker, NEUBOX, PostgreSQL y datos reales fuera del alcance.
- No apto para producción ni para datos reales.

## Stack

- Python 3.12
- FastAPI 0.165.1
- Pydantic 2.14.4
- SQLAlchemy 2.1.10
- Alembic 1.20.1
- SQLite para desarrollo; el modelo usa tipos portables para PostgreSQL futuro.

## Instalación ligera

```bash
python3.12 -m venv .lab/venv
.lab/venv/bin/pip install -r backend/requirements-dev.txt
```

No se requiere Docker para este backend.

## Inicialización y dataset demo

```bash
.lab/venv/bin/python -m backend.app.cli init
.lab/venv/bin/python -m backend.app.cli create-admin
.lab/venv/bin/python -m backend.app.cli seed-demo
.lab/venv/bin/python -m backend.app.cli status
```

`create-admin` es interactivo y es el único camino para crear el primer
administrador; la migración y el seed no crean usuarios. El usuario se crea con
`must_change_password=true`.

La base por defecto es `backend/var/admin.sqlite3`. Se puede cambiar con `SENTINEL_ADMIN_DATABASE_URL`. El dataset `demo-v1` es idempotente, ficticio y no crea archivos de respaldo ni credenciales reales. Incluye cuentas, sistemas, políticas, trabajos, artefactos, alertas y, desde Fase 6, 4 schedules, 3 ocurrencias y 1 trabajo de cola cancelado. Las notificaciones se generan al ejecutar una comprobación que crea alertas.

En una base `demo-v1` anterior sin schedules, el mismo comando añade el bloque de Fase 6 sin reemplazar schedules existentes. Si ya hay cualquier schedule, no inserta datos adicionales.

Las raíces físicas autorizadas se configuran con `SENTINEL_STORAGE_ROOTS`:

```bash
export SENTINEL_STORAGE_ROOTS='primary=/ruta/absoluta/primary;secondary=/ruta/absoluta/secondary'
```

Por defecto se usan `backend/var/storage` y `backend/var/secondary`. El mínimo
libre global es 64 MiB (`SENTINEL_STORAGE_MINIMUM_FREE_BYTES`). Las rutas deben
ser absolutas y no pueden ser symlinks.

## Ejecución local

```bash
SENTINEL_ENV=development .lab/venv/bin/uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

La API exige autenticación y permanece en loopback. Abrir
`http://127.0.0.1:8000/docs` solo después de iniciar sesión; `/docs` está
protegido. No publicar la API en red pública.

Configuración relevante:

```bash
export SENTINEL_ENV=development
export SENTINEL_AUTH_MODE=enabled
export SENTINEL_CORS_ORIGINS='http://localhost:5173,http://127.0.0.1:5173'
```

`SENTINEL_AUTH_MODE` solo acepta `enabled`; `SENTINEL_ENV=production` exige
cookies `Secure` y TLS, que no forma parte de esta entrega local.

## Migraciones

```bash
.lab/venv/bin/alembic -c backend/alembic.ini upgrade head
.lab/venv/bin/alembic -c backend/alembic.ini downgrade base
.lab/venv/bin/alembic -c backend/alembic.ini check
```

La migración inicial `18679ef42aad`, la migración Fase 4 `874272c58c9c`, la
migración Fase 6 `6a1f2c3d4e5f` y la migración Fase 7 `7b2c3d4e5f60` se probaron
sobre SQLite temporal con upgrade, `check`, downgrade y upgrade. El downgrade de
Fase 7 vuelve a `6a1f2c3d4e5f`. PostgreSQL no se ejecutó.

## Pruebas

```bash
.lab/venv/bin/python -m pytest backend/tests -q -p no:cacheprovider
.lab/venv/bin/ruff check backend/app backend/tests backend/migrations/versions
```

Las pruebas usan SQLite temporal y `TestClient` en proceso. No abren puertos, no usan red externa y no requieren Docker. Los fixtures de almacenamiento son pequeños y se limitan a raíces temporales autorizadas. Resultado actual: **86 passed** en `backend/tests`; desde la raíz, **161 passed, 8 skipped, 1 warning**. Los 8 omitidos requieren Docker/MariaDB/benchmarks y están bloqueados por `RESOURCE-HOLD`. El warning es la deprecación conocida de FastAPI/Starlette con `httpx`.

## Endpoints principales

- `GET /health` (público)
- `GET /api/v1/auth/csrf`, `POST /api/v1/auth/login` (públicos)
- `GET /api/v1/auth/me`, `POST /api/v1/auth/change-password`, `POST /api/v1/auth/logout`
- `GET/POST /api/v1/users`; `GET/PATCH /api/v1/users/{id}`; `POST /api/v1/users/{id}/reset-password`
- `GET /api/v1/roles`; `GET /api/v1/permissions`
- `GET /api/v1/security/summary`; `GET /api/v1/security/events`; `GET /api/v1/security/sessions`; `DELETE /api/v1/security/sessions/{id}`
- `GET/POST /api/v1/approvals`; `POST /api/v1/approvals/{id}/decision`
- `GET /api/v1/dashboard/summary`
- `GET/POST /api/v1/hosting-accounts`; `GET/PATCH /api/v1/hosting-accounts/{id}`
- `GET/POST /api/v1/systems`; `GET/PATCH /api/v1/systems/{id}`
- `GET /api/v1/agents`; `GET /api/v1/agents/{id}`
- `GET/POST /api/v1/policies`; `GET /api/v1/policies/{id}`
- `GET /api/v1/backups`; `GET /api/v1/backups/{id}`; `GET /api/v1/backups/{id}/copies`
- `GET/POST /api/v1/jobs`; `GET /api/v1/jobs/{id}`; `POST /api/v1/jobs/{id}/simulate`
- `GET/POST /api/v1/storage`; `GET/PATCH /api/v1/storage/{id}`
- `GET /api/v1/storage/{id}/capacity`; `GET /api/v1/storage/{id}/health`
- `GET /api/v1/storage/summary`; `GET /api/v1/storage/usage-by-system`
- `GET /api/v1/storage/alerts`; `POST /api/v1/storage/reconciliation/preview`
- `POST /api/v1/retention/preview`
- `GET/POST /api/v1/alerts`; `GET/PATCH /api/v1/alerts/{id}`
- `GET /api/v1/audit-events`
- `GET/POST /api/v1/restorations`; `GET /api/v1/restorations/{id}`; `POST /api/v1/restorations/{id}/simulate`
- `GET/POST /api/v1/schedules`; `GET/PATCH /api/v1/schedules/{id}`; `GET /api/v1/schedules/upcoming`; `POST /api/v1/schedules/preview`
- `GET /api/v1/automation/summary`; `GET /api/v1/automation/history`; `GET /api/v1/automation/jobs`; `POST /api/v1/automation/run`
- `GET /api/v1/monitoring/components`; `GET /api/v1/monitoring/summary`; `GET /api/v1/monitoring/rpo`; `POST /api/v1/monitoring/check`
- `GET /api/v1/notifications`; `PATCH /api/v1/notifications/{id}/read`

Los endpoints de simulación son exclusivamente de desarrollo y rechazan `execution_mode: REAL` con HTTP 403.

## Seguridad y límites

- Autenticación y RBAC activos; todas las rutas `/api/v1` requieren sesión salvo `/auth/csrf` y `/auth/login`.
- Protección CSRF obligatoria en mutaciones, cookies `HttpOnly` y sesiones de servidor; no se guardan tokens en el cliente.
- La API debe permanecer en `127.0.0.1`; `SENTINEL_LOCAL_ONLY` no puede desactivarse.
- Referencias de credenciales write-only; nunca se devuelven en respuestas ni auditoría.
- Se validan hosts, dominios, referencias, ventanas de políticas y destinos de restauración.
- Se validan raíces autorizadas, referencias relativas, symlinks y umbrales de capacidad.
- `operation_mode=REAL` se rechaza con 403; la retención solo permite dry-run.
- Las métricas de capacidad, estado NEUBOX y resultados de ejecución son simulados o administrativos.
- No se implementa cifrado real, transferencia real ni un daemon de trabajos. Los schedules se avanzan solo con un tick manual; la retención no se ejecuta.
- La monitorización solo comprueba de verdad la API y la base local; motores, agentes, almacenamiento, NEUBOX y RPO son simulados o desconocidos.
- Las notificaciones son exclusivamente `IN_APP`/`STORED_LOCAL`; no hay correo, SMS ni webhook.
- El frontend es una consola visual local sin integración real.
- No se adoptan archivos huérfanos ni se borran históricos.

## Documentación

- `docs/releases/v0.7.0-preview-readiness.md`
- `docs/releases/phase-7.2-local-api-integration.md`
- `docs/architecture/central-management-api.md`
- `docs/architecture/database-schema.md`
- `docs/architecture/local-storage-design.md`
- `docs/architecture/backup-catalog.md`
- `docs/architecture/retention-engine.md`
- `docs/architecture/storage-replication.md`
- `docs/architecture/engine-adapters.md`
- `docs/architecture/job-state-machine.md`
- `docs/architecture/automation-engine.md`
- `docs/architecture/scheduler-design.md`
- `docs/architecture/job-queue.md`
- `docs/architecture/monitoring-and-alerting.md`
- `docs/operations/light-development-guide.md`
- `docs/operations/security-administration-guide.md`
- `docs/operations/local-automation-guide.md`
- `docs/operations/external-storage-guide.md`
- `docs/security/api-security-design.md`
- `docs/security/authentication-rbac.md`
- `docs/security/storage-security-model.md`
- `docs/testing/phase-3-test-plan.md`
- `docs/testing/phase-3-test-report.md`
- `docs/testing/phase-4-test-plan.md`
- `docs/testing/phase-4-test-report.md`
- `docs/testing/phase-6-test-report.md`
- `docs/testing/phase-7-test-report.md`
- `docs/releases/phase-3-report.md`
- `docs/releases/phase-4-report.md`
- `docs/releases/phase-6-report.md`
- `docs/releases/phase-7-report.md`
