# Informe final — Fase 10.3.3.3

- Fecha: 2026-12-18
- Base Git: `ce9e8c0` (`feat(agent): add NEUBOX PHP agent core and native validation`, `main`)
- Alcance: motor de publicación segura local (`SecurePublisher`), comando `publish`, estado `published`, publicación atómica por rename en laboratorio, presupuesto de publicación, verificación/limpieza de destinos publicados, pruebas y documentación
- Restricción: `RESOURCE-HOLD` activo; sin NEUBOX, FTPS real, MariaDB, Docker, XAMPP, credenciales, datos reales, claves persistentes, instalación de paquetes, sudo, `ExecutionMode.REAL`, protocolo v1, backend/frontend ni publicación fuera de un directorio temporal de laboratorio
- Estado: **SECURE PUBLICATION OFFLINE VALIDATION — PASS; ATOMIC PUBLICATION — PASS; PUBLISHED PACKAGE VERIFICATION — PASS; PHP 8.2 RUNTIME COMPATIBILITY — PENDING; NEUBOX DEPLOYMENT — NO-GO; PRODUCTION — NO-GO**

## 1. Resumen ejecutivo

Se implementó y validó el motor de publicación segura de la Fase 10.3.3.3 para
el agente PHP. El nuevo `SecurePublisher` recibe el paquete cifrado y firmado
en `staging/<backup_id>/sealed/`, vuelve a verificar la captura privada, el
manifiesto, la firma, hashes, tamaños, entradas y permisos, construye un
candidato privado, verifica el candidato y lo promueve con un único `rename()`
de directorio al mismo filesystem hacia `ready/<backup_id>/`. La publicación
solo se permite en un `transfer_root` temporal de laboratorio con
`runtime_profile=fixture` y modo de prueba explícito; el backend se identifica
como `shared_directory_lab`.

El comando `publish` transiciona `sealed_private` → `published`, conserva el
lock hasta `cleanup` y registra el evento sanitizado `job.published`. Los
comandos `verify` y `cleanup` aceptan el estado `published` y verifican también
el destino publicado. Una colisión incompatible se conserva y devuelve
`publish_target_exists` (salida 7); un destino válido equivalente es idempotente
y devuelve `already_published=true`.

La verificación final ejecutó **99 pruebas Python: 99 aprobadas, 0 fallidas**
(incluidas **24 pruebas nuevas de publicación**), y el runner PHP nativo
**15 pruebas, 0 fallos**. `ruff check`, `pip check`, `compileall`, `php -l` y
`sh -n` pasaron. No se publicó fuera de `/tmp`/`/dev/shm` de laboratorio, no se
usó NEUBOX/FTPS/MariaDB/Docker, no se instalaron paquetes y no se hizo commit ni
staging.

La evidencia permite declarar **SECURE PUBLICATION OFFLINE VALIDATION — PASS**,
**ATOMIC PUBLICATION — PASS** y **PUBLISHED PACKAGE VERIFICATION — PASS**. No
autoriza declarar compatibilidad PHP 8.2/NEUBOX ni publicación de producción:
**PHP 8.2 RUNTIME COMPATIBILITY — PENDING**, **NEUBOX DEPLOYMENT — NO-GO**,
**PRODUCTION — NO-GO**.

## 2. Objetivo y alcance

Objetivos de la fase:

1. Implementar un publicador seguro que valide el paquete sellado antes de
   publicar y rechace paquetes incompletos, alterados, inválidos o inseguros.
2. Publicar de forma atómica e idempotente en `ready/<backup_id>/` dentro de un
   destino temporal de laboratorio, sin visibilidad parcial ni sobrescritura.
3. Integrar `publish` en el CLI, añadir el estado `published`, auditoría
   `job.published` y ampliar `verify`/`cleanup` al destino publicado.
4. Controlar espacio y rechazar cross-device antes de crear `ready/`.
5. Probar los 20 casos obligatorios, concurrencia, gate de laboratorio,
   manipulación del destino y ciclo de vida; documentar seguridad, matriz e
   informe.

Fuera de alcance, no implementado ni simulado:

- backend `SharedDirectory` de producción, `FtpsUpload.php`, subida FTPS real,
  servidor FTP, retención/borrado remoto, publicación en NEUBOX;
