# Matriz de pruebas — Fase 10.3.2

- Fecha: 2026-12-17
- Base Git: `b9460cc`
- Estado: **EJECUTADA EN HOST LOCAL WINDOWS — VALIDACIÓN POSIX/PHP 8.2 BLOQUEADA**
- Documento asociado: [Diseño del agente PHP](../architecture/neubox-php-agent-design.md)
- Informe: [Informe 10.3.2](../releases/phase-10.3.2-report.md)
- Restricción: `RESOURCE-HOLD` activo; sin NEUBOX real, Docker, MariaDB,
  credenciales, datos reales ni conexiones remotas.

## 1. Evidencia ejecutada y cómo leer esta matriz

Esta matriz sustituye como registro de ejecución a la matriz de diseño
[phase-10.3.1-test-matrix.md](phase-10.3.1-test-matrix.md). Los estados posibles
son:

- `aprobado`: salida reproducible en el host local;
- `aprobado (mock/unitario)`: contrato ejercitado con mocks o pruebas unitarias,
  no con PHP 8.2/POSIX reales;
- `parcial`: cubierto solo un subconjunto o con limitación de host;
- `bloqueado`: requiere PHP 8.2/POSIX, Sodium, MariaDB o permisos no disponibles;
- `omitido`: no ejecutado por restricción expresa;
- `pendiente`: pertenece a 10.3.3 o 10.3.4.

Evidencia de la ejecución local:

| Verificación | Resultado |
|---|---|
| `pytest -q tests/test_phase1032_php_core.py tests/test_phase1032_wrapper.py tests/test_phase1032_php_units.py` | **31 passed** (20 core + 9 wrapper + 2 php_units) |
| `php -l` sobre todos los `.php` de `agent/php/` | **sin errores de sintaxis** |
| Runner PHP `agent/php/tests/run.php` | **10 tests, 0 failures** (invocado por `test_phase1032_php_units.py`) |
| Paridad CanonicalJson PHP↔Python | **aprobada** |
| `sh -n agent/php/bin/run-cron.sh` | **OK** |
| Búsqueda de `exec`, `proc_open`, `shell_exec`, `system`, `passthru` en `agent/php/{src,bin,tests}` | **sin coincidencias** |
| Modo del wrapper `agent/php/bin/run-cron.sh` | **755** |
| Host PHP | **8.5.1 CLI ZTS x64 Windows** (`/mnt/d/php/php.exe`) |
| Extensiones locales | zip, pdo_mysql, openssl, json, hash, zlib disponibles; **sodium y posix ausentes** |

Los fixtures usan `BACKUP_SENTINEL_TEST_MODE=1` propagado por `WSLENV`. Los
avisos SNMP/MIB de PHP Windows se filtran en los helpers de prueba y no forman
parte del resultado del agente. En Windows los modos POSIX no se verifican de
forma real y un symlink WSL puede observarse como archivo especial; estas
limitaciones se marcan abajo y no se presentan como validación de NEUBOX.

## 2. Configuración, CLI, capacidades y lock

| ID | Caso | Oráculo corregido/esperado | Estado | Evidencia |
|---|---|---|---|---|
| CFG-01 | Configuración fixture mínima válida | Aceptada; probe/prepare sin secretos en salida | aprobado | `test_probe...`, `test_files_prepare...` |
| CFG-02 | Campo desconocido, tipo incorrecto o ausente | Rechazo `config_invalid`; sin procesar | aprobado | `test_invalid_config_unknown_field_duplicate_and_webroot` |
| CFG-03 | JSON con claves duplicadas o límites | Rechazo de JSON estricto; no usar la última clave | aprobado | runner PHP `strict json duplicate key and limits` |
| CFG-04 | Ruta relativa, `..`, null, control o no canónica | Rechazo `path_invalid` | parcial | relativa/symlink/overlap cubiertos; casos null/control no todos ejercitados |
| CFG-05 | Configuración, secreto o raíz dentro de webroot; solapes | Rechazo `path_web_visible` / `path_invalid` | aprobado | `test_invalid_config...`, `test_config_rejects_symlink_relative_ids_and_web_overlap` |
| CFG-06 | Archivo secreto con modo distinto de `0600` o symlink | Rechazo `secret_file_insecure` / `config_file_insecure` | parcial | symlink de config rechazado; modo POSIX real **bloqueado** en Windows |
| CFG-07 | Invocación por SAPI web | Termina sin procesar ni revelar rutas | aprobado (estático) | guardia `PHP_SAPI=cli` en entrada; no se levantó servidor web |
| CFG-08 | `site_id`, `source_id`, `agent_id` inválidos | Rechazo de identificadores | aprobado | `test_config_rejects_symlink_relative_ids_and_web_overlap` |
| CFG-09 | `allowed_directories` duplicados o solapados | Rechazo `path_invalid` | aprobado | `test_config_rejects...` (caso `site` + `site/sub`) |
| CAP-01 | Probe local con extensiones disponibles | Reporte `available`/`missing` saneado, sin declarar NEUBOX | aprobado (host local) | `test_probe_reports_local_capabilities_without_neubox_claim` |
| CAP-02 | Probe sin Sodium | `sodium=missing`; bloquea publicación | aprobado (observado) | PHP local no carga `sodium`; publicación no se implementa en 10.3.2 |
| CAP-03 | Probe con `disable_functions`/`proc_open` restringido | Reporta `unsupported` sin eludir | omitido/bloqueado | no se ejecutó PHP con restricciones distintas |
| CAP-04 | Espacio libre insuficiente | `insufficient_space`; no crea staging publicable | aprobado (unitario) | runner PHP `storage budget is conservative and fail closed`; falta prueba de disco lleno real |
| LOCK-01 | Dos ejecuciones concurrentes | Solo una adquiere lock; la otra `lock_busy` | aprobado | `test_lock_busy_second_prepare_rejected_without_breaking_first` |
| LOCK-02 | Lock obsoleto de ejecución interrumpida | No se rompe automáticamente; recuperación manual | parcial | comportamiento implementado; sin prueba dedicada de lock obsoleto |
| LOCK-03 | Salida normal o con error | Libera lock propio; no borra lock ajeno | aprobado | `test_cleanup_active_job_conflict_keeps_lock_and_work`, wrapper `lock_busy` |

