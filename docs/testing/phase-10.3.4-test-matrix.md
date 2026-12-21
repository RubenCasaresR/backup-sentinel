# Matriz de pruebas — Bloque 2 (Fase 10.3.4)

- Fecha: 2026-12-18
- Base Git: `ce9e8c0` (`main`)
- Alcance: integración end-to-end del MVP en laboratorio local aislado — paquete público PHP → FTPS loopback → worker/verificación/journal/ACK → backend SQLite `LOCAL_LAB` → restauración segura de archivos sintéticos.
- Estado: **LOCAL END-TO-END MVP — PASS (LOCAL_LAB); PHP 8.2/NEUBOX — PENDING/NO-GO; MARIADB — BLOCKED; PRODUCTION — NO-GO**
- Contrato histórico relacionado: [matriz 10.3.1](phase-10.3.1-test-matrix.md) (estados `pendiente` conservados como contrato, no como estado actual).
- Restricción: `RESOURCE-HOLD` activo; sin NEUBOX, FTPS real, Docker, MariaDB, XAMPP, credenciales, datos reales, claves persistentes, instalación de paquetes, sudo, `ExecutionMode.REAL` ni protocolo v1.

## 1. Entorno y evidencia ejecutada

| Componente | Valor |
|---|---|
| Host | WSL Ubuntu 24.04, usuario no root no privilegiado (identidad omitida) |
| Python | 3.12.3 (`.lab/venv/bin/python`) |
| Dependencias | PyNaCl 1.6.2, pyftpdlib 2.2.0, pyOpenSSL 26.5.1, cryptography 50.0.2; `pip check` sin conflictos |
| PHP | `/usr/bin/php` 8.3.6 CLI NTS Linux; `sodium` y `posix`; libsodium 1.0.18 |
| Servicios | FTPS loopback propio en `127.0.0.1`; SQLite de laboratorio; MariaDB `inactive`; sin Docker ni NEUBOX |
| Datos | Fixtures sintéticos, claves efímeras y base SQLite temporal `.lab/neubox*` |
| Hold | `.lab/phase21/RESOURCE-HOLD` presente; mutaciones requieren `--authorized` explícito |

Comandos y resultados de la verificación final:

```text
$ .lab/venv/bin/python -m pytest tests \
    --ignore=tests/test_phase2.py --ignore=tests/test_phase21.py -q
138 passed in 53.91s

$ .lab/venv/bin/python -m pytest \
    tests/test_phase103_neubox_backend.py \
    tests/test_phase103_archive.py \
    tests/test_neubox_end_to_end.py -q
33 passed in 34.32s

$ /usr/bin/php agent/php/tests/run.php
15 tests, 0 failures

$ .lab/venv/bin/ruff check sentinel_neubox \
    backend/app/lab/neubox.py backend/app/lab/neubox_workspace.py \
    tests/test_phase103_neubox_backend.py tests/test_phase103_archive.py \
    tests/test_neubox_end_to_end.py
All checks passed!

$ .lab/venv/bin/python -m compileall -q sentinel_neubox \
    backend/app/lab/neubox.py backend/app/lab/neubox_workspace.py \
    tests/test_phase103_neubox_backend.py tests/test_phase103_archive.py \
    tests/test_neubox_end_to_end.py
sin errores

$ /usr/bin/php -l <cada archivo PHP de src, tests y bin>
No syntax errors detected

$ sh -n agent/php/bin/run-cron.sh
sin errores

$ .lab/venv/bin/pip check
No broken requirements found.
```

`tests/test_phase2.py` y `tests/test_phase21.py` (Docker/SQL histórico) no se
ejecutaron ni se desbloquearon bajo el hold vigente; no se inició Docker ni
MariaDB. No se ejecutaron benchmarks ni pruebas de carga.

## 2. Cobertura nueva ejecutada

### 2.1 Archivos ZIP y límites (`tests/test_phase103_archive.py`, 12 pruebas)

