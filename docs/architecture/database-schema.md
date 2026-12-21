# Esquema de base de datos administrativa (Fases 3, 4, 6 y 7)

## Alcance

Las Fases 3, 4, 6 y 7 usan una base administrativa independiente para
metadatos. No reemplaza ni modifica las bases del receptor HTTPS, la base de
restauración del laboratorio ni los artefactos de fases anteriores.

Ruta por defecto: `backend/var/admin.sqlite3`. Configuración: `SENTINEL_ADMIN_DATABASE_URL`.

La migración inicial es `backend/migrations/versions/18679ef42aad_initial_administrative_schema.py`.
La migración aditiva de Fase 4 es `874272c58c9c_phase.py`, la de Fase 6 es
`6a1f2c3d4e5f` y la de Fase 7 es `7b2c3d4e5f60_phase7_security_audit.py`.

## Tipos portables

- `Uuid(as_uuid=True)` para identificadores.
- `DateTime(timezone=True)` con UTC en la aplicación.
- `JSON` para perfiles, listas y ventanas horarias.
- `Enum(native_enum=False, length=32)` para valores estables.
- `BigInteger` para tamaños y presupuestos.
- `server_default=false()` para booleanos, portable a PostgreSQL.

La verificación de PostgreSQL está pendiente. No se afirmó compatibilidad ejecutada.

## Tablas

### `hosting_accounts`

Cuenta de hosting autorizada.

- `id` UUID PK.
- `name` único.
- `provider`, `host`, `connection_protocol` (`FTPS`, `SFTP`, `HTTPS`).
- `credentials_reference` write-only; referencia `secret-ref://...`, nunca secreto.
- `status` (`ACTIVE`, `DISABLED`, `UNVERIFIED`, `ERROR`).
- `last_checked_at`.
- `created_at`, `updated_at`, `is_demo`.

Relaciones: sistemas y agentes. Los descendientes usan `ondelete=RESTRICT`.

### `systems`

Sistema respaldable asociado a una cuenta.

- `hosting_account_id` FK obligatoria.
- `name`, `domain`; unicidad por `(hosting_account_id, name)` y `(hosting_account_id, domain)`.
- `system_type` (`WEBSITE`, `APPLICATION`, `DATABASE`, `MIXED`).
- `description`.
- `authorized_directories`, `database_references` como JSON.
- `criticality` (`LOW`…`CRITICAL`).
- `status` (`ACTIVE`, `PAUSED`, `DISABLED`).
- timestamps y `is_demo`.

### `agents`

Agente registrado (solo lectura en esta fase; no hay canal de registro).

- `hosting_account_id` FK.
- `name`, único por cuenta.
- `version`, `capability_profile`, `status`, `last_communication_at`, `public_key_ids`.
- timestamps y `is_demo`.

### `backup_policies`

Política administrativa por sistema.

- `system_id` FK.
- `name`, único por sistema.
- `frequency` (`HOURLY`, `DAILY`, `WEEKLY`, `MONTHLY`).
- `backup_type` (`FULL`, `FILES`, `DATABASE`).
- `retention_days > 0`, `retention_copies > 0`.
- Fase 4: `weekly_retention_weeks`, `monthly_retention_months`,
  `minimum_copies`, `protect_pinned`.
- `max_jobs` entre 1 y 100.
- `storage_budget_bytes > 0`.
- `allowed_window` JSON validado: `start`, `end`, `timezone=UTC`, inicio anterior al fin.
- `enabled`; timestamps y `is_demo`.

### `backup_artifacts`

Metadatos de un artefacto; no contiene el archivo.

- `system_id`, `storage_location_id` FKs; `hosting_account_id` y
  `retention_policy_id` opcionales.
- `backup_type` (`FULL`, `FILES`, `DATABASE`), `agent_identity`.
- `size_bytes >= 0`.
- `sha256` de 64 caracteres hex (simulado en demo).
- `encryption_status` (`ENCRYPTED`, `PENDING`, `FAILED`).
- `authenticity_status` (`VERIFIED`, `PENDING`, `FAILED`, `UNKNOWN`).
- `verification_status` (`VERIFIED`, `PENDING`, `FAILED`).
- `catalog_status` (`CATALOGED`, `RECEIVED`, `AUTHENTICATED`, `VERIFIED`,
  `RESTORED`, `INVALID`, `MISSING`).
- `recovery_status` (`NOT_REQUESTED`, `REQUESTED`, `COMPLETED`, `FAILED`,
  `BLOCKED`).
