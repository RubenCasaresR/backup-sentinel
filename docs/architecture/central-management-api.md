# Central Management API (Fases 3, 4, 6 y 7)

## Propósito

La API administrativa de Backup Sentinel expone metadatos para la consola de gestión: cuentas de hosting, sistemas autorizados, agentes, políticas, artefactos cifrados, trabajos, almacenamiento, catálogo, capacidad, copias, retención, alertas, auditoría, solicitudes de restauración, automatización, monitorización, usuarios, roles, seguridad y aprobaciones.

En Fases 3, 4, 6 y 7 la API es **local**, **provisional** y **solo simulada**. No ejecuta transferencias, cifrado, backups, borrado de retención ni restauraciones reales. La automatización avanza solo con un tick manual; no hay daemon. La Fase 7 añade autenticación y RBAC reales solo para la administración local.

## Límites de arquitectura

```text
HTTP local
  -> middleware local-only, request ID y cabeceras de seguridad
  -> autenticación de sesión, CSRF/Origin y autorización RBAC
  -> router /api/v1
  -> servicios de aplicación
  -> repositorios SQLAlchemy
  -> SQLite administrativo (PostgreSQL futuro)
```

Las operaciones de motor se resuelven mediante adaptadores simulados. Un adaptador `REAL` no existe y la fábrica lanza `RealAdaptersDisabled`.

## Arranque

```bash
.lab/venv/bin/python -m backend.app.cli init
.lab/venv/bin/python -m backend.app.cli create-admin
.lab/venv/bin/python -m backend.app.cli seed-demo
SENTINEL_ENV=development .lab/venv/bin/uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

No iniciar con `--host 0.0.0.0`. `create-admin` es interactivo y es el único
camino para crear el primer administrador; la migración y el seed no crean
usuarios. La comprobación de cliente local es una defensa adicional, no un
sustituto de autenticación.

La documentación interactiva está en `http://127.0.0.1:8000/docs` y el contrato
OpenAPI en `http://127.0.0.1:8000/openapi.json`; ambos requieren sesión. Las
únicas rutas públicas son `GET /health`, `GET /api/v1/auth/csrf` y
`POST /api/v1/auth/login`.

## Convenciones

- Base: `/api/v1`; salud en `/health`.
- Identificadores: UUID.
- Fechas: ISO 8601 UTC; las respuestas normalizan a sufijo `Z`.
- Enumeraciones de dominio en mayúsculas (`ACTIVE`, `RUNNING`, `VERIFIED`). Los escenarios de simulación usan minúsculas (`success`, `failure`, `incomplete`, `blocked`).
- JSON de entrada con `extra="forbid"`: cualquier campo desconocido produce 422.
- Las credenciales se envían como referencia write-only `secret-ref://...`; nunca se devuelven.
- Paginación: `page`, `page_size` (1–100), `search`, `sort`, `order=asc|desc`.
- El envelope de error es estable:

```json
{
  "error": {
    "code": "not_found",
    "message": "hosting account not found",
    "details": []
  },
  "request_id": "0123456789abcdef"
}
```

`X-Request-ID` identifica la petición y se registra en auditoría para escrituras.

## Autenticación, sesiones y CSRF

- Login con Argon2id y política de contraseña; bloqueo temporal tras 5 fallos en
  15 minutos.
- Cookie `sentinel_session`: opaca, `HttpOnly`, `SameSite=Lax` y `Secure` en
  producción. Solo se persiste su SHA-256. Expiración absoluta 12 h e inactividad
  30 min.
- Cookie `sentinel_csrf`: legible por JS, `SameSite=Lax` y `Secure` en producción.
  Toda mutación exige `X-CSRF-Token` coherente con cookie, cabecera y sesión.
- CORS explícito con credenciales para `http://localhost:5173` y
  `http://127.0.0.1:5173`; `*` no es válido.
- Un usuario con cambio de contraseña pendiente solo puede usar `/auth/me`,
  `/auth/change-password` y `/auth/logout`.
- Cada operación se autoriza con un permiso declarado. Las rutas no declaradas
  fallan cerradas y el arranque falla si `validate_route_coverage` detecta un
  hueco.
- Aprobar una operación sensible nunca habilita ejecución real:
  `execution_allowed=false` y `blocked_reason='effective_simulation_only'`.

Detalle completo en
[authentication-rbac.md](../security/authentication-rbac.md).

## Endpoints

