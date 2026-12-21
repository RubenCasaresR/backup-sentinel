# Informe consolidado — Bloque 2 (Fase 10.3.4)

- Fecha: 2026-12-18
- Base Git: `ce9e8c0` (`main`)
- Alcance: cierre del Bloque 2 — integración end-to-end del MVP en laboratorio local aislado: publicación PHP → FTPS loopback → worker/verificación/journal/ACK → catálogo backend SQLite `LOCAL_LAB` → restauración segura de archivos sintéticos.
- Estado: **LOCAL END-TO-END MVP — PASS (LOCAL_LAB); PHP 8.2/NEUBOX — PENDING/NO-GO; MARIADB — BLOCKED; PRODUCTION — NO-GO**
- Restricción: `RESOURCE-HOLD` activo; sin NEUBOX, FTPS real, Docker, MariaDB, XAMPP, credenciales, datos reales, claves persistentes, instalación de paquetes, sudo, `ExecutionMode.REAL`, protocolo v1, cambios de frontend ni publicación/restauración fuera de `.lab`/temporales sintéticos.
- Documentos relacionados: [matriz Bloque 2](../testing/phase-10.3.4-test-matrix.md) · [informe 10.3.3.3](phase-10.3.3.3-report.md) · [publicación segura 10.3.3.3](../security/phase-10.3.3.3-secure-publication.md) · [protocolo criptográfico 10.3.3.2](../security/phase-10.3.3.2-crypto-protocol.md) · [diseño del agente PHP](../architecture/neubox-php-agent-design.md).

## 1. Resumen ejecutivo

El Bloque 2 quedó integrado y validado de extremo a extremo **solo en
laboratorio local** con fixtures sintéticos. Un paquete generado, cifrado,
firmado y publicado por el agente PHP en `ready/<backup_id>/` es consumido por
el cliente FTPS con TLS y `PROT P`, verificado y almacenado por el worker con
journal anti-replay y ACK firmado, registrado en el backend local como
artefacto `LOCAL_LAB`, y restaurado de forma segura a un destino vacío
(`FILES`/`FULL`) sin ejecutar ninguna base de datos.

La verificación final ejecutó **138 pruebas no-Docker: 138 aprobadas, 0
fallidas**, incluidas **33 pruebas nuevas** del bloque (12 de archivo/ZIP, 10 de
backend/CLI/restauración y 11 end-to-end reales con PHP y FTPS loopback). El
runner PHP nativo pasó **15 pruebas, 0 fallos**; `ruff`, `compileall`, `php
-l`, `sh -n` y `pip check` pasaron. `RESOURCE-HOLD` permanece activo e intacto.

La evidencia permite declarar el flujo local del MVP como **PASS**, pero **no**
autoriza declarar compatibilidad PHP 8.2/NEUBOX, restauración MariaDB, piloto
Sede Demo ni producción.

## 2. Objetivo, alcance y restricciones

Objetivo: disponer de un flujo reproducible y aislado que una las piezas ya
validadas en fases anteriores (agente PHP, protocolo criptográfico,
publicación atómica, workspace/backend de laboratorio) y demuestre el ciclo
completo con evidencia ejecutada.

Incluido:

- cliente FTPS estricto con verificación TLS y reanudación `REST`/fallback;
- worker con preflight, journal SQLite, anti-replay, verificación local, ACK y
  publicación atómica del paquete en el repositorio;
- workspace backend aislado que instala trust y clave de recuperación privadas;
- ingesta idempotente al catálogo backend (`BackupArtifact`/`BackupJob`/storage)
  con auditoría sanitaria;
- solicitud, ejecución, verificación y estado de restauración de archivos;
- restauración segura de ZIP con límites de expansión y rechazo explícito de
  paquetes solo-DATABASE;
- pruebas y documentación del bloque.

Excluido y no afirmado:

- ejecución/importación en MariaDB (`SQL-09/10/13/14`, `RST-03/04`);
- compatibilidad runtime PHP 8.2 y despliegue NEUBOX;
- restauración real de bases de datos, retención/borrado remoto o credenciales
  reales;
- API web/frontend/RBAC de producción, `ExecutionMode.REAL` y custodia
  KMS/HSM/rotación de claves.

Restricciones respetadas: no se inició Docker, MariaDB, XAMPP ni NEUBOX; no se
usaron datos/credenciales reales; no se instalaron paquetes; no se modificó
`frontend/`, protocolo v1, `ExecutionMode.REAL` ni `RESOURCE-HOLD`; no se hizo
push ni operación Git destructiva.