- `storage_reference` relativa; único por ubicación de almacenamiento.
- `manifest_version`, `manifest_valid`, `key_id`.
- `physical_expected`, `is_pinned`, `pin_reason`, `last_verified_at`.
- `execution_mode` (`SIMULATED`, `REAL`; REAL no se produce).
- timestamps y `is_demo`.

### `storage_locations`

Metadatos de capacidad; la API mide una ruta autorizada o simula el valor.

- `name` único.
- `storage_type` (`LOCAL`, `EXTERNAL`, `NAS`, `HDD`, `SSD`,
  `WINDOWS_DIRECTORY`).
- `root_alias` y `location_reference`; unicidad `(root_alias,
  location_reference)`.
- `configured_capacity_bytes`, `total_bytes`, `available_bytes`, `used_bytes`,
  `backup_bytes`, `reserved_bytes`, `minimum_free_bytes` no negativos.
- Umbrales ordenados `warning_percent < critical_percent < block_percent`.
- `capacity_verified`; `status` (`AVAILABLE`, `OFFLINE`, `READ_ONLY`,
  `LOW_SPACE`, `FULL`, `UNVERIFIED`, `ERROR`, más valores legacy).
- `is_primary`, `read_only`.
- `device_identity`, `device_identity_verified`, `operation_mode`.
- `last_checked_at`, `last_capacity_at`, `last_error`, timestamps e `is_demo`.

### `backup_copies`

Copia secundaria verificada o en curso.

- `artifact_id`, `storage_location_id` FKs; únicos en conjunto.
- `size_bytes >= 0`, `sha256`, `storage_reference` única por ubicación.
- `status` (`PENDING`, `COPYING`, `VERIFIED`, `FAILED`, `MISSING`).
- `attempts >= 0`, `last_error`, `verified_at`.
- timestamps e `is_demo`.

### `storage_capacity_snapshots`

Muestras históricas de capacidad.

- `storage_location_id` FK.
- `observed_at`, `total_bytes`, `available_bytes`, `used_bytes`,
  `backup_bytes`, `reserved_bytes`.
- `source` (`MEASURED`, `SIMULATED`, `CONFIGURED`); `simulated`.

### `storage_reconciliation_reports`

Informe de reconciliación de solo lectura.

- `storage_location_id` FK opcional.
- `created_at`, `status` (`COMPLETED`, `PARTIAL`, `FAILED`).
- `summary` y `issues` JSON.
- `simulated`, `is_demo`.

### `backup_jobs`

Trabajo administrativo, no una ejecución real.

- `system_id` FK; `policy_id` FK opcional.
- `backup_artifact_id` FK opcional (se enlaza al completar una simulación).
- `job_type`, `requested_at`, `status`.
- `priority` 0–100; `attempts >= 0`.
- `started_at`, `finished_at`, `result`.
- `execution_mode` (`SIMULATED`, `REAL`; REAL rechazado).
- timestamps e `is_demo`.

### `restore_requests`

Solicitud administrativa; no es una restauración ejecutada.

- `backup_artifact_id` FK.
- `authorized_destination` relativo y bajo `restore/`.
- `status` (`REQUESTED`, `VALIDATING`, `READY`, `RUNNING`, `COMPLETED`, `FAILED`, `REJECTED`, `BLOCKED`, `CANCELLED`).
- `requested_at`.
- `verification_result` (`PENDING`, `VERIFIED`, `FAILED`, `BLOCKED`).
- `recovery_report_reference`, `result`, `completed_at`.
- `execution_mode`, timestamps e `is_demo`.

### `alerts`

- `system_id` FK opcional.
- `storage_location_id` FK opcional (Fase 4).
- `severity`, `status`, `category`, `title`, `message`, `resolved_at`.
- timestamps e `is_demo`.

### `users`

Usuario administrativo con credenciales locales.

- `username` y `email` únicos; `email` opcional.
- `name`, `password_hash` Argon2id (write-only).
- `status` (`ACTIVE`, `DISABLED`, `LOCKED`, `PENDING_PASSWORD_CHANGE`).
- `security_version >= 1`, `failed_login_count >= 0`, `locked_until`.
- `last_login_at`, `password_changed_at`, `must_change_password`.
- timestamps e `is_demo`. No hay endpoint de borrado de usuarios.

### `roles`, `permissions`, `user_roles`, `role_permissions`

Catálogo RBAC global. `roles.name` y `permissions.code` son únicos. Las
asociaciones usan claves compuestas y `ondelete=CASCADE` solo para pertenencia;
los usuarios no se eliminan por API. La migración crea los roles
`ADMIN`/`OPERATOR`/`AUDITOR`/`VIEWER` y sus permisos.