| Método | Ruta | Uso |
|---|---|---|
| GET | `/health` | Estado de servicio y BD (público) |
| GET | `/api/v1/auth/csrf` | Emitir token CSRF (público) |
| POST | `/api/v1/auth/login` | Iniciar sesión (público, CSRF obligatorio) |
| GET | `/api/v1/auth/me` | Sesión y permisos actuales |
| POST | `/api/v1/auth/change-password` | Cambiar contraseña y revocar sesiones |
| POST | `/api/v1/auth/logout` | Cerrar sesión actual |
| GET/POST | `/api/v1/users` | Listar/crear usuarios |
| GET/PATCH | `/api/v1/users/{id}` | Consultar/actualizar usuario y roles |
| POST | `/api/v1/users/{id}/reset-password` | Reset administrativo y revocación |
| GET | `/api/v1/roles` | Roles y permisos |
| GET | `/api/v1/permissions` | Catálogo de permisos |
| GET | `/api/v1/security/summary` | Resumen del centro de seguridad |
| GET | `/api/v1/security/events` | Eventos de autenticación/seguridad |
| GET | `/api/v1/security/sessions` | Sesiones administrativas |
| DELETE | `/api/v1/security/sessions/{id}` | Revocar sesión |
| GET/POST | `/api/v1/approvals` | Listar/solicitar aprobación |
| POST | `/api/v1/approvals/{id}/decision` | Aprobar o rechazar |
| GET | `/api/v1/dashboard/summary` | Métricas simuladas para dashboard |
| GET/POST | `/api/v1/hosting-accounts` | Listar/crear cuentas |
| GET/PATCH | `/api/v1/hosting-accounts/{id}` | Consultar/actualizar cuenta |
| GET/POST | `/api/v1/systems` | Listar/crear sistemas |
| GET/PATCH | `/api/v1/systems/{id}` | Consultar/actualizar sistema |
| GET | `/api/v1/agents` | Listar agentes |
| GET | `/api/v1/agents/{id}` | Consultar agente |
| GET/POST | `/api/v1/policies` | Listar/crear políticas |
| GET | `/api/v1/policies/{id}` | Consultar política |
| GET | `/api/v1/backups` | Listar artefactos/backups con filtros Fase 4 |
| GET | `/api/v1/backups/{id}` | Consultar artefacto |
| GET | `/api/v1/backups/{id}/copies` | Consultar copias secundarias |
| GET/POST | `/api/v1/jobs` | Listar/crear trabajos |
| GET | `/api/v1/jobs/{id}` | Consultar trabajo |
| POST | `/api/v1/jobs/{id}/simulate` | Simular pipeline de backup |
| GET/POST | `/api/v1/storage` | Listar/crear almacenamiento |
| GET/PATCH | `/api/v1/storage/{id}` | Consultar/actualizar almacenamiento |
| GET | `/api/v1/storage/{id}/capacity` | Medir o simular capacidad |
| GET | `/api/v1/storage/{id}/health` | Salud de disco y escenarios |
| GET | `/api/v1/storage/summary` | Resumen global de almacenamiento |
| GET | `/api/v1/storage/usage-by-system` | Uso por sistema |
| GET | `/api/v1/storage/alerts` | Alertas de almacenamiento |
| POST | `/api/v1/storage/reconciliation/preview` | Reconciliación de solo lectura |
| POST | `/api/v1/retention/preview` | Plan de retención dry-run |
| GET/POST | `/api/v1/alerts` | Listar/crear alertas |
| GET | `/api/v1/alerts/{id}` | Consultar alerta |
| GET | `/api/v1/audit-events` | Consultar auditoría append-only |
| GET/POST | `/api/v1/restorations` | Listar/solicitar restauración |
| GET | `/api/v1/restorations/{id}` | Consultar solicitud |
| POST | `/api/v1/restorations/{id}/simulate` | Simular recuperación |
| GET/POST | `/api/v1/schedules` | Listar/crear schedules |
| GET/PATCH | `/api/v1/schedules/{id}` | Consultar/actualizar schedule |
| GET | `/api/v1/schedules/upcoming` | Próximas ejecuciones |
| POST | `/api/v1/schedules/preview` | Previsualizar sin persistir |
| GET | `/api/v1/automation/summary` | Resumen de automatización |
| GET | `/api/v1/automation/history` | Historial de ocurrencias |
| GET | `/api/v1/automation/jobs` | Cola administrativa |
| POST | `/api/v1/automation/run` | Tick manual |
| GET | `/api/v1/monitoring/components` | Salud de 13 componentes |
| GET | `/api/v1/monitoring/summary` | Resumen de monitorización |
| GET | `/api/v1/monitoring/rpo` | RPO por sistema |
| POST | `/api/v1/monitoring/check` | Comprobación local manual |
| GET | `/api/v1/notifications` | Bandeja local |
| PATCH | `/api/v1/notifications/{id}/read` | Marcar notificación leída |

`PATCH /api/v1/alerts/{id}` admite `ACKNOWLEDGE` y `RESOLVE`; resolver exige evidencia de al menos 5 caracteres.

