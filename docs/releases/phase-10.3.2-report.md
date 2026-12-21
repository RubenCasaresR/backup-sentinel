# Informe final — Fase 10.3.2

- Fecha: 2026-12-17
- Base Git: `b9460cc` (`feat: complete database and integral disaster recovery engines`)
- Alcance: **núcleo PHP privado en staging local, sin publicación ni conexión a NEUBOX**
- Veredicto: **IMPLEMENTATION COMPLETE — RUNTIME VALIDATION BLOCKED — PRODUCTION NO-GO**
- Restricción: `RESOURCE-HOLD` activo; sin NEUBOX real, credenciales, datos reales, Docker ni MariaDB local.

## 1. Resumen ejecutivo

Se implementó el núcleo privado del agente PHP CLI de 10.3.2 en `agent/php/` y
se añadieron pruebas sintéticas en `tests/test_phase1032_php_core.py`,
`tests/test_phase1032_wrapper.py` y `tests/test_phase1032_php_units.py`. La
suite específica de la fase pasa con **31 passed**; el runner PHP interno pasa
con **10 tests, 0 failures**, el lint de todos los PHP no reporta errores y el
wrapper POSIX pasa `sh -n` y una búsqueda estática de funciones de proceso
prohibidas.

La validación completa de runtime sigue **bloqueada** porque el único PHP local
es **8.5.1 ZTS Windows**, no existe PHP en WSL, faltan las extensiones `sodium`
y `posix`, no se dispone de PHP 8.2/POSIX de NEUBOX y no se iniciaron MariaDB ni
Docker. Por ello no se declara compatibilidad de producción ni se inicia
10.3.3. El veredicto es:

**IMPLEMENTATION COMPLETE — RUNTIME VALIDATION BLOCKED — PRODUCTION NO-GO**

## 2. Alcance implementado

- **CLI:** `probe`, `prepare`, `run`, `finalize`, `fail`, `verify` y `cleanup`
  con opciones `--key=value`, códigos de salida documentados, errores JSON
  sanitizados y guardia `PHP_SAPI=cli`.
- **Configuración:** carga estricta del perfil
  `backup-sentinel-neubox-config/1`; campos cerrados, IDs, límites, JSON sin
  duplicados, rutas canónicas, secretos `0600`, rechazo de webroots/symlinks y
  solapes entre `private_root`, `transfer_root`, `source_root`, `web_roots` y
  directorios permitidos.
- **Capability probe:** reporte local saneado de PHP/SAPI, extensiones,
  funciones y espacio libre, sin declarar compatibilidad con NEUBOX.
- **Staging y lock:** `JobStore` con estados `prepared`, `files_captured`,
  `dump_pending`, `capture_complete_private`, `failed`; lock atómico por
  `mkdir 0700`, token retenido durante el ciclo y rollback de directorios si
  falla la preparación.
- **Archivos:** `SourcePlanner` + `ZipCapture` con allowlist, exclusiones,
  límites, rechazo de symlinks/especiales antes de exclusiones, copia privada,
  detección de cambios, ZIP validado con `CHECKCONS` y soporte de árbol vacío
  mediante ZIP vacío válido.
- **Base de datos:** `InventoryCoverage`, `DumpPlan` y `DumpResult` con
  perfiles `mariadb-dump-basic-v1` / `mariadb-dump-full-v1`, opciones SQL
  privadas, validación estricta de exit/job/stderr/tamaño/marcador final/hash,
  cobertura de objetos fail-closed y wrapper POSIX de dos fases
  `agent/php/bin/run-cron.sh` (modo 755).
- **Presupuesto de espacio:** `StorageBudget` con margen mínimo de 16 MiB y
  verificación conservadora para FILES, DATABASE y FULL antes de crear staging.
- **Metadatos privados:** `PrivateMetadata` y `CaptureVerifier` producen y
  validan `private-metadata.json` con máximo estado
  `capture_complete_private`, `publishable=false`, `encrypted=false` y
  `signed=false`; no se escribe `ready/`, no se firma, no se cifra y no se
  simula criptografía. `CaptureVerifier` vincula el hash/tamaño/payload de
  metadata con `state.json`.
- **Documentación:** diseño corregido en
  `docs/architecture/neubox-php-agent-design.md`; nueva matriz ejecutada
  `docs/testing/phase-10.3.2-test-matrix.md`; este informe.

## 3. Correcciones de diseño y decisiones cerradas

- **Marcador de dump:** solo se acepta la línea final exacta
  `-- Dump completed on YYYY-MM-DD HH:MM:SS` seguida de `\n`; un marcador
  presente con exit code distinto de cero se rechaza con `dump_exit_nonzero`.
  El dump debe pertenecer al job activo y superar límites de tamaño; un dump
  truncado o sin marcador falla con `dump_marker_invalid` en PHP o
  `dump_validation_failed` en el wrapper.