| ID | Caso | Oráculo | Evidencia | Estado |
|---|---|---|---|---|
| FILE-13 | ZIP con nombre duplicado, miembro corrupto o ruta inválida | Rechazo antes de extraer; sin destino parcial | `test_duplicate_traversal_and_path_conflicts_are_rejected_before_extraction` (incluye duplicado, `../`, doble slash, letra de unidad, backslash, control, conflicto archivo/directorio), `test_corrupt_member_crc_is_rejected_before_extraction`, `test_symlink_archive_entry_is_rejected_before_extraction` | aprobado |
| FILE-14 | ZIP bomba por ratio, miembros o tamaño expandido | Rechazo por `ArchiveLimits`; sin extracción | `test_high_compression_ratio_bomb_is_rejected_without_extraction`, `test_member_count_and_total_size_limits_are_enforced` (incluye `max_members`, `max_files`, `max_total_bytes`) | aprobado |
| RST-01/02 | Extracción segura válida y control de rutas | Archivos `0600`, directorios `0700`, hashes/tamaños exactos, `directories` devuelto | `test_valid_zip_returns_exact_files_and_directories_with_private_modes`; pruebas de archivo malicioso anteriores | aprobado |

### 2.2 Worker/FTPS/Journal/ACK (`tests/test_neubox_end_to_end.py`, 11 pruebas)

Todas usan PHP real, FTPS loopback con TLS/PROT P, certificados y credenciales
efímeras, y manifiesto/firma/artefactos cifrados reales.