El único `DELETE` es la revocación de sesiones (`/api/v1/security/sessions/{id}`);
no existe borrado de entidades operativas ni de auditoría, para proteger
evidencias.

## Filtros útiles

- Cuentas: `status`, `provider`.
- Sistemas: `hosting_account_id`, `status`, `criticality`, `system_type`.
- Agentes: `hosting_account_id`, `status`.
- Políticas: `system_id`, `enabled`, `frequency`.
- Backups: `system_id`, `storage_location_id`, `catalog_status`, `recovery_status`, `backup_type`, `is_pinned`, `verification_status`, `authenticity_status`, `encryption_status`.
- Jobs: `system_id`, `status`, `job_type`.
- Storage: `storage_type`, `status`, `is_primary`, `root_alias`.
- Alertas de almacenamiento: `status`, `severity`, `storage_location_id`.
- Restauraciones: `status`, `artifact_id`.
- Schedules: `system_id`, `enabled`, `kind`.
- Historial: `schedule_id`, `status`, `queue_status`.
- Cola: `status`, `task_type`, `system_id`.
- Notificaciones: `unread_only`.
- Auditoría: `action`, `entity_type`, `outcome`, `actor`.

`sort` solo admite campos explicitados por repositorio. Un campo no permitido devuelve 422 `invalid_sort`; no se interpola SQL del usuario.

## Crear y simular un job

```http
POST /api/v1/jobs
Content-Type: application/json

{
  "system_id": "00000000-0000-0000-0000-000000000000",
  "policy_id": null,
  "job_type": "FULL",
  "priority": 50,
  "execution_mode": "SIMULATED"
}
```

Después:

```http
POST /api/v1/jobs/{job_id}/simulate
Content-Type: application/json

{
  "scenario": "success",
  "artifact_size_bytes": 1048576
}
```

Una simulación exitosa crea un `BackupArtifact` simulado con cifrado/autenticidad/verificación simulados y enlaza el artefacto al job. Un job no puede pasar a `COMPLETED` sin ese artefacto enlazado y verificado.

## Solicitar y simular restauración

```http
POST /api/v1/restorations
Content-Type: application/json

{
  "backup_artifact_id": "00000000-0000-0000-0000-000000000000",
  "authorized_destination": "restore/demo",
  "execution_mode": "SIMULATED"
}
```

Crear la solicitud no restaura nada. Si el artefacto no está verificado, la solicitud nace `BLOCKED`; una simulación posterior no puede desbloquearla sin corregir el artefacto.

## Almacenamiento, catálogo y retención (Fase 4)

### Crear una ubicación

```http
POST /api/v1/storage
Content-Type: application/json

{
  "name": "Secundario simulado",
  "storage_type": "EXTERNAL",
  "root_alias": "secondary",
  "location_reference": "external/demo",
  "configured_capacity_bytes": 8388608,
  "total_bytes": 8388608,
  "available_bytes": 8388608,
  "reserved_bytes": 0,
  "minimum_free_bytes": 0,
  "warning_percent": 75,
  "critical_percent": 90,
  "block_percent": 95,
  "is_primary": false,
  "operation_mode": "SIMULATED"
}
```

No se aceptan rutas absolutas, traversal ni raíces no configuradas.
`operation_mode=REAL` se rechaza con `403 real_operations_disabled`. En tipos
locales el motor crea el directorio con modo privado; los tipos externos no
crean montajes ni inventan capacidad física.

### Capacidad y salud

```http
GET /api/v1/storage/{id}/capacity
GET /api/v1/storage/{id}/health?scenario=connected
```

`capacity` persiste una muestra y devuelve `status`, `writes_allowed`, `level`,
`source`, `simulated`, umbrales y porcentaje. `health` acepta los escenarios
`connected`, `disconnected`, `read_only`, `full`, `wrong_device` y
`mountpoint_without_device`; con escenario no modifica la ubicación.

### Retención dry-run

```http
POST /api/v1/retention/preview

{
  "system_id": null,
  "policy_id": null,
  "dry_run": true
}
```

La respuesta incluye `candidates`, `retained`, `reclaimable_bytes`, `warnings`,
`execution_enabled: false` y `deletion_performed: false`. `dry_run=false`
devuelve `403 retention_execution_disabled`. No se borra ningún archivo.

### Reconciliación

```http
POST /api/v1/storage/reconciliation/preview

{
  "storage_location_id": null,
  "include_orphans": true,
  "max_files": 200
}
```

Crea un informe persistido con `status` (`COMPLETED`/`PARTIAL`/`FAILED`),
`summary` e `issues`. Los tipos incluyen `missing_file`, `checksum_mismatch`,
`orphan_file`, `duplicate_artifact`, `unsafe_symlink`, `copy_missing`,
`copy_mismatch` y `scan_limit_reached`. No repara ni adopta archivos.

