# Matriz de pruebas — Fase 10.3.3.2

- Fecha: 2026-12-17
- Base Git: `ce9e8c0` (`feat: add NEUBOX PHP agent core and native validation`, `main`)
- Estado: **75 passed; CRYPTO PROTOCOL OFFLINE VALIDATION — PASS; PRIVATE ENCRYPTED PACKAGE — PASS; SECURE PUBLICATION — PENDING; PHP 8.2 RUNTIME COMPATIBILITY — PENDING; NEUBOX DEPLOYMENT — NO-GO; PRODUCTION — NO-GO**
- Documentos asociados: [Protocolo criptográfico y paquete privado](../security/phase-10.3.3.2-crypto-protocol.md), [Informe 10.3.3.2](../releases/phase-10.3.3.2-report.md), [Diseño del agente PHP](../architecture/neubox-php-agent-design.md).
- Restricción: `RESOURCE-HOLD` activo; sin NEUBOX, FTPS real, MariaDB, Docker, XAMPP, credenciales, datos reales, claves persistentes, instalación de paquetes, sudo, `ExecutionMode.REAL`, protocolo v1 ni publicación.

## 1. Entorno de ejecución

| Componente | Valor |
|---|---|
| Host | WSL Ubuntu 24.04, usuario no root no privilegiado (identidad y UID omitidos) |
| PHP | `/usr/bin/php` → PHP 8.3.6 CLI NTS Linux; `sodium` y `posix` cargadas; libsodium 1.0.18 |
| Python | 3.12.3 (`.lab/venv/bin/python`) |
| PyNaCl | 1.6.2; `pip check`: `No broken requirements found.` |
| Dependencias | `requirements-local.lock` fija 10 paquetes, incluido `pynacl==1.6.2` |
| Datos | Fixtures sintéticos y claves efímeras; sin secretos ni evidencias reales |
| Servicios externos | Ninguno; sin NEUBOX, Docker, MariaDB ni red |

La validación se ejecutó con PHP 8.3.6. **No** demuestra ejecución en PHP 8.2 ni
en el hosting NEUBOX.

## 2. Evidencia ejecutada

Comando principal (WSL Ubuntu 24.04):

```bash
.lab/venv/bin/python -m pytest -q \
  tests/test_phase1032_php_core.py \
  tests/test_phase1032_php_units.py \
  tests/test_phase1032_php_native.py \
  tests/test_phase1032_wrapper.py \
  tests/test_phase1032_wrapper_native.py \
  tests/test_phase10332_crypto.py
```

Resultado de la última ejecución: **75 passed in 9.50s** (una ejecución previa
de la misma suite dio **75 passed in 8.89s**).

| Suite | Pruebas | Resultado | Cobertura principal |
|---|---:|---|---|
| `tests/test_phase1032_php_core.py` | 20 | passed | regresión de configuración, captura FILES/FULL, SQL fixture, locking, metadata, verificación y cleanup |
| `tests/test_phase1032_php_units.py` | 3 | passed | identidad PHP Linux, runner PHP de 14 pruebas y paridad canonical PHP↔Python |
| `tests/test_phase1032_php_native.py` | 23 | passed | POSIX real, permisos, symlinks, hardlinks, concurrencia, locks, integridad, hosting restringido y sintaxis estática PHP 8.2 |
| `tests/test_phase1032_wrapper.py` | 9 | passed | wrapper POSIX con PHP mock e inyección de fallos |
| `tests/test_phase1032_wrapper_native.py` | 7 | passed | wrapper POSIX real con `/usr/bin/php` y dump simulado |
| `tests/test_phase10332_crypto.py` | 13 | passed | protocolo criptográfico, sellado privado, verificación/descifrado offline, CLI y hardlinks |
| **Total** | **75** | **passed** | |

Verificaciones complementarias:

| Verificación | Resultado |
|---|---|
| `/usr/bin/php agent/php/tests/run.php` | **14 tests, 0 failures** |
| `/usr/bin/php -l` sobre los archivos PHP de `agent/php/src` y `agent/php/tests` | sin errores de sintaxis |
| `python -m py_compile` sobre `sentinel_neubox/*.py` y `tests/*.py` | sin errores de sintaxis |
| `pip check` en `.lab/venv` | `No broken requirements found.` |
| Paridad `CanonicalJson` PHP↔Python y vector AAD | aprobado |
| Búsqueda de secretos en salida JSON/auditoría de `seal`/`verify`/`cleanup` | sin semillas, claves secretas ni contraseñas |
| `RESOURCE-HOLD` | presente y sin modificar |
| `git diff --cached` | vacío; sin commit ni push |

## 3. Pruebas nuevas de protocolo y paquete (`test_phase10332_crypto.py`)

