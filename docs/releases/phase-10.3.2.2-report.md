# Informe final — Fase 10.3.2.2

- Fecha: 2026-12-17
- Base Git: `b9460cc` (`feat: complete database and integral disaster recovery engines`)
- Alcance: **validación nativa Linux del núcleo privado PHP de 10.3.2.2, sin publicación, criptografía de producción ni NEUBOX**
- Veredicto: **NATIVE LINUX PHP 8.3 CORE VALIDATION — PASS — PHP 8.2 RUNTIME COMPATIBILITY — PENDING — PRODUCTION — NO-GO**
- Restricción: `RESOURCE-HOLD` activo; sin NEUBOX real, credenciales, datos reales, Docker, MariaDB, XAMPP, instalación de dependencias, sudo, `ExecutionMode.REAL`, protocolo v1 ni commits.

## 1. Resumen ejecutivo

Se ejecutó la validación nativa de 10.3.2.2 en WSL Ubuntu 24.04 usando el PHP
Linux nativo `/usr/bin/php` (`PHP 8.3.6 CLI NTS`) y un entorno controlado con
extensión `sodium` (`libsodium 1.0.18`) y `posix`. La suite específica pasa con
**61 passed**: 20 pruebas core migradas, 3 unitarias de identidad/paridad,
22 pruebas nativas nuevas de POSIX/seguridad/integridad, 9 pruebas del wrapper
con PHP mock y 7 pruebas de integración del wrapper con PHP nativo real. El
runner PHP interno pasa con **11 tests, 0 failures**, los 32 archivos PHP pasan
`/usr/bin/php -l`, el wrapper pasa `sh -n` y la búsqueda de llamadas directas a
funciones de proceso en PHP no encuentra coincidencias.

La validación cubre los bloqueos críticos de la fase 10.3.2: permisos POSIX
reales `0600`/`0700`, propietario fail-closed, `umask(0077)`, rechazo de symlinks
y archivos especiales, concurrencia de lock, lock obsoleto, desincronización de
metadata/estado, dump truncado, cleanup seguro, hosting con `disable_functions`/
`open_basedir`, round-trips Sodium aislados en memoria y wrapper POSIX real con
`/usr/bin/php`. La compatibilidad runtime con PHP 8.2 y con NEUBOX sigue
pendiente, y **no se inició 10.3.3**.

## 2. Objetivo y alcance

- Validar el núcleo PHP privado de 10.3.2 en un host Linux nativo, eliminando
  la dependencia de PHP Windows/WSL heredada de la validación anterior.
- Endurecer y probar controles POSIX de permisos, propietario, `umask`, rutas,
  symlinks, archivos especiales, locks, staging, metadata y cleanup.
- Probar el wrapper POSIX de dos fases con PHP nativo real y un dump simulado
  POSIX, incluyendo éxito, fallo de dump, marcador ausente, lock retenido y
  rechazo de override `.exe`.
- Verificar disponibilidad de Sodium y primitivas requeridas sin implementar
  criptografía de publicación ni declarar `publication_crypto_ready=true`.
- Mantener el alcance estricto de 10.3.2.2: no implementar 10.3.3, no tocar
  backend/frontend, no habilitar publicación ni `ready/`.

## 3. Restricciones respetadas

- `RESOURCE-HOLD` presente y activo; no se eliminó ni modificó.
- No se inició Docker ni Docker Desktop; MariaDB permaneció detenido; no se usó
  XAMPP.
- No se contactó NEUBOX, no se abrió cPanel, no se usó FTPS real y no se usaron
  credenciales, archivos, bases ni respaldos reales.
- No se instalaron paquetes ni dependencias; se usaron el PHP nativo del sistema
  y el entorno Python `.lab/venv` existente.
- No se usó sudo ni se modificó `php.ini` global o configuración del sistema.
- No se modificó backend, frontend, `sentinel_pull`, protocolo v1,
  `sentinel_remote` ni `ExecutionMode.REAL`.