- **Metadata privada, no manifiesto publicable:** en 10.3.2 no existe manifiesto
  publicable ni firma; el único artefacto de metadata es privado y no
  publicable. La criptografía, firma y publicación quedan para 10.3.3.
- **Cobertura de BD fail-closed:** en producción no se acredita cobertura sin
  inventario verificado (`database_inventory_unverified`). En fixture el
  inventario debe declarar `visibility_complete=true` y coincidir con los
  objetos esperados; no se omiten vistas, triggers, rutinas, eventos ni tablas
  no transaccionales en silencio.
- **Lock y cleanup:** el lock no se rompe automáticamente; `finalize`, `fail` y
  `cleanup` exigen job y token; `cleanup` de un job activo devuelve conflicto y
  conserva lock y trabajo.
- **Seguridad de rutas:** se rechazan solapes de webroots/raíces y directorios
  permitidos solapados; `SourcePlanner` rechaza symlinks y archivos especiales
  antes de aplicar exclusiones.
- **Presupuesto de espacio:** la comprobación es conservadora y previa a la
  captura; existe un test unitario para `insufficient_space`. La prueba de
  disco lleno real en PHP 8.2/POSIX queda bloqueada.

## 4. Archivos creados y modificados

Creados (sin trackear):

- `agent/php/bin/backup-sentinel-agent.php`
- `agent/php/bin/run-cron.sh` (modo 755)
- `agent/php/config/agent.example.json` (ficticio, no ejecutable sin adaptación)
- `agent/php/src/bootstrap.php`
- `agent/php/src/Audit/EventLog.php`
- `agent/php/src/Capability/CapabilityProbe.php`
- `agent/php/src/Cli/Application.php`
- `agent/php/src/Config/{AgentConfig,ConfigLoader,DatabaseOptions,DatabaseSettings,SecretFile}.php`
- `agent/php/src/Database/{DumpPlan,DumpResult,InventoryCoverage}.php`
- `agent/php/src/Files/{SourcePlanner,ZipCapture}.php`
- `agent/php/src/Metadata/{CaptureVerifier,PrivateMetadata}.php`
- `agent/php/src/State/JobStore.php`
- `agent/php/src/Support/{AgentError,CanonicalJson,Clock,ExitCode,FileUtil,JsonObject,PathGuard,Platform,StorageBudget,StrictJson,Utf8,Uuid}.php`
- `agent/php/tests/canonical_stream.php`
- `agent/php/tests/run.php`
- `tests/test_phase1032_php_core.py`
- `tests/test_phase1032_wrapper.py`
- `tests/test_phase1032_php_units.py`
- `docs/testing/phase-10.3.2-test-matrix.md`
- `docs/releases/phase-10.3.2-report.md` (este informe)

Modificaciones funcionales relevantes dentro de los archivos anteriores:

- `ConfigLoader`: rechazo de solapes de `allowed_directories` y de raíces web;
  validación estricta de perfil, secretos y rutas.
- `ZipCapture`: conserva warnings de cambios previos, compara tamaño posterior
  contra el plan y genera ZIP vacío válido cuando el árbol está vacío.
- `JobStore`: rollback de directorios creados si falla la preparación.
- `Application`: rollback de SQL/metadata si falla `finalize`; integración de
  `StorageBudget`; limpieza y transiciones verificadas.
- `CaptureVerifier`: validación de hash/tamaño/payload de metadata frente a
  `state.json`, además de ZIP/SQL/miembros.
- `SourcePlanner`: rechazo previo de symlinks/especiales y orden de exclusiones.

No se modificaron archivos trackeados ni se tocaron backend, frontend,
`sentinel_pull`, protocolo v1, `sentinel_remote` o documentación histórica de
fases anteriores.

## 5. Pruebas y verificaciones ejecutadas

Comando principal (desde WSL Ubuntu 24.04):

```bash
.lab/venv/bin/python -m pytest -q \
  tests/test_phase1032_php_core.py \
  tests/test_phase1032_wrapper.py \
  tests/test_phase1032_php_units.py
```

Resultado: **31 passed** en ~20 s.

Desglose:

| Archivo | Pruebas | Resultado | Cobertura principal |
|---|---:|---|---|
| `tests/test_phase1032_php_core.py` | 20 | passed | probe, configuración, FILES/empty/tamper, lock, límites, SQL fixture/full, marcador, inventario, run, cleanup, symlink, perfiles fail-closed |
| `tests/test_phase1032_wrapper.py` | 9 | passed | éxito FULL/basic, argumentos SQL, fallos de dump/finalize/cleanup, marcador ausente, límite de tamaño, lock busy, modos/opciones inválidas, binario fuera de test root |
| `tests/test_phase1032_php_units.py` | 2 | passed | runner PHP interno y paridad CanonicalJson PHP↔Python |

Runner PHP `agent/php/tests/run.php`: **10 tests, 0 failures**, incluyendo
canonicalización, JSON estricto, modos, opciones SQL, marcador, captura
determinista, árbol vacío, cambios, límites, presupuesto de espacio y
producción DB fail-closed.