## 3. Flujo end-to-end implementado

1. **Captura y publicación PHP (reutilizado de 10.3.3.2/3.3):** el agente crea
   el paquete cifrado/firmado y lo publica atómicamente en
   `ready/<backup_id>/{manifest.json,manifest.sig,artefactos}` dentro de un
   `transfer_root` temporal de laboratorio.
2. **Preparación del backend:** `prepare` carga la configuración del worker,
   exige que el repositorio coincida con el del workspace, instala
   `keys/neubox-trust.json` con claves públicas de firma y ACK derivadas, e
   instala la clave privada de recuperación (`keys/receiver/recovery.x25519`) con
   permisos privados; no copia credenciales FTPS. Requiere `--authorized` si el
   hold está activo.
3. **Worker (`sync`):** `run_once` adquiere lock, conecta por FTPS con CA
   confiable/TLS ≥1.2/hostname/`PROT P`, hace preflight de manifiesto y firma con
   identidad esperada, crea/actualiza journal, descarga a `.incomplete/<id>`
   con reanudación `REST` y fallback, revalida el remoto, verifica hashes/firma,
   publica el directorio del paquete atómicamente y escribe ACK firmado con
   `cleanup_authorized=false`.
4. **Backend (`sync`):** ejecuta `run_once` y `verify_local`, re-verifica cada
   paquete con el trust local, registra de forma idempotente artefacto,
   `BackupJob` y almacenamiento `LOCAL_LAB`, y registra
   `neubox.package_registered`; los rechazos del worker se reportan sin
   registrarse y los huecos de secuencia se informan explícitamente.
5. **Solicitud y restauración:** `request` crea una `RestoreRequest` privada;
   `execute` valida hold/estado, re-verifica paquete/trust/ACK, descifra y
   extrae el ZIP a staging aislado con límites, verifica árbol/permisos/hashes y
   publica atómicamente en el destino elegido bajo `restored/`; los paquetes
   solo-DATABASE fallan explícitamente sin crear destino; `verify` revalida
   paquete, ACK, reporte y árbol final; `status` resume solicitudes y reportes.
   En ningún paso se ejecuta SQL ni se sobrescribe un destino existente.

## 4. Componentes y archivos

### 4.1 Código nuevo o modificado en este bloque

| Archivo | Rol |
|---|---|
| `sentinel_neubox/ftps.py` | Cliente FTPS estricto; lista, `SIZE`, `read_bytes`, descarga con offset; **corregido** `REST` para aceptar respuesta intermedia `350` con `sendcmd` (antes `voidcmd` provocaba falso `ftp_io_error`) |
| `sentinel_neubox/worker.py` | Preflight, journal, staging/reconciliación, reanudación/fallback, revalidación remota, publicación atómica, ACK, revalidación; distinción `sequence_replay`/`sequence_rollback`/`backup_collision` y sin pre-rechazo erróneo de secuencias duplicadas en el set remoto |
| `sentinel_neubox/archive.py` | Extracción ZIP segura con límites y devolución de `directories` para verificación exacta del árbol |
| `backend/app/lab/neubox_workspace.py` | `NeuboxLabWorkspace` aislado (`phase=10.3`), rutas de trust, clave, repositorio, paquetes/acks y restauración bajo `.lab/neubox*` |
| `backend/app/lab/neubox.py` | Motor backend y CLI: preparación/trust, sync/catálogo/auditoría, inspección/verificación de paquetes, solicitud/ejecución/verificación/estado de restauración y salvaguardas |
| `tests/test_phase103_archive.py` | 12 pruebas unitarias de ZIP/límites/seguridad |
| `tests/test_phase103_neubox_backend.py` | 10 pruebas de backend, CLI, catálogo, restauración y negativas |
| `tests/test_neubox_end_to_end.py` | 11 pruebas E2E reales PHP+FTPS worker/cola/reanudación/colisiones/TLS/cuota |
| `docs/testing/phase-10.3.4-test-matrix.md` | Matriz de evidencia y pendientes del Bloque 2 |
| `docs/releases/phase-10.3.4-report.md` | Este informe consolidado |

Se reutilizaron sin reescritura el protocolo criptográfico, el publicador PHP y
las pruebas de las fases 10.3.3.2/3.3, todas incluidas en la suite de 138
pruebas.

### 4.2 Contratos y decisiones de seguridad

- **Transporte:** TLS obligatorio en control/datos, CA+hostname verificados,
  TLS mínimo 1.2, usuario de solo lectura en el servidor FTPS loopback.
