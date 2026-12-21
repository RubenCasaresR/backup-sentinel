# Resultado de pruebas — Fase 9.2

- Fecha: 2026-12-10
- Ámbito: respaldo y recuperación lógica MariaDB en `LOCAL_LAB`
- Estado: **Etapa A y Etapa B física PASS local**; producción e integración
  empresarial **NO-GO**
- Restricción: `RESOURCE-HOLD` activo; sin Docker, PostgreSQL, NEUBOX, REAL,
  benchmarks ni servicios persistentes

## 1. Resumen

| Validación | Resultado |
|---|---|
| Pruebas focalizadas 9.2, Etapa A | **17 passed** en 15,41 s |
| Suite backend completa, Etapa A | **199 passed**, 1 warning en 259,02 s |
| Pruebas focalizadas post-correcciones físicas | **20 passed** en 25,28 s |
| Ruff focalizado post-correcciones | PASS |
| `py_compile` focalizado post-correcciones | PASS |
| Migración `a2b3c4d5e6f7` upgrade/downgrade/upgrade/check | PASS (Etapa A) |
| Smoke de paquete con fixture real y age | PASS (`package-smoke-ok`) |
| Preparación y CLI de sólo lectura | PASS |
| Preflight físico 9.2B | PASS: recursos suficientes; binarios ausentes al inicio |
| Distribución portátil MariaDB 10.11.14 | PASS: paquetes verificados y extraídos |
| Backup físico MariaDB | **PASS**: 6 tablas, 23 filas, paquete `10.440` bytes |
| Recuperación física MariaDB | **PASS**: 6 tablas, 23 filas, inventario/hashes/funcionales |
| Verificación sin MariaDB | PASS: `VERIFIED` |
| Docker / PostgreSQL / NEUBOX / REAL | BLOCKED por hold y alcance |
| Frontend | NOT RUN; no hubo cambios de frontend |

La advertencia es la deprecación conocida de `fastapi.testclient`/`httpx`. La
suite completa de 199 pruebas corresponde a la Etapa A; después de las
correcciones físicas se ejecutaron las 20 pruebas focalizadas, no se repitió la
suite completa. No se ejecutaron benchmarks ni recuperación empresarial.

## 2. Comandos ejecutados

```bash
.lab/venv/bin/python -m pytest backend/tests/test_phase92_database_backup.py -q
.lab/venv/bin/python -m pytest backend/tests -q -ra
# después de las correcciones físicas:
.lab/venv/bin/python -m pytest backend/tests/test_phase92_database_backup.py -q
.lab/venv/bin/ruff check backend/app/lab/database_tools.py \
  backend/app/lab/database_engine.py backend/tests/test_phase92_database_backup.py
.lab/venv/bin/python -m py_compile backend/app/lab/database_tools.py \
  backend/app/lab/database_engine.py agent/lib/sentinel.py \
  backend/tests/test_phase92_database_backup.py
.lab/venv/bin/ruff check backend/app/lab backend/app/models \
  backend/app/services/scheduler.py backend/app/services/dispatcher.py \
  backend/migrations/versions/a2b3c4d5e6f7_phase92_database_recovery.py \
  backend/tests/test_phase92_database_backup.py
.lab/venv/bin/python -m py_compile backend/app/lab/database_tools.py \
  backend/app/lab/database_secure.py backend/app/lab/database_engine.py \
  backend/app/lab/database_workspace.py backend/app/lab/phase92.py \
  backend/app/lab/secure.py backend/app/services/scheduler.py \
  backend/app/services/dispatcher.py backend/app/models/entities.py \
  backend/migrations/versions/a2b3c4d5e6f7_phase92_database_recovery.py \
  backend/tests/test_phase92_database_backup.py

export SENTINEL_ADMIN_DATABASE_URL=sqlite+pysqlite:////tmp/phase92-migration-check.sqlite3
.lab/venv/bin/alembic -c backend/alembic.ini upgrade head
.lab/venv/bin/alembic -c backend/alembic.ini downgrade 9d4e5f607182
.lab/venv/bin/alembic -c backend/alembic.ini upgrade head
.lab/venv/bin/alembic -c backend/alembic.ini check
```

