# Resultado de pruebas — Fase 9.1

- Fecha: 2026-12-10
- Ámbito: recuperación física de archivos en `LOCAL_LAB`
- Estado: **PASS técnico local**; integración empresarial y producción **NO-GO**
- Restricción: `RESOURCE-HOLD` activo; sin Docker, MariaDB, PostgreSQL, NEUBOX,
  benchmarks, daemons ni servicios persistentes

## 1. Resumen

| Validación | Resultado |
|---|---|
| Pruebas focalizadas 9.1 | **35 passed** |
| Suite backend completa | **182 passed**, 1 warning |
| Ruff focalizado | PASS |
| `py_compile` focalizado | PASS |
| Migración `9d4e5f607182` upgrade/downgrade/upgrade/check | PASS |
| Demostración oficial `.lab/phase91` | **COMPLETED / VERIFIED** |
| Verificación física posterior | 5 archivos, 5 directorios, PASS |
| Reconciliación oficial | 1 completada, 0 fallidas, 0 huérfanas, sin mutación |
| Prueba negativa `.lab/phase91-negative` | **FAILED controlado**, sin publicación |
| Evidencia fuente `.lab/phase83` | Sin cambios; mismo digest antes/después |
| Frontend | NOT RUN; no hubo cambios de frontend en 9.1 |
| Docker/MariaDB/PostgreSQL/REAL | BLOCKED por hold y alcance |

No se ejecutaron benchmarks, pruebas Docker, restauración MariaDB ni la suite
histórica global de Fase 2. Los resultados demuestran recuperación física local
aislada, no recuperación de aplicación ni preparación de producción.

## 2. Comandos ejecutados

```bash
.lab/venv/bin/python -m pytest backend/tests/test_phase91_file_recovery.py -q
.lab/venv/bin/python -m pytest backend/tests -q -ra
.lab/venv/bin/ruff check backend/app/lab/recovery_engine.py \
  backend/app/lab/recovery_workspace.py backend/app/lab/phase91.py \
  backend/app/models/entities.py backend/app/schemas/restorations.py \
  backend/migrations/versions/9d4e5f607182_phase91_file_recovery.py \
  backend/tests/test_phase91_file_recovery.py
.lab/venv/bin/python -m py_compile backend/app/lab/recovery_engine.py \
  backend/app/lab/recovery_workspace.py backend/app/lab/phase91.py \
  backend/migrations/versions/9d4e5f607182_phase91_file_recovery.py

export SENTINEL_ADMIN_DATABASE_URL=sqlite+pysqlite:////tmp/phase91-migration-check.sqlite3
.lab/venv/bin/alembic -c backend/alembic.ini upgrade head
.lab/venv/bin/alembic -c backend/alembic.ini downgrade 8c3d4e5f6071
.lab/venv/bin/alembic -c backend/alembic.ini upgrade head
.lab/venv/bin/alembic -c backend/alembic.ini check
```

La advertencia de la suite es la deprecación conocida de
`fastapi.testclient`/`httpx`.

## 3. Cobertura focalizada

Archivo: `backend/tests/test_phase91_file_recovery.py`.