## 3. Captura de archivos

| ID | Caso | Oráculo corregido/esperado | Estado | Evidencia |
|---|---|---|---|---|
| FILE-01 | Árbol sintético con archivos, ocultos y subdirectorios | ZIP con miembros exactos y orden determinista | aprobado | runner PHP `files capture deterministic and empty tree`, `test_files_prepare...` |
| FILE-02 | Directorio permitido ausente o fuera de raíz | Rechazo de configuración; no omitir en silencio | aprobado (config) | validación `allowed_directories` en `ConfigLoader`; prueba de solape |
| FILE-03 | Exclusión configurada de caché o respaldo | Excluido del ZIP; sin recursión | aprobado (unitario) | runner PHP de captura determinista con exclusiones |
| FILE-04 | `private_root`, `transfer_root` o `ready/` dentro de origen | Rechazo de solape; nunca autoincluir ni escribir `ready/` | aprobado | `test_config_rejects...`, aserciones de ausencia de `ready/` en core |
| FILE-05 | Ruta con `../`, absoluta o nombre con salto de línea | Rechazo; no archivar | parcial | validación en `SourcePlanner`; no todos los casos ejercitados en integración |
| FILE-06/07 | Symlink externo/interno o cadena | Rechazo `symlink_rejected`; nunca seguir | aprobado con limitación de host | `test_symlink_in_source_rejected_and_lock_released` acepta también `special_file_rejected` por drvfs Windows |
| FILE-08 | Socket, FIFO o dispositivo | Rechazo `special_file_rejected` | aprobado con limitación de host | misma prueba; WSL/Windows no discrimina todos los tipos POSIX |
| FILE-09 | Archivo no legible | Fallo `source_unreadable` | bloqueado | modo POSIX/lectura real no verificable en Windows test-mode |
| FILE-10 | Archivo o total mayor que el límite | `file_size_limit_exceeded` / `total_size_limit_exceeded` | aprobado | `test_file_size_limit_fails_closed`, runner `file limits fail before capture` |
| FILE-11 | Demasiados archivos o miembros | Fallo de límite antes de agotar memoria | aprobado (unitario) | runner `file limits fail before capture` |
| FILE-12 | Archivo cambia durante la captura | Warning o fallo según política; nunca snapshot consistente falso | aprobado (unitario) | runner `files changed between plan and capture fail or warn` |
| FILE-13/14 | ZIP con miembro corrupto o bomba sintética | Rechazo por integridad/límites antes de extraer | pendiente | fase 10.3.4 |
| FILE-15 | Directorio o árbol vacío válido | ZIP vacío verificable, sin crash | aprobado | runner PHP `files capture deterministic and empty tree` y core |

## 4. Wrapper SQL, inventario y dump