- No se implementaron cifrado, firma, manifiesto publicable, `ready/` ni
  retención remota.
- No se realizaron commits, push ni operaciones Git destructivas.

## 4. Preflight del host nativo

- Host: WSL Ubuntu 24.04 sobre Windows; usuario no root no privilegiado (identidad y UID omitidos).
- Intérprete: `/usr/bin/php` es enlace simbólico a `/etc/alternatives/php` →
  `/usr/bin/php8.3`; `PHP_BINARY=/usr/bin/php8.3`.
- Versión: **PHP 8.3.6 CLI NTS**; `PHP_OS_FAMILY=Linux`; `PHP_SAPI=cli`.
- Extensiones críticas: `sodium` disponible (`libsodium 1.0.18`), `posix`
  disponible; las ocho primitivas requeridas figuran disponibles.
- Límites base: `disable_functions=''`, `open_basedir=''`, `memory_limit=-1`.
- Python de pruebas: `.lab/venv/bin/python` con `cryptography 50.0.2`; no se
  instalaron paquetes. `/usr/bin/python3` (`3.12.3`) existe para los mocks del
  wrapper.
- `WSLENV` se elimina en `native_php_env()` para que la ejecución nativa no
  herede variables Windows.

## 5. Migración de runners a PHP nativo Linux

- Se añadió `tests/php_native.py` como única vía de resolución del intérprete:
  por defecto `/usr/bin/php`, override explícito mediante
  `BACKUP_SENTINEL_PHP`, rechazo de `os.name != 'posix'`, sufijo `.exe` y rutas
  `/mnt/`, y comprobación de archivo ejecutable. No existe fallback Windows.
- `tests/test_phase1032_php_core.py` se migró a rutas nativas `/tmp`, comandos
  nativos, `AGENT_BIN`, `native_php_env()`, `native_php_command()`, validaciones
  estrictas de modos POSIX, `preexec_fn` para probar `umask` y `php_options`
  para probar `disable_functions`/`open_basedir`.
- `tests/test_phase1032_php_units.py` verifica ahora la identidad real del
  intérprete Linux, ejecuta el runner PHP interno y exige la paridad
  `CanonicalJson` PHP↔Python.
- `tests/test_phase1032_php_core.py` mantiene los fixtures nativos y exige los
  códigos Linux observados (`fixture_mode_not_allowed`, `symlink_rejected`,
  etc.) en lugar de aceptar alternativas de Windows.
- Las pruebas del wrapper con PHP mock (`tests/test_phase1032_wrapper.py`) se
  conservan intactas para inyección de fallos; la integración real se añadió en
  `tests/test_phase1032_wrapper_native.py`.

## 6. Endurecimiento del núcleo PHP

- **`Platform.php`:** `assertPrivateDirectory()` y `assertSecretFile()` rechazan
  symlinks, exigen `posix_geteuid()` en POSIX (si falta falla con
  `platform_permissions_unverified`) y comparan `fileowner()` con el UID
  efectivo; una lectura de propietario fallida o distinta falla cerrado. En
  Windows sin POSIX el modo test mantiene el comportamiento de fixture, pero
  nunca se declara verificación POSIX real.
- **`FileUtil.php`:** `atomicWrite()` crea el temporal bajo `umask(0077)` con
  restauración en `finally`, aplica modo inmediatamente y mantiene escritura
  exclusiva; añadido manejo de carrera en `ensurePrivateDirectory()` cuando otro
  proceso crea el directorio entre la comprobación y `mkdir` (revalida el
  directorio existente en vez de devolver un falso `private_dir_insecure`).
- **`ZipCapture.php`:** las copias temporales privadas se crean bajo
  `umask(0077)` y reciben `chmod(0600)` inmediato.
- **`EventLog.php`:** la apertura en append usa `umask(0077)`, aplica `0600` y
  valida el archivo secreto POSIX antes de escribir.