- `sentinel_neubox/worker.py`, descarga FTPS, journal anti-replay, ACK firmado,
  ingesta en backend, restauración real de ZIP/SQL/MariaDB, custodia de claves,
  KMS/HSM, rotación y piloto NEUBOX;
- cualquier publicación en `runtime_profile=production` o fuera de un
  `transfer_root` temporal autorizado.

## 3. Restricciones respetadas

- `RESOURCE-HOLD` permanece activo en `.lab/phase21/RESOURCE-HOLD`; no se
  modificó ni eliminó.
- No se inició Docker, MariaDB, XAMPP ni ningún servicio; MariaDB se comprobó
  como `inactive` y no se contactó NEUBOX, cPanel ni FTPS real.
- No se usaron credenciales, archivos, bases de datos, respaldos, correos ni
  datos reales. Las claves y plaintexts fueron efímeros y sintéticos; los
  destinos de publicación fueron `/tmp` y `/dev/shm` de WSL.
- No se instalaron ni actualizaron paquetes; `pip check` devolvió `No broken
  requirements found.` y se usó el `.lab/venv` existente con PyNaCl 1.6.2.
- No se alteraron `frontend/`, `backend/`, `sentinel_pull/`, `sentinel_remote/`,
  `agent/lib/`, protocolo v1, `ExecutionMode.REAL` ni `RESOURCE-HOLD`.
- No se ejecutaron commits, push, `git add`, amend, reset, clean ni operaciones
  Git destructivas; `git diff --cached` está vacío y `HEAD` sigue en `ce9e8c0`.
- Los temporales `/tmp/bs1032_*`, `/tmp/bs1033_*`, `/dev/shm/bs1033_*` y los
  `__pycache__` propios se eliminaron al cierre.
- No se ejecutaron benchmarks ni pruebas de carga.

## 4. Resultado técnico

### 4.1 Backend local y gate de laboratorio

- Backend único: `shared_directory_lab` (`SecurePublisher::BACKEND`).
- `assertLabEnvironment()` exige `runtime_profile=fixture`, modo de prueba
  explícito (`Platform::testMode()`), POSIX, `transfer_root` real `0700`, sin
  symlinks, con propietario válido y dentro de `sys_get_temp_dir()` real o
  `/dev/shm` real. `/dev/shm` se añadió solo para poder probar el rechazo
  cross-device frente a `/tmp`; no es un destino de producción.
- Errores de gate: `publication_test_only` (salida 5),
  `publication_path_invalid` (salida 3); la falta de modo de prueba produce
  `fixture_mode_not_allowed` (salida 3) antes de publicar.
- No hay campo de configuración que seleccione backend ni bypass del gate.

### 4.2 Validación, candidato y atomicidad

- `publish` exige lock propio, tipo coincidente, estado `sealed_private` (o
  `published` para la ruta idempotente del CLI) y verifica la captura con
  `CaptureVerifier`, incluido el resumen sellado persistido.
- Verifica las entradas exactas del paquete sellado: `manifest.json`,
  `manifest.sig` y los artefactos cifrados del tipo; rechaza nombres inválidos,
  symlinks, archivos especiales, permisos inseguros, hardlinks
  (`hardlink_rejected`, salida 5), entradas extra y manifiestos/firmas
  inválidos.
- Comprueba presupuesto (`packageBytes + 1048576`) contra `transfer_root` y
  mismo filesystem `stagingRoot`/`transferRoot` antes de crear `ready/`.
- Copia cada entrada a un candidato oculto
  `staging/<backup_id>/.publishing.<backup_id>.<hex>/` con modo `0700`, apertura
  exclusiva, `umask(0077)`, modo `0600`, streaming de 64 KiB, verificación de
  `fstat`/`lstat`, tamaño y SHA-256, `fflush` y `fsync` si está disponible.
- Reinspecciona el candidato y ejecuta `PackageVerifier` sobre él; compara el
  resumen con el sellado persistido antes de promover.
- `ready/` se crea con `ensurePrivateDirectory` **después** de verificar el
  candidato, por lo que los fallos de copia/verificación previos no crean
  `ready/`. Después se repite la comprobación de filesystem entre candidato y
  `ready/`.
