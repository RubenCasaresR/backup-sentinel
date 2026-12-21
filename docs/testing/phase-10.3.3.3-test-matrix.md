# Matriz de pruebas — Fase 10.3.3.3

- Fecha: 2026-12-18
- Base Git: `ce9e8c0` (`feat: add NEUBOX PHP agent core and native validation`, `main`)
- Estado: **99 passed; SECURE PUBLICATION OFFLINE VALIDATION — PASS; ATOMIC PUBLICATION — PASS; PUBLISHED PACKAGE VERIFICATION — PASS; PHP 8.2 RUNTIME COMPATIBILITY — PENDING; NEUBOX DEPLOYMENT — NO-GO; PRODUCTION — NO-GO**
- Documentos asociados: [Publicación segura local](../security/phase-10.3.3.3-secure-publication.md), [Informe 10.3.3.3](../releases/phase-10.3.3.3-report.md), [Protocolo criptográfico 10.3.3.2](../security/phase-10.3.3.2-crypto-protocol.md), [Diseño del agente PHP](../architecture/neubox-php-agent-design.md).
- Restricción: `RESOURCE-HOLD` activo; sin NEUBOX, FTPS real, MariaDB, Docker, XAMPP, credenciales, datos reales, claves persistentes, instalación de paquetes, sudo, `ExecutionMode.REAL`, protocolo v1 ni publicación fuera de un `transfer_root` temporal de laboratorio.

## 1. Entorno de ejecución

| Componente | Valor |
|---|---|
| Host | WSL Ubuntu 24.04, usuario no root no privilegiado (identidad y UID omitidos) |
| PHP | `/usr/bin/php` → PHP 8.3.6 CLI NTS Linux; `sodium` y `posix` cargadas; libsodium 1.0.18 |
| Python | 3.12.3 (`.lab/venv/bin/python`) |
| PyNaCl | 1.6.2; `pip check`: `No broken requirements found.` |
| Dependencias | `requirements-local.lock` fija 10 paquetes, incluido `pynacl==1.6.2` |
| Datos | Fixtures sintéticos y claves efímeras; sin secretos ni evidencias reales |
| Destino de publicación | `/tmp` local para el flujo normal y `/dev/shm` tmpfs local para el rechazo cross-device |
| Servicios externos | Ninguno; sin NEUBOX, Docker, MariaDB ni red |

La validación se ejecutó con PHP 8.3.6. **No** demuestra ejecución en PHP 8.2 ni
en el hosting NEUBOX, ni la publicación mediante FTPS o backend de producción.

## 2. Evidencia ejecutada

Comando principal (WSL Ubuntu 24.04, desde la raíz del repositorio):

```bash
.lab/venv/bin/python -m pytest -q \
  tests/test_phase1032_php_core.py \
  tests/test_phase1032_php_units.py \
  tests/test_phase1032_php_native.py \
  tests/test_phase1032_wrapper.py \
  tests/test_phase1032_wrapper_native.py \
  tests/test_phase10332_crypto.py \
  tests/test_phase10333_publication.py
```

Resultado de la última ejecución: **99 passed in 17.71s** (ejecuciones previas
de la misma suite dieron **99 passed in 17.69s** y, tras la limpieza Ruff,
**99 passed in 17.17s**; la variación es de tiempos del entorno).

| Suite | Pruebas | Resultado | Cobertura principal |
|---|---:|---|---|
| `tests/test_phase1032_php_core.py` | 20 | passed | regresión de configuración, captura FILES/FULL, SQL fixture, locking, metadata, verificación y cleanup |
| `tests/test_phase1032_php_units.py` | 3 | passed | identidad PHP Linux, runner PHP de 15 pruebas y paridad canonical PHP↔Python |
| `tests/test_phase1032_php_native.py` | 23 | passed | POSIX real, permisos, symlinks, hardlinks, concurrencia, locks, integridad, hosting restringido y sintaxis estática PHP 8.2 |
| `tests/test_phase1032_wrapper.py` | 9 | passed | wrapper POSIX con PHP mock e inyección de fallos |
| `tests/test_phase1032_wrapper_native.py` | 7 | passed | wrapper POSIX real con `/usr/bin/php` y dump simulado |
| `tests/test_phase10332_crypto.py` | 13 | passed | protocolo criptográfico, sellado privado, verificación/descifrado offline, CLI y hardlinks |
| `tests/test_phase10333_publication.py` | 24 | passed | publicación local atómica, colisiones, idempotencia, fallos, concurrencia, seguridad y ciclo de vida |
| **Total** | **99** | **passed** | |