| ID | Caso | Oráculo | Evidencia | Estado |
|---|---|---|---|---|
| FTP-01 | Loopback con CA válida, TLS y `prot_p` | Lista/descarga correcta; ACK escrito; replay idempotente | `test_01_valid_package_is_received_verified_and_acknowledged`, `test_02_receiver_restart_reconciles_without_redownload_when_download_complete` | aprobado |
| FTP-02/03 | CA no confiable / certificado no verificado | Rechazo `tls_verification_failed`; sin descarga ni ACK | `test_10_untrusted_ca_is_rejected_before_download_or_ack` | aprobado para CA no confiable; hostname/expiración no probados por separado (parcial) |
| FTP-04 | Descarga interrumpida y reanudación con offset | Reanuda con `REST` desde el byte parcial; hash final válido; sin reenvío del prefijo | `test_04_partial_download_is_resumed_with_rest_without_replaying_prefix`; detectó y corrigió el uso de `voidcmd` frente a la respuesta `350` de `REST` | aprobado |
| FTP-05 | Servidor sin soporte `REST` | Reinicia artefacto desde cero y verifica; no mezcla contenido | `test_05_unsupported_rest_falls_back_to_full_download_after_partial_stage` (offsets registrados `[parcial, 0]`) | aprobado |
| FTP-06 | Objeto remoto cambia durante descarga | Rechazo `remote_changed`; sin publicación ni ACK | `test_07_remote_manifest_change_during_download_is_rejected_without_publication` | aprobado para manifiesto/listado; cambio de bytes de artefacto se rechaza por verificación/hash (`package_verification_failed`) |
| FTP-07 | Paquete remoto alterado | Rechazo por hash/firma; sin estado verificado ni publicación | `test_03_corrupt_package_is_rejected_without_verified_state_or_final_publish` y pruebas backend de manipulación | aprobado |
| FTP-08 | Borrado remoto entre listado y descarga | Fallo controlado, sin corrupción local | Código de error controlado en `worker.py`; no existe prueba dedicada de borrado remoto en este bloque | pendiente/no ejecutado |
| FTP-09 | Límites de tamaño/metadatos del worker | Rechazo antes de consumir disco/memoria | Límites implementados en `_probe_package`/`_read_private`; los límites ZIP están probados en FILE-14; no hay prueba dedicada de límites remotos del worker | parcial |
| FTP-10 | `MLSD` no disponible, nombre no UUID o entrada inesperada | No procesar; error registrado | `test_06_unexpected_remote_entry_is_rejected_before_download_or_ack`; `_UUIDV4_RE`/`too_many_remote_packages` en código; `MLSD` no disponible no probado | parcial |
| JRN-01 | Primera ingesta válida | Estado verificado, journal, hashes, identidad y secuencia | `test_01...` (worker) y `test_backend_sync_registers_catalog_idempotently_and_restores_files` | aprobado |
| JRN-02 | Mismo `backup_id` y bytes firmados | Idempotente; no duplica paquete ni ACK/seq | `test_01...` (replay `replayed=true`, `downloaded=false`) y backend `reused_count=1` | aprobado |
| JRN-03 | Mismo `backup_id` con manifiesto/bytes distintos | Rechazo `backup_collision` | `test_08_resigned_manifest_for_same_backup_id_is_rejected_as_collision` (paquete re-firmado con clave de fixture) | aprobado |
| JRN-04 | Secuencia ya aceptada con otro `backup_id` | Rechazo `sequence_replay` | `test_09_sequence_replay_and_rollback_are_rejected_with_distinct_codes` | aprobado (se separó de `sequence_collision`) |
| JRN-05 | Secuencia menor a la máxima aceptada | Rechazo `sequence_rollback`; sin rollback silencioso | `test_09_sequence_replay_and_rollback_are_rejected_with_distinct_codes` | aprobado |
| JRN-06 | Hueco de secuencia | Reporte de huecos sin aceptar como normal silencioso | Backend `synced["gaps"]` con `missing_sequences=[1..6]` y `status=OK`; `test_backend_sync...` | aprobado (reporte explícito) |
| JRN-07 | Identidad ajena a la cuenta | Rechazo antes de descargar | Verificación de identidad en `ManifestVerifier`/`_probe_package`; no hay prueba dedicada de este bloque | pendiente/parcial |
| JRN-08 | Clave de firma desconocida o rotada | Rechazo/identidad histórica según trust store | Interoperabilidad y claves en pruebas 10.3.3.2; worker acepta mapa de claves; rotación/desconocida no probada end-to-end aquí | parcial |
| JRN-09 | Paquete verificado existente revalidado; alteración local | Falla en cerrado | Backend: `test_store_tampering_fails_restore_without_destination_or_plaintext` y `test_tampered_ack_fails_package_verification_and_restore`; worker `verify_local` en baseline | aprobado en backend; no hay prueba dedicada de alteración local + rerun del worker |
| JRN-10 | ACK local | `disposition=stored_verified`, `cleanup_authorized=false`, firma válida | `test_01...` (payload y firma), backend verificación de ACK y prueba de ACK manipulado | aprobado |
| JRN-11 | Ingesta backend con `REAL` rechazada; catálogo solo `LOCAL_LAB` | Catálogo/ejecución local; sin modo real | Backend `execution_mode=LOCAL_LAB`, `database_executed=false` en sync/restauración; sin API web ni modo REAL | aprobado en `LOCAL_LAB`; API/RBAC real no integrada |
| JRN-12 | Auditoría sanitaria de aceptación/rechazo | Eventos sin secretos; RBAC aplicado | Backend verifica `neubox.package_registered`, `neubox.restore.requested`, `neubox.restore.completed` y `neubox.restore.failed`; principal de laboratorio `neubox-lab-cli`; no se ejercita RBAC de API | parcial |

### 2.3 Backend, catálogo y restauración (`tests/test_phase103_neubox_backend.py`, 10 pruebas)