- Un único `rename(candidate, target)` en el mismo filesystem hace visibles
  todas las entradas juntas; no existe `.part` ni visibilidad parcial en
  `ready/<backup_id>/`. El destino se verifica de nuevo tras el rename.
- Limitaciones documentadas: PHP estándar no ofrece `RENAME_NOREPLACE`; el
  código comprueba el destino antes y después del rename y reconcilia destinos
  válidos, pero queda una ventana TOCTOU residual frente a un atacante con el
  mismo UID. No se hace `fsync` del directorio padre, por lo que la evidencia es
  de visibilidad atómica en ejecución normal, no de durabilidad ante corte de
  energía.

### 4.3 Colisiones, idempotencia y concurrencia

- Destino existente incompatible, inválido o symlink: se conserva sin modificar
  y se devuelve `publish_target_exists` (salida 7). El test de colisión comprueba
  que se mantienen inodo, contenido y entrada extra.
- Destino existente válido equivalente al resumen sellado: reconciliación y
  `already_published=true` sin tocar el destino.
- Estado ya `published` en el CLI: `verifyPublished` comprueba resumen
  persistido, `ready/`, permisos y paquete, registra `job.published` con
  `already_published=true` y devuelve el resumen persistido.
- Concurrencia: tres helpers pausados antes de promover produjeron exactamente
  un `already_published=false` y dos `true`; después cuatro CLI concurrentes del
  mismo job/token convergieron en `published` con `already_published=true`, sin
  corrupción y con cuatro eventos de auditoría. El destino es el árbitro
  atómico; el lock propio impide que otro trabajo tome el lock. Los helpers
  directos no transicionan estado ni auditan.
- Si el CLI encuentra `state_conflict` al transicionar porque otro proceso ya
  publicó, recarga el estado, verifica el destino y devuelve el resultado
  idempotente sin corromper el estado.

### 4.4 Estado, CLI, auditoría y limpieza

- Nuevo estado `JobStore::STATE_PUBLISHED='published'`; transición
  `sealed_private` → `published` con resumen `publication`.
- Comando `publish --config= --job= --token=`; no libera el lock. Errores de
  token: `lock_not_owned` (salida 4); estado no publicable: `state_conflict`
  (salida 7); tras `cleanup` sin lock: `lock_missing` (salida 5).
- Resumen `publication`: `verified`, `backend="shared_directory_lab"`,
  `publication_dir="ready/<job_id>"`, `backup_id`, `sequence_number`,
  `manifest_sha256`, `signature_sha256`, `artifacts` reducidos
  (`name`, `ciphertext_size_bytes`, `ciphertext_sha256`), `published_at`,
  `encrypted=true`, `signed=true`.
- Salida de `publish`: incluye `state="published"`, `already_published`,
  `publication`, `sealed`, `metadata`, `files`, `database`,
  `publishable=false`, `encrypted=true`, `signed=true`; sin plaintext, claves,
  contraseñas ni rutas privadas.
- Auditoría `job.published`: `job_id`, `type`, `already_published`,
  `sequence_number`, número de artefactos, `manifest_sha256`, `backend`; sin
  secretos ni contenido.
- `verify` acepta `capture_complete_private`, `sealed_private` y `published`; en
  `published` devuelve `verification.capture_state="published"` y
  `verification.publication.verified=true`.
- `cleanup` acepta `capture_complete_private`, `sealed_private`, `published` y
  `failed`; en `published` verifica captura, paquete sellado y destino
  publicado antes de borrar. Conserva staging, `sealed/` y `ready/<job>/`,
  elimina solo `work/<job>/`, actualiza estado y libera el lock. Un destino
  manipulado o con permisos incorrectos bloquea `verify` y `cleanup` sin
  liberar el lock.

### 4.5 Presupuesto de publicación

- `StorageBudget::PUBLICATION_BUFFER_BYTES=1048576`.
- `requiredPublicationBytes(packageBytes)` suma el tamaño exacto del paquete
  verificado (manifiesto, firma y artefactos cifrados) más 1 MiB; satura a
  `PHP_INT_MAX`, rechaza negativos y se prueba en el runner PHP.