| ID | Caso | Oráculo corregido/esperado | Estado | Evidencia |
|---|---|---|---|---|
| SQL-01 | `prepare` DATABASE/FULL válido en fixture | Crea plan/opciones privados; PHP no ejecuta procesos | aprobado | `test_database_fixture_prepare_finalize_verify_cleanup`, runner unitario |
| SQL-02 | Base con nombre o opciones no permitidas | Rechazo de configuración/opciones | aprobado | `test_invalid_config...`, `test_database_options_reject_disallowed_directives` |
| SQL-03 | Wrapper con dump simulado exitoso | Ejecuta dump y `finalize`; job completo | aprobado (mock) | `test_wrapper_full_success_and_argument_profile`, `test_wrapper_basic_profile` |
| SQL-04 | Dump con exit code distinto de cero | `fail` y cleanup; sin captura completa | aprobado (mock) | `test_wrapper_dump_failure...`, `test_finalize_rejects_bad_marker_and_nonzero_exit_then_fail_cleanup` |
| SQL-05 | Dump vacío o truncado / sin marcador final | `dump_marker_invalid` en PHP o `dump_validation_failed` en wrapper; no aceptar marcador con exit≠0 (`dump_exit_nonzero`) | aprobado | runner `dump marker strict final line`, `test_wrapper_missing_marker...`, `test_marker_alone_insufficient_when_exit_nonzero` |
| SQL-06 | Dump con stderr de error o demasiado grande | No filtrar secretos; rechazo por tamaño/exit/marcador | aprobado (mock) | wrapper y `dump_stderr_limit_exceeded` |
| SQL-07 | Contraseña en `database.cnf` `0600` | No aparece en argv, logs, JSON ni auditoría | aprobado (mock/estático) | `test_wrapper_full_success_and_argument_profile` y revisión de `DatabaseOptions` |
| SQL-08 | Opciones SQL con directiva inesperada | Rechazo del archivo de opciones | aprobado | `test_database_options_reject_disallowed_directives` |
| SQL-09 | Vistas/triggers/rutinas/eventos o privilegios insuficientes | No omitir: inventario incompleto/mismatch falla; producción `database_inventory_unverified` | parcial | `test_inventory_incomplete_and_mismatch_fail_before_lock`, `test_fixture_and_production_profile_fail_closed`; **sin MariaDB real** |
| SQL-10 | Dump real solo InnoDB en fixture | Aceptar con cobertura/warnings documentados | omitido/bloqueado | sin MariaDB local; contrato de inventario fixture cubierto |
| SQL-11 | Tabla no transaccional | `database_non_transactional_unsupported` si `require_innodb` | parcial | implementado en `InventoryCoverage`; sin prueba directa de tabla real |
| SQL-12 | Wrapper sin `proc_open` | PHP no ejecuta procesos; wrapper es el único ejecutor | aprobado (estático) | búsqueda de funciones prohibidas sin coincidencias; `run-cron.sh` probado con mocks |
| SQL-13/14 | Restauración SQL aislada / `DEFINER` | Restauración controlada en entorno autorizado | pendiente | fase 10.3.4 |

## 5. Metadatos, canonicalización y fases posteriores

| Área/caso | Estado 10.3.2 | Evidencia o motivo |
|---|---|---|
| MAN-01..09, MAN-11..12 (manifiesto publicable y firma) | pendiente (10.3.3) | 10.3.2 solo produce `private-metadata.json` privado `publishable=false`; no se simula manifiesto publicado |
| MAN-10 / CanonicalJson | aprobado (contrato parcial) | runner PHP `canonical data encoding and exact round trip` + paridad PHP↔Python |
| Metadatos privados y binding con estado | aprobado | `test_verify_rejects_metadata_extra_field`; `CaptureVerifier` compara hash/tamaño y payload de metadata con `state.json` |
| SQL/archivo manipulado | aprobado | `test_verify_rejects_sql_tamper`, `test_verify_and_cleanup_reject_tampered_zip` |
| CRY-01..14 (secretstream, box_seal, Ed25519) | pendiente (10.3.3) | Sodium no disponible; 10.3.2 no implementa ni simula criptografía |
| PUB-01..12 (publicación/ready/retención) | pendiente (10.3.3/10.3.4) | 10.3.2 no escribe `ready/` ni publica; verificación/cleanup privado cubiertos |
| FTP-01..10 (FTPS loopback) | pendiente (10.3.3/10.3.4) | sin conexiones remotas ni FTPS real |
| JRN-01..12 (journal, anti-replay, ingesta) | pendiente (10.3.4) | sin backend ni API modificados |
| RST-01..04, REG-01 | pendiente (10.3.4) | sin restauración real ni suite regresión completa en esta fase |
| REG-02 | aprobado (estático) | `php -l` sin errores y grep de funciones prohibidas sin resultados |

## 6. Criterios de salida

- Los casos `aprobado` tienen evidencia local reproducible; los `aprobado
  (mock/unitario)` no se presentan como validación de producción.
- Los bloqueos de PHP 8.2/POSIX, Sodium, MariaDB real y permisos de archivo
  impiden declarar validación runtime completa y mantienen producción **NO-GO**.
- No se ejecutó ninguna prueba contra NEUBOX; cualquier piloto requiere
  autorización separada y matriz de campo propia.
