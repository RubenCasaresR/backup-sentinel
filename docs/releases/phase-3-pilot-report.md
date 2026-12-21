# Informe consolidado — Bloque 3: piloto controlado Sede Demo

- Fecha: 2026-12-18
- Ámbito: cierre local del paquete agente PHP/cPanel y ensayo ficticio completo
- Base Git: rama `main`, `6a94109`, cambios de esta entrega sin `push`
- Estado: **ensayo local ficticio superado; ejecución real en entorno real no autorizada ni ejecutada**
- Restricciones respetadas: sin Docker, sin arrancar MariaDB, sin credenciales reales,
  sin conexión o cambios en entorno real, sin Cron remoto, sin `push`, sin tocar
  el frontend y sin modificar `.lab/phase21/RESOURCE-HOLD`.

## 1. Resultado de la entrega

El agente PHP dispone ahora de un perfil `pilot` separado del perfil de laboratorio
`fixture` y de `production`:

- captura `FILES`, `DATABASE` o `FULL` en un directorio privado de cPanel;
- inventario previo de base de datos con alcance explícito `tables_views_only`;
- exportación con perfil `mariadb-dump-basic-v1` (`--skip-triggers`, sin rutinas,
  eventos ni secuencias);
- sellado cifrado y firmado con numeración monotónica persistente;
- publicación determinista en `transfer_root/ready/<backup_id>` mediante
  `cpanel_private_directory_v1`;
- consumidor local compatible con verificación de firma/hash, ACK y descifrado
  offline del paquete con clave de recuperación X25519;
- paquete reproducible y sanitizado, más un verificador estático de PHP 8.2.

Flujo ficticio validado de extremo a extremo:

`run-pilot.sh` → `prepare` → `mariadb-dump` simulado → `finalize` → `seal-auto`
→ `publish` → FTPS loopback → trabajador `sentinel_neubox` → ACK y registro local
→ descifrado y verificación de `database.sql` y `files.zip`.

## 2. Cambios implementados

### 2.1 Perfil y validación de configuración

- `agent/php/src/Config/AgentConfig.php`: nuevo `publicationBackend` y campo
  `publication_backend` en el resumen de configuración.
- `agent/php/src/Config/ConfigLoader.php`:
  - perfiles `production`, `fixture`, `pilot`;
  - `publication` solo acepta el objeto exacto `{"backend": "..."}`;
  - `pilot` exige `cpanel_private_directory_v1`, `mariadb-dump-basic-v1`,
    `expected_objects` sin triggers/rutinas/eventos/secuencias y
    `inventory_file` privado;
  - `fixture` conserva `shared_directory_lab` y `production` rechaza
    `publication`;
  - el binario de dump solo admite rutas aprobadas fuera de modo de prueba.
- `agent/php/src/Config/DatabaseOptions.php`: conexión de solo lectura mediante
  PDO (`pdo_mysql`), socket o host/puerto, sin mostrar secretos en errores.
- `agent/php/config/agent.pilot.example.json`, `database.cnf.example` y
  `PILOT-README.md`: ejemplos sanitizados y documentación mínima de instalación.

### 2.2 Inventario de base de datos y cobertura

- `agent/php/src/Database/InventoryCoverage.php`:
  - inventario de piloto `backup-sentinel-pilot-db-inventory/1`;
  - visibilidad explícita: `tables`/`views` completas, resto `not_in_scope`;
  - valida alcance, nombres, duplicados, timestamps, objetos no permitidos,
    motores no transaccionales y coincidencia con `expected_objects`;
  - conserva el flujo `fixture`.
- `agent/php/src/Database/DatabaseInventory.php`:
  - comando `db-inventory` y método puro `inventoryFromRows()`;
  - consulta `information_schema.TABLES` y clasifica `BASE TABLE`/`VIEW`;
  - rechaza objetos fuera del perfil de identificadores o tipos no soportados;
  - escribe JSON canónico privado `0600` de forma atómica;
  - permite la primera generación aunque `expected_objects_match` sea `false`
    para que el operador complete el inventario esperado; la captura posterior
    falla cerrada si no coincide.
- `agent/php/src/Metadata/CaptureVerifier.php`: recalcula cobertura de piloto y
  compara contra los metadatos sellados; una diferencia produce
  `database_verification_failed`.
- `agent/php/src/Crypto/PackageSealer.php`: advertencia
  `database_capture_scope_tables_views_only` en `DATABASE`/`FULL` de piloto.

### 2.3 Secuencia monotónica, publicación y CLI

- `agent/php/src/State/SequenceCounter.php`: contador persistente bajo
  `state/sequence.json`, ligado a `site_id`/`source_id`/`agent_id`, con reserva
  idempotente para el mismo trabajo, escritura canónica atómica `0600` y fallo
  cerrado ante corrupción o agotamiento. Nunca se reinicia.