| ID | Caso | Oráculo esperado | Estado | Evidencia |
|---|---|---|---|---|
| CANON-01 | JSON canónico y AAD PHP↔Python | Bytes idénticos; vector AAD `50c255b8...`; rechazo de duplicados, floats, `-0`, entero fuera de rango, BOM, surrogates y JSON no canónico | aprobado | `test_canonical_json_and_aad_match_php_and_reject_noncanonical_input` |
| STREAM-01 | Secretstream PHP→Python en límites | Plaintexts de `0`, `1`, `1048575`, `1048576` y `1048577` bytes; tamaño, SHA-256, frames y plaintext exactos | aprobado | `test_secretstream_php_encrypt_python_decrypt_boundaries_and_authentication` |
| STREAM-02 | Secretstream negativo | Rechazo de payload, clave y AAD alterados; truncamiento `-1` byte; byte extra; prefijo manipulado; header truncado; entrada vacía | aprobado | misma prueba |
| ENV-01 | Box Seal PHP↔Python | Sobre de 80 bytes descifrado por Python; sobre Python abierto por PHP; clave incorrecta y Base64 no canónico/longitud inválida rechazados | aprobado | `test_key_envelope_interoperability_and_canonical_base64` |
| SIGN-01 | Ed25519 y dominio | Firma PHP de 64 bytes verificada en Python y viceversa; firma sin dominio, firma alterada, manifiesto alterado y clave distinta rechazados | aprobado | `test_signing_interoperability_domain_and_tamper_rejection` |
| CFG-01 | Configuración `crypto` opcional y validada | Ausencia válida para probe; IDs iguales, campo faltante/extra, modo `0644`, clave corta, pareja Ed25519 incoherente y ruta fuera de `private_root` rechazados | aprobado | `test_crypto_config_is_optional_and_validated` |
| PKG-01 | Paquete `FILES`, `DATABASE`, `FULL` | Estado `sealed_private`, directorio `0700`, archivos `0600`, entradas exactas, manifiesto canónico, firma/hash/framing, descifrado exacto y ausencia de `ready/` | aprobado (3 parametrizaciones) | `test_sealed_package_verify_decrypt_cleanup_and_no_ready` con `FILES`, `DATABASE` y `FULL` |
| PKG-02 | Verificación y descifrado offline | `verify` reporta `encrypted/signed`; `verify_and_decrypt` restaura plaintext con modos privados; modo en memoria y `output_dir` existente vacío aceptados; `verify`/`cleanup` nativos conservan paquete y staging | aprobado | misma prueba |
| PKG-03 | Manipulación y vínculos del paquete | Rechazo de manifiesto/firma alterados, manifiesto no canónico, artefacto alterado, entrada extra/ausente, symlink, permisos inseguros, envelope inválido, AAD/hash/timestamp/identidad/secuencia/tipo/clave desconocida y paquete sin trust store | aprobado | `test_package_tampering_wrong_bindings_and_authenticated_decryption` |
| PKG-04 | Autenticación al descifrar | Un artefacto re-firmado con hash actualizado pasa `verify` pero falla autenticación al descifrar; no deja salida parcial | aprobado | misma prueba |
| CLI-01 | `seal` con entradas inválidas | Secuencias `0`, `-1`, `abc`, `9007199254740992` → `usage_invalid`; token incorrecto → `lock_not_owned`; doble seal → `state_conflict`; paquete existente → `sealed_package_exists`; estado conservado | aprobado | `test_cli_seal_rejects_invalid_inputs_and_preserves_state` |
| CLI-02 | `seal` sin `crypto` | `crypto_not_configured` (exit 3); sin `sealed/`; lock conservado; `cleanup` posterior libera lock y conserva `capture_complete_private` | aprobado | `test_cli_seal_without_crypto_config_fails_closed_and_cleanup_works` |
| CLI-03 | `verify`/`cleanup` ante paquete manipulado | Ambos rechazan con `package_verification_failed`; lock y metadata se conservan; restaurado el artefacto, `verify`/`cleanup` pasan | aprobado | `test_cli_verify_and_cleanup_reject_tampered_sealed_package` |
| HARD-01 | Hardlink desde exclusión y desde fuera de la raíz | `prepare` falla con `hardlink_rejected` (exit 5); no deja lock ni staging | aprobado | `test_hardlink_from_excluded_and_external_paths_rejected` |

## 4. Pruebas PHP nativas añadidas/actualizadas