La migración `a2b3c4d5e6f7` crea `database_backup_metadata` y
`database_recovery_metadata`, y `alembic check` responde: «No new upgrade
operations detected».

## 3. Cobertura focalizada

Archivo: `backend/tests/test_phase92_database_backup.py`.

| Área | Prueba | Resultado |
|---|---|---|
| Workspace aislado, fixture, expected e inventario | `test_phase92_prepare_isolates_database_workspace` | PASS |
| Loopback obligatorio y endpoints independientes | `test_phase92_config_rejects_non_loopback_and_same_endpoint` | PASS |
| Permisos privados `0600` de las opciones | `test_phase92_options_require_private_permissions` | PASS |
| Dump incompleto y comandos de cliente prohibidos | `test_phase92_dump_scanner_rejects_incomplete_and_client_commands` | PASS |
| Hold y autorización explícita | `test_phase92_backup_requires_authorization_when_hold_active` | PASS |
| Flujo respaldo + recuperación + metadatos + sin secretos | `test_phase92_backup_and_recovery_without_mariadb` | PASS |
| Atestación `--source-stopped` obligatoria | `test_phase92_recovery_requires_source_stopped_attestation` | PASS |
| Ciphertext alterado y fallo controlado | `test_phase92_tampered_ciphertext_blocks_recovery` | PASS |
| Preparación idempotente y conflicto de fixture | `test_phase92_prepare_is_idempotent_and_rejects_fixture_drift` | PASS |
| Opciones extra y archivo ausente | `test_phase92_config_rejects_extra_client_options_and_missing_file` | PASS |
| Socket confinado al directorio privado | `test_phase92_socket_options_are_confined_to_the_private_directory` | PASS |
| Importación con payload descomprimido | `test_phase92_import_sends_the_decompressed_dump` | PASS |
| Reintento tras fallo sin datos parciales | `test_phase92_clean_failed_recovery_allows_a_new_request` | PASS |
| Límites de tamaño y gzip inválido | `test_phase92_dump_scanner_rejects_size_and_invalid_gzip` | PASS |
| Comando de dump seguro, sin shell ni contraseña | `test_phase92_dump_command_uses_private_options_and_no_shell` | PASS |
| Reutilización de job y base no autorizada | `test_phase92_job_is_reused_and_only_fixture_database_is_authorized` | PASS |
| Destino inseguro y artefacto ausente | `test_phase92_recovery_request_rejects_unsafe_destination_and_missing_artifact` | PASS |
| Recuperación completada no reejecutada | `test_phase92_completed_recovery_is_not_re_executed` | PASS |
| Manifiesto firmado alterado | `test_phase92_tampered_signed_manifest_blocks_recovery` | PASS |
| Ausencia de MariaDB y mapeo scheduler/dispatcher | `test_phase92_has_no_mariadb_service_and_scheduler_maps_database` | PASS |

## 4. Qué se prueba realmente

Pruebas reales:

- criptografía age y firmas Ed25519 con las claves del laboratorio;
- construcción, publicación, verificación y descifrado del bundle;
- manifiesto interior, checksums, tar y límites;
- validación de dump sobre el fixture real comprimido;
- estados, checkpoints, reportes, auditoría, locks y hold;
- comportamiento de fallo ante ciphertext o manifiesto alterados;
- ausencia de la contraseña de prueba en reportes y SQLite;
- reutilización de job y solicitud completada.

Sustituciones deliberadas, sólo en pruebas unitarias:

- `preflight_source`, `run_inventory`, `routine_counts`, `stream_dump_to_gzip`,
  `destination_state`, `run_import` y `run_functional_checks` se sustituyen
  para no iniciar MariaDB.
- El dump sintético se genera comprimiendo el fixture real; el escáner y el
  paquete seguro se ejecutan de verdad.

Estas pruebas unitarias **no** sustituyen la demostración física; ésta se
ejecutó por separado y se resume en la sección 6.

## 5. Smoke de CLI