| Área | Pruebas | Resultado |
|---|---|---|
| Root seguro y rechazo de directorios fuera de `.lab/phase91*` | `test_phase91_workspace_rejects_unsafe_roots` | PASS |
| Copia de evidencia y confianza sin clave privada de origen | `test_prepare_copies_evidence_and_trust_without_origin_private_key` | PASS |
| Idempotencia de preparación y fuente no requerida después | `test_prepare_is_idempotent_and_does_not_need_source_after_copy` | PASS |
| Detección de payload fuente alterado | `test_prepare_rejects_tampered_source_payload` | PASS |
| SHA esperado independiente | `test_prepare_rejects_independent_checksum_mismatch` | PASS |
| Hold y autorización explícita | `test_request_and_execute_require_hold_authorization` | PASS |
| Destinos inseguros y traversal | `test_request_rejects_unsafe_destinations` (parametrizada) | PASS |
| Destino por defecto y destino directo de `restore/` | `test_request_defaults_to_a_new_child_of_restore` | PASS |
| No reejecución de solicitud completada | `test_completed_request_is_not_re_executed` | PASS |
| Nueva solicitud y destino para nueva recuperación | `test_new_recovery_requires_a_new_request_and_destination` | PASS |
| Flujo feliz, publicación y evidencia persistente | `test_happy_path_publishes_verified_files_and_persistent_evidence` | PASS |
| Evidencia original sin cambios | `test_original_evidence_is_unchanged_by_copy_and_recovery` | PASS |
| Ejecución sin workspace fuente disponible | `test_source_workspace_can_be_unavailable_during_execution` | PASS |
| Ciphertext copiado alterado | `test_tampered_copied_payload_fails_without_publishing` | PASS |
| Identidad age incorrecta | `test_wrong_age_identity_fails_without_publishing` | PASS |
| Clave de firma desconocida | `test_unknown_signing_key_fails_without_publishing` | PASS |
| Symlinks en el árbol recuperado | `test_recovery_tree_rejects_symlinks` | PASS |
| Permisos inseguros | `test_recovery_tree_rejects_unsafe_permissions` (parametrizada) | PASS |
| Entradas no previstas | `test_recovery_tree_rejects_unexpected_entries` | PASS |
| Límite de archivos | `test_recovery_tree_enforces_file_count` | PASS |
| Destino existente sin sobrescritura | `test_existing_destination_is_not_overwritten` | PASS |
| Fallo de publicación sin éxito parcial | `test_publish_failure_is_reported_without_partial_success` | PASS |
| Fallo de verificación posterior a publicación | `test_post_publish_verification_failure_is_not_success` | PASS |
| Ciphertext truncado | `test_truncated_ciphertext_fails_before_publication` | PASS |
| Timeout de verificación | `test_recovery_tree_timeout_is_explicit` | PASS |
| Reconciliación sin mutación | `test_reconcile_detects_pending_report_without_mutating` | PASS |
| Ausencia de material de clave privada en reportes/SQLite | `test_reports_and_sqlite_do_not_contain_private_key_material` | PASS |
| Bloqueo de `REAL` | `test_real_mode_is_blocked` | PASS |
| `RUNNING` obsoleto requiere inspección | `test_stale_running_request_requires_inspection` | PASS |
| CLI status/artifacts/execute/verify/report/reconcile | `test_cli_status_artifacts_verify_and_report` | PASS |
| CLI report de solicitud fallida no devuelve error de comando | `test_cli_report_of_failed_request_returns_success` | PASS |

Resultado: `35 passed` en 26.42 s, con una advertencia de deprecación.

## 4. Demostración oficial

Workspace: `.lab/phase91`.

- Artefacto: `3c9f0bc5-76dd-4800-81a1-4e0fbd6e09d4`.
- Ciphertext: 10.440 bytes, SHA-256
  `5fb09acd9f49495d85308bb20a3978e232832ea24e92b697b600f423cfe2e003`.
- Solicitud: `39a316b5-9f55-4cdd-be50-418cf7bc10f8`.
- Destino: `restore/official-phase91`.
- Inicio: `2026-12-10T17:51:55.429479+00:00`.
- Fin: `2026-12-10T17:51:55.556679+00:00`.
- Duración: `0.127 s`.
- Resultado: `COMPLETED`, `VERIFIED`, `reused: false`, `executed: true`.
- Archivos: 5; directorios: 5; bytes: 443.
- Archive interno: 615 bytes, SHA-256
  `d0a26d4de2498f5b10194ad076d29cf83d630b148d54e016124852edc0330e71`.
- Checksums: SHA-256
  `93e44e72144a8350dc36ff4db1968d5f05e35065af26943506c33573f61667e1`.
- Reporte: `reports/39a316b5-9f55-4cdd-be50-418cf7bc10f8.json`.
- Checkpoint: `state/checkpoints/39a316b5-9f55-4cdd-be50-418cf7bc10f8.json`.

Archivos verificados:

| Archivo | Bytes | Modo | SHA-256 |
|---|---:|---:|---|
| `config/parametros.json` | 74 | 0600 | `c7abf01738f4342c8efb0d31c077da78893f0b32f5cb5ea567ed7c8f4ce7d3af` |
| `datos/inventario.csv` | 59 | 0600 | `fd3b65f556e21e5c284d112725df528aa2e43c1f75caf5d378576c3732b30f7a` |
| `documentos/nota.txt` | 99 | 0600 | `ffa605d1d40c5e4c312c6b64d7849793e97f5a4855a36b47f5a1d643023c1f74` |
| `web/assets/estilo.css` | 74 | 0600 | `4c6198069e9154a5a1ee5aa4ac05111295539cff24daa8ce0d6f723a575e9f67` |
| `web/index.html` | 137 | 0600 | `cd1f79fd52a592ff75d3a56fa0498fd0a47ab1f1fc1c3ffa9575e6d31ac50fb1` |

Verificación posterior:

- `verify`: `PASS`, 5 archivos, 443 bytes, hashes `VERIFIED`.
- `status`: 1 solicitud completada; 0 fallidas; 0 en curso.
- `inspect`: 0 interrupciones; 1 checkpoint completado; 1 reporte.
- `reconcile`: `RECONCILED`, 0 huérfanos, 0 reportes pendientes,
  `mutated: false`.
- Evidencia fuente: 79 archivos, digest de árbol
  `b126770968d6946094171300d94516550946598abf39c7c24f7479e180324469`
  idéntico antes y después.
- `source_independence`: sin FTPS, sin clave privada de firma, sin certificado
  privado del servidor, sin archivos de origen y sin repositorio de origen.
- `original_phase83_evidence_modified: false`; staging preservado.

## 5. Prueba negativa

Workspace: `.lab/phase91-negative`.

- Se copió el mismo artefacto y se alteró un byte de la copia de `payload.age`.
- Solicitud: `81d7d27b-3737-4390-8147-cf1fcb171ff4`.
- Destino: `restore/altered-copy`.
- Resultado: `FAILED`.
- Código: `ciphertext_checksum_mismatch`.
- Etapa: `VALIDATING`.
- `destination_published: false`.
- `partial_recovery_declared_success: false`.
- Destino final ausente; staging preservado.
- El comando `execute` devolvió código 1, como corresponde a un fallo.
- El comando `report` devolvió código 0 y mostró el fallo sin convertirlo en
  éxito.

## 6. Migración y compatibilidad

- Revisión nueva: `9d4e5f607182`.
- Revisión anterior: `8c3d4e5f6071`.
- Operaciones: upgrade head, downgrade a `8c3d4e5f6071`, upgrade head y check.
- Resultado: PASS; `No new upgrade operations detected`.
- La migración es aditiva sobre `restore_requests`: `started_at`,
  `failure_code`, `files_restored`, `bytes_restored`, `provenance`.
- No se aplicó a `LOCAL DEMO` ni a una base MariaDB.

## 7. No ejecutado y limitaciones

- Frontend: NOT RUN; no hubo cambios de UI en esta fase.
- Docker, MariaDB, PostgreSQL, NEUBOX, FTPS de origen y `REAL`: BLOCKED por
  hold, alcance y autorización.
- Recuperación de aplicación o base de datos: NOT CLAIMED.
- Recuperación lógica MariaDB: corresponde a Fase 9.2; no se inició.
- Suite histórica de raíz: NOT RUN; conserva 8 skipped no convertidos en PASS.
- 7.3.3 persistencia visual tras recarga: NO CONFIRMADA.
- Producción, HA, retención, deduplicación e integración empresarial: NO-GO.

## 8. Veredicto de pruebas

- Recuperación física local: **PASS**.
- Independencia del origen en la ejecución: **PASS**.
- Autenticidad, descifrado e integridad: **PASS**.
- Seguridad de extracción y publicación: **PASS** en el alcance probado.
- Auditoría, reporte y reconciliación: **PASS**.
- Fallo controlado ante evidencia alterada: **PASS**.
- Preparación documental de Fase 9.2: **PASS documental, no ejecutada**.
- Integración empresarial y producción: **NO-GO**.
