# Matriz de pruebas — Fase 10.3.2.2

- Fecha: 2026-12-17
- Base Git: `b9460cc` (`feat: complete database and integral disaster recovery engines`)
- Estado: **EJECUTADA EN HOST LINUX NATIVO — PHP 8.3 PASS; PHP 8.2 RUNTIME PENDIENTE**
- Documento asociado: [Diseño del agente PHP](../architecture/neubox-php-agent-design.md)
- Informe: [Informe 10.3.2.2](../releases/phase-10.3.2.2-report.md)
- Evidencia histórica preservada: [Matriz 10.3.2](phase-10.3.2-test-matrix.md), [Informe 10.3.2](../releases/phase-10.3.2-report.md)
- Restricción: `RESOURCE-HOLD` activo; sin NEUBOX real, Docker, MariaDB, credenciales, datos reales, instalación de dependencias, sudo, `ExecutionMode.REAL`, protocolo v1 ni publicación.

## 1. Evidencia ejecutada

Comando principal (WSL Ubuntu 24.04, PHP Linux nativo):

```bash
.lab/venv/bin/python -m pytest -q \
  tests/test_phase1032_php_core.py \
  tests/test_phase1032_php_units.py \
  tests/test_phase1032_php_native.py \
  tests/test_phase1032_wrapper.py \
  tests/test_phase1032_wrapper_native.py
```

Resultado: **61 passed** en 6.18 s.

| Archivo | Pruebas | Resultado | Cobertura principal |
|---|---:|---|---|
| `tests/test_phase1032_php_core.py` | 20 | passed | probe, configuración, FILES/FULL, ZIP/tamper, límites, SQL fixture, inventario, cleanup y perfiles fail-closed |
| `tests/test_phase1032_php_units.py` | 3 | passed | identidad PHP Linux nativa, runner PHP de 11 pruebas, paridad `CanonicalJson` PHP↔Python |
| `tests/test_phase1032_php_native.py` | 22 | passed | POSIX real, propietario, umask, symlinks/especiales, hardlinks, concurrencia, lock obsoleto, metadata, dump truncado, cleanup, hosting restringido, Sodium aislado y escaneo PHP 8.2 |
| `tests/test_phase1032_wrapper.py` | 9 | passed | wrapper POSIX con PHP mock para inyección de fallos, argumentos, modos, lock y cleanup |
| `tests/test_phase1032_wrapper_native.py` | 7 | passed | wrapper POSIX real con `/usr/bin/php`, dump simulado POSIX, fallos, marcador, lock retenido, modo 0700 y rechazo de `.exe` |

| Verificación | Resultado |
|---|---|
| Runner PHP `agent/php/tests/run.php` | **11 tests, 0 failures** |
| `/usr/bin/php -l` sobre los 32 archivos `.php` de `agent/php/` | sin errores de sintaxis |
| `sh -n agent/php/bin/run-cron.sh` | OK |
| Modo de `agent/php/bin/run-cron.sh` | `0700` |
| Búsqueda de `proc_open|exec|shell_exec|system|passthru|popen(` en `agent/php/**/*.php` | sin coincidencias |
| Escaneo estático de sintaxis/API posterior a PHP 8.2 | aprobado (solo estático) |
| `RESOURCE-HOLD` | presente y sin modificar |
| `git diff --stat` | sin cambios en archivos trackeados |

Identidad del host usada por los runners:

- WSL Ubuntu 24.04, usuario no root no privilegiado (identidad y UID omitidos).
- `/usr/bin/php` → `/etc/alternatives/php` → `/usr/bin/php8.3`.
- PHP `8.3.6 CLI NTS`, `PHP_OS_FAMILY=Linux`, `PHP_SAPI=cli`.
- libsodium `1.0.18`; extensiones `sodium` y `posix` disponibles.
- `disable_functions=''`, `open_basedir=''`, `memory_limit=-1` en el entorno base.
- `WSLENV` eliminado explícitamente del entorno de pruebas nativo.

## 2. Runners y entorno de ejecución