- **Integridad/autenticidad:** manifiesto canónico firmado Ed25519 con dominio
  propio; artefactos cifrados con SecretStream y envelope X25519; el worker
  verifica firma, hashes, tamaños, identidad y límites antes de publicar; el
  backend re-verifica con trust local antes de registrar o restaurar.
- **Trust/ACK:** la clave pública ACK se deriva de la clave privada del worker y
  se guarda en el trust local; el ACK firmado usa `cleanup_authorized=false` y
  se verifica en ingesta/restauración. ACK manipulado bloquea el flujo.
- **Journal/anti-replay:** `backup_id` colisionado con manifiesto re-firmado se
  rechaza (`backup_collision`); secuencia ya aceptada devuelve
  `sequence_replay`; secuencia inferior devuelve `sequence_rollback`; huecos se
  reportan.
- **Archivos:** sin symlinks, entradas especiales, rutas absolutas/traversal,
  duplicados, nombres inválidos o CRC corrupto; límites de miembros, archivos,
  bytes, profundidad y ratio de compresión; permisos `0600`/`0700`.
- **Restauración:** destino solo dentro de `restored/`; padre y destino
  existentes/symlink se rechazan sin sobrescritura; staging privado se elimina
  tras éxito o fallo; verificación exacta de árbol, hashes, tamaños y permisos;
  sin plaintext en reportes/salidas; sin ejecución de DB.
- **Hold/autorización:** todas las mutaciones (`prepare`, `sync`, `request`,
  `execute`) exigen `--authorized` cuando el hold está activo; la CLI devuelve
  código 2 para `hold_active`/`lab_busy`, 1 para otros errores y 0 para éxito.

## 5. Evidencia de pruebas

### 5.1 Ejecución consolidada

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