- `assertPublicationAvailable()` usa `disk_free_space(transfer_root)` o una
  sonda inyectada; falla cerrado con `insufficient_space` (salida 5) si el valor
  no es numérico o es inferior al requerido. Es una estimación lógica, no una
  reserva física; la cuota real de NEUBOX sigue sin medir.

### 4.6 Ajustes e incidencias corregidas durante la fase

- **Propiedad `AgentConfig::transferRoot`:** es una propiedad pública, no un
  método; se corrigió su uso en la comprobación de filesystem de
  `SecurePublisher`.
- **Conteo de auditoría concurrente:** el test esperaba siete eventos y son
  cuatro porque los helpers directos no auditan; los cuatro CLI concurrentes
  generan un evento cada uno. Se ajustó la aserción a los cuatro eventos reales.
- **Estado tras cleanup:** `cleanup` libera el lock, por lo que el intento
  posterior de `publish` devuelve `lock_missing` (salida 5), no
  `lock_not_owned` (salida 4); se corrigió la expectativa del test.
- **Nombre del error de colisión:** se sustituyó `publication_collision` por
  `publish_target_exists` (salida 7) para alinear con el contrato histórico
  PUB-04 de la matriz de 10.3.1; el test 07 y la documentación usan ese código.
- **Creación diferida de `ready/`:** se movió `ensureReadyDirectory` después de
  copiar y verificar el candidato; así los fallos de copia, permiso, presupuesto
  o verificación no crean `ready/`. Se actualizaron las aserciones de los casos
  02–06, 09–16 y cross-device.
- **`/dev/shm` en el gate:** se admitió `/dev/shm` además de
  `sys_get_temp_dir()` para poder ejecutar la prueba real de cross-device en
  tmpfs local distinto; el gate lo trata solo como raíz temporal de laboratorio.
- **Limpieza Ruff:** se corrigieron avisos en `sentinel_neubox/protocol.py`
  (try/except redundante), `sentinel_neubox/verify.py` (ifs anidados y variable
  no usada), imports/orden y anotaciones en `sentinel_neubox`, y en
  `tests/test_phase10332_crypto.py`, `tests/test_phase10333_publication.py` y
  `tests/test_phase1032_php_units.py` (variables desempaquetadas no usadas,
  comparación trivial, `check=False`). No cambiaron las aserciones funcionales.

## 5. Evidencia de pruebas

### 5.1 Suite consolidada y runner

```text
$ .lab/venv/bin/python -m pytest -q \
    tests/test_phase1032_php_core.py \
    tests/test_phase1032_php_units.py \
    tests/test_phase1032_php_native.py \
    tests/test_phase1032_wrapper.py \
    tests/test_phase1032_wrapper_native.py \
    tests/test_phase10332_crypto.py \
    tests/test_phase10333_publication.py
99 passed in 17.71s

$ /usr/bin/php agent/php/tests/run.php
15 tests, 0 failures

$ .lab/venv/bin/ruff check sentinel_neubox \
    tests/test_phase10332_crypto.py \
    tests/test_phase10333_publication.py \
    tests/test_phase1032_php_units.py
All checks passed!

$ .lab/venv/bin/pip check
No broken requirements found.
```

Verificaciones adicionales: `php -l` sobre todos los archivos PHP de
`agent/php/src`, `agent/php/tests` y `agent/php/bin` sin errores;
`compileall` sobre `sentinel_neubox` y `tests` sin errores; `sh -n
agent/php/bin/run-cron.sh` sin errores.

### 5.2 Desglose

| Suite | Casos | Resultado |
|---|---:|---|
| `tests/test_phase1032_php_core.py` | 20 | PASS |
| `tests/test_phase1032_php_units.py` | 3 | PASS |
| `tests/test_phase1032_php_native.py` | 23 | PASS |
| `tests/test_phase1032_wrapper.py` | 9 | PASS |
| `tests/test_phase1032_wrapper_native.py` | 7 | PASS |
| `tests/test_phase10332_crypto.py` | 13 | PASS |
| `tests/test_phase10333_publication.py` | 24 | PASS |
| **Total** | **99** | **PASS** |