| ID | Caso | Oráculo esperado | Estado | Evidencia |
|---|---|---|---|---|
| PHP-01 | Runner PHP interno | 14 pruebas, 0 fallos; expectativa actualizada en `test_phase1032_php_units.py` | aprobado | `test_php_unit_runner_passes`; `/usr/bin/php agent/php/tests/run.php` |
| PHP-02 | Hardlinks en planner y captura | Archivo regular con `nlink > 1` rechazado por planner y por carrera de captura con `hardlink_rejected`; no queda staging | aprobado | `agent/php/tests/run.php`: `hardlinked source files are rejected by planner and capture race` |
| PHP-03 | Primitivas Secretstream y AAD | Vector AAD, round-trip en `0/1/1048575/1048576/1048577`, detección de tamper/truncado/extra/clave/AAD incorrectos, archivo de 1048580 bytes y rechazo de prefijo manipulado | aprobado | `agent/php/tests/run.php`: `crypto protocol primitives round trip, domain separation, and framing boundaries` |
| PHP-04 | KeyEnvelope y firma | Box Seal 80 bytes, Base64 canónico, rechazo de clave incorrecta/longitud inválida; firma 64 bytes y rechazo de firma/manifiesto alterados | aprobado | `agent/php/tests/run.php`: `key envelopes and manifest signatures reject wrong keys and tampering` |
| PHP-05 | Escritura atómica | Escritura privada `0600`, exclusividad y ausencia de temporales parciales | aprobado | `agent/php/tests/run.php`: `atomic write is exclusive, private, and leaves no partial temp` |
| NAT-01 | Hardlink en origen real | `prepare` falla con `hardlink_rejected`; no crea lock, staging ni `files.zip` | aprobado | `test_hardlinked_source_file_is_rejected` en `test_phase1032_php_native.py` |
| NAT-02 | Hardlink a árbol privado | Enlace desde archivo del árbol privado hacia el origen rechazado con `hardlink_rejected`; sin staging | aprobado | `test_hardlink_to_private_staging_tree_is_rejected` |

## 5. Regresión y controles POSIX heredados

La suite de regresión mantiene los controles aprobados en 10.3.2.2:

- permisos reales `0600`/`0700`, propietario fail-closed, `umask(0077)`,
  `private_dir_insecure`, `secret_file_insecure`, `config_file_insecure`;
- rechazo de symlinks en config, raíz, origen y `allowed_directories`; rechazo
  de FIFO, socket Unix y nombres con controles;
- límites de tamaño, ZIP/índice/metadata, dump truncado, lock concurrente,
  lock obsoleto y desincronización metadata/estado;
- `open_basedir`/`disable_functions` y ausencia de llamadas directas a
  `proc_open`, `exec`, `shell_exec`, `system` o `passthru` en PHP;
- wrapper POSIX real con dump simulado, fallo de dump, marcador ausente, lock
  retenido y rechazo de override `.exe`;
- escaneo estático de sintaxis/API posterior a PHP 8.2 (no sustituye runtime
  PHP 8.2).

Las pruebas de capture/verify/cleanup de 10.3.2 se ejecutaron de nuevo junto con
la suite criptográfica y todas pasaron.

## 6. Validación negativa y límites de la evidencia

| Caso/capacidad | Estado | Motivo |
|---|---|---|
| PHP 8.2 runtime y Sodium de NEUBOX | bloqueado | Solo existe PHP 8.3.6 Linux local; no se ejecutó en el hosting |
| Publicación `SharedDirectory`, FTPS y `ready/` | pendiente (fuera de alcance) | No implementadas; las pruebas confirman que no se crea `ready/` |
| Worker/journal/replay/ACK | pendiente (fuera de alcance) | No implementados en 10.3.3.2 |
| Restauración real de ZIP/SQL/MariaDB | pendiente (fuera de alcance) | El descifrado offline verifica framing/hashes, pero no restaura en motor real |
| Claves persistentes, custodia, KMS/HSM, rotación | bloqueado (fuera de alcance) | Solo se usaron claves efímeras de fixture |
| Claves privadas en logs/salida | aprobado | Comprobación explícita en salida de `seal`/`verify`/`cleanup` y auditoría |
| PyNaCl en lock | aprobado | `requirements-local.txt` y `requirements-local.lock` actualizados; `pip check` OK |

## 7. Criterios de salida

- La suite relevante completa pasa: **75 passed**.
- El runner PHP nativo pasa: **14 tests, 0 failures**.
- `pip check` y lint PHP/Python pasan.
- No se creó `ready/`, no se publicó, no se usó NEUBOX/FTPS/MariaDB/Docker, no
  se instalaron paquetes ni se hicieron commits.
- La evidencia permite declarar **CRYPTO PROTOCOL OFFLINE VALIDATION — PASS** y
  **PRIVATE ENCRYPTED PACKAGE — PASS**, pero no autoriza publicación segura,
  compatibilidad PHP 8.2/NEUBOX ni producción.