### Copias secundarias

```http
GET /api/v1/backups/{artifact_id}/copies
```

Devuelve copias con `status`, `attempts`, `sha256`, `storage_reference`,
`verified_at` y `last_error`. La escritura de copias se realiza mediante el
servicio interno; no hay endpoint de replicación en esta fase.

## Automatización y monitorización (Fase 6)

### Schedules

```http
POST /api/v1/schedules

{
  "system_id": "00000000-0000-0000-0000-000000000000",
  "name": "Copia diaria demo",
  "kind": "DAILY",
  "timezone": "Europe/Madrid",
  "local_time": "02:30",
  "task_type": "BACKUP_FULL",
  "priority": 50,
  "enabled": true
}
```

Los schedules persisten UTC y zona IANA. `POST /api/v1/schedules/preview` usa la
misma aritmética sin persistir. Un cambio de `kind` sobre un schedule existente
devuelve `409 invalid_schedule`.

### Tick manual

```http
POST /api/v1/automation/run
```

El tick recupera leases vencidos, evalúa schedules, crea ocurrencias dentro de la
ventana de catch-up, marca como perdidas las que exceden la ventana y procesa
como máximo un trabajo de cola. No hay ejecución en segundo plano.

### Monitorización

- `GET /api/v1/monitoring/components`: 13 componentes con estado `HEALTHY`,
  `SIMULATED`, `UNKNOWN`, `DEGRADED`, `UNAVAILABLE` o `DISABLED`.
- `GET /api/v1/monitoring/rpo`: estados `HEALTHY`, `AT_RISK`, `BREACHED`,
  `NO_BACKUP` o `UNKNOWN`; solo cuentan artefactos cifrados, auténticos y
  verificados.
- `POST /api/v1/monitoring/check`: comprueba de verdad solo API y BD local;
  persiste instantáneas y evalúa alertas. No contacta sistemas externos.
- `GET /api/v1/notifications`: solo `channel=IN_APP` y
  `delivery_status=STORED_LOCAL`.

## Contrato de la consola frontend

- Consumir exclusivamente `/api/v1`; MOCK es determinista y LOCAL DEMO no cae a
  MOCK de forma silenciosa.
- Mostrar `mode: SIMULATED` en cabecera de la aplicación.
- No presentar `real_records` como datos operativos; en Fases 3, 4 y 6 están vacíos.
- Mostrar porcentajes de almacenamiento con etiqueta “capacidad no verificada”
  cuando `capacity_verified=false`.
- Mostrar `writes_allowed`, `status`, `level` y alertas de almacenamiento.
- Diferenciar visualmente `is_demo`.
- Tratar `credentials_configured` como booleano; nunca solicitar ni mostrar la referencia secreta.
- Enviar `execution_mode: SIMULATED` explícitamente en creación de jobs/restauraciones.
- Tratar `retention.preview` como planificación; nunca como borrado ejecutado.
- Mostrar copias y reconciliación como metadatos administrativos, no como prueba de recuperación real.
- Presentar automatización, monitorización, RPO y alertas como simulados o
  desconocidos; no como telemetría de producción.
- Reservar la UI de simulación para desarrollo y no publicarla como ejecución real.
- No guardar tokens en `localStorage`/`sessionStorage`; usar cookies y
  `credentials: 'include'`.
- Enviar `X-CSRF-Token` en toda mutación y reintentar el bootstrap CSRF si la
  cookie no es legible.
- Ocultar navegación según permisos sin presentarlo como autorización: el backend
  sigue siendo la fuente de verdad y devuelve 403.
- Tratar `execution_allowed=false` y
  `blocked_reason='effective_simulation_only'` como estados permanentes de las
  aprobaciones.

## Limitaciones

- Autenticación y RBAC globales implementados; no hay aislamiento por tenant ni
  SSO/MFA. El único `DELETE` permitido es revocar sesiones.
- Sin servidor de producción, TLS, rate limiting distribuido ni proxy.
- Sin PostgreSQL ejecutado; la migración usa tipos portables pero no está validada contra una instancia real.
- Sin motor real, cifrado real ni transferencia real.
- La automatización no tiene daemon, worker remoto, bloqueo distribuido ni
  ejecución puntual; depende de un tick manual y de un único slot de concurrencia.
- Sin SSE/WebSocket; la consola refresca mediante consultas.
- Sin endpoint de escritura de copias ni ejecución de retención.
- La monitorización externa, NEUBOX, discos, agentes y RPO son simulados o
  desconocidos; solo API y BD local se comprueban de verdad.
- Las métricas y capacidades son simuladas o administrativas; no reflejan NEUBOX ni discos físicos.