Verificaciones complementarias:

| Verificación | Resultado |
|---|---|
| `.lab/venv/bin/python -m pytest -q tests/test_phase10333_publication.py` | **24 passed in 8.76s** |
| `/usr/bin/php agent/php/tests/run.php` | **15 tests, 0 failures** (incluye `publication storage budget reserves buffer and fails closed`) |
| `/usr/bin/php -l` sobre los archivos PHP de `agent/php/src`, `agent/php/tests` y `agent/php/bin` | sin errores de sintaxis |
| `compileall` sobre `sentinel_neubox` y `tests` | sin errores de sintaxis |
| `.lab/venv/bin/ruff check sentinel_neubox tests/test_phase10332_crypto.py tests/test_phase10333_publication.py tests/test_phase1032_php_units.py` | `All checks passed!` |
| `.lab/venv/bin/pip check` | `No broken requirements found.` |
| `sh -n agent/php/bin/run-cron.sh` | sin errores |
| Búsqueda de secretos en salida JSON/auditoría de `publish` | sin plaintext, contraseñas, semillas ni claves |
| `RESOURCE-HOLD` | presente y sin modificar |
| MariaDB | `inactive` |
| `git diff --cached` | vacío; sin commit ni push |

## 3. Matriz obligatoria de 20 casos

Todos los casos se ejecutan en PHP 8.3.6 Linux con `runtime_profile=fixture`,
`BACKUP_SENTINEL_TEST_MODE=1` y un `transfer_root` temporal bajo `/tmp`. Las
rutas de los tests corresponden a `tests/test_phase10333_publication.py`.

