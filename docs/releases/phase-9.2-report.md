# Fase 9.2 — Database Backup & Recovery Engine

- Fecha: 2026-12-10
- Repo: `backup-sentinel`
- Base: `721c121` (`feat: integrate backup orchestration and file disaster recovery`)
- Estado: **Etapa A y Etapa B física PASS LOCAL_LAB**; producción e integración
  empresarial **NO-GO**
- Restricción: `RESOURCE-HOLD` activo; sin staging, commit ni push

## 1. Resumen ejecutivo

La Fase 9.2 implementa la Etapa A del motor de respaldo lógico MariaDB y
recuperación lógica independiente en `LOCAL_LAB`. El flujo exporta una base
fixtura con `mariadb-dump`, normaliza y comprime el dump, valida inventario
antes/después, construye un bundle cifrado age y firmado Ed25519 con manifiesto
interior exacto, y lo publica en un catálogo aislado.

La recuperación re-verifica el bundle, descifra, importa en una instancia local
independiente, exige inventario idéntico y consultas funcionales de sólo
lectura, y publica un resultado lógico sin sobrescribir. El proceso no contacta
el origen ni usa sus claves privadas. Una importación parcial nunca se informa
como éxito.

La Etapa A se validó con 17 pruebas focalizadas y 199 pruebas de regresión,
Ruff, `py_compile`, migración Alembic y un smoke real de paquete con age.

La Etapa B se ejecutó después con autorización explícita y una distribución
portátil de MariaDB 10.11.14 extraída dentro del proyecto. El backup y la
recuperación física completaron sobre `ventas_demo`: 6 tablas, 23 filas,
inventario y hashes idénticos, 4 FKs válidas y 6/6 consultas funcionales. No se
usó `sudo`, `apt install`, `dpkg -i`, Docker, systemd ni un servicio global.
Tras las correcciones físicas, las 20 pruebas focalizadas pasan; no se repitió
la suite completa de 199. El hold sigue activo y no hubo commit/push.

## 2. Entregables

### Backend

- `backend/app/lab/database_workspace.py`: workspace 9.2, límites y layout.
- `backend/app/lab/database_tools.py`: configuración estricta, opciones
  privadas, comandos sin shell, dump gzip, inventario, rutinas y checks.
- `backend/app/lab/database_secure.py`: manifiesto interior, bundle cifrado,
  descifrado y verificación.
- `backend/app/lab/database_engine.py`: preparación, job, respaldo, solicitud,
  recuperación, reportes, checkpoints, auditoría y reconciliación; reintento
  seguro tras fallo sin datos parciales.
- `backend/app/lab/phase92.py`: CLI `backup-sentinel-phase92`.
- `backend/app/models/entities.py`: `DatabaseBackupMetadata` y
  `DatabaseRecoveryMetadata`.
- `backend/app/models/__init__.py`: exportación de los modelos.
- `backend/app/lab/secure.py`: kind de base de datos, overhead de artefacto y
  límite configurable en la publicación.
- `backend/app/services/scheduler.py` y `dispatcher.py`: aceptación de
  `BACKUP_DATABASE` LOCAL_LAB y mapeo a `JobType.DATABASE`.

### Migración

- `backend/migrations/versions/a2b3c4d5e6f7_phase92_database_recovery.py`
  (revises `9d4e5f607182`), aditiva, con FKs, checks, unique constraints e
  índices.

### Fixtures

- `backend/app/lab/fixtures/phase92_ventas_demo.sql`: 6 tablas, 23 filas, 1
  vista, 1 trigger, 1 procedimiento, 1 función, 1 evento deshabilitado y 4 FKs.
- `backend/app/lab/fixtures/phase92_ventas_demo.expected.json`: conteos y
  consultas funcionales.

### Tooling físico portátil

- `.lab/tools/mariadb/packages/`: 10 paquetes `.deb` oficiales.
- `.lab/tools/mariadb/manifests/`: procedencia, versiones, tamaños y hashes.
- `.lab/tools/mariadb/runtime/`: MariaDB 10.11.14 extraído con `dpkg-deb -x`.
- `.lab/tools/mariadb/bin/`: wrappers con `LD_LIBRARY_PATH` limitado al proceso.
- `.lab/phase92/instances/`: datadirs, logs y sockets de origen/recuperación.

### Pruebas y documentación

- `backend/tests/test_phase92_database_backup.py`: 20 pruebas focalizadas.
- `docs/architecture/database-backup-recovery.md`.
- `docs/operations/local-database-recovery-lab.md`.
- `docs/testing/phase-9.2-test-report.md`.
- `docs/releases/phase-9.2-report.md`.

## 3. Decisiones de diseño

1. **Reutilizar el sobre seguro 8.x.** No se creó un segundo formato de
  transferencia. El bundle conserva `payload.age`, `transfer`,
  `publication` y `secure-manifest` firmados; sólo se añade un `kind` y un
  bloque `database` específicos.
2. **Inventario antes y después.** El dump sólo se acepta si el inventario
  posterior coincide con el previo y con los conteos esperados. Las rutinas se
  cuentan por tipo (`PROCEDURE`/`FUNCTION`) porque el helper existente no las
  separa.
3. **Opciones privadas, no argumentos.** Host, puerto, usuario y contraseña
  viven en archivos `0600`; la línea de comandos no contiene credenciales.
4. **Instancia de recuperación independiente y socket Unix.** Se rechaza el
   mismo endpoint y se exige un destino vacío con event scheduler `OFF`. Las
   opciones aceptan `protocol=socket` con `mariadb.sock` confinado al directorio
   privado; el servidor se arranca con `--skip-networking`.
5. **Atestación explícita.** `--source-stopped` es obligatorio y queda en
  auditoría; no se simula una comprobación que requeriría contacto con el
  origen.