La ejecución aislada de `tests/test_phase10333_publication.py` dio **24 passed
in 8.76s**. La suite consolidada también se ejecutó tras la limpieza Ruff con
**99 passed in 17.17s** y de nuevo en la verificación final con **99 passed in
17.71s**; las diferencias son variación de tiempos del entorno.

### 5.3 Cobertura de publicación

- **20 casos obligatorios:** publicación válida; paquete incompleto; artefacto
  alterado; manifiesto inválido; firma inválida; identidad de job inconsistente;
  colisión (`publish_target_exists`); reintento idempotente; interrupción antes
  de finalizar; error de escritura; espacio insuficiente; permisos incorrectos;
  symlinks; hardlinks; path traversal/entradas extra; archivos especiales;
  publicaciones concurrentes; ausencia de datos privados en destino, salida y
  auditoría; visibilidad exclusiva de paquetes completos; y verificación
  offline con consumidor Python más ciclo `verify`/`cleanup`/`publish`.
- **Pruebas adicionales (4):** rechazo cross-device real `/tmp`→`/dev/shm`;
  gate de laboratorio y `ready/` symlink/`0755`; manipulación del destino
  publicado bloqueando `verify`/`cleanup` hasta restaurarlo; lock y estado
  requeridos.
- **Runner PHP:** test nuevo de presupuesto
  `publication storage budget reserves buffer and fails closed`.

El detalle por caso, oráculo, evidencia y trazabilidad con PUB-01..12 está en
[matriz de pruebas 10.3.3.3](../testing/phase-10.3.3.3-test-matrix.md).

## 6. Estado Git y archivos

`HEAD` permanece en `ce9e8c0`; sin commits, sin staging efectivo
(`git diff --cached` vacío) y con `RESOURCE-HOLD` intacto.

**Modificados (16):**

- PHP: `agent/php/src/Cli/Application.php`,
  `src/Config/{AgentConfig,ConfigLoader}.php`,
  `src/Files/{SourcePlanner,ZipCapture}.php`,
  `src/Metadata/CaptureVerifier.php`, `src/State/JobStore.php`,
  `src/Support/StorageBudget.php`, `tests/run.php`.
- Pruebas y dependencias: `tests/test_phase1032_php_native.py`,
  `tests/test_phase1032_php_units.py`, `requirements-local.txt`,
  `requirements-local.lock`, `scripts/lock_local.py`.
- Documentación: `docs/architecture/neubox-php-agent-design.md`,
  `docs/security/phase-10.3.3.1-crypto-interoperability.md` (corrección de
  detalle de la fase previa).

**Sin trackear (entradas de `git status`, nuevas de 10.3.3.2/10.3.3.3 y ruido preexistente):**

- PHP: `agent/php/src/Config/CryptoConfig.php`,
  `agent/php/src/Crypto/`, `agent/php/src/Manifest/`,
  `agent/php/src/Publish/SecurePublisher.php`,
  `agent/php/tests/crypto_helper.php`,
  `agent/php/tests/publication_helper.php`.
- Python: `sentinel_neubox/` (cuatro módulos de 10.3.3.2).
- Pruebas: `tests/test_phase10332_crypto.py`,
  `tests/test_phase10333_publication.py`.
- Documentación: `docs/security/phase-10.3.3.2-crypto-protocol.md`,
  `docs/testing/phase-10.3.3.2-test-matrix.md`,
  `docs/releases/phase-10.3.3.2-report.md`,
  `docs/security/phase-10.3.3.3-secure-publication.md`,
  `docs/testing/phase-10.3.3.3-test-matrix.md`,
  `docs/releases/phase-10.3.3.3-report.md`.
- **Preservados sin incluir:** `typescript`, `frontend/tsconfig.tsbuildinfo`.
- **Eliminados:** `/tmp/bs1032_*`, `/tmp/bs1033_*`, `/dev/shm/bs1033_*` y
  `sentinel_neubox/__pycache__` / `tests/__pycache__` al cierre.

## 7. Límites, riesgos residuales y observaciones