Se ejecutó un workspace temporal `.lab/phase92-cli-smoke`:

- `prepare --authorized`: `PREPARED`, `maria_instances_started: 0`.
- `deps` de Etapa A: `mariadb` y `mariadb-dump` ausentes.
- `deps` de Etapa B: wrappers portátiles presentes en
  `.lab/tools/mariadb/bin`.
- `limits`: límites de 16 MiB comprimido, 64 MiB expandido, 50 tablas y
  250.000 filas.
- Smoke de paquete temporal: `package-smoke-ok`, 1.767 bytes, 6 tablas.

El workspace temporal se eliminó. La evidencia oficial es la ejecución física
de `.lab/phase92`.

## 6. Demostración física 9.2B

### 6.1 Entorno y procedencia

- WSL: 7.613 MiB de RAM, 6.086 MiB disponibles al preflight, swap 2.048 MiB sin
  uso, presión 0, 942 GiB libres, 12 CPUs.
- Anfitrión: 15,4 GiB de RAM, ~3,7-4,0 GiB libres; Docker Desktop detenido.
- Paquetes oficiales Ubuntu 24.04: `mariadb-server-core`,
  `mariadb-client-core`, `mariadb-common`, `mariadb-server`, `mariadb-client`,
  `libmariadb3`, `liburing2`, `libnuma1`, `libncurses6`, `mysql-common`.
- Versiones principales: MariaDB `1:10.11.14-0ubuntu0.24.04.1`,
  `liburing2 2.5-1build1`, `mysql-common 5.8+1.1.0build1`.
- Firmas `InRelease` de Ubuntu verificadas con `gpgv`; todos los `.deb`
  coinciden con `Size`, SHA-256 y SHA-512 de los índices APT. Manifiestos:
  `.lab/tools/mariadb/manifests/packages.json` y `packages.tsv`.
- Runtime extraído con `dpkg-deb -x` en `.lab/tools/mariadb/runtime`
  (`185.360.790` bytes); wrappers locales con `LD_LIBRARY_PATH` de proceso.
- No se usó `sudo`, `apt install`, `dpkg -i`, systemd, Docker, XAMPP ni NEUBOX.
- Hold activo; cada operación usó `--authorized`. Evidencia de preflight:
  `.lab/phase92/preflight/phase92b-preflight.txt`, SHA-256
  `39eda0ae08aa45f3e82bd07743eb154b3875176270e48f4bd481ef78dd940a41`.

### 6.2 Aislamiento

- Origen y recuperación con datadirs separados bajo
  `.lab/phase92/instances/`.
- Sockets Unix exclusivos en `database-origin/mariadb.sock` y
  `database-recovery/mariadb.sock`.
- `--skip-networking`, `--local-infile=0`, event scheduler `OFF`, sin log binario.
- InnoDB buffer pool 64 MiB; máximo de servidor 10 conexiones (mínimo aceptado
  por MariaDB); en recuperación, usuario `lab` con `MAX_USER_CONNECTIONS 5`.
  En origen no se fijó ese atributo de usuario y sólo se usó un cliente.
- Sólo una instancia activa: origen detenido antes de arrancar recuperación.

### 6.3 Backup

- Job fallido inicial `42c4e014-cd81-4d82-b96c-10239a70a1d6` por
  `TypeError: gzip.open(..., mtime=0)`; corregido con `gzip.GzipFile`.
- Backup correcto `a10d8b6c-eea2-4257-b741-85a7db2d57e9`: `COMPLETED`,
  `6` tablas, `23` filas, `0.699 s`.
- Paquete: `10.440` bytes, SHA-256
  `114d2134efa661cb6a60fda21bdb3e6d301c47a0d76f8536caf2de96f767d5cc`.
- Dump comprimido: `3.041` bytes, SHA-256
  `d0253a32cbec3383c9a97c5dfbcd3102ab9e51877f03f65ae261bc049259aac2`.
- Dump descomprimido: `14.878` bytes, SHA-256
  `22495f6a148ca5462aea80e814ed991927eb7ae437ec9cc1034dfb38828ec48a`.