- **`backup-sentinel-agent.php`:** establece `umask(0077)` tras la guardia CLI.
- **`PathGuard.php`:** las comprobaciones de componentes/ancestros usan
  `@is_link`/`@file_exists` para no emitir warnings de `open_basedir` al recorrer
  prefijos fuera del sandbox (p. ej. `/tmp` cuando el fixture está permitido);
  PHP sigue aplicando `open_basedir` y las rutas existentes mantienen la
  comprobación de `realpath` canónico.
- **`CapabilityProbe.php`:** añade `SODIUM_PRIMITIVES` con las ocho primitivas y
  reporta `sodium_available`, `sodium_library_version`, estado
  `available|unsupported|missing` por primitiva, `publication_crypto_ready=false`
  y la nota de que Sodium solo se sondea y la criptografía de publicación no está
  implementada en 10.3.2.2.
- **`agent/php/tests/run.php`:** añadida la prueba 11 de escritura atómica
  exclusiva, modo privado `0600`, rechazo de destino existente y ausencia de
  temporales parciales.

## 7. Endurecimiento del wrapper POSIX

- `agent/php/bin/run-cron.sh` usa `/usr/bin/php` por defecto y mantiene el
  override `--php=` solo en modo test dentro de `BACKUP_SENTINEL_TEST_ROOT`.
- Rechazo explícito de cualquier override `.exe`/`.EXE` con
  `php_windows_binary_not_allowed` antes de crear lock o ejecutar dump.
- Los binarios aprobados `/usr/bin/php` y `/usr/local/bin/php` pueden ser
  symlinks; cualquier otro override debe ser archivo regular no symlink y
  ejecutable.
- Se añadieron comprobaciones de propietario (`stat -c %u` frente a `id -u`) para
  `private_root`, configuración, lock y sus archivos, work, staging,
  `dump-plan.env` y `database.cnf`, además de las comprobaciones de modo
  `0700`/`0600` existentes.
- El wrapper se ajustó a modo **`0700`** para alinearlo con el diseño; la
  evidencia histórica 10.3.2 registró `755` y no se reescribe.
- `sh -n` pasa y el wrapper se ejecutó con `/usr/bin/php` real y dump simulado
  POSIX en 7 pruebas de integración.

## 8. Defectos encontrados y corregidos durante la validación

- **Carrera en creación de directorios privados:** en tres `prepare` nativos
  concurrentes, un proceso podía ver el directorio ausente, fallar en `mkdir`
  porque otro lo acababa de crear y responder `private_dir_insecure` en vez de
  competir por el lock. Se corrigió `ensurePrivateDirectory()` para revalidar el
  directorio existente tras un `mkdir` fallido; las pruebas concurrentes ahora
  devuelven un ganador y dos `lock_busy`.
- **Warnings de `open_basedir` en ancestros:** `PathGuard` consultaba `/tmp`
  fuera del sandbox al comprobar symlinks ancestrales y PHP emitía warnings que
  contaminaban la salida estructurada. Se suprimieron los warnings en las
  comprobaciones de prefijos inaccesibles sin desactivar `open_basedir`.
- **Prueba Sodium incorrecta:** `sodium_crypto_secretstream_xchacha20poly1305_init_pull()`
  devuelve el estado directamente, no un array; se corrigió el fixture aislado.
- **Fixture de lock obsoleto:** el directorio padre `state` se creaba con modo
  por defecto al usar `mkdir(parents=True, mode=...)`; se creó explícitamente con
  `0700` antes del lock para probar el caso correcto.
- **Modo del wrapper:** se cambió de `755` a `0700` y se añadió una prueba que
  verifica el modo.

## 9. Pruebas ejecutadas y resultados

Comando ejecutado:

```bash
.lab/venv/bin/python -m pytest -q \
  tests/test_phase1032_php_core.py \
  tests/test_phase1032_php_units.py \
  tests/test_phase1032_php_native.py \
  tests/test_phase1032_wrapper.py \
  tests/test_phase1032_wrapper_native.py
```

Resultado: **61 passed** en 6.18 s.

| Suite | Pruebas | Resultado |
|---|---:|---|
| `tests/test_phase1032_php_core.py` | 20 | passed |
| `tests/test_phase1032_php_units.py` | 3 | passed |
| `tests/test_phase1032_php_native.py` | 22 | passed |
| `tests/test_phase1032_wrapper.py` | 9 | passed (PHP mock) |
| `tests/test_phase1032_wrapper_native.py` | 7 | passed (PHP nativo `/usr/bin/php`) |
| **Total** | **61** | **passed** |

Verificaciones complementarias:

| Verificación | Resultado |
|---|---|
| `/usr/bin/php agent/php/tests/run.php` | **11 tests, 0 failures** |
| `/usr/bin/php -l` sobre 32 archivos `.php` de `agent/php/` | sin errores de sintaxis |
| `sh -n agent/php/bin/run-cron.sh` | OK |
| Modo de `agent/php/bin/run-cron.sh` | `0700` |
| Búsqueda de funciones de proceso en `agent/php/**/*.php` | sin coincidencias |
| Escaneo estático de sintaxis/API posterior a PHP 8.2 | aprobado (solo estático) |
| Prueba de propietario con `/root` | ejecutada, no omitida |
| `RESOURCE-HOLD` | presente y activo |

## 10. Resultados POSIX, permisos y seguridad

- Configuración en modo `0644`/`0666` rechazada con `config_file_insecure` incluso
  con `BACKUP_SENTINEL_TEST_MODE=1` en Linux.
- Directorio privado `0755` rechazado con `private_dir_insecure`; opciones,
  inventario y auditoría `0644` rechazados con `secret_file_insecure`/
  `inventory_file_insecure`.
- Directorio `/root` (`0700`, UID distinto) rechazado con
  `private_dir_insecure`; la comprobación de propietario falla cerrada.
- Con `umask(0000)` heredado, todos los directorios propios quedan `0700` y todos
  los archivos privados `0600`; no se crea `ready/`.
- Symlinks de archivo, de directorio, de raíz de origen y en
  `allowed_directories` son rechazados; FIFO, socket Unix y nombres con control
  o barra invertida fallan cerrado.
- Hosting restringido: con `disable_functions=proc_open,exec,shell_exec,system,passthru`,
  `open_basedir=REPO:fixture.root` y `memory_limit=128M`, el probe reporta las
  funciones prohibidas como `unsupported` y `run --type=FILES` completa con
  verificación.
- `Platform` y `run-cron.sh` validan propietario y modo; no se probó una
  configuración propiedad de otro UID dentro de un `private_root` propio porque
  requeriría privilegios no autorizados.

## 11. Resultados de archivos, base de datos e integridad

- Captura FILES/FULL determinista, árbol vacío, exclusiones y detección de
  cambios se mantienen aprobados.
- Hardlinks: política documentada y probada; cada ruta regular se archiva como
  copia independiente, sin deduplicación por inodo, y ambas entradas del ZIP y
  del índice comparten SHA-256. Un enlace duro externo no se detecta como tal y
  permanece como limitación conocida en el diseño §14.3.
- Wrapper nativo FULL y DATABASE basic completan con `/usr/bin/php` real y dump
  simulado POSIX; los argumentos SQL son los esperados, sin `--force`, sin
  contraseña en argv/salida y con artefactos privados `0600`.
- Fallo de dump y marcador ausente ejecutan `fail` y `cleanup` nativos, dejan
  estado `failed`, eliminan work/staging parcial, liberan el lock y no filtran
  stderr sensible.
- Concurrencia nativa: 3 `prepare` simultáneos → 1 ganador y 2 `lock_busy`; un
  solo job; lock con el `job_id` del ganador.