6. **Fallo parcial visible.** Si la importación empezó y falla, se conserva el
  estado parcial y se marca `partial_database_retained=true`; nunca se emite
  `COMPLETED`.
7. **Reintento seguro.** Un fallo con datos parciales exige limpieza manual. Un
   fallo anterior a la importación, sin datos parciales, permite una solicitud
   nueva; el destino se vuelve a validar vacío en `execute`.
8. **Completado local específico.** El artefacto de base es LOCAL_LAB; la
   transición de la solicitud usa una validación de elegibilidad local en lugar
   de la regla genérica de artefactos simulados.
9. **Importación descomprimida.** El payload se descomprime acotado y se envía
   por stdin; no se pasa un descriptor de archivo gzip al cliente MariaDB.

## 4. Validación

| Validación | Resultado |
|---|---|
| Pruebas focalizadas Etapa A | 17 passed, 15,41 s |
| Suite backend Etapa A | 199 passed, 1 warning, 259,02 s |
| Pruebas focalizadas post-correcciones | 20 passed, 25,28 s |
| Ruff post-correcciones | PASS |
| `py_compile` post-correcciones | PASS |
| Migración upgrade/downgrade/upgrade/check | PASS (Etapa A) |
| Smoke de paquete age | PASS |
| Paquetes MariaDB portátiles | PASS: firmas APT y hashes |
| Backup físico MariaDB | PASS: 6 tablas / 23 filas |
| Recuperación física MariaDB | PASS: inventario, hashes y funcionales |
| Verificación sin MariaDB | PASS: VERIFIED |
| Docker / PostgreSQL / NEUBOX / REAL | BLOCKED |

La advertencia es la deprecación conocida de `fastapi.testclient`/`httpx`. La
suite completa no se repitió después de las correcciones físicas; se ejecutaron
las 20 pruebas focalizadas.

## 5. Estado de la fase

La Fase 9.2 queda **validada físicamente en LOCAL_LAB**. La Etapa A está
implementada y probada; la Etapa B se ejecutó con autorización explícita,
MariaDB portátil y dos instancias aisladas. El campo estático
`physical_stage_b` del CLI conserva `BLOCKED_PENDING_AUTHORIZATION` como
marcador de política de código; la evidencia operativa son los reportes y
checkpoints.

No se declara recuperación de aplicación, empresarial ni de producción.

### 5.1 Paquetes y ejecución física

El 2026-12-10 se descargaron diez paquetes oficiales de Ubuntu 24.04 y se
verificaron firmas `InRelease` y hashes SHA-256/SHA-512. Se extrajeron con
`dpkg-deb -x` en `.lab/tools/mariadb/runtime` (`185.360.790` bytes) sin `sudo`,
`apt install`, `dpkg -i` ni servicio global. MariaDB reportó
`10.11.14-MariaDB-0ubuntu0.24.04.1`.

Backup `a10d8b6c-eea2-4257-b741-85a7db2d57e9`: `COMPLETED`, 6 tablas, 23 filas,
paquete de 10.440 bytes, SHA-256
`114d2134efa661cb6a60fda21bdb3e6d301c47a0d76f8536caf2de96f767d5cc`, 0,699 s.
Recuperación `109fa891-f917-432a-ba8d-5a973944aa83`: `COMPLETED`, `VERIFIED`,
6 tablas, 23 filas, hashes idénticos, 4 FKs válidas y 6/6 checks funcionales,
0,725 s. Verificación del bundle sin MariaDB: `VERIFIED`.

Durante la validación se corrigieron tres defectos: `gzip.open(..., mtime=0)`
no soportado, el descriptor gzip pasado al cliente MariaDB en lugar del payload
descomprimido, y el bloqueo absoluto de reintento tras un fallo sin datos
parciales. Las 20 pruebas focalizadas pasan después de las correcciones.

Preflight y procedencia: `.lab/phase92/preflight/phase92b-preflight.txt`
(SHA-256 `39eda0ae08aa45f3e82bd07743eb154b3875176270e48f4bd481ef78dd940a41`) y
`.lab/tools/mariadb/manifests/`.

Al cierre no queda ningún proceso `mariadbd` ni socket activo. Se eliminó el
material temporal descifrado de depuración; el uso final del workspace es
`237.712.619` bytes.

## 6. Limitaciones conocidas

- El scheduler/dispatcher acepta `BACKUP_DATABASE`, pero el ejecutor automático
  8.3 sólo procesa archivos. El camino validado para base de datos es la CLI
  9.2; la ejecución automática requiere integración adicional.
- No se probó una base real, una base grande, concurrencia, bloqueos, caída del
  proceso ni una segunda versión de MariaDB.
- No hay recuperación punto en el tiempo, binlogs, réplica ni renombrado de
  esquema.
- No hay API pública, pantalla ni promoción a `REAL`.
- MariaDB impone `max_connections=10` como mínimo; en recuperación el usuario
  `lab` se limitó a 5 conexiones. En origen no se fijó el atributo y sólo se
  ejecutó un cliente.
- No se probó recuperación empresarial ni de la aplicación; el alcance es la
  base ficticia `ventas_demo`.

## 7. Git y evidencia

- No se hizo `git add`, `git commit` ni `git push`.
- Los cambios 9.2 están en el árbol de trabajo sobre `721c121`.
- Se preservaron los untracked conocidos `typescript` y
  `frontend/tsconfig.tsbuildinfo`.
- No se modificó `LOCAL DEMO`, no se habilitó `REAL` y no se dejó MariaDB en
  ejecución.
- El hold `.lab/phase21/RESOURCE-HOLD` sigue activo.
- Direcciones y credenciales de MariaDB no se publicaron; los archivos de
  opciones siguen en `0600`.