| ID | Caso | Oráculo esperado | Estado | Evidencia |
|---|---|---|---|---|
| RUN-01 | Identidad del intérprete de pruebas | PHP Linux CLI 8.3.x, Sodium presente, sin `WSLENV` | aprobado | `test_native_php_runner_identity_is_linux` |
| RUN-02 | Resolución de PHP de pruebas | Sin fallback Windows; rechazo de `.exe`, `/mnt/` y binarios no ejecutables | aprobado (código + wrapper) | `tests/php_native.py`; `test_native_wrapper_rejects_exe_php_override` |
| RUN-03 | Runner PHP interno | 11 pruebas, 0 fallos | aprobado | `test_php_unit_runner_passes`; salida `11 tests, 0 failures` |
| RUN-04 | Paridad de canonicalización | Mismo payload que el canonicalizador Python | aprobado | `test_canonical_json_matches_python_protocol_canonicalizer` |
| RUN-05 | Lint PHP nativo | 32 archivos sin errores de sintaxis | aprobado | `/usr/bin/php -l` |
| RUN-06 | Sintaxis del wrapper | Sin errores POSIX sh | aprobado | `sh -n agent/php/bin/run-cron.sh` |
| RUN-07 | PHP no ejecuta procesos | Sin llamadas directas a funciones de proceso en PHP | aprobado (estático) | `test_agent_php_source_has_no_direct_process_function_calls`; búsqueda sin coincidencias |

## 3. Capacidades, Sodium y permisos POSIX

| ID | Caso | Oráculo esperado | Estado | Evidencia |
|---|---|---|---|---|
| CAP-01 | Probe nativo Linux | Reporta PHP 8.3, Linux CLI, Sodium/posix disponibles, sin declarar NEUBOX | aprobado | `test_probe_reports_native_linux_sodium_capabilities_without_publication_claim` |
| CAP-02 | Primitivas Sodium | Las 8 primitivas requeridas figuran `available`; `publication_crypto_ready=false` | aprobado | misma prueba; `SODIUM_PRIMITIVES` en `CapabilityProbe` |
| CAP-03 | Round-trip aislado en memoria | secretstream, box_seal y Ed25519 funcionan; firma alterada rechazada | aprobado (prueba aislada) | `test_sodium_primitives_isolated_in_memory_round_trip`; no implementa publicación 10.3.3 |
| CAP-04 | Hosting restringido | `proc_open/exec/shell_exec/system/passthru` reportados `unsupported`; `flock`, `posix_geteuid`, `fsync` disponibles; captura FILES completa con `open_basedir` y `memory_limit=128M` | aprobado | `test_agent_runs_with_disabled_process_functions_and_open_basedir` |
| POS-01 | Configuración `0600` | Modos `0644`/`0666` rechazados con `config_file_insecure` incluso en test mode Linux | aprobado | `test_secret_config_modes_rejected_in_linux_test_mode` |
| POS-02 | Directorios y secretos privados | Directorio `0755` → `private_dir_insecure`; opciones/inventario/auditoría `0644` → `secret_file_insecure`/`inventory_file_insecure` | aprobado | `test_private_directory_and_secret_file_modes_rejected_in_linux_test_mode` |
| POS-03 | Propietario incorrecto | Directorio `/root` propio `0700` con UID distinto falla cerrado (`private_dir_insecure`) | aprobado | `test_owner_mismatch_fails_closed_for_private_directory` (ejecutado, no omitido) |
| POS-04 | Umask permisivo del proceso | Con `umask(0000)`, directorios `0700` y archivos `0600`; sin `ready/` | aprobado | `test_restrictive_umask_produces_private_artifacts` |
| POS-05 | Wrapper privado | `run-cron.sh` en modo `0700` | aprobado | `test_native_wrapper_file_mode_is_private` |

## 4. Configuración, rutas y árbol de archivos