- `finalize` duplicado → `state_conflict` conservando lock; lock obsoleto no se
  toca y bloquea con `lock_busy`.
- Desincronización metadata/estado → `metadata_invalid`; dump truncado →
  `dump_size_invalid` sin `database.sql` ni metadata; cleanup con symlink →
  `cleanup_refused_symlink` conservando lock, work y objetivo.
- Wrapper mantiene el lock durante el dump: un `prepare` nativo concurrente
  devuelve `lock_busy`; al liberar el dump, el wrapper finaliza, limpia y libera
  el lock.

## 12. Capacidades Sodium, PHP 8.2 y hosting

- Probe nativo: `sodium_available=true`, `sodium_library_version=1.0.18`, las 8
  primitivas requeridas `available`, `publication_crypto_ready=false`, nota de
  que la criptografía de publicación no se implementa en 10.3.2.2.
- Prueba aislada en memoria: secretstream XChaCha20-Poly1305, `crypto_box_seal`
  y Ed25519 detached round-trip; una firma sobre datos alterados es rechazada.
  Esta prueba **no** implementa ni simula el protocolo de publicación de 10.3.3.
- PHP 8.2: no hay runtime PHP 8.2 autorizado en el host; solo se ejecutó el
  escaneo estático de sintaxis/API posterior a 8.2, que no encontró usos.
  `PHP 8.2 RUNTIME COMPATIBILITY` queda **PENDING**.
- NEUBOX: sin acceso ni credenciales; no se validaron Cron real, cPanel,
  permisos del hosting ni `mariadb-dump` real. Compatibilidad **NO-ESTABLECIDA**.
- MariaDB: permaneció detenido; el dump del wrapper es un script POSIX simulado.
  La restauración SQL real queda para 10.3.4 bajo autorización.

## 13. Documentación actualizada

- Nuevo: `docs/testing/phase-10.3.2.2-test-matrix.md`, con la evidencia,
  desglose por suites y estados por caso.
- Nuevo: `docs/releases/phase-10.3.2.2-report.md` (este informe).
- Actualizado: `docs/architecture/neubox-php-agent-design.md`:
  - §14.3 explicita la política de hardlinks (no se rechazan; copia independiente
    por ruta; limitación de enlace externo).
  - Nueva subfase §20 `10.3.2.2 — Validación nativa Linux y endurecimiento POSIX`.
- Preservados sin modificar: `docs/testing/phase-10.3.2-test-matrix.md`,
  `docs/releases/phase-10.3.2-report.md` y el resto de documentación histórica.

## 14. Archivos creados y modificados

Nuevos (sin trackear):

- `tests/php_native.py`
- `tests/test_phase1032_php_native.py`
- `tests/test_phase1032_wrapper_native.py`
- `docs/testing/phase-10.3.2.2-test-matrix.md`
- `docs/releases/phase-10.3.2.2-report.md`

Modificados (artefactos de 10.3.2/10.3.2.2 aún sin trackear):

- `agent/php/src/Support/Platform.php`
- `agent/php/src/Support/FileUtil.php`
- `agent/php/src/Support/PathGuard.php`
- `agent/php/src/Files/ZipCapture.php`
- `agent/php/src/Audit/EventLog.php`
- `agent/php/src/Capability/CapabilityProbe.php`
- `agent/php/bin/backup-sentinel-agent.php`
- `agent/php/bin/run-cron.sh` (contenido y modo `0700`)
- `agent/php/tests/run.php` (prueba 11)
- `tests/test_phase1032_php_core.py` (migración nativa)
- `tests/test_phase1032_php_units.py` (identidad/runner/paridad nativa)
- `docs/architecture/neubox-php-agent-design.md`

No modificados: `tests/test_phase1032_wrapper.py`, documentación histórica,
backend, frontend, agente Python, `sentinel_pull`, protocolo v1 y archivos
trackeados. Los probes temporales de `.lab` usados durante el preflight fueron
eliminados.

