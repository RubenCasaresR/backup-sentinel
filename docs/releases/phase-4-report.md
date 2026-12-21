# Informe de Fase 4 — Local Storage Engine (Light Development Mode)

## 1. Resumen ejecutivo

Se implementó el motor administrativo de almacenamiento local, catálogo,
capacidad, salud de discos, retención no destructiva, reconciliación y
replicación de copias secundarias, integrado con la API de Fase 3 y ejecutado
solo en modo simulado.

Resultado: **PASS técnico de desarrollo ligero**.

- 40/40 pruebas aprobadas (20 de regresión Fase 3 + 20 de Fase 4).
- Lint y compilación limpios.
- Migración aditiva reversible y probada con datos existentes.
- 31 rutas OpenAPI.
- Sin Docker, PostgreSQL, NEUBOX, discos reales, datos reales ni commits.
- `RESOURCE-HOLD` permanece activo.
- La Fase 5 no se inició.

## 2. Alcance y exclusiones

Incluido:

- Servicios `StorageService`, `BackupCatalogService`, `CapacityMonitor`,
  `RetentionEngine`, `IntegrityManager`, `StorageReconciliationService`,
  `ReplicationService`, `ExternalDiskDetector` y `StorageAlertService`.
- API de almacenamiento, catálogo, copias, capacidad, salud, alertas, retención
  y reconciliación.
- Persistencia SQLite y migración Alembic.
- Rutas autorizadas, detección de symlinks y validación de referencias.
- Muestras de capacidad y alertas.
- Pruebas ligeras, documentación y este informe.

Excluido:

- Ejecución real de backups, restauración, cifrado o borrado.
- Montaje, formateo o diagnóstico físico de discos.
- Docker, PostgreSQL, NEUBOX, cloud y datos de producción.
- Autenticación/RBAC real, TLS, scheduler, frontend y despliegue.
- Instalación, ejecución o benchmark de Restic.
- Benchmarks de capacidad, concurrencia o fallo eléctrico.

## 3. Estado previo preservado

No se modificaron:

- el repositorio cifrado de Fase 2.1;
- las bases del receptor HTTPS;
- las evidencias de pruebas anteriores;
- los datos demo de la BD administrativa de desarrollo;
- el `RESOURCE-HOLD`.

Estado histórico registrado:

- Fase 1: 39 PASS.
- Fase 2: 47 PASS / 1 BLOCKED.
- Fase 2.1: 32 PASS / 3 BLOCKED.
- Benchmark SQL 10/100/500 MiB: PASS histórico; 1 GiB pendiente.
- Fase 3: 20 PASS / 1 warning.
- Diagnóstico de apagados del equipo: sin causa raíz confirmada.

## 4. Arquitectura implementada

```text
HTTP /api/v1
  -> routers de storage, backups, retention
  -> schemas Pydantic y validación
  -> StorageService / catálogo / retención / reconciliación / replicación
  -> CapacityMonitor + ExternalDiskDetector
  -> StorageRootPolicy
  -> SQLite administrativo + archivos pequeños bajo raíces autorizadas
```

El motor administrativo es distinto del journal local-first. No lee claves age,
no ejecuta comandos externos, no descarga paquetes y no borra históricos. Las
operaciones físicas se limitan a rutas configuradas y se validan antes de tocar
el sistema de archivos.

## 5. Archivos principales

- `backend/app/services/storage_engine.py`: servicios y políticas Fase 4.
- `backend/app/api/v1/storage.py`: CRUD, summary, uso, alertas, capacity,
  health y reconciliación.
- `backend/app/api/v1/backups.py`: filtros, detalle y copias.
- `backend/app/api/v1/retention.py`: preview de retención.
- `backend/app/api/v1/router.py`, `backend/app/main.py`: registro y OpenAPI.
- `backend/app/models/entities.py`: nuevas tablas y columnas.
- `backend/app/models/enums.py`: estados, tipos y fuentes de capacidad.
- `backend/app/schemas/storage.py`, `schemas/backups.py`,
  `schemas/retention.py`: contratos.
- `backend/app/core/config.py`: raíces, umbrales y mínimo libre.
- `backend/app/repositories/admin.py`: consultas y filtros.
- `backend/migrations/versions/874272c58c9c_phase.py`: migración Fase 4.
- `backend/tests/test_phase4_storage.py`: 19 casos de comportamiento Fase 4.
- `backend/tests/test_phase4_migration_data.py`: migración con datos Fase 3.
- `docs/`: arquitectura, operación, seguridad, pruebas y este informe.

## 6. Modelo de datos y migración

Se añadieron:

- `BackupCopy`: copia secundaria con estado, intentos, hash y verificación.
- `StorageCapacitySnapshot`: muestras de capacidad medidas/simuladas.
- `StorageReconciliationReport`: informe JSON de solo lectura.

Se ampliaron:

- `StorageLocation`: `root_alias`, `location_reference`, total/uso/reserva,
  umbrales, identidad de dispositivo, modo simulado y errores.
- `BackupArtifact`: cuenta, política, tipo, agente, catálogo, recuperación,
  manifiesto, pin, expectativa física y verificación.
- `BackupPolicy`: ventanas semanal/mensual, mínimo de copias y protección de
  fijados.
- `Alert`: `storage_location_id`.

La migración `874272c58c9c_phase.py` depende de
`18679ef42aad_initial_administrative_schema.py`. Se probó upgrade, `check`,
downgrade y upgrade sobre SQLite temporal vacío y sobre una BD con una cuenta
existente; los datos se conservaron. PostgreSQL no se ejecutó.

## 7. API y contratos

Rutas Fase 4:

- `GET/POST /api/v1/storage`
- `GET/PATCH /api/v1/storage/{id}`
- `GET /api/v1/storage/{id}/capacity`
- `GET /api/v1/storage/{id}/health`
- `GET /api/v1/storage/summary`
- `GET /api/v1/storage/usage-by-system`
- `GET /api/v1/storage/alerts`
- `POST /api/v1/storage/reconciliation/preview`
- `GET /api/v1/backups`
- `GET /api/v1/backups/{id}`
- `GET /api/v1/backups/{id}/copies`
- `POST /api/v1/retention/preview`

Se mantienen UUID, UTC, error envelope, `X-Request-ID`, paginación 1–100,
`extra=forbid` y ausencia de `DELETE`. Las rutas estáticas se declaran antes que
las dinámicas. El contrato detallado está en
`docs/architecture/central-management-api.md`.

## 8. Catálogo de respaldos

El catálogo diferencia metadatos de archivos físicos. El registro directo desde
archivo valida raíz, referencia relativa y archivo regular, calcula tamaño y
SHA-256, y crea un artefacto simulado con `physical_expected=True`.

Estados de catálogo: `CATALOGED`, `RECEIVED`, `AUTHENTICATED`, `VERIFIED`,
`RESTORED`, `INVALID`, `MISSING`. La recuperabilidad administrativa exige
cifrado, autenticidad y verificación `VERIFIED`, y catálogo no inválido/ausente.
No se adopta un archivo huérfano y no se borra nada.

## 9. Capacidad, salud y detección externa

- Fuente `MEASURED`, `SIMULATED` o `CONFIGURED`.
- Umbrales por ubicación: warning, critical y block; mínimo libre efectivo.
- Estados: `AVAILABLE`, `OFFLINE`, `READ_ONLY`, `LOW_SPACE`, `FULL`,
  `UNVERIFIED`, `ERROR` y valores legacy de Fase 3.
- Escenarios: connected, disconnected, read_only, full, wrong_device,
  mountpoint_without_device.
- Identidad de dispositivo mediante marcador `.sentinel-volume.json` o
  `dev:<st_dev>`; una identidad incorrecta bloquea escrituras incluso con
  capacidad en warning.
- La capacidad medida solo se obtiene de una ruta local autorizada; no se
  inspeccionó ningún disco externo real.

## 10. Retención

La retención es **solo dry-run**. Calcula candidatos con ventanas diaria,
semanal y mensual, y protege:

- último respaldo recuperable;
- mínimo de copias;
- única copia recuperable;
- artefactos fijados;
- artefactos no recuperables para revisión;
- representantes semanales y mensuales.

`dry_run=false` devuelve `403 retention_execution_disabled`. La auditoría
registra `retention.preview`; no se elimina ningún archivo ni registro. El
endpoint y las reglas están en `docs/architecture/retention-engine.md`.

## 11. Copias secundarias

`ReplicationService` copia a `replicas/<artifact_id>/<filename>` en una ubicación
distinta, con temporal privado, `fsync`, publicación sin sobrescritura y
verificación de tamaño/SHA-256. Las copias verificadas se reutilizan de forma
idempotente; los fallos quedan `FAILED`; una copia alterada se marca `MISSING`.
No se borra el origen ni se sustituye un archivo existente.

La API expone las copias mediante `GET /api/v1/backups/{id}/copies`. No existe
endpoint de replicación en Fase 4. Una copia en el mismo disco no se considera
protección física independiente y no se valida esa independencia.

## 12. Reconciliación e integridad

`POST /api/v1/storage/reconciliation/preview` recorre ubicaciones y detecta:

- ubicación desconectada;
- archivo ausente, tipo inválido, symlink o ruta inválida;
- tamaño o SHA-256 distinto;
- archivo ilegible o incompleto;
- manifiesto inválido;
- estado contradictorio;
- copia secundaria ausente, alterada o ilegible;
- duplicado por hash;
- archivo huérfano y límite de escaneo.

El informe se persiste como JSON con UUID normalizados, pero no adopta huérfanos
ni corrige archivos automáticamente. `PARTIAL` indica incidencias o resultados
incompletos.

## 13. Seguridad

Controles principales:

- Raíces explícitas, referencias relativas y rechazo de escapes/symlinks.
- `operation_mode` simulado forzado desde la API; `REAL` responde 403.
- Identidad de dispositivo y umbrales antes de permitir escrituras.
- Copias temporales privadas y publicación atómica sin sobrescritura.
- Sin ejecución de comandos, red, claves ni credenciales.
- Auditoría de escrituras y previews.
- Retención sin borrado.

Riesgos residuales: sin autenticación/RBAC real, sin TLS, sin WORM, sin pruebas
físicas, sin validación TOCTOU formal y sin independencia física de copias. Ver
`docs/security/storage-security-model.md`.

## 14. Pruebas, lint y compilación

Comando y resultado final:

```text
.lab/venv/bin/python -m pytest backend/tests -q -p no:cacheprovider
40 passed, 1 warning in 41.63s
```

- Regresión Fase 3: 20/20.
- Fase 4: 20/20 escenarios.
- `ruff check backend/app backend/tests`: All checks passed.
- `compileall backend/app backend/tests`: sin errores.
- OpenAPI: 31 rutas.
- CLI smoke: `init`, `seed-demo`, `status` correctos.
- Migración con datos existentes: PASS.

El warning es
`StarletteDeprecationWarning` por `httpx` en `TestClient`. No se instaló
`httpx2` para no añadir una dependencia no autorizada.

## 15. Operación ligera y recursos

- Docker no fue invocado.
- No se iniciaron contenedores, servidores persistentes ni puertos.
- No se usó red externa, PostgreSQL, NEUBOX ni discos reales.
- No se ejecutaron benchmarks ni cargas en segundo plano.
- Pruebas secuenciales y archivos de fixtures pequeños.
- `RESOURCE-HOLD` sigue activo en `.lab/phase21/RESOURCE-HOLD`.

## 16. Git y dependencias

- Rama `main` sin commits; todo el contenido permanece sin trackear.
- No se hicieron commits, amend, push ni PR.
- No se añadieron dependencias nuevas para Fase 4.
- La versión de la aplicación se actualizó a `4.0.0-dev`.
- Se usó el entorno `.lab/venv` ya existente.

## 17. Limitaciones y riesgos

- SQLite únicamente; PostgreSQL no ejecutado.
- Sin pruebas Docker/integrales por el hold y el incidente de hardware.
- Sin autenticación/RBAC, TLS, rate limiting ni revisión externa.
- Sin operaciones reales, cifrado real, firma de manifiestos ni restauración.
- Sin montaje/desmontaje real de discos externos.
- Sin deduplicación, garbage collection ni ejecución de retención.
- Sin garantía de independencia física entre copias.
- Restic no se instaló ni ejecutó; solo se evaluó su integración futura.
- No hay frontend; el contrato es para una fase posterior.

## 18. Contrato para frontend y recomendaciones

El frontend futuro debe:

- mostrar `mode: SIMULATED` y `capacity_verified=false` cuando corresponda;
- distinguir `is_demo` y no presentar capacidad simulada como real;
- no mostrar referencias de credenciales;
- tratar `retention.preview` como plan, nunca como borrado;
- mostrar `writes_allowed`, `status` y alertas de almacenamiento;
- no ofrecer acciones reales ni `DELETE`;
- representar copias y reconciliación como metadatos administrativos.

Antes de Fase 5: definir autenticación/RBAC, TLS, auditoría de identidad,
validación PostgreSQL, pruebas de discos/energía, firmas de manifiesto,
aprobación de retención y revisión de seguridad. No iniciar Fase 5 hasta
resolver los gates externos.

## 19. Veredicto GO/NO-GO

**Fase 4: PASS técnico de desarrollo ligero, aprobación provisional como motor
local simulado.**

**Fase 5: NO-GO por ahora.** No se autoriza avanzar a operaciones reales,
producción, datos de clientes, NEUBOX, borrado de retención, discos físicos ni
despliegue mientras sigan el `RESOURCE-HOLD`, las pruebas pesadas bloqueadas,
la falta de autenticación/RBAC/TLS y la ausencia de validación PostgreSQL y de
recuperación real. Fase 4 no se presenta como aprobación de producción.