| # | Caso | Oráculo esperado | Estado | Evidencia |
|---:|---|---|---|---|
| 01 | Publicación válida | `publish` sale 0; estado `published`; `already_published=false`; `publication.verified=true`, backend `shared_directory_lab`, `publication_dir=ready/<job>`; destino `0700` con entradas exactas `0600` bytes idénticos; `ready/` y staging/`sealed/` conservados; auditoría `job.published` una vez | aprobado | `test_01_valid_publication_files_creates_complete_atomic_layout_and_state` |
| 02 | Paquete incompleto | Falta `files.zip.enc`; `publish` falla con `package_verification_failed` (exit 1); sin `ready/`, sin candidatos, estado `sealed_private` y lock intacto | aprobado | `test_02_incomplete_package_is_rejected_before_any_ready_directory` |
| 03 | Paquete alterado | Un bit alterado en `files.zip.enc` (permisos restaurados) → `package_verification_failed`; no se crea `ready/` ni candidatos; estado y lock conservados | aprobado | `test_03_altered_artifact_is_rejected_before_any_ready_directory` |
| 04 | Manifiesto inválido | Manifiesto re-firmado con `schema_version=2` → `manifest_invalid` (exit 1); sin `ready/`; estado `sealed_private` | aprobado | `test_04_invalid_signed_manifest_is_rejected_before_publication` |
| 05 | Firma inválida | Un bit alterado en `manifest.sig` → `signature_invalid` (exit 1); sin `ready/`; estado `sealed_private` | aprobado | `test_05_invalid_manifest_signature_is_rejected_before_publication` |
| 06 | Identidad de job inconsistente | `sealed.backup_id` cambiado en `state.json` → `package_verification_failed` (exit 1); sin `ready/`, sin candidatos, lock conservado | aprobado | `test_06_inconsistent_job_identity_is_rejected_before_publication` |
| 07 | Colisión con destino existente | `ready/<job>` preexistente con `unexpected.txt`; `publish` falla con `publish_target_exists` (exit 7); se conserva el inodo, contenido y entrada extra; no se sobrescribe; sin candidatos; estado `sealed_private` | aprobado | `test_07_collision_with_existing_target_is_preserved_and_not_overwritten` |
| 08 | Reintento idempotente | Segundo `publish` sale 0 con `already_published=true`, mismo `publication`, mismo inodo y bytes del destino; dos eventos `job.published` con `[false, true]`; sin candidatos | aprobado | `test_08_idempotent_retry_returns_already_published_without_touching_target` |
| 09 | Interrupción antes de finalizar | Hook `interrupt_before_promote` lanza `simulated_interruption` (exit 1); sin `ready/<job>`, `ready/` vacío o inexistente, sin candidatos; estado `sealed_private` y lock conservados; reintento posterior publica correctamente | aprobado | `test_09_interruption_before_finalization_leaves_no_target_and_cleans_candidate` |
| 10 | Error de escritura | Inyección `--fail_after=files.zip.enc` → `simulated_write_failed` (exit 1); sin destino ni candidatos; estado y lock conservados; reintento posterior publica y verifica offline | aprobado | `test_10_simulated_write_error_cleans_candidate_and_preserves_state` |
| 11 | Espacio insuficiente | Sondas `--free=1`, `--free=unavailable` y `required-1` → `insufficient_space` (exit 5); no se crea `ready/` ni candidatos; publicación normal posterior funciona | aprobado | `test_11_insufficient_space_and_unavailable_space_fail_before_ready_creation` |
| 12 | Permisos incorrectos | `files.zip.enc` en `0644` → `package_verification_failed` (exit 1); sin `ready/`; al restaurar `0600` publica y el destino queda `0600` | aprobado | `test_12_incorrect_package_permissions_are_rejected` |
| 13 | Symlinks | Artefacto sustituido por symlink a archivo externo → `package_verification_failed`; sin `ready/`, sin candidatos; estado `sealed_private` | aprobado | `test_13_symlinks_in_package_are_rejected` |
| 14 | Hardlinks | Enlace duro externo de `files.zip.enc` (`nlink=2`) → `hardlink_rejected` (exit 5); sin `ready/` ni candidatos; al retirar el enlace externo publica y verifica | aprobado | `test_14_hardlinks_in_package_are_rejected_before_publication` |
| 15 | Path traversal | Entrada extra `unexpected.bin` → `package_verification_failed`; manifiesto re-firmado con artefacto `../files.zip.enc` → `manifest_invalid`; no se escribe fuera de raíces; `--job=../escape` → `lock_not_owned` (exit 4) | aprobado | `test_15_path_traversal_and_extra_entries_are_rejected` |
| 16 | Archivos especiales | FIFO en lugar de `files.zip.enc` con modo `0600` → `package_verification_failed`; sin `ready/` ni candidatos; estado `sealed_private` | aprobado | `test_16_special_files_are_rejected` |
| 17 | Publicaciones concurrentes | 3 helpers pausados antes de promover: exactamente uno `already_published=false` y dos `true`; destino válido verificado offline. Después 4 CLI concurrentes salen 0 con `already_published=true`; estado `published`; 4 eventos de auditoría; destino íntegro y sin candidatos | aprobado | `test_17_concurrent_publications_do_not_corrupt_target_or_state` |
| 18 | Ausencia de datos privados en destino | Paquete `FULL` con secreto en origen: el destino solo tiene cifrados, manifiesto y firma; no aparecen plaintext, SQL, contraseña, semilla de firma ni clave de recuperación en destino, salida JSON ni auditoría; sin `.zip`/`.sql`/`.json.plain` ni temporal `<job>.tmp` | aprobado | `test_18_private_data_never_reaches_destination_audit_or_cli_output` |
| 19 | Visibilidad exclusiva de paquetes completos | Con pausa antes de promover, `ready/` existe `0700` y vacío; no existe `ready/<job>`; hay un único candidato oculto privado completo; tras promover, el destino aparece con las tres entradas y verifica offline; el CLI posterior devuelve `already_published=true` | aprobado | `test_19_target_visibility_is_exclusive_until_candidate_is_complete` |
| 20 | Verificación offline con consumidor Python | Paquete `FULL` publicado en `ready/<job>`: `PackageVerifier` Python valida firma, manifiesto, hashes, framing y descifra a `output_dir` con `files.zip`/`database.sql` `0600` exactos; `verify` nativo reporta `capture_state=published` y `publication.verified=true`; `cleanup` conserva staging/`sealed/` y destino, libera lock; `publish` posterior devuelve `lock_missing` (exit 5) | aprobado | `test_20_full_package_offline_verification_and_published_cleanup_lifecycle` |