## 15. Estado Git y trazabilidad

| Momento | Estado |
|---|---|
| Antes | `main`, `HEAD=b9460cc`; artefactos de 10.1/10.2/10.3/10.3.2 sin trackear; `RESOURCE-HOLD` activo |
| Después | Mismo `HEAD=b9460cc`; nuevos artefactos 10.3.2.2 sin trackear; sin cambios en archivos trackeados |
| `git diff --stat` | Sin salida |
| Commit / push | No realizados |
| `RESOURCE-HOLD` | Presente; no modificado |

Los artefactos previos sin trackear (scripts, documentos, `typescript`,
`frontend/tsconfig.tsbuildinfo`, etc.) no fueron modificados.

## 16. Bloqueos y riesgos residuales

- **PHP 8.2 runtime:** no disponible en host autorizado; solo existe evidencia
  estática. No se declara compatibilidad runtime con PHP 8.2.
- **NEUBOX:** sin piloto ni acceso; Cron real, cPanel, cuotas, permisos del
  hosting y compatibilidad de PHP 8.2 siguen **NO-ESTABLECIDOS**.
- **MariaDB real:** sin servidor; dump simulado, vistas/triggers/rutinas/eventos,
  privilegios y restauración real no validados.
- **Criptografía/publicación:** Sodium disponible y probado de forma aislada, pero
  SecretStream/KeyEnvelope/Signer, manifiesto publicable, firma, `ready/`, FTPS y
  retención remota pertenecen a 10.3.3 y no se implementaron.
- **Hardlinks:** enlaces duros externos no se detectan como tales; política
  documentada y aceptada como limitación conocida.
- **Hosting restringido:** `disable_functions` y `open_basedir` se probaron en
  local con PHP 8.3; el comportamiento exacto de PHP 8.2 de NEUBOX debe
  verificarse en piloto autorizado.
- **Producción:** **NO-GO** hasta completar validación runtime 8.2/hosting,
  restauración, custodia, RTO/RPO y aceptación formal.

## 17. Criterios de parada cumplidos

- Se ejecutó solo el alcance 10.3.2.2; no se inició 10.3.3.
- Se mantuvieron `RESOURCE-HOLD`, MariaDB detenido, sin Docker, sin NEUBOX y sin
  instalación de dependencias.
- No se declaró compatibilidad de producción ni de PHP 8.2.
- No se escribió en `ready/`, no se cifró, no se firmó y no se publicó nada.
- No se realizaron commits ni cambios en archivos trackeados.

## 18. Veredicto y recomendación

- **NATIVE LINUX PHP 8.3 CORE VALIDATION — PASS**
- **PHP 8.2 RUNTIME COMPATIBILITY — PENDING**
- **NEUBOX HOSTING COMPATIBILITY — NO-ESTABLISHED**
- **PRODUCTION — NO-GO**

Se recomienda cerrar 10.3.2.2 con este veredicto y **no avanzar a 10.3.3** hasta
contar con autorización expresa y un gate que confirme Sodium/interoperabilidad y
un host PHP 8.2/POSIX autorizado para ejecutar la validación de runtime. Cualquier
paso posterior debe seguir sin datos reales ni conexiones a NEUBOX.

## Referencias

- [Diseño del agente PHP](../architecture/neubox-php-agent-design.md)
- [Matriz de pruebas 10.3.2.2](../testing/phase-10.3.2.2-test-matrix.md)
- [Matriz de pruebas 10.3.2](../testing/phase-10.3.2-test-matrix.md)
- [Informe 10.3.2](phase-10.3.2-report.md)
- [Informe 10.3.1](phase-10.3.1-report.md)
- [Plan 10.3 histórico](phase-10.3-adaptation-plan.md)
- [Informe final 10.2](phase-10.2-report.md)