- Manifiesto seguro: SHA-256
  `3edcb24e55918f02cb4535a67da129b844ba10184fbdc2140a50d49e41a01b63`.
- Inventario: `e68500d79443d660895e22bf13dab12e17b5bea26dc0ef3ee053989a5bdb68b0`.
- `verify --artifact-id` sin MariaDB: `VERIFIED`, `maria_connected: false`.

### 6.4 Recuperación

- Primera solicitud `6609eafa-3754-4070-b283-567158196c28` falló en
  `IMPORTING`: el cliente recibía el descriptor del gzip y bytes comprimidos.
  Se corrigió `run_import` para enviar el payload descomprimido acotado.
- Recuperación correcta `109fa891-f917-432a-ba8d-5a973944aa83`: `COMPLETED`,
  `VERIFIED`, `6` tablas, `23` filas, `0.725 s`, `partial_database_retained:
  false`.
- Inventario recuperado idéntico al firmado; hashes de las 6 tablas idénticos al
  origen; `foreign_keys_valid: true`.
- Objetos: 6 tablas, 1 vista, 1 trigger, 1 procedimiento, 1 función, 1 evento y
  4 FKs.
- Funcionales `6/6`: vista 3 filas, suma `256.50`, pedido 1 `66.00`, función
  `13.65`, cliente sin email 1, evento deshabilitado 1.
- Reporte:
  `.lab/phase92/reports/109fa891-f917-432a-ba8d-5a973944aa83.json`,
  SHA-256 `af61f0cd20d224f5889d95d02ea6ffe67e6e7268a0ca87e9dd09050b24b9a7c8`.
- Reejecución de la solicitud completada: `reused: true`, `executed: false`.
- Destino ocupado detectado físicamente con `recovery_database_not_empty`.
- Una importación truncada fue rechazada con `database_import_failed` en una
  base de sonda desechable, sin tocar el destino oficial.
- Destino inseguro `recovery/../escape` rechazado con
  `recovery_destination_invalid`.
- Ciphertext y manifiesto firmado alterados ya están cubiertos por las pruebas
  focalizadas; no se manipuló el artefacto oficial.

### 6.5 Cierre del entorno

- La instancia de recuperación se detuvo al finalizar; no quedó ningún proceso
  `mariadbd` ni socket activo.
- No se abrieron puertos `3306`/`3307`; la conexión fue por socket Unix.
- Se eliminó el material temporal `quarantine/debug-import`. Uso final de
  `.lab/phase92`: `237.712.619` bytes; RSS de MariaDB ~98 MiB y ~6,0 GiB
  disponibles en WSL durante la validación.
- Evidencia física: reportes, checkpoints, bundle y este documento. No se hizo
  commit.

## 7. Riesgos y observaciones

- El ejecutor automático 8.3 sólo procesa archivos. Un schedule LOCAL_LAB de
  tipo `BACKUP_DATABASE` se acepta y mapea a `JobType.DATABASE`, pero no debe
  ejecutarse por esa vía hasta integrar un ejecutor de base de datos. El camino
  validado es la CLI 9.2.
- La recuperación depende de que el operador detenga el origen; la herramienta
  no puede comprobarlo sin contacto.
- El fixture es pequeño; no se han medido tiempos, bloqueos ni recuperación de
  bases grandes.
- La importación parcial se conserva para inspección y exige limpieza antes de
  reintentar; no hay auto-limpieza del destino. Un fallo anterior a la
  importación sin datos parciales permite una solicitud nueva, pero no evita la
  comprobación física de destino vacío.
- MariaDB no acepta `max_connections=5`; el servidor quedó en 10 y el usuario
  `lab` en 5 conexiones. No se probó concurrencia.
- Los campos estáticos `physical_stage_b` del CLI conservan
  `BLOCKED_PENDING_AUTHORIZATION` como marcador de política; no deben citarse
  como estado físico frente a los reportes de backup/recovery.
- No se probó una segunda versión de MariaDB ni un esquema renombrado, que está
  explícitamente rechazado.