## 4. Pruebas adicionales de publicación

| ID | Caso | Oráculo esperado | Estado | Evidencia |
|---|---|---|---|---|
| PUB-X01 | Cross-device | `transfer_root` en `/dev/shm` (distinto `st_dev` de `/tmp`) → `publication_cross_device` (exit 5); no crea `/dev/shm/.../ready`; estado y lock intactos; al volver a `/tmp` publica y verifica offline | aprobado | `test_cross_device_transfer_root_is_rejected_before_ready_creation` |
| PUB-X02 | Gate de laboratorio y rutas | `runtime_profile=production` → `publication_test_only` (exit 5); sin modo de prueba → `fixture_mode_not_allowed` (exit 3); `ready/` symlink → `publication_path_invalid` (exit 3) sin escribir en el señuelo; `ready/` `0755` → `publication_path_invalid` sin contenido; restaurado `0700` publica | aprobado | `test_lab_gate_blocks_non_fixture_profile_missing_test_mode_and_unsafe_ready` |
| PUB-X03 | Manipulación del destino publicado | Alterar un byte de `ready/<job>/files.zip.enc` → `verify` y `cleanup` fallan con `package_verification_failed`; lock y estado `published` se conservan; restaurar contenido y `0600` permite verificar y limpiar; `0644` vuelve a bloquear `verify` | aprobado | `test_published_target_tampering_blocks_verify_and_cleanup_until_restored` |
| PUB-X04 | Lock y estado requeridos | Token incorrecto → `lock_not_owned` (exit 4); sin `ready/`; `publish` sobre `capture_complete_private` → `state_conflict` (exit 7); sin destino; lock conservado en ambos casos; cleanup posterior libera | aprobado | `test_publish_requires_lock_and_sealed_state` |
| PHP-PUB-01 | Presupuesto de publicación en runner PHP | `requiredPublicationBytes(1234)=1234+1048576`, saturación a `PHP_INT_MAX`, rechazo de negativo; `assertPublicationAvailable` acepta exacto y `float`, rechaza `required-1` y `false` con `insufficient_space` | aprobado | `agent/php/tests/run.php`: `publication storage budget reserves buffer and fails closed` |

## 5. Trazabilidad con la matriz histórica 10.3.1 (PUB-01..12)

La matriz de [10.3.1](phase-10.3.1-test-matrix.md) definió los contratos
`PUB-01..12` para la publicación futura. En 10.3.3.3 se reemplaza la
publicación archivo-a-archivo por un rename atómico de directorio, por lo que
algunos casos se satisfacen de forma más fuerte y otros quedan fuera de alcance:

| ID histórico | Estado en 10.3.3.3 | Evidencia/observación |
|---|---|---|
| PUB-01 | aprobado (laboratorio) | Caso 01 (`FILES`) y caso 20 (`FULL`, cuatro archivos); el conjunto exacto de entradas se deriva del tipo y se verifica en todos los casos |
| PUB-02 | aprobado | Casos 02–06, 09–16: cualquier fallo previo al rename no crea objeto aceptable ni deja candidato; se conserva evidencia privada |
| PUB-03 | aprobado por invariante más fuerte | El rename de directorio no hace visible un manifiesto sin artefactos; el verificador Python y `PackageVerifier` rechazan paquetes incompletos (ver también `PKG-03` de 10.3.3.2) |
| PUB-04 | aprobado | Caso 07: `publish_target_exists` (exit 7), sin sobrescritura, inodo y contenido previos intactos |
| PUB-05 | aprobado | `PUB-X01`: `publication_cross_device` (exit 5) y sin `ready/` en el destino |
| PUB-06 | aprobado por invariante más fuerte | Caso 09: interrupción antes del rename no deja destino; no existe estado visible intermedio artefactos/manifiesto |
| PUB-07 | pendiente (fuera de alcance) | La limpieza/retención automática de staging antiguo no se implementa; `cleanup` actual conserva deliberadamente staging y `sealed/` de trabajos completados/publicados |
| PUB-08 | aprobado (regresión) | `CLN-02` de 10.3.2.2: `cleanup_refused_symlink` mantiene lock, objetivo y work; además el gate y la verificación de destino rechazan symlinks |
| PUB-09 | aprobado con arbitraje de destino | Caso 17: publicadores concurrentes convergen sin corrupción; el rename arbitra el destino y el lock propio impide que otro job tome el lock. Los CLI concurrentes del mismo job/token convergen idempotentemente |
| PUB-10 | aprobado | Caso 11: `insufficient_space` antes de crear `ready/`; no se crea un manifiesto completo ni se borra un respaldo previo |
| PUB-11 | pendiente (fuera de alcance) | No existe operación de retención/borrado remoto ni ACK en 10.3.3.3; no hay código remoto que pueda borrar |
| PUB-12 | aprobado | No se crea `.part` en `ready/` (candidato oculto en staging); entradas extra rechazadas en caso 15 y por el verificador Python (`PKG-03`) |

## 6. Validación negativa y límites de la evidencia

| Caso/capacidad | Estado | Motivo |
|---|---|---|
| PHP 8.2 runtime y Sodium de NEUBOX | bloqueado | Solo existe PHP 8.3.6 Linux local; no se ejecutó en el hosting |
| Publicación FTPS, `FtpsUpload.php`, backend de producción y retención remota | pendiente (fuera de alcance) | No implementados ni simulados; solo existe `shared_directory_lab` bajo gate de laboratorio |
| Worker de descarga, journal anti-replay, ACK, ingesta y restauración real | pendiente (fuera de alcance) | Corresponden a fases posteriores |
| Colisión con directorio vacío en la ventana de rename | riesgo residual documentado | PHP estándar no ofrece `RENAME_NOREPLACE`; las comprobaciones pre/post y la reconciliación reducen la ventana, pero no eliminan TOCTOU con el mismo UID |
| Durabilidad ante corte de energía | no demostrada | Se hace `fsync` de archivos cuando está disponible, no de directorios; las pruebas son de ejecución normal |
| Mismo filesystem en `/tmp` y `/dev/shm` | aprobado/observado | Se validó el rechazo cross-device con `st_dev` distinto; no se probó el filesystem de NEUBOX |
| Claves persistentes, custodia, KMS/HSM, rotación | bloqueado (fuera de alcance) | Solo se usaron claves efímeras de fixture |
| Claves privadas y plaintext en logs/salida/destino | aprobado | Caso 18 y revisión de auditoría/salida JSON; solo se publican artefactos cifrados, manifiesto y firma |
| `RESOURCE-HOLD` y ausencia de servicios/commits | aprobado | Hold intacto, MariaDB inactivo, `git diff --cached` vacío, sin commit/push |

## 7. Criterios de salida

- La suite consolidada pasa: **99 passed** (incluye **24** pruebas nuevas de
  publicación).
- El runner PHP nativo pasa: **15 tests, 0 failures**.
- `php -l`, `compileall`, `ruff check`, `pip check` y `sh -n` pasan.
- Los 20 casos obligatorios, las 4 pruebas adicionales de publicación y el test
  PHP de presupuesto están aprobados con evidencia ejecutada.
- No se publicó fuera de `/tmp`/`/dev/shm`, no se usó NEUBOX/FTPS/MariaDB/Docker,
  no se instalaron paquetes, no se tocaron backend/frontend/protocolo v1 ni
  `RESOURCE-HOLD`, y no se hicieron commits.
- La evidencia permite declarar **SECURE PUBLICATION OFFLINE VALIDATION — PASS**,
  **ATOMIC PUBLICATION — PASS** y **PUBLISHED PACKAGE VERIFICATION — PASS**; no
  autoriza declarar PHP 8.2/NEUBOX, publicación de producción ni producción.