| ID | Caso | Oráculo esperado | Estado | Evidencia |
|---|---|---|---|---|
| CFG-01 | Configuración fixture válida | Probe/prepare sin filtrar contraseña ni usuario | aprobado | `test_probe_reports_local_capabilities_without_neubox_claim`, `test_files_prepare_verify_cleanup_and_no_ready` |
| CFG-02 | Campos desconocidos, duplicados, webroots/solapes | Rechazo `config_invalid`/`path_web_visible`/`path_invalid` | aprobado | `test_invalid_config_unknown_field_duplicate_and_webroot`, `test_config_rejects_symlink_relative_ids_and_web_overlap` |
| CFG-03 | Raíz de origen con componente symlink | Rechazo `path_invalid` | aprobado | `test_source_root_symlink_component_is_rejected` |
| CFG-04 | Rutas no canónicas o raíces solapadas | Rechazo `path_invalid` (`//`, `..`, `.`, origen dentro de origen) | aprobado | `test_noncanonical_and_overlapping_roots_rejected` |
| FILE-01 | Archivo no legible | Fallo `source_unreadable` y liberación del lock | aprobado | `test_unreadable_source_fails_controlled_and_releases_lock` |
| FILE-02 | Symlink de archivo en origen | Rechazo `symlink_rejected` y liberación del lock | aprobado | `test_symlink_variants_in_source_and_config_are_rejected` |
| FILE-03 | Symlink de directorio en origen | Rechazo `symlink_rejected` y liberación del lock | aprobado | misma prueba |
| FILE-04 | Symlink dentro de `allowed_directories` | Rechazo `path_invalid` | aprobado | misma prueba (`site-alias`) |
| FILE-05 | FIFO en origen | Rechazo `special_file_rejected` y liberación del lock | aprobado | `test_fifo_unix_socket_and_control_character_entries_are_rejected` |
| FILE-06 | Socket Unix en origen | Rechazo `special_file_rejected` y liberación del lock | aprobado | misma prueba |
| FILE-07 | Nombre con salto de línea o barra invertida | Rechazo `path_invalid` | aprobado | misma prueba |
| FILE-08 | Hardlink dentro del origen | Política documentada: cada ruta se archiva como archivo regular, sin deduplicación por inodo; mismo hash en ZIP e índice | aprobado (política documentada) | `test_hardlinks_follow_documented_regular_file_policy`; diseño §14.3 |
| FILE-09 | Captura determinista, exclusiones, vacío y cambios | ZIP/índice coherentes y detección de cambios | aprobado | runner PHP y `test_files_prepare_verify_cleanup_and_no_ready`, `test_full_capture_contains_files_and_database` |
| FILE-10 | Límites de tamaño | Fallo cerrado sin staging completo | aprobado | `test_file_size_limit_fails_closed`; runner PHP |

## 5. Base de datos, dump y wrapper nativo

| ID | Caso | Oráculo esperado | Estado | Evidencia |
|---|---|---|---|---|
| SQL-01 | Perfil `fixture` DATABASE/FULL | Plan/opciones privados, dump validado y staging privado | aprobado | `test_database_fixture_prepare_finalize_verify_cleanup`, `test_full_capture_contains_files_and_database` |
| SQL-02 | Perfiles fail-closed | Inventario incompleto/mismatch falla antes del lock; producción sin inventario verificado falla cerrado | aprobado | `test_inventory_incomplete_and_mismatch_fail_before_lock`, `test_fixture_and_production_profile_fail_closed` |
| SQL-03 | Wrapper nativo FULL | `/usr/bin/php` real; dump simulado POSIX; salida vacía; `files.zip` + `database.sql` + metadata privada; argumentos completos; sin contraseña en argv/salida | aprobado | `test_native_wrapper_full_success_and_dump_profile` |
| SQL-04 | Wrapper nativo perfil basic | `--skip-triggers`, sin `--triggers/--routines/--events`, sin `--force` | aprobado | `test_native_wrapper_basic_profile` |
| SQL-05 | Fallo de dump | `fail` y `cleanup` nativos, estado `failed`, staging/work eliminados, lock liberado, sin filtrar stderr sensible | aprobado | `test_native_wrapper_dump_failure_calls_native_fail_and_cleanup` |
| SQL-06 | Dump sin marcador final | `dump_validation_failed`, `fail` y `cleanup` nativos, estado `failed`, sin `database.sql` | aprobado | `test_native_wrapper_missing_marker_calls_native_fail_and_cleanup` |
| SQL-07 | Lock retenido durante dump | Mientras el dump espera, `prepare` concurrente devuelve `lock_busy`; tras liberar, wrapper completa y libera lock | aprobado | `test_native_wrapper_holds_lock_during_native_dump` |
| SQL-08 | Override PHP Windows | `--php=...exe` rechazado con `php_windows_binary_not_allowed` antes de lock/dump | aprobado | `test_native_wrapper_rejects_exe_php_override` |
| SQL-09 | Wrapper mock: fallos de finalize/cleanup y opciones | Códigos y preservación de lock según contrato | aprobado (mock) | `tests/test_phase1032_wrapper.py` |
| SQL-10 | MariaDB real | Dump/restauración real y privilegios efectivos | bloqueado | MariaDB permanece detenido; dump simulado POSIX |