- `agent/php/src/Cli/Application.php`: comandos `db-inventory` y `seal-auto`;
  `seal` y `seal-auto` comparten la misma lógica de sellado; auditoría
  `database.inventory_generated`.
- `agent/php/src/Publish/SecurePublisher.php`: backend de piloto
  `cpanel_private_directory_v1`, validación de propietario/modo `0700`, raíz de
  transferencia fuera de raíces web/privadas/origen, resumen de publicación con
  `backend` dinámico y bloqueo de producción (`publication_test_only`).
- `agent/php/bin/run-cron.sh`: opción `--publish=1|0`; selección segura de PHP
  (`/usr/local/bin/php` o `/usr/bin/php`), secuencia opcional
  `seal-auto` → `publish` antes de limpiar y códigos de error sanitizados.
- `agent/php/bin/run-pilot.sh`: delega en `run-cron.sh --publish=1`, modo `0700`.

### 2.4 Distribución y compatibilidad

- `scripts/phase3_package.py`: empaquetado `tar.gz` reproducible con `mtime=0`,
  lista blanca estricta, rechazo de symlinks/archivos no PHP, modo `0700` para
  `bin/*`, `0644` para el resto, manifiesto con SHA-256 y tamaño, y archivo
  `.sha256`.
- `scripts/check_php82_compat.py`: análisis estático de construcciones y
  funciones PHP 8.3/8.4, regla de prohibición de funciones de proceso directas y
  lint opcional con el PHP del host. Corregida la detección de `#[\Override]`.
- `.gitignore`: añadido `/dist/`.

## 3. Verificación ejecutada

| Comprobación | Resultado |
|---|---|
| Suite focalizada no-Docker (incluye `test_phase3_pilot.py`) | **148 passed** |
| Pruebas PHP nativas del agente (`agent/php/tests/run.php`) | **15 tests, 0 failures** |
| Unidades PHP de piloto (`agent/php/tests/pilot_units.php`) | **3 tests, 0 failures** |
| `php -l` sobre PHP del agente | **48 archivos sin errores de sintaxis** |
| `sh -n` sobre `run-cron.sh` y `run-pilot.sh` | **OK** |
| `ruff check` sobre scripts y pruebas nuevas | **OK** |
| `scripts/check_php82_compat.py` | **43 archivos; estado `static_compatible_runtime_82_pending`; PHP host 8.3.6; `runtime_82_executed=false`** |
| Paquete reproducible | **48 archivos; 59 821 bytes; SHA-256 `db3289712ce4f46a1244640e87eefa209de10ff355145fea34e05b8c64e3415f`** |
| Ensayo PHP + paquete + FTPS loopback + trabajador + descifrado | **PASS (LOCAL_LAB ficticio)** |

Pruebas nuevas en `tests/test_phase3_pilot.py`:

1. `pilot` exige backend de publicación, perfil básico, alcance de objetos y
   rutas privadas; rechaza publicación en `production`.
2. La generación inicial sin inventario permite onboarding y la captura falla
   cerrada con `database_inventory_unverified`.
3. La publicación `FILES` de piloto funciona sin modo de prueba.
4. `seal-auto` persiste secuencia `1`, advertencia de alcance y publica un
   `FULL` verificable/descifrable.
5. Dos ejecuciones consecutivas de `run-pilot.sh` producen secuencias `1` y `2`
   y paquetes independientes verificables.
6. Un paquete generado por `run-pilot.sh` es consumido por el trabajador FTPS,
   deja ACK con `cleanup_authorized=false`, se puede verificar localmente y se
   descifra con la clave de recuperación.
7. Unidades PHP de inventario/cobertura y secuencia monotónica.
8. Empaquetado determinista, modos privados, exclusión de secretos/pruebas y
   rechazo de archivos inesperados/symlinks.
9. Verificador PHP 8.2 y detección de construcciones 8.3/8.4.

El artefacto desplegable local está en `.lab/phase3-dist/` (ignorado por Git):

- `backup-sentinel-agent-0.1.0-pilot.tar.gz`
- `backup-sentinel-agent-0.1.0-pilot.manifest.json`
- `backup-sentinel-agent-0.1.0-pilot.tar.gz.sha256`

## 4. Veredictos