| ID | Caso | Oráculo | Evidencia | Estado |
|---|---|---|---|---|
| RST-01/02 | Restauración FILES/FULL desde paquete verificado; sin plaintext persistente ni rutas maliciosas | Árbol exacto `0600`, destino `0700`, sin DB ejecutada, staging limpio, verificación posterior independiente | `test_backend_sync_registers_catalog_idempotently_and_restores_files`, `test_full_package_restores_files_without_executing_database`, `test_verify_restore_detects_destination_tampering_and_prepare_conflicts` | aprobado |
| SQL bloqueado | Paquete solo DATABASE | Falla explícita `database_only_restore_unsupported`, sin destino ni SQL importado | `test_database_only_package_fails_explicitly_without_restore` | aprobado como rechazo; restauración MariaDB no habilitada |
| RST-02/seguridad | Ruta de destino existente o padre symlink | Nunca sobrescribe destino; rechaza padre no seguro | `test_existing_destination_and_symlinked_parent_are_never_overwritten` | aprobado |
| CRY-14 | Clave de recuperación ausente/inválida | Fallo claro antes de descifrar; sin plaintext | `test_missing_recovery_key_fails_restore_without_decrypting` | aprobado |
| PUB-03/12 | Paquete manipulado, incompleto o con entrada extra | Rechazo antes de descargar/restaurar | `test_store_tampering_fails_restore_without_destination_or_plaintext`, `test_06_unexpected_remote_entry...`, verificación de paquete/trust | aprobado |
| Autorización/hold | Mutaciones sin hold y repositorio incorrecto | `hold_active`/`repository_mismatch`; sin instalar trust/clave | `test_prepare_requires_explicit_hold_authorization_and_rejects_wrong_repository`, CLI con código 2 | aprobado |
| CLI | `prepare`/`sync`/`artifacts`/`verify-packages`/`request`/`execute`/`verify`/`status` | JSON por stdout/stderr y códigos 0/1/2; `--authorized` | `test_cli_runs_prepare_sync_restore_and_verify_with_json_and_exit_codes` | aprobado |
| CRY/trust | ACK y paquete manipulados | Rechazo de verificación y restauración; sin destino | `test_tampered_ack_fails_package_verification_and_restore` | aprobado |

### 2.4 Casos históricos no ejecutados o condicionados

| IDs | Estado | Motivo |
|---|---|---|
| SQL-09, SQL-10, SQL-13, SQL-14, RST-03, RST-04 | bloqueado / NO-GO | Requieren MariaDB/Docker o autorización expresa; MariaDB está `inactive`; no se importó SQL |
| FTP-08, FTP-09 (worker), FTP-10 (`MLSD` ausente) | pendiente | Sin prueba dedicada en este bloque; controles implementados y documentados como límite |
| JRN-07, JRN-08 y revalidación local del worker | parcial/pendiente | Verificación implementada y cubierta en capas adyacentes; falta vector dedicado end-to-end en este bloque |
| CRY-13 (clave histórica/rotación) | pendiente | Requiere política de custodia/rotación y claves persistentes; no se usan claves reales |
| REG-01 | no ejecutado bajo hold | `tests/test_phase2.py`/`test_phase21.py` requieren material/servicios históricos; las 138 pruebas no-Docker sí pasan |
| REG-02 / PHP 8.2 | PASS estático / PENDING runtime | `php -l`, lint y pruebas PHP 8.3 pasan; no hay PHP 8.2 ni hosting NEUBOX autorizado |
| MAN-10 / CRY-11 | aprobado | Interoperabilidad canónica, firma/cifrado PHP↔Python en suite 10.3.3.2 incluida en las 138 pruebas |

## 3. Criterios de salida de la matriz

- Suite no-Docker ejecutada: **138 pruebas aprobadas, 0 fallidas**.
- Pruebas nuevas del Bloque 2: **33 aprobadas** (12 archivo, 10 backend, 11 E2E).
- Runner PHP nativo: **15 pruebas, 0 fallos**; lint/compilación/sintaxis pasan.
- `RESOURCE-HOLD` intacto, sin Docker/MariaDB/NEUBOX ni credenciales reales.
- Ningún caso crítico ejecutado queda en `fallido`; los casos condicionados se
  documentan como bloqueados/pendientes y no se presentan como aprobados.
- La evidencia autoriza: **LOCAL END-TO-END MVP — PASS (LOCAL_LAB)**; no autoriza
  PHP 8.2/NEUBOX, restauración MariaDB, piloto Sede Demo ni producción.