### `auth_sessions`

Sesión de servidor.

- `user_id` FK, `token_hash` y `csrf_hash` SHA-256.
- `status` (`ACTIVE`, `REVOKED`, `EXPIRED`).
- `security_version` coherente con el usuario.
- `created_at`, `last_seen_at`, `expires_at`, `idle_expires_at`.
- `revoked_at`, `revoke_reason`.
- token y CSRF en claro nunca se persisten.

### `auth_attempts`

Intentos de login para bloqueo y evidencia.

- `user_id` opcional, `username`, `succeeded`, `reason`.
- `attempted_at`, `request_id`.
- No almacena contraseñas ni tokens.

### `approval_requests`

Solicitud de aprobación de una operación sensible simulada.

- `requester_id` y `approver_id` FKs; no pueden coincidir al decidir.
- `operation`, `resource_type`, `resource_id`, `reason` (mínimo 5).
- `status` (`PENDING`, `APPROVED`, `REJECTED`, `EXPIRED`, `CANCELLED`).
- `decision`, `decision_reason`, `decided_at`, `expires_at`.
- `execution_allowed` no se persiste como habilitado: el contrato lo deriva
  siempre a `false` con `blocked_reason='effective_simulation_only'`.

### Automatización y monitorización (Fase 6)

- `backup_schedules`: schedule por sistema, tipo, expresión/ventana, siguiente
  ejecución, estado y `is_demo`.
- `schedule_occurrences`: ocurrencias planificadas con estado, lease y resultado.
- `job_queue_items`: cola administrativa con estado, intentos, lease, errores y
  `execution_mode=SIMULATED`.
- `component_health_snapshots`: salud de los 13 componentes monitorizados.
- `notifications`: bandeja `IN_APP`/`STORED_LOCAL`; no hay correo, SMS ni webhook.

Detalle en [job-queue.md](job-queue.md), [scheduler-design.md](scheduler-design.md)
y [monitoring-and-alerting.md](monitoring-and-alerting.md).

### `audit_events`

Registro append-only desde la API.

- `occurred_at`, `actor`, `actor_user_id` FK opcional.
- `action`, `entity_type`, `entity_id`.
- `outcome` (`SUCCESS`, `FAILURE`, `DENIED`).
- `details` JSON redactado, `reason` opcional.
- `request_id` opcional.
- `id`, `is_demo`.

No existe `updated_at` ni endpoint de modificación/borrado. Las contraseñas,
tokens, hashes y referencias secretas no se guardan en `details`.

### `demo_seeds`

Tabla interna de idempotencia del dataset.

- `key` PK (`demo-v1`).
- `version`, `applied_at`, `details`.

No se expone por API.

## Índices y restricciones

Hay índices en claves foráneas, estados, fechas de solicitud/creación, verificación, `is_demo` y campos de filtro. Las restricciones de unicidad y `CHECK` protegen duplicados, rangos y presupuestos. La base activa `PRAGMA foreign_keys=ON` en SQLite. Los borrados en cascada no se usan para entidades administrativas.

## Migración y evidencia

Fase 3: `test_20_alembic_upgrade_check_and_downgrade`.

1. `upgrade head` sobre SQLite temporal.
2. Verificación de tablas.
3. `alembic check` sin diferencias.
4. `downgrade base`.
5. Verificación de eliminación del esquema.

Fase 4: `test_31_phase4_migration_preserves_existing_data`.

1. `upgrade` hasta la revisión inicial `18679ef42aad`.
2. Inserción de una cuenta administrativa ficticia.
3. `upgrade head` a `874272c58c9c`.
4. `alembic check` y conservación de la cuenta.
5. `downgrade` a la revisión inicial y verificación de que la cuenta sigue
   presente y las tablas Fase 4 desaparecen.
6. `upgrade head` final y nueva verificación de los datos.

Fase 6: `test_phase6_migration_preserves_existing_data` (upgrade, `check`,
downgrade a Fase 4 y conservación de datos). PASS.

Fase 7: `test_p7_13_migration_adds_security_without_default_users`.

1. `upgrade head` sobre SQLite temporal.
2. Verificación de tablas Fase 7 y de que no se crean usuarios por defecto.
3. `downgrade 6a1f2c3d4e5f` y verificación de que las tablas desaparecen.
4. `upgrade head` final.

Resultado: PASS. No se ejecutó PostgreSQL ni Docker.