- **Solo laboratorio:** `shared_directory_lab` no es un backend de producción ni
  FTPS. No hay `FtpsUpload.php`, cuenta FTP, reintentos remotos, retención,
  worker, journal/replay, ACK, ingesta, restauración real ni despliegue NEUBOX.
- **TOCTOU y rename:** PHP estándar no ofrece `RENAME_NOREPLACE`; la
  comprobación previa/posterior y la reconciliación protegen colisiones normales
  y carreras de publicadores, pero no eliminan una ventana TOCTOU frente a un
  atacante con el mismo UID. Tampoco hay `fsync` del directorio padre ni prueba
  de corte de energía.
- **Filesystem objetivo:** solo se validó `/tmp` y `/dev/shm` de WSL Ubuntu
  24.04; no se probó el filesystem, permisos o cuota de NEUBOX.
- **PHP 8.2/NEUBOX pendientes:** la ejecución fue PHP 8.3.6 Linux con Sodium;
  el escaneo estático PHP 8.2 no sustituye la ejecución real en el hosting.
- **Custodia de claves y restauración:** solo se usaron claves efímeras de
  fixture; el descifrado offline verifica framing/hashes/plaintext, pero no
  restaura un ZIP ni importa SQL en MariaDB real.
- **`publishable=false`:** se conserva en estado/salida como indicador de que el
  paquete privado no es una publicación de producción; el resumen de
  publicación reporta `verified=true`, `encrypted=true` y `signed=true` para el
  destino local.
- **Retención remota:** no existe operación remota; `cleanup` conserva staging,
  paquete sellado y `ready/` y no borra remotamente.

## 8. Veredictos y recomendación

- **SECURE PUBLICATION OFFLINE VALIDATION — PASS**
- **ATOMIC PUBLICATION — PASS**
- **PUBLISHED PACKAGE VERIFICATION — PASS**
- **PHP 8.2 RUNTIME COMPATIBILITY — PENDING**
- **NEUBOX DEPLOYMENT — NO-GO**
- **PRODUCTION — NO-GO**

Se recomienda revisar y autorizar por separado: (a) el backend de publicación de
producción/FTPS, worker, journal anti-replay, ACK y retención remota; (b) una
validación controlada en PHP 8.2/NEUBOX con claves y datos de prueba; y (c) la
estrategia de custodia de claves y restauración aislada real. Hasta entonces no
se recomienda publicar fuera del laboratorio, desplegar en NEUBOX ni declarar
producción. No se realizó commit ni push.

## 9. Criterios de parada, referencias y confirmación

Criterios de parada cumplidos: la suite consolidada y el runner PHP pasan; el
lint, `pip check`, `compileall`, `php -l` y `sh -n` pasan; la matriz de 20 casos
y las pruebas adicionales tienen evidencia real; no se publicó fuera de
`/tmp`/`/dev/shm`; no se usó NEUBOX, FTPS, MariaDB, Docker ni datos reales; no
se instalaron paquetes; no se modificaron backend, frontend, protocolo v1 ni
`RESOURCE-HOLD`; no se hizo commit ni push; y los temporales propios se
eliminaron. La ejecución se detiene aquí; no se inicia la Fase 10.3.4 sin
autorización expresa.

Referencias:

- [Publicación segura local 10.3.3.3](../security/phase-10.3.3.3-secure-publication.md)
- [Matriz de pruebas 10.3.3.3](../testing/phase-10.3.3.3-test-matrix.md)
- [Diseño del agente PHP para NEUBOX](../architecture/neubox-php-agent-design.md)
- [Protocolo criptográfico y paquete privado 10.3.3.2](../security/phase-10.3.3.2-crypto-protocol.md)
- [Matriz de pruebas 10.3.3.2](../testing/phase-10.3.3.2-test-matrix.md)
- [Informe final 10.3.3.2](phase-10.3.3.2-report.md)
- [Informe 10.3.3.1](phase-10.3.3.1-report.md)
- [Interoperabilidad criptográfica 10.3.3.1](../security/phase-10.3.3.1-crypto-interoperability.md)
- [Informe 10.3.2.2](phase-10.3.2.2-report.md)
- [Matriz de pruebas 10.3.2.2](../testing/phase-10.3.2.2-test-matrix.md)
- [Informe final 10.2](phase-10.2-report.md)
