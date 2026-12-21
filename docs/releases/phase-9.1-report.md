# Fase 9.1 — File Disaster Recovery Engine

- Fecha: 2026-12-10
- Repo: `backup-sentinel`
- Base: `87a98edd8652a14e845dc9b339fb993687c6a69c` (Fase 8.3 sin commit)
- Estado: **PASS técnico local**; producción e integración empresarial **NO-GO**
- Restricción: `RESOURCE-HOLD` activo; sin staging, commit ni push

## 1. Resumen ejecutivo

La Fase 9.1 implementa y demuestra la recuperación física de archivos desde una
copia de un artefacto cifrado de Fase 8.3, sin acceso al sistema de origen, a su
FTPS ni a sus claves privadas. El flujo valida autenticidad, descifra, verifica
checksums, extrae de forma segura, publica sin sobrescribir y genera evidencia
auditable.

La demostración oficial recuperó 5 archivos y 5 directorios del artefacto
`3c9f0bc5-76dd-4800-81a1-4e0fbd6e09d4` en 0,127 s. La prueba negativa alteró
un byte de una copia y falló con `ciphertext_checksum_mismatch` antes de
publicar. La evidencia original `.lab/phase83` conservó exactamente el mismo
digest de árbol antes y después.

No se abrió la API a recuperación física, no se modificó `LOCAL DEMO`, no se
habilitó `REAL` y no se ejecutó MariaDB. No se inició la implementación de Fase
9.2; sólo se preparó su alcance documental.

## 2. Entregables

### Backend

- `backend/app/lab/recovery_workspace.py`: workspace aislado 9.1, layout,
  límites, confianza, identidad receptora y validación estricta del root.
- `backend/app/lab/recovery_engine.py`: preparación, catálogo, solicitud,
  ejecución, verificación, reporte, inspección y reconciliación.
- `backend/app/lab/phase91.py`: CLI one-shot `backup-sentinel-phase91`.
- `backend/app/models/entities.py`: campos físicos en `RestoreRequest`.
- `backend/app/schemas/restorations.py`: contrato de lectura ampliado.
- `backend/migrations/versions/9d4e5f607182_phase91_file_recovery.py`:
  migración aditiva validada.

### Pruebas y evidencia

- `backend/tests/test_phase91_file_recovery.py`: 35 pruebas focalizadas.
- `.lab/phase91`: demostración oficial completada y verificada.
- `.lab/phase91-negative`: prueba negativa controlada.
- `.lab/phase91-official-demo.log`: log JSON de la demostración.
- `.lab/phase83`: evidencia fuente preservada sin cambios.

### Documentación

- `docs/architecture/file-disaster-recovery.md`
- `docs/operations/local-recovery-lab.md`
- `docs/testing/phase-9.1-test-report.md`
- `docs/releases/phase-9.1-report.md`

## 3. Demostración oficial

| Dato | Valor |
|---|---|
| Workspace | `.lab/phase91` |
| Artefacto | `3c9f0bc5-76dd-4800-81a1-4e0fbd6e09d4` |
| Ciphertext | 10.440 bytes |
| SHA-256 ciphertext | `5fb09acd9f49495d85308bb20a3978e232832ea24e92b697b600f423cfe2e003` |
| Solicitud | `39a316b5-9f55-4cdd-be50-418cf7bc10f8` |
| Destino | `restore/official-phase91` |
| Resultado | `COMPLETED` / `VERIFIED` |
| Archivos / directorios | 5 / 5 |
| Bytes restaurados | 443 |
| Duración | 0,127 s |
| Reporte | `reports/39a316b5-9f55-4cdd-be50-418cf7bc10f8.json` |
| Checkpoint | `state/checkpoints/39a316b5-9f55-4cdd-be50-418cf7bc10f8.json` |

Hashes publicados:

| Archivo | SHA-256 |
|---|---|
| `config/parametros.json` | `c7abf01738f4342c8efb0d31c077da78893f0b32f5cb5ea567ed7c8f4ce7d3af` |
| `datos/inventario.csv` | `fd3b65f556e21e5c284d112725df528aa2e43c1f75caf5d378576c3732b30f7a` |
| `documentos/nota.txt` | `ffa605d1d40c5e4c312c6b64d7849793e97f5a4855a36b47f5a1d643023c1f74` |
| `web/assets/estilo.css` | `4c6198069e9154a5a1ee5aa4ac05111295539cff24daa8ce0d6f723a575e9f67` |
| `web/index.html` | `cd1f79fd52a592ff75d3a56fa0498fd0a47ab1f1fc1c3ffa9575e6d31ac50fb1` |

El reporte incluye `application_recovery: NOT_CLAIMED`, staging preservado,
`original_phase83_evidence_modified: false` e independencia del origen:

- `origin_ftps_used: false`
- `origin_private_signing_key_used: false`
- `origin_server_private_certificate_used: false`
- `source_files_used: false`
- `source_repository_accessed: false`
- `source_repository_required: false`

Digest del árbol fuente antes y después: 79 archivos,
`b126770968d6946094171300d94516550946598abf39c7c24f7479e180324469`.

## 4. Prueba negativa

- Workspace: `.lab/phase91-negative`.
- Solicitud: `81d7d27b-3737-4390-8147-cf1fcb171ff4`.
- Destino: `restore/altered-copy`.
- Alteración: XOR de un byte en la copia de `payload.age`.
- Resultado: `FAILED`, `ciphertext_checksum_mismatch`, etapa `VALIDATING`.
- `destination_published: false`; destino final ausente.
- `partial_recovery_declared_success: false`; staging preservado.
- `execute` devolvió 1; `report` devolvió 0 mostrando el fallo.

## 5. Decisiones técnicas

### 5.1 Workspace y contrato 8.3

El workspace declara `phase = "9.1"` y `agent_version = "8.3"` porque valida
bundles y manifiestos producidos por el agente 8.3. Se reutilizaron las
primitivas de `backend/app/lab/secure.py` y `archive.py` para no duplicar
criptografía, parsing o extracción segura.

### 5.2 Separación de la API

`artifact_is_recoverable()` sigue excluyendo `LOCAL_LAB`, y `RestoreService`
sigue rechazando modos distintos de `SIMULATED`. La recuperación física 9.1 es
CLI-only. La finalización usa la comprobación de transición y un cierre local
explícito, sin abrir la finalización administrativa a `LOCAL_LAB`.

### 5.3 Independencia del origen

`execute_recovery()` no acepta un `source_root`. La fuente se usa sólo en
`prepare`, que copia evidencia, confianza e identidad receptora. La prueba de
independencia elimina la copia fuente temporal antes de ejecutar.

### 5.4 Publicación y fallos

El destino es exactamente `restore/<un-segmento>`. Se rechazan traversal,
rutas absolutas, anidamiento, symlinks y destinos existentes. La publicación usa
un staging privado y `RENAME_NOREPLACE`. Un fallo antes de publicar deja
`destination_published: false`; un fallo posterior conserva el destino y el
reporte `FAILED`. Nunca se declara éxito parcial.

### 5.5 Estados e idempotencia

`REQUESTED -> VALIDATING -> READY -> RUNNING -> COMPLETED/FAILED`. Una solicitud
completada se reutiliza sin volver a ejecutar. Una solicitud fallida exige un
destino nuevo. Un `RUNNING` obsoleto exige inspección y una solicitud nueva.

### 5.6 Límites

- 100 archivos.
- 10 MiB restaurados.
- 64 MiB de laboratorio.
- Timeout de 60 s.
- Una operación física a la vez.
- Sin Docker, MariaDB, PostgreSQL, NEUBOX, `REAL`, benchmarks ni daemons.

## 6. Pruebas y validación

| Validación | Resultado |
|---|---|
| Focalizadas 9.1 | 35 passed |
| Suite backend | 182 passed, 1 warning |
| Ruff | PASS |
| `py_compile` | PASS |
| Migración upgrade/downgrade/upgrade/check | PASS |
| Demo oficial | COMPLETED / VERIFIED |
| Verificación | PASS |
| Reconciliación | RECONCILED, sin mutación |
| Negativa | FAILED controlado, sin publicación |
| Frontend | NOT RUN; sin cambios de UI |

La migración `9d4e5f607182` añade `started_at`, `failure_code`,
`files_restored`, `bytes_restored` y `provenance` a `restore_requests`. No se
aplicó a `LOCAL DEMO`.

## 7. Preparación documental de Fase 9.2

Fase 9.2 no se inició. Esta sección sólo registra lo necesario para planificarla
y confirma que no se ejecutaron MariaDB, Docker ni una restauración SQL.

### 7.1 Lógica existente inspeccionada

El agente Bash (`agent/bin/backup-sentinel`, versión 0.2.1) y el helper
`agent/lib/sentinel.py` ya contienen:

- Respaldo lógico con `mariadb-dump --single-transaction --quick
  --skip-lock-tables --routines --events --triggers --hex-blob`.
- Normalización de `DEFINER` a `CURRENT_USER` en `agent/lib/sql_normalize.py`.
- Compresión gzip y archivo junto al backup de archivos.
- Inventario antes y después del dump; si cambia, el respaldo falla.
- Inventario de tablas con recuento de filas y SHA-256 de filas normalizadas en
  HEX, preservando NULL, texto «NULL», tabs, saltos y binarios.
- Metadatos de columnas, vistas, triggers, rutinas y eventos.
- Validación genérica de claves foráneas huérfanas, incluso con
  `FOREIGN_KEY_CHECKS` desactivado.