$ .lab/venv/bin/python -m compileall -q <módulos y pruebas del bloque>
sin errores
$ /usr/bin/php -l <archivos PHP de src/tests/bin>
No syntax errors detected
$ sh -n agent/php/bin/run-cron.sh
sin errores
$ .lab/venv/bin/pip check
No broken requirements found.
```

`tests/test_phase2.py` y `tests/test_phase21.py` (pruebas históricas con
Docker/SQL) no se ejecutaron ni desbloquearon bajo el hold; no se inició Docker
ni MariaDB.

### 5.2 Cobertura por dominio

- **ZIP/archivos:** 12 pruebas nuevas: extracción válida con permisos/hashes,
  duplicados, traversal, nombres inválidos/conflictos, symlink, CRC corrupto,
  bomba por ratio, límites de miembros/archivos/bytes y ausencia de extracción
  parcial.
- **Worker/FTPS:** 11 pruebas E2E nuevas/actualizadas: ingesta real, replay tras
  reinicio, paquete corrupto, reanudación `REST` desde byte parcial, fallback sin
  `REST`, entrada remota inesperada, cambio remoto durante descarga, colisión de
  `backup_id` con manifiesto re-firmado, `sequence_replay`/`sequence_rollback`,
  CA no confiable y cuota de repositorio.
- **Backend/restauración:** 10 pruebas: sync/catálogo idempotente, huecos de
  secuencia, auditoría de aceptación y restauración, restauración FILES y FULL,
  rechazo DATABASE-only, manipulación de paquete/ACK, clave de recuperación
  ausente, destino/padre symlink, conflicto de preparación, tampering del árbol
  restaurado, hold y CLI completa con códigos/JSON.
- **Regresión:** las 99 pruebas previas de PHP/crypto/publicación y las pruebas
  adicionales de hosting siguen pasando dentro de las 138.

Detalle por caso, evidencia y pendientes en la
[matriz del Bloque 2](../testing/phase-10.3.4-test-matrix.md).

## 6. Limitaciones y riesgos residuales

- **Restauración SQL/MariaDB no validada:** no hay importación de dumps,
  restauración de esquema/datos, pruebas de `DEFINER`/rutinas ni MariaDB
  aislada; los paquetes solo-DATABASE se rechazan explícitamente. `SQL-09/10/13/14`
  y `RST-03/04` permanecen bloqueados.
- **PHP 8.2/NEUBOX no validados en runtime:** solo se ejecutó PHP 8.3.6 Linux
  local; el análisis estático/lint no sustituye una prueba en el hosting real.
- **FTPS real no probado:** el transporte se validó solo contra loopback; no hay
  credenciales, cuota, latencia, cortes ni servidor NEUBOX reales.
- **Casos negativos aún sin prueba dedicada:** `FTP-08` (borrado remoto durante
  descarga), `FTP-09` límites remotos del worker, `FTP-10` ausencia de `MLSD`,
  `JRN-07` identidad ajena dedicada, `JRN-08` clave desconocida/rotada,
  revalidación local del worker tras alteración, y CRY-13 rotación histórica.
- **Recuperación de estado `RUNNING`:** `execute_restore` no implementa un
  comando `reconcile` para una solicitud interrumpida en `RUNNING`; el estado se
  consulta con `status`/`verify`, pero no hay recuperación automática.
- **`max_entries` en listado FTPS:** no está acotado en `list_directory`; el
  worker sí acota el número de paquetes listos (`MAX_READY_PACKAGES=512`) y las
  entradas esperadas por paquete.
- **TOCTOU/durabilidad:** las salvaguardas de destino y rename no eliminan una
  ventana residual frente a un atacante con el mismo UID; no se demuestra
  durabilidad ante corte de energía más allá de `fsync` de archivos.
- **RBAC/API:** la auditoría usa el principal de laboratorio
  `neubox-lab-cli`; no se ejercita autenticación/RBAC de la API web ni modo REAL.
- **Fuera de alcance:** custodia KMS/HSM, rotación de claves, retención/borrado
  remoto, frontend, `sentinel_pull`/protocolo v1, despliegue NEUBOX y piloto
  Sede Demo.

## 7. Estado Git y artefactos

- Rama `main`, base `ce9e8c0`; cambios del Bloque 2 y de las fases
  10.3.3.2/3.3 preservados sin pérdida.
- Sin `git push`; sin operaciones destructivas; `RESOURCE-HOLD` presente y sin
  modificar; MariaDB `inactive`.
- Archivos nuevos principales: `sentinel_neubox/` (completo),
  `backend/app/lab/neubox.py`, `backend/app/lab/neubox_workspace.py`,
  `tests/test_neubox_end_to_end.py`, `tests/test_phase103_neubox_backend.py`,
  `tests/test_phase103_archive.py`, `docs/testing/phase-10.3.4-test-matrix.md`,
  `docs/releases/phase-10.3.4-report.md`.
- Cambios previos preservados de 10.3.3.2/3.3 en `agent/php/src`, `agent/php/tests`,
  `requirements-local.*`, `scripts/lock_local.py`, documentación de fase y
  pruebas 10.3.3.2/3.3.
- Ruido preexistente preservado fuera del staging/commit:
  `frontend/tsconfig.tsbuildinfo`, `typescript`.
- El cierre local se registra con un único commit consolidado si la validación
  final permanece verde; no se hace push. Los temporales/pycache propios se
  eliminan antes de cerrar.

## 8. Demostración reproducible en laboratorio

Con el hold autorizado explícitamente para la ejecución local (el permiso se
limita a `.lab/neubox*` y datos sintéticos), el flujo CLI es:

```bash
# 1) Preparar workspace, trust y clave de recuperación (sin copiar credenciales FTPS)
.lab/venv/bin/python -m backend.app.lab.neubox --root .lab/neubox prepare \
  --worker-config <worker-config.json> \
  --recovery-key <recovery.key> --authorized

# 2) Consumir el paquete publicado, verificar y registrar catálogo
.lab/venv/bin/python -m backend.app.lab.neubox --root .lab/neubox sync \
  --worker-config <worker-config.json> --authorized

# 3) Consultar artefactos y re-verificar paquetes
.lab/venv/bin/python -m backend.app.lab.neubox --root .lab/neubox artifacts
.lab/venv/bin/python -m backend.app.lab.neubox --root .lab/neubox verify-packages

# 4) Solicitar, ejecutar y verificar restauración de archivos
.lab/venv/bin/python -m backend.app.lab.neubox --root .lab/neubox request \
  --artifact-id <backup_id> --destination restore/demo --authorized
.lab/venv/bin/python -m backend.app.lab.neubox --root .lab/neubox execute \
  --request-id <request_id> --authorized
.lab/venv/bin/python -m backend.app.lab.neubox --root .lab/neubox verify \
  --request-id <request_id>