## 6. Lock, concurrencia, integridad y cleanup

| ID | Caso | Oráculo esperado | Estado | Evidencia |
|---|---|---|---|---|
| LOCK-01 | 3 `prepare` nativos concurrentes | Exactamente un ganador; dos `lock_busy` (exit 4); un solo job y lock con job del ganador | aprobado | `test_concurrent_native_prepare_allows_single_lock_owner` |
| LOCK-02 | `finalize` duplicado con lock retenido | Segundo `finalize` → `state_conflict`; lock y trabajo conservados; `cleanup` posterior libera | aprobado | `test_duplicate_finalize_rejected_while_lock_held` |
| LOCK-03 | Lock obsoleto | No se rompe ni se modifica; `prepare` → `lock_busy`; contenido preservado | aprobado | `test_stale_lock_is_kept_for_manual_recovery` |
| INT-01 | Metadata/estado desincronizados | Mutar metadata, `metadata_sha256` o `state.files.files_count` → `metadata_invalid`; lock retenido | aprobado | `test_metadata_binding_rejects_metadata_and_state_desync` |
| INT-02 | Dump truncado/vacío | `dump_size_invalid`; sin `database.sql` ni metadata; lock retenido | aprobado | `test_finalize_rejects_truncated_dump_without_staging_artifacts` |
| INT-03 | ZIP/SQL/metadata manipulados | Rechazo de verificación/cleanup | aprobado | `test_verify_and_cleanup_reject_tampered_zip`, `test_verify_rejects_sql_tamper`, `test_verify_rejects_metadata_extra_field` |
| CLN-01 | Limpieza de parciales propios | Work eliminado; staging completo preservado; lock liberado | aprobado | `test_cleanup_removes_own_partial_work_and_preserves_staging` |
| CLN-02 | Cleanup ante symlink | `cleanup_refused_symlink`; symlink, objetivo, work y lock intactos | aprobado | `test_cleanup_refuses_symlink_and_keeps_lock_and_target` |
| CLN-03 | Cleanup de job activo | Conflicto; lock y work conservados | aprobado | `test_cleanup_active_job_conflict_keeps_lock_and_work` |

## 7. Compatibilidad estática PHP 8.2 y fases posteriores

| Área/caso | Estado 10.3.2.2 | Evidencia o motivo |
|---|---|---|
| Sintaxis/API posterior a PHP 8.2 (`json_validate`, atributo `Override`, constantes tipadas, `mb_str_pad`, `str_increment/decrement`, `array_find/any/all`) | aprobado (estático) | `test_php82_static_scan_has_no_post_82_syntax_or_api` |
| Ejecución real en PHP 8.2 de NEUBOX | bloqueado | No hay runtime PHP 8.2 autorizado; no se declara compatibilidad de runtime |
| Cron/cPanel/permisos reales de NEUBOX | bloqueado | Sin acceso a NEUBOX ni credenciales; compatibilidad **NO-ESTABLECIDA** |
| Criptografía, firma, manifiesto publicable, `ready/` y publicación | pendiente (10.3.3) | Sodium solo probado con primitivas aisladas; `publication_crypto_ready=false`; no se creó `ready/` |
| FTPS, journal/ingesta, restauración SQL/archivos | pendiente (10.3.4) | Sin conexiones remotas, backend ni MariaDB real |

## 8. Criterios de salida

- Los casos `aprobado` se ejecutaron en Linux nativo con PHP 8.3.6 CLI; los casos `aprobado (mock)` corresponden al wrapper con PHP mock para inyección de fallos y no se presentan como validación de producción.
- La validación nativa de 10.3.2 cierra los gates POSIX, wrapper, concurrencia y hosting restringido de esta fase, pero no demuestra PHP 8.2 ni NEUBOX.
- `PHP 8.2 RUNTIME COMPATIBILITY — PENDING` y `PRODUCTION — NO-GO` se mantienen; no se inicia 10.3.3.