- Restauración CLI con `backup-sentinel restore --backup ... --target ...
  --config ... --policy ...`.
- Exigencia de base destino vacía y `event_scheduler` en `OFF`/`DISABLED`.
- Extracción segura de archivos y verificación contra el archivo, no contra la
  fuente posiblemente cambiada.
- Importación con `mariadb --binary-mode=1 --local-infile=0`.
- Comparación del inventario recuperado con el registrado y escritura de
  `recovery-report.json`.
- Conservación de una recuperación parcial aislada si la importación falla.

Actualmente no existe un workspace 9.2, adaptador administrativo real, canal
desde la API, prueba integral sin origen ni orquestación de MariaDB. El agente
tampoco se invoca desde la API en esta fase.

### 7.2 Requisitos para implementar 9.2

1. Autorización del usuario y revisión del hold.
2. Disponibilidad controlada de MariaDB cliente/servidor y `mariadb-dump`, en un
   laboratorio aislado y sin datos reales.
3. Workspace `phase92` con root restricto, límites, claves, staging, reportes y
   checkpoints.
4. Copia local del artefacto 8.3 y ejecución sin origen, reutilizando las
   primitivas de autenticidad y descifrado de 9.1.
5. Extracción segura de `database.sql.gz` y verificación de su checksum antes
   de importar.
6. Instancia/base destino efímera, dedicada y vacía; usuario restringido;
   `event_scheduler` desactivado; `local_infile=0`; sin credenciales en argv.
7. Importación controlada con timeout y detección de fallo; nunca declarar
   éxito por el mero hecho de que exista una base parcial.
8. Comparación exacta contra el inventario firmado: tablas, filas, hashes,
   columnas, vistas, triggers, rutinas, eventos y claves foráneas huérfanas.
9. Verificación separada de archivos y de base; reporte que distinga ambos
   resultados y declare `application_recovery` sólo si corresponde.
10. Pruebas de dump alterado, dump truncado, base no vacía, scheduler activo,
    permisos insuficientes, charset/binarios/NULL, timeout, fallo de importación,
    FK huérfana, rutina/trigger/evento alterado y ausencia de secretos.
11. Limpieza explícita de la instancia efímera sólo con autorización; conservar
    evidencia y no borrar respaldos.
12. Sin producción, sin NEUBOX, sin datos empresariales y sin cambios visuales.

### 7.3 Bloqueos

- Hold activo y riesgo de estabilidad no resuelto.
- Docker/MariaDB no disponibles bajo las restricciones actuales.
- No hay autorización para levantar servicios ni ejecutar una restauración SQL.
- No existe implementación 9.2; crearla queda fuera de esta fase.

## 8. Estado de Git y evidencias

- Sin staging, commit, push, remoto ni etiquetas.
- Cambios 8.3 y 9.1 permanecen en el árbol de trabajo.
- `typescript` y `frontend/tsconfig.tsbuildinfo` siguen preservados como
  artefactos untracked conocidos.
- `.lab/**` está ignorado por Git.
- `.lab/phase83`, `.lab/phase91` y `.lab/phase91-negative` se conservan.
- `.lab/phase21/RESOURCE-HOLD` sigue activo.
- No hay servicios escuchando en `8000`, `5173`, `3306` o `5432` al cierre.

## 9. Veredictos independientes

| Dimensión | Veredicto |
|---|---|
| Recuperación física de archivos | **PASS local** |
| Independencia del origen | **PASS local** |
| Autenticidad, descifrado e integridad | **PASS local** |
| Seguridad de extracción y publicación | **PASS en alcance probado** |
| Persistencia, auditoría y reconciliación | **PASS local** |
| Fallo controlado ante alteración | **PASS local** |
| Recuperación de aplicación/MariaDB | **NO IMPLEMENTADA / NO DEMOSTRADA** |
| Fase 9.2 | **DOCUMENTADA, NO INICIADA** |
| Persistencia visual 7.3.3 | **NO CONFIRMADA** |
| Integración empresarial | **NO-GO** |
| Producción | **NO-GO** |

## 10. Limitaciones

- La recuperación es física; no se ejecutó la aplicación ni se validó su
  consistencia después de restaurar archivos.
- No se restauró MariaDB ni se comparó un esquema SQL real.
- No se probó en otro sistema operativo, con permisos de otro usuario, con
  discos reales ni con cuotas.
- El laboratorio usa datos ficticios y una única operación física a la vez.
- No hay alta disponibilidad, retención, deduplicación, inmutabilidad ni
  recuperación ante desastre de sitio completo.
- El hold y la autorización puntual limitan las pruebas; la reproducibilidad
  operativa sigue condicionada a la estabilidad del equipo.
- Las 8 omisiones históricas de Fase 2 y las pruebas dependientes de Docker,
  MariaDB o FTPS no se convirtieron en PASS.