Verificaciones estáticas:

| Verificación | Resultado |
|---|---|
| `php -l` sobre todos los `.php` de `agent/php/` | sin errores de sintaxis |
| `sh -n agent/php/bin/run-cron.sh` | OK |
| Grep de `exec`, `proc_open`, `shell_exec`, `system`, `passthru` en `agent/php/{src,bin,tests}` | sin coincidencias |
| Modo de `run-cron.sh` | `755` |
| Avisos SNMP/MIB de PHP Windows | filtrados en helpers de prueba; no afectan JSON del agente |

No se ejecutó la suite completa del repositorio ni pruebas de frontend/backend;
no se modificó código funcional de esas áreas. La validación de 10.3.2 se limita
a las pruebas anteriores y a las comprobaciones estáticas indicadas.

### Limitaciones de ejecución local

- PHP local: **8.5.1 CLI ZTS x64 Windows** (`/mnt/d/php/php.exe`); WSL no tiene
  binario PHP. No se validó PHP 8.2 de NEUBOX.
- `sodium` y `posix` ausentes; no se validaron AEAD/firmas ni permisos POSIX
  reales.
- `BACKUP_SENTINEL_TEST_MODE=1` se propaga mediante `WSLENV`; en Windows el
  test mode permite fixture y no sustituye una validación de permisos reales.
- Symlinks WSL observados como especiales por PHP Windows: las pruebas aceptan
  `symlink_rejected` o `special_file_rejected`; ambos fallan en cerrado.
- No se iniciaron Docker, MariaDB, XAMPP ni servicios de red; no se instalaron
  paquetes.

## 6. Estado Git

| Momento | Estado |
|---|---|
| Antes | `main`, `HEAD=b9460cc`; artefactos de 10.1/10.2 sin trackear; `RESOURCE-HOLD` activo |
| Después | Mismo `HEAD`; `agent/php/`, pruebas 10.3.2 y documentos nuevos sin trackear; sin cambios en archivos trackeados |
| Commit / push | No realizados |
| `git diff --stat` | Sin salida (no hay cambios en tracked) |

Los artefactos previos sin trackear (`agent/bin/neubox-diagnose.php`,
`scripts/neubox_ftps_check.py`, `tests/test_phase102_hosting_tools.py`,
documentos 10.1/10.2, `typescript`, `frontend/tsconfig.tsbuildinfo`, etc.) no
fueron modificados.

## 7. Bloqueos, riesgos y estado de producción

- **Bloqueante de runtime:** imposible validar PHP 8.2/POSIX real, permisos
  `0600`/`0700` reales, `disable_functions`/`open_basedir`, wrapper sin PHP WSL
  y compatibilidad de Cron de NEUBOX en este host.
- **Sodium ausente:** la publicación cifrada/firmada de 10.3.3 no puede
  implementarse ni validarse; 10.3.2 no la simula.
- **Sin MariaDB real:** el wrapper y el dump se probaron con mocks/fixtures;
  vistas, triggers, rutinas, eventos, privilegios y restauración real quedan
  para 10.3.4 bajo autorización.
- **Sin piloto NEUBOX:** no se contactó el hosting ni se usaron credenciales o
  datos reales. La compatibilidad de NEUBOX sigue **NO-ESTABLECIDA**.
- **Producción:** **NO-GO** hasta completar validación real, restauración,
  custodia, RTO/RPO y aceptación formal.

## 8. Confirmaciones de restricciones

- `RESOURCE-HOLD` presente y activo; no se eliminó ni modificó.
- Docker no se inició ni se usó; MariaDB no se inició.
- No se contactó NEUBOX, no se abrió cPanel, no se usó FTPS real y no se usaron
  credenciales, archivos, bases ni respaldos reales.
- No se instalaron paquetes ni dependencias del sistema.
- No se habilitó `ExecutionMode.REAL` ni se modificaron backend, frontend o
  agente Python.
- No se creó commit ni push.
- No se implementaron cifrado, firma, publicación, `ready/` ni retención remota.

## 9. Recomendación

Cerrar 10.3.2 con el veredicto indicado y **no avanzar a 10.3.3** hasta resolver
los gates de Sodium/interoperabilidad y obtener un host PHP 8.2/POSIX autorizado
para ejecutar la validación de runtime. Cualquier paso posterior requiere
autorización expresa, sin usar datos reales ni conectar con NEUBOX.

## Referencias

- [Diseño del agente PHP](../architecture/neubox-php-agent-design.md)
- [Matriz de pruebas 10.3.2](../testing/phase-10.3.2-test-matrix.md)
- [Matriz de diseño 10.3.1](../testing/phase-10.3.1-test-matrix.md)
- [Informe 10.3.1](phase-10.3.1-report.md)
- [Plan 10.3 histórico](phase-10.3-adaptation-plan.md)
- [Informe final 10.2](phase-10.2-report.md)