.lab/venv/bin/python -m backend.app.lab.neubox --root .lab/neubox status
```

La vía automatizada equivalente está en
`tests/test_phase103_neubox_backend.py::test_cli_runs_prepare_sync_restore_and_verify_with_json_and_exit_codes`
y el flujo real PHP+FTPS en `tests/test_neubox_end_to_end.py`. Para una demo
completa se reutiliza el fixture temporal de esas pruebas; no se deben usar
datos, rutas ni credenciales reales.

## 9. Requisitos para el piloto Sede Demo

El piloto **no está autorizado ni ejecutado** (`NO-GO / BLOCKED`). Para pasar a
un ensayo controlado se requiere, como mínimo:

1. Autorización expresa del responsable y levantamiento/limitación documentada
   del `RESOURCE-HOLD` solo para el alcance del piloto.
2. Ambiente de staging de Sede Demo identificado con datos de prueba o copia
   autorizada; nunca datos productivos sin ventana y aprobación.
3. Validación real en PHP/versión del hosting NEUBOX y PHP 8.2 (o decisión de
   perfil soportado), incluyendo `sodium`, `posix`, permisos y límites de
   `disable_functions`/`proc_open`.
4. Cuenta FTPS dedicada de solo lectura, TLS con CA/hostname validados,
   credenciales fuera del repositorio y política de rotación/revocación.
5. Custodia de claves: generación y resguardo offline de la clave de
   recuperación X25519 y clave de firma; procedimiento de recuperación y
   rotación; prohibición de claves productivas en fixtures.
6. Cuota/espacio medidos en NEUBOX y en el repositorio local, con política de
   retención y alertas por huecos/secuencias.
7. Destino de restauración aislado, ventana de prueba, verificación de archivos
   y plan de rollback; restauración MariaDB solo con autorización separada y
   usuario restringido (SQL-13/14).
8. Criterios de aceptación del piloto, responsable de guardia, registro
   sanitizado de evidencias y revisión de riesgos residuales antes de ampliar
   alcance.

Hasta completar lo anterior no se recomienda conectar NEUBOX/Sede Demo real ni
declarar producción.

## 10. Siete veredictos de cierre

| # | Veredicto | Resultado | Base de evidencia |
|---:|---|---|---|
| 1 | Flujo end-to-end local NEUBOX → FTPS loopback → repositorio (Bloque 2) | **PASS (LOCAL_LAB)** | 11 E2E reales, 138 pruebas no-Docker, reanudación/fallback/colisiones/TLS/cuota verificados |
| 2 | Integración backend/catálogo/auditoría en modo local aislado | **PASS (LOCAL_LAB)** | 10 pruebas backend/CLI, idempotencia, trust, huecos, eventos auditados |
| 3 | Restauración segura de archivos sintéticos (FILES/FULL) | **PASS (LOCAL_LAB)** | árbol/permisos/hashes exactos, staging limpio, sin DB, tampering y destino symlink rechazados |
| 4 | Restauración MariaDB/SQL real | **BLOCKED / NO-GO** | MariaDB inactiva, sin autorización; paquetes solo-DATABASE fallan explícitamente |
| 5 | Compatibilidad runtime PHP 8.2 / NEUBOX | **PENDING / NO-GO** | solo PHP 8.3.6 Linux local; sin hosting/credenciales reales |
| 6 | Producción / `ExecutionMode.REAL` | **NO-GO** | ejecución y restauración real no habilitadas; custodia/rotación/RBAC/API y TOCTOU residuales |
| 7 | Piloto Sede Demo | **NO-GO / BLOCKED** | requisitos de staging, autorización, claves, FTPS real, cuota y plan de rollback no ejecutados |

La evidencia autoriza únicamente cerrar el **Bloque 2 local** con el veredicto
**LOCAL END-TO-END MVP — PASS (LOCAL_LAB)**; el siguiente paso requiere
autorización separada para validación en PHP 8.2/NEUBOX y para cualquier prueba
con MariaDB o datos reales.

## 11. Referencias

- [Matriz de pruebas Bloque 2](../testing/phase-10.3.4-test-matrix.md)
- [Informe 10.3.3.3](phase-10.3.3.3-report.md)
- [Publicación segura local 10.3.3.3](../security/phase-10.3.3.3-secure-publication.md)
- [Protocolo criptográfico 10.3.3.2](../security/phase-10.3.3.2-crypto-protocol.md)
- [Matriz 10.3.3.3](../testing/phase-10.3.3.3-test-matrix.md)
- [Diseño del agente PHP para NEUBOX](../architecture/neubox-php-agent-design.md)
- [Runbook del piloto Sede Demo](../operations/pilot-cpanel-runbook.md)
- [Matriz histórica 10.3.1](../testing/phase-10.3.1-test-matrix.md)