| Veredicto | Resultado | Base y límite |
|---|---|---|
| **AGENT DISTRIBUTION READINESS** | **READY (LOCAL PACKAGE) / RUNTIME PENDING** | Paquete determinista, sanitizado y con modos correctos; falta ejecutarlo en PHP 8.2/NEUBOX reales. |
| **LOCAL CONSUMER READINESS** | **READY (LOCAL_LAB) / REAL CONSUMER ENDPOINT PENDING** | Trabajador FTPS, firma, ACK, catálogo local y descifrado validados con paquetes reales del agente; no se dispone de host/CA/credenciales reales del consumidor local para declarar producción. |
| **PHP 8.2 COMPATIBILITY STATUS** | **STATIC COMPATIBLE / RUNTIME PENDING** | 43 archivos sin construcciones 8.3/8.4 detectadas y sin funciones de proceso directas; solo se ejecutó lint con PHP 8.3.6. Las pruebas nativas de esta entrega usan PHP 8.3.6, no 8.2. |
| **SEDE DEMO LAB PILOT READINESS** | **CONDITIONAL GO para ensayo ficticio autorizado / REAL LAB BLOCKED** | El flujo ficticio completo pasa; la ejecución real requiere ventana autorizada, credenciales/cuota/permisos verificados, claves custodiadas y aceptación de límites. |
| **PRODUCTION READINESS** | **NO-GO** | Sin validación PHP 8.2/NEUBOX, FTPS real, custodia/rotación de claves, RBAC/API de producción, restauración SQL real, retención/borrado remoto ni resolución de riesgos residuales. |

## 5. Bloqueos y pendientes antes de un piloto real

1. Autorización expresa del responsable y ventana de mantenimiento; el hold
   local sigue vigente y no se levantó.
2. Ejecutar `probe` y el paquete en el PHP 8.2.36 real de NEUBOX; confirmar
   `sodium`, `zip`, `pdo_mysql`, `posix`, permisos y `disable_functions`.
3. Verificar FTPS real: TLS en control y datos, CA/hostname, modo pasivo,
   cuenta de solo lectura, jail y `remote_root` exacto.
4. Generar y custodiar las claves offline; no copiar claves privadas de
   recuperación, ACK ni seeds de firma a Git, tickets o documentación.
5. Confirmar cuenta SQL de solo lectura, base autorizada, espacio/cuota real,
   ausencia de tablas no InnoDB y alcance tables/views coincidente.
6. Medir tiempo y espacio de captura/publicación; preservar evidencia sanitizada.
7. No confundir este piloto con restauración SQL real: MariaDB no se inició y
   la recuperación de base sigue siendo un bloqueo separado.
8. Riesgos residuales heredados de 10.3.4: TOCTOU bajo mismo UID, ausencia de
   reconciliación de solicitudes `RUNNING`, RBAC/API de producción y límites de
   `LIST` sin `max_entries` permanecen fuera de alcance.

## 6. Rollback seguro

- En cPanel: no borrar `staging/`, `state/`, `logs/` ni `transfer_root/ready/`
  antes de conservar evidencia; detener la ejecución manual, revocar la cuenta
  FTPS de lectura y retirar/rotar las claves de piloto si se sospecha exposición.
- No existe Cron remoto instalado por esta entrega; si el operador creó uno,
  deshabilitarlo y documentar la fecha.
- El agente no modifica el sitio ni la base (solo lee y escribe en directorios
  privados); para retirarlo, archivar el paquete y la evidencia y eliminar
  únicamente sus directorios privados/de transferencia con autorización.
- En el consumidor local: detener nuevas ejecuciones `once`, conservar
  `repository/`, journal, ACK y registro de auditoría; no borrar paquetes
  verificados. La clave X25519 de recuperación debe seguir bajo custodia offline.
- Cualquier rotación de claves exige conservar las claves públicas antiguas
  necesarias para verificar paquetes históricos.

## 7. Archivos principales

- Nuevos: `agent/php/src/Database/DatabaseInventory.php`,
  `agent/php/src/State/SequenceCounter.php`, `agent/php/bin/run-pilot.sh`,
  `agent/php/config/{agent.pilot.example.json,database.cnf.example,PILOT-README.md}`,
  `agent/php/tests/pilot_units.php`, `scripts/phase3_package.py`,
  `scripts/check_php82_compat.py`, `tests/test_phase3_pilot.py`,
  `docs/releases/phase-3-pilot-report.md`.
- Modificados: `agent/php/src/Cli/Application.php`,
  `agent/php/src/Config/{AgentConfig,ConfigLoader,DatabaseOptions}.php`,
  `agent/php/src/Database/InventoryCoverage.php`,
  `agent/php/src/Crypto/PackageSealer.php`,
  `agent/php/src/Metadata/CaptureVerifier.php`,
  `agent/php/src/Publish/SecurePublisher.php`,
  `agent/php/bin/run-cron.sh`, `.gitignore`,
  `docs/operations/pilot-cpanel-runbook.md`.
- No se incluyen pruebas, claves, `.lab/`, `dist/` ni ruido preexistente del
  frontend (`frontend/tsconfig.tsbuildinfo`, `typescript`) en el paquete.
