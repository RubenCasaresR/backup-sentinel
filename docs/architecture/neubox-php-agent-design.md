# Diseño del agente remoto PHP para NEUBOX — Fases 10.3.1 a 10.3.3.3

- Fecha: 2026-12-18
- Base Git: `ce9e8c0` (`feat(agent): add NEUBOX PHP agent core and native validation`, `main`)
- Estado: **NÚCLEO PRIVADO 10.3.2 IMPLEMENTADO; PROTOCOLO CRIPTOGRÁFICO Y PAQUETE PRIVADO 10.3.3.2 IMPLEMENTADOS; PUBLICACIÓN SEGURA LOCAL 10.3.3.3 IMPLEMENTADA — VALIDACIÓN OFFLINE PASS; PHP 8.2 RUNTIME COMPATIBILITY — PENDING; NEUBOX DEPLOYMENT — NO-GO; PRODUCTION — NO-GO**
- Veredicto de producción: **NO-GO**
- Restricción: `RESOURCE-HOLD` activo; sin conexiones a NEUBOX, sin credenciales ni datos reales.
- Fase: diseño **10.3.1** con correcciones aplicadas en **10.3.2**, validación nativa
  **10.3.2.2**, interoperabilidad **10.3.3.1**, protocolo/paquete privado
  **10.3.3.2** y publicación segura local **10.3.3.3**; ver
  [informe 10.3.3.3](../releases/phase-10.3.3.3-report.md),
  [publicación segura local](../security/phase-10.3.3.3-secure-publication.md),
  [matriz de pruebas 10.3.3.3](../testing/phase-10.3.3.3-test-matrix.md),
  [informe 10.3.3.2](../releases/phase-10.3.3.2-report.md),
  [protocolo criptográfico](../security/phase-10.3.3.2-crypto-protocol.md) y
  [matriz de pruebas 10.3.3.2](../testing/phase-10.3.3.2-test-matrix.md).

> Este documento nació como contrato de diseño de 10.3.1. El núcleo PHP privado
> de 10.3.2 existe en `agent/php/`; 10.3.3.2 sella un paquete cifrado y firmado
> en `staging/<backup_id>/sealed/` con estado `sealed_private`, y 10.3.3.3 lo
> publica atómicamente en `ready/<backup_id>/` **solo en un directorio temporal
> de laboratorio** mediante `SecurePublisher` y el backend
> `shared_directory_lab`, alcanzando el estado `published`. No existen
> `FtpsUpload`, backend `SharedDirectory` de producción, worker/journal/ACK ni
> publicación en NEUBOX. La salida conserva `publishable=false` como indicador
> de que no es una publicación de producción; la verificación offline no
> demuestra compatibilidad de producción.

## 0. Trazabilidad de los entregables 10.3.1

| # | Entregable | Sección |
|---|---|---|
| 1 | Estado actual del repositorio | 2 |
| 2 | Arquitectura real | 3 |
| 3 | Inventario de módulos reutilizables | 4 |
| 4 | Funcionalidades existentes | 5 |
| 5 | Brechas frente a NEUBOX/PHP | 6 |
| 6 | Estructura propuesta del agente PHP | 9 |
| 7 | Diagrama de arquitectura | 8 |
| 8 | Protocolo de respaldo | 10 |
| 9 | Manifiesto versionado | 11 |
| 10 | Modelo de amenazas | 12 |
| 11 | Estrategia criptográfica | 13 |
| 12 | Estrategia de compatibilidad NEUBOX | 14 |
| 13 | Gestión de credenciales y configuración | 15 |
| 14 | Publicación, limpieza y retención | 16 |
| 15 | Integración futura con FastAPI/React | 17 |
| 16 | Matriz de pruebas | [Documento de matriz](../testing/phase-10.3.1-test-matrix.md) |
| 17 | Riesgos y capacidades no verificadas | 19 |
| 18 | Plan detallado por subfases | 20 |
| 19 | Criterios GO/NO-GO | 21 |
| 20 | Archivos creados/modificados | 22 y [informe](../releases/phase-10.3.1-report.md) |

## 1. Alcance, fuentes y límites

### 1.1 Qué se decide en esta fase

Se audita el repositorio existente y se define un diseño completo para un
**agente remoto PHP CLI** que genere, cifre, firme y publique respaldos de
archivos y bases de datos en un hosting compartido NEUBOX, para su descarga
posterior desde el entorno local. El diseño mantiene el modelo **local-first**:
el hosting no descifra, no restaura y no custodia claves privadas de descifrado.

En el alcance original de 10.3.1 no se implementaba código PHP funcional, no se
modificaba el agente Bash/Python, no se alteraba la API administrativa, no se
cambiaba el frontend y no se conectaba a NEUBOX. La implementación y las
pruebas offline se autorizaron y ejecutaron en fases posteriores (sección 20);
cualquier piloto real sigue requiriendo autorización expresa.

### 1.2 Evidencia utilizada

La evidencia de campo de NEUBOX fue suministrada por el usuario durante la
preparación de 10.3.1. No fue reproducida por este repositorio en esta fase:
no se abrió cPanel, no se ejecutó PHP en el hosting, no se usó FTPS real y no se
accedió a bases de datos ni archivos del cliente. Se etiqueta como
**CONFIRMED (evidencia suministrada)** y no como una prueba ejecutada aquí.

La documentación de 10.1 y 10.2 se conserva como baseline histórico. Sus
etiquetas `UNVERIFIED`/`NOT_ESTABLISHED` describen el alcance de 10.2; para el
diseño de 10.3.1 se usa la evidencia actualizada de la sección 14. Cuando hay
diferencia, prevalece la evidencia actualizada para el diseño, sin declarar por
ello un piloto compatible.

### 1.3 Reglas de honestidad técnica

- No se declara implementado lo que solo está diseñado.
- No se declara verificado lo inferido ni compatible lo que solo se ha probado
  en laboratorio.
- Las capacidades no confirmadas de PHP, Sodium, shell, cuotas o permisos se
  mantienen como gates bloqueantes; no se asume una alternativa más débil.
- No se usa FTP claro, no se deshabilita TLS, no se desactiva `open_basedir` ni
  funciones de seguridad y no se elude una restricción del proveedor.
- No se usan secretos, datos, claves ni rutas de producción en documentos o
  fixtures.

## 2. Estado actual del repositorio

### 2.1 Git y árbol de trabajo

| Dato | Valor |
|---|---|
| Rama | `main` |
| `HEAD` | `ce9e8c0` (`feat(agent): add NEUBOX PHP agent core and native validation`) |
| Remotos / push | No configurados / no realizados |
| Commits de 10.3.3.2/10.3.3.3 | Ninguno; implementación y documentos nuevos sin commit ni staging |
| `RESOURCE-HOLD` | Activo en `.lab/phase21/RESOURCE-HOLD` |

La base `ce9e8c0` incluye el núcleo PHP de 10.3.2 y su documentación. Los
cambios de 10.3.3.2 y 10.3.3.3 permanecen en el árbol de trabajo sin commit:
módulos `Crypto/`, `Manifest/` y `Publish/`, `Config/CryptoConfig.php`, helpers
`crypto_helper.php` y `publication_helper.php`,
`sentinel_neubox/{__init__,protocol,verify,decrypt}.py`, las suites
`tests/test_phase10332_crypto.py` y `tests/test_phase10333_publication.py`,
ajustes de integración, hardlinks, publicación local, dependencias y esta
documentación. Se preservan sin incluir `typescript` y
`frontend/tsconfig.tsbuildinfo`.

### 2.2 Baseline 10.2

La Fase 10.2 cerró con veredicto **LOCAL TOOLING PASS — HOSTING COMPATIBILITY
NOT_ESTABLISHED — PRODUCTION NO-GO**. Sus pruebas locales fueron:

- `pytest tests/test_phase102_hosting_tools.py -q`: **5 passed, 1 skipped**;
- `ruff check`: PASS; `py_compile`: PASS;
- `php -l` sobre `agent/bin/neubox-diagnose.php` con PHP 8.5.1 de Windows: PASS,
  con avisos de MIB SNMP y sin errores de sintaxis;
- no se ejecutó la suite completa ni pruebas de carga; no se declara ausencia
  global de regresiones.

El skip es el lint PHP dentro de pytest porque no hay `php` en WSL. El entorno
local sigue siendo Python 3.12.3; no incluye `age`, `lftp`, `php`, PyNaCl ni
PHP 8.2 de NEUBOX. MariaDB está detenido y no se inicia en esta fase.

### 2.3 Qué existe ya para NEUBOX

- `agent/bin/neubox-diagnose.php`: diagnóstico PHP CLI pasivo, sin red, BD ni
  procesos; no es un agente de respaldo.
- `scripts/neubox_ftps_check.py`: utilidad local de descarga FTPS contra un
  fixture; no publica ni borra en remoto.
- `agent/bin/neubox-preflight` y documentación 10.1/10.2: perfiles de
  dependencias históricos, superados en parte por la evidencia actualizada.
- El agente operativo existente es Python/Bash (`agent/bin/backup-sentinel`,
  `agent/bin/sentinel-publish`, `agent/bin/sentinel-remote`); no es ejecutable
  en NEUBOX porque Python no está disponible.

## 3. Arquitectura real existente

> Base histórica del agente Python/Bash y del backend administrativo descrita
> en 10.3.1; no describe el agente PHP añadido en 10.3.2–10.3.3.3, cuyo estado
> está en las secciones 9, 13, 16, 17 y 20.

```text
[Hosting remoto / agente actual]
  Bash + Python 3.12 + tar/gzip + mariadb-dump + age + OpenSSL
        |
        |  sentinel-publish: captura -> age -> Ed25519 -> ready/<object_id>/
        v
[FTPS pasivo con TLS en control y datos]
        |
        |  sentinel_pull/worker.py: FTPS download, firma, SHA-256, journal
        v
[Repositorio local: .incomplete/ -> systems/ -> commit durable]
        |
        +--> local-recovery / backend/app/lab/*: descifrado y restauración aislada
        |
[FastAPI local + SQLite administrativo] <--> [React/Vite local]
        |
        +--> catálogo, alertas, auditoría, cola y scheduler solo simulados
```

| Capa | Ubicación | Estado real |
|---|---|---|
| Agente de captura | `agent/bin/*`, `agent/lib/sentinel.py` | Implementado en Python/Bash; requiere Python y utilidades POSIX; `UNSUPPORTED` en NEUBOX |
| Publicador pull | `sentinel_pull/publisher.py` | Implementado; requiere Python, age, OpenSSL, `fcntl`, `posix-fallocate`, `renameat2` |
| Transporte pull | `sentinel_pull/worker.py`, `repository.py` | Implementado y probado en laboratorio local; FTPS con `FTP_TLS`, `prot_p`, `MLSD`, journal SQLite y commit durable |
| Criptografía actual | `sentinel_remote/crypto.py`, `sentinel_pull/signatures.py` | age (X25519/ChaCha20-Poly1305) + Ed25519/OpenSSL; no hay implementación PHP |
| Recuperación local | `agent/bin/backup-sentinel`, `sentinel_remote/crypto.py`, `backend/app/lab/*` | Implementada para laboratorio; restauración de archivos y MariaDB aislada; no es producción |
| API administrativa | `backend/app/` | FastAPI/SQLAlchemy/SQLite; operaciones reales deshabilitadas por código; sin daemon; tick manual |
| Frontend | `frontend/src/` | React/Vite local; consume API o mock; no ejecuta respaldos |
| Pruebas | `tests/`, `backend/tests/`, `frontend/tests/` | Diferentes niveles; la suite completa no se ejecutó en 10.2 ni se ejecuta aquí |

Hallazgos relevantes del código auditado:

- `backend/app/services/dispatcher.py` rechaza `ExecutionMode.REAL` con
  `DispatchError('real_operations_disabled', 'REAL automation is not allowed')`.
- `backend/README.md` y `docs/architecture/central-management-api.md` confirman
  que no hay daemon, scheduler en segundo plano ni transferencia real; el avance
  requiere un tick manual explícito.
- `backend/app/api/v1/agents.py` solo expone lectura (`GET /api/v1/agents`,
  `GET /api/v1/agents/{id}`); no se encontró registro ni ingesta real de
  agentes. Es una brecha de integración, no una capacidad existente.
- `sentinel_pull/protocol.py` define el protocolo pull vigente
  `backup-sentinel-pull/1` con `payload.age`, `transfer.json/sig` y
  `publication.json/sig`; `sentinel_remote/crypto.py` cifra con age y firma con
  OpenSSL. Este protocolo no es ejecutable por un agente PHP sin una
  implementación equivalente de age/criptografía que hoy no existe.
- `sentinel_pull/repository.py` aporta el patrón de journal, cuota local,
  identidad de volumen, staging y commit durable; es reutilizable como patrón,
  no como contrato directo del nuevo protocolo.

## 4. Inventario de módulos reutilizables

| Módulo/patrón | Ruta | Reutilización propuesta | Límite o adaptación |
|---|---|---|---|
| Canonización JSON y validación estricta | `sentinel_remote/common.py` | Reglas para manifiesto canónico, identificadores, hashes y límites | PHP debe reproducir exactamente los mismos bytes; probar vectores cruzados |
| Firma/verificación Ed25519 | `sentinel_pull/signatures.py` | Verificación local de firmas del nuevo manifiesto | Nuevo dominio de firma y protocolo; `cryptography` ya disponible en local |
| Descarga FTPS y robustez de transporte | `sentinel_pull/worker.py` | Patrón de TLS validado, descarga por streaming, reintentos y rechazo fail-closed | El worker actual espera `payload.age` y el protocolo v1; se requiere un adaptador nuevo |
| Journal local, cuota y commit durable | `sentinel_pull/repository.py`, `sentinel_core/durable.py` | Patrón de staging, journal SQLite, volumen y publicación local sin reemplazo | Nuevas tablas/estado y metadatos del protocolo PHP; no reutilizar el esquema `jobs` sin migración |
| Validación de manifiestos y paquetes | `agent/lib/sentinel.py`, `backend/app/lab/*` | Reglas de integridad, límites, rutas, symlinks y restauración aislada | El formato de manifiesto nuevo es distinto; no confundir schema 1 con el nuevo protocolo |
| Diagnóstico de hosting | `agent/bin/neubox-diagnose.php` | Convenciones CLI-only, JSON sanitizado, código de salida y directorio privado | No es un agente; ampliar solo con diseño y pruebas autorizadas |
| Catálogo administrativo | `backend/app/models/`, `services/catalog.py`, `schemas/backups.py` | Entidades `Agent`, `BackupArtifact`, `System`, `StorageLocation` y contratos de lectura | Faltan campos/mapeo para site/source/secuencia del nuevo protocolo; migración futura |
| RBAC y autenticación | `backend/app/security/`, `services/security.py` | Permisos denegados por defecto, sesiones y auditoría para futuras operaciones de ingesta | No habilitar `REAL`; no exponer secretos |
| Auditoría | `backend/app/services/audit.py`, entidad `AuditEvent` | Eventos de aceptación/rechazo/verificación con sanitización | No se ha implementado aún la ingesta que los origine |
| Cola y scheduler | `backend/app/services/queue.py`, `scheduler.py`, `dispatcher.py` | Idempotencia, leases, reintentos y tick manual | Son de simulación; el trabajador local futuro no debe reactivar `REAL` |
| Frontend | `frontend/src/api/`, `types/api.ts`, `features/*` | Consumo de nuevos metadatos cuando exista API | No se cambia la apariencia ni se añade UI en 10.3.2–10.3.4 |
| Pruebas y fixtures | `tests/`, `backend/tests/`, `tests/test_phase102_hosting_tools.py` | Convenciones pytest, FTPS loopback y fixtures sintéticos | El nuevo agente PHP necesita sus propias pruebas; PHP 8.2 real no está en local |

No se reutiliza el contrato `payload.age`/`transfer.json` como formato del nuevo
agente PHP. Se propone un protocolo versionado nuevo, con adaptador local
específico, para no mezclar dos formatos ni fingir paridad no probada.

## 5. Funcionalidades existentes

> Cuadro baseline de 10.3.1 para el agente Python/Bash y el backend; las
> capacidades del agente PHP añadidas después se detallan en la sección 20.

| Funcionalidad | Estado | Evidencia local/real |
|---|---|---|
| Respaldo de archivos | Implementado en agente Python/Bash y laboratorio | ZIP/tar + gzip y restauración; no ejecutable en NEUBOX |
| Respaldo de BD | Implementado en laboratorio con MariaDB/MariaDB dump | Restauración de fixture; no piloto NEUBOX |
| Respaldo integral | Implementado en laboratorio (Fases 9.x) | PASS `LOCAL_LAB`; no producción |
| Descarga FTPS | Implementado y probado en loopback 10.2 | TLS explícito, `prot_p`, `MLSD`, SHA-256; no NEUBOX real en esta fase |
| Verificación de firma/hash | Implementado para protocolo v1 | Ed25519 + SHA-256; faltan metadatos de sitio/secuencia/replay del nuevo protocolo |
| Restauración aislada | Implementada en laboratorio | Archivos y MariaDB; no RTO/RPO reales |
| Catálogo y almacenamiento | Implementado en backend/UI | Datos demo/simulados; no ingesta real |
| Scheduler/cola/automatización | Implementado en modo simulado y `LOCAL_LAB` acotado | Sin daemon; `REAL` rechazado |
| RBAC, sesiones y auditoría | Implementado para API administrativa | Sin integración aún con el agente PHP |
| Diagnóstico NEUBOX | Implementado y validado solo en lint local | No se ejecutó en la cuenta actual |

## 6. Brechas frente a NEUBOX/PHP

> Brechas identificadas en 10.3.1. Estado al cierre de 10.3.3.3: G-02, G-04,
> G-07, G-09, G-11, G-13 y G-14 quedan cubiertas total o parcialmente por
> 10.3.2–10.3.3.3 (agente PHP, protocolo, cifrado/firma, verificador offline,
> hardlinks, secretos, publicación local de laboratorio y pruebas). G-01/G-03/
> G-05/G-06/G-08/G-10/G-12/G-15/G-16 siguen abiertas total o parcialmente, en
> particular Sodium/PHP 8.2/NEUBOX, cuota, publicación productiva/FTPS e
> ingesta.

| ID | Brecha | Impacto | Resolución de diseño |
|---|---|---|---|
| G-01 | Agente actual depende de Python/Bash y herramientas no confirmadas | No se puede desplegar en NEUBOX | Nuevo agente PHP CLI sin `proc_open` ni procesos residentes |
| G-02 | No existe agente PHP de respaldo | No hay captura remota ejecutable | Estructura de la sección 9 |
| G-03 | Sodium no está confirmado en NEUBOX | Sin cifrado autenticado no se puede publicar | Gate bloqueante; no hay fallback a texto claro ni a algoritmos propios |
| G-04 | `age` no está confirmado y no hay implementación PHP | No se puede reutilizar el protocolo v1 | Protocolo nuevo con primitivas libsodium estándar y adaptador local |
| G-05 | `proc_open` no está disponible; ejecución de procesos PHP no es asumible | PHP no puede lanzar `mariadb-dump` como en Python | Orquestación en dos fases mediante wrapper de shell validado y Cron; PHP solo lee/valida el resultado |
| G-06 | PHP no expone `renameat2`/`posix-fallocate` | No hay paridad con la publicación local actual | Backend de publicación explícito, lock propio, target único y limitación documentada; sin afirmar atomicidad no probada |
| G-07 | El manifiesto v1 no contiene los campos requeridos | Sin identidad de sitio/secuencia, clave, artefactos o cifrado | Esquema versionado de la sección 11 |
| G-08 | No hay registro/ingesta real de agentes en la API | Los paquetes nuevos no entrarían al catálogo | Adaptador local y futura integración de la sección 17; fuera de 10.3.1 |
| G-09 | No hay descifrador local para el nuevo cifrado | El paquete no sería recuperable | Módulo local futuro; gate de interoperabilidad PHP-Python |
| G-10 | El protocolo v1 no cubre todos los requisitos de replay/identidad/gaps | Riesgo de confusión de sitio/secuencia | Identidad compuesta y reglas de journal de sección 10 |
| G-11 | No hay implementación PHP de exclusiones, symlinks y límites | Riesgo de fuga de rutas, bombas ZIP o recursos | Reglas de captura de sección 16 y pruebas de sección 18 |
| G-12 | Cuota, inodos, CPU/RAM y ventanas de Cron no están medidos | Puede fallar la captura o llenar el hosting | Presupuesto conservador configurable, chequeos de espacio y gate de medición antes de piloto |
| G-13 | Gestión de secretos en PHP/shell no está implementada | Riesgo de fuga por argv, logs o permisos | Archivos 0600, sin secretos en línea de comandos, logs sanitizados |
| G-14 | No hay pruebas PHP/Python del nuevo protocolo | No se puede aprobar implementación | Matriz de 10.3.4 y pruebas de contrato |
| G-15 | La cuenta FTPS permite escritura/eliminación | Un compromiso FTP puede borrar o sustituir objetos | Firma local, hash, cuota, retención local y alertas; no confiar solo en FTPS |
| G-16 | No hay RTO/RPO ni restauración real | Producción no demostrada | Gate posterior; 10.3.1 mantiene NO-GO |

## 7. Decisiones de arquitectura

1. **Protocolo nuevo, no reutilización forzada de `age`:** se define
   `backup-sentinel-neubox-agent/1` para artefactos cifrados y manifiesto
   firmado. El flujo v1 permanece intacto para no romper el laboratorio local.
2. **PHP sin ejecución de procesos:** toda la lógica de captura de archivos,
   manifiesto, cifrado, firma y limpieza es PHP. `mariadb-dump` se ejecuta
   únicamente desde un wrapper de shell/Cron de dos fases, porque `proc_open`
   no está disponible y `exec`/`shell_exec` no deben asumirse.
3. **Criptografía con libsodium estándar:** secretstream XChaCha20-Poly1305 para
   artefactos y Ed25519 para manifiesto. La ausencia de Sodium bloquea la
   publicación; no hay fallback a `openssl_encrypt`, Base64, gzip ni plano.
4. **Directorio FTP no confiable:** solo recibe objetos cifrados, manifiesto y
   firma. Nunca aloja claves privadas, credenciales, logs, configuración ni
   archivos en claro.
5. **Paquete privado y publicación local gateada:** en 10.3.3.2 el paquete se
   construye y verifica en `staging/<backup_id>/sealed/`; en 10.3.3.3
   `SecurePublisher` lo publica en `ready/<backup_id>/` solo bajo el gate de
   laboratorio (`runtime_profile=fixture`, modo de prueba explícito,
   `transfer_root` temporal `0700`). La promoción usa un rename de directorio
   en el mismo filesystem; no se afirma `RENAME_NOREPLACE` ni durabilidad ante
   corte de energía, y el backend de producción/FTPS sigue sin implementar.
6. **Integración local desacoplada:** `sentinel_neubox/` verifica y descifra
   localmente bajo demanda; no se modifica el protocolo v1 ni se habilita
   `REAL` en el backend administrativo. El worker FTPS, journal, replay y ACK
   quedan para una fase posterior.
7. **Gates explícitos:** Sodium, wrapper SQL, almacenamiento/cuota, permisos
   SQL, integridad de claves y pruebas offline son condiciones de avance.
8. **Captura privada, sellado y publicación local:** 10.3.2 llega como máximo a
   `capture_complete_private`; 10.3.3.2 añade `seal` y alcanza
   `sealed_private` con `manifest.json`/`manifest.sig` privados y
   `publishable=false`. 10.3.3.3 añade `publish` y alcanza `published` en un
   `transfer_root` temporal de laboratorio con `ready/<backup_id>/` completo
   tras un rename atómico y `verify`/`cleanup` ampliados. No se implementa
   publicación FTPS ni de producción; la canonicalización usa
   `backup-sentinel-canonical-json/1`, no una conformidad plena implícita con
   RFC 8785.
9. **Correcciones normativas 10.3.2 y contrato 10.3.3.2:** antes de implementar
   se fijan los contratos de: (4.1) formato binario Secretstream ya
   implementado en 10.3.3.2; (4.2) perfil JSON canónico; (4.3) cobertura SQL
   fail-closed; (4.4) lock durante todo el ciclo externo; (4.5)
   rutas/secretos/almacenamiento y rechazo de hardlinks; (4.6) estados privados.
   Las secciones 9.1, 11.1, 13.2, 14.3, 16.1, 16.2 y 20 desarrollan estas
   reglas y prevalecen sobre resúmenes anteriores.

## 8. Diagrama de arquitectura propuesta

```text
NEUBOX (usuario cPanel, sin SSH ni Python)
┌──────────────────────────────────────────────────────────────────────┐
│ Cron Jobs                                                            │
│   └─ /bin/sh  agent/php/bin/run-cron.sh  (wrapper POSIX validado)     │
│        │                                                             │
│        ├─ Fase PHP 1: prepare  ──► trabajo privado + plan SQL        │
│        ├─ mariadb-dump --defaults-file=... --result-file=...         │
│        ├─ Fase PHP 2: finalize ──► valida SQL y captura privada      │
│        └─ Fase PHP 3: seal (10.3.3.2) ──► staging/<id>/sealed/       │
│        └─ Fase PHP 4: publish (10.3.3.3, lab) ──► ready/<id>/       │
│           [backend shared_directory_lab; FTPS real no implementado]  │
│                                                                      │
│  Directorio privado 0700  (fuera de public_html y de la jaula FTP)   │
│  ┌───────────────────────────────────────────────────────────────┐   │
│  │ config/, secrets/ (0600), keys/ (0600), work/, staging/,      │   │
│  │ logs/, state/                                                 │   │
│  └───────────────────────────────────────────────────────────────┘   │
│                                                                      │
│  Directorio de transferencia (zona NO confiable)                     │
│  En 10.3.3.3 solo se valida un transfer_root temporal de laboratorio │
│  ┌───────────────────────────────────────────────────────────────┐   │
│  │ ready/<backup_id>/                                            │   │
│  │   files.zip.enc                                               │   │
│  │   database.sql.enc                                            │   │
│  │   manifest.json                                               │   │
│  │   manifest.sig        <-- último en publicarse                │   │
│  └───────────────────────────────────────────────────────────────┘   │
└──────────────────────────────────────────────────────────────────────┘
                              ▲
                              │ FTPS explícito, pasivo, TLS, CA/hostname verificados
                              │ (solo lectura para el trabajador local; nunca FTP claro)
┌─────────────────────────────┴────────────────────────────────────────┐
│ Entorno local (PC del operador; sin puertos entrantes)               │
│                                                                      │
│  sentinel_neubox/ (10.3.3.2: verify.py, decrypt.py, protocol.py)      │
│   ├─ verifica firma Ed25519 y manifiesto canónico con trust store    │
│   ├─ valida hashes, tamaños y framing; descifra offline controlado    │
│   ├─ [futuro] worker.py: lista/descarga FTPS ready/<backup_id>/       │
│   ├─ [futuro] secuencia/replay, staging local y ACK firmado           │
│   └─ [futuro] valida ZIP/SQL y publica en repositorio local durable   │
│                                                                      │
│  FastAPI local + React (lectura/catálogo/auditoría)                  │
│   └─ sin ejecución REAL; tick manual; RBAC y auditoría existentes    │
└──────────────────────────────────────────────────────────────────────┘
```

Fronteras de confianza:

- **Hosting privado:** contiene configuración, clave de firma y credenciales
  SQL; no está accesible por el directorio FTP.
- **Directorio de transferencia:** puede ser leído, escrito y borrado por la
  cuenta FTP; se trata como no confiable. La autenticidad se comprueba en local.
- **Entorno local:** custodia la clave privada de descifrado y las claves
  públicas de firma; no depende de que el hosting sea honesto para verificar.
- **FTP/TLS:** protege el transporte y autentica el servidor; no autentica el
  contenido ni impide que una cuenta comprometida publique o borre objetos.

## 9. Estructura propuesta del agente PHP

Ubicación propuesta, coherente con `agent/` existente:

```text
agent/php/
├── bin/
│   ├── backup-sentinel-agent.php   # entrada CLI; rechaza SAPI != cli
│   └── run-cron.sh                 # wrapper POSIX de dos fases (SQL/Cron)
├── src/
│   ├── bootstrap.php               # autoload sin Composer
│   ├── Cli/Application.php         # comandos: probe, run, prepare, finalize, fail, verify, cleanup, seal, publish
│   ├── Config/AgentConfig.php      # configuración validada e inmutable
│   ├── Config/ConfigLoader.php     # esquema estricto versionado y rutas
│   ├── Config/CryptoConfig.php     # configuración crypto opcional (10.3.3.2)
│   ├── Config/DatabaseOptions.php  # parser [client] con lista blanca
│   ├── Config/DatabaseSettings.php # ajustes de base de datos
│   ├── Config/SecretFile.php       # lectura 0600, propietario y no-symlink
│   ├── Capability/CapabilityProbe.php # extensiones, funciones, entorno y límites
│   ├── State/JobStore.php          # lock mkdir atómico, estados y directorios privados
│   ├── Files/SourcePlanner.php     # allowlist, exclusiones, rutas, symlinks, hardlinks
│   ├── Files/ZipCapture.php        # copia privada, ZIP, límites y política de cambios
│   ├── Database/InventoryCoverage.php # cobertura fail-closed y objeto esperado
│   ├── Database/DumpPlan.php       # plan/options privadas para el wrapper
│   ├── Database/DumpResult.php     # exit, job id, tamaño, marcador, hash y cobertura
│   ├── Metadata/PrivateMetadata.php # captura privada estructural, no publicable
│   ├── Metadata/CaptureVerifier.php # verificación de ZIP/SQL/hashes privados
│   ├── Crypto/CryptoKeys.php       # carga/validación de claves y KeyEnvelope
│   ├── Crypto/SecretStream.php     # Secretstream XChaCha20-Poly1305 y framing
│   ├── Crypto/KeyEnvelope.php      # Box Seal X25519 (sobre de 80 bytes)
│   ├── Crypto/Signer.php           # Ed25519 detached con dominio de firma
│   ├── Crypto/ArtifactAad.php      # AAD canónica y su SHA-256
│   ├── Crypto/PackageSealer.php    # sellado atómico y verificación previa
│   ├── Crypto/PackageVerifier.php  # verificación estructural/firma/hashes/framing
│   ├── Manifest/ManifestBuilder.php  # manifiesto cerrado de 19 claves
│   ├── Manifest/ManifestValidator.php # validación de esquema y coherencia
│   ├── Publish/SecurePublisher.php  # publicación atómica local (10.3.3.3)
│   ├── Audit/EventLog.php          # eventos JSON sanitizados, sin secretos
│   └── Support/                    # CanonicalJson, StrictJson, PathGuard, Platform, StorageBudget, FileUtil, etc.
├── config/
│   └── agent.example.json
└── tests/
    ├── run.php                     # runner nativo (15 pruebas)
    ├── crypto_helper.php           # vectores y operaciones para pruebas Python
    └── publication_helper.php      # publicación con presupuesto/fallos/pausas (10.3.3.3)
```

`Crypto/*`, `Manifest/*`, `Config/CryptoConfig.php`,
`sentinel_neubox/{protocol,verify,decrypt}.py` están implementados en 10.3.3.2.
`Publish/SecurePublisher.php` está implementado en 10.3.3.3 para el backend
local `shared_directory_lab`; `Retention/*`, `FtpsUpload.php`,
`sentinel_neubox/worker.py`, `repository.py` y el journal de replay siguen
pendientes de fases posteriores y **no** se implementan ni se simulan aquí. El
wrapper no usa manifiesto publicable: solo consume el plan privado
`dump-plan.env` y los archivos de resultado del trabajo.

No se propone Composer ni dependencias externas: solo PHP 8.2 CLI con
extensiones estándar. La implementación futura debe usar `declare(strict_types=1)`,
namespace `BackupSentinel\Agent`, y no crear endpoints web ni archivos bajo
`public_html`. Las funciones de proceso (`proc_open`, `exec`, `shell_exec`,
`system`, `passthru`) no se usan; `capability/probe` las reporta como no
disponibles sin intentar sortear `disable_functions`.

Responsabilidades mínimas y separación:

- **Config/SecretFile:** rechazo de JSON con claves duplicadas, campos
  desconocidos, rutas no canónicas, symlinks, permisos peligrosos y secretos
  embebidos.
- **Capability/Probe:** detecta versión PHP, ZipArchive, PDO MySQL, OpenSSL,
  Sodium, hash/json/zlib, `random_bytes`, límites de memoria y tiempo; registra
  resultados sanitizados con códigos `available`/`missing`/`unverified`.
- **State/Lock:** evita dos ejecuciones concurrentes; no depende de `flock` ni
  `proc_open`. Un lock obsoleto no se rompe automáticamente por PID.
- **Files/SourcePlanner + ZipCapture:** captura archivos permitidos; no sigue
  symlinks; aplica límites y presupuesto; registra advertencias de cambios.
- **Database/DumpPlan + DumpResult:** prepara el trabajo y valida el resultado
  del wrapper; nunca construye ni ejecuta comandos desde PHP.
- **Crypto:** implementado en 10.3.3.2 con libsodium; cifra y firma el paquete
  privado en `sealed/` y lo preverifica. Nunca publica ni usa la clave privada
  de recuperación.
- **Manifest:** constructor y validador cerrados; `manifest.json` privado de 19
  claves con `aad_sha256`, `ciphertext_sha256`, tamaños y firma de dominio.
- **Publish:** `SecurePublisher` implementado en 10.3.3.3 para el laboratorio:
  valida el paquete sellado, copia a un candidato oculto, verifica, crea
  `ready/` si falta y promueve con un rename en el mismo filesystem bajo gate
  `fixture`/modo de prueba; documenta la ausencia de `RENAME_NOREPLACE` y la
  ventana TOCTOU residual. No incluye backend de producción ni FTPS.
- **Audit/EventLog:** append-only, JSON sanitizado; no guarda contraseñas,
  contenido SQL, claves ni rutas completas de usuario en logs operativos.

### 9.1 Flujo SQL sin `proc_open`

```text
Cron
  └─ /bin/sh agent/php/bin/run-cron.sh \
       --config=<privado>/agent.json --private-root=<privado> \
       --type=DATABASE|FULL [--php=<solo test>]
       1. set -eu; umask 077; LC_ALL=C; sin eval/source/pipefail; sin secretos en argv
       2. valida argumentos, modo 0700/0600, tipo, PHP permitido y llama:
          php agent.php prepare --config=... --type=...
          (el proceso PHP adquiere y CONSERVA el lock state/run.lock)
       3. el wrapper lee job_id/token/type del lock con formato estricto,
          valida dump-plan.env, database.cnf 0600, binario aprobado y
          ausencia de resultados previos; llama en subshell con ulimit -f/-t:
          /usr/bin/mariadb-dump --defaults-file=<privado>/database.cnf \
            <opciones fijas del perfil> --databases <base>
            > work/<job>/dump.sql.part 2> work/<job>/dump.stderr
       4. escribe dump.exit/dump.job; valida exit 0, tamaño, job id y
          marcador final; si algo falla llama fail --reason=<code> y cleanup
       5. si todo es válido llama finalize; si finalize falla llama fail y cleanup
       6. si finalize termina bien llama cleanup; solo cleanup libera el lock
          propio; una interrupción deja el lock para recuperación manual
```

El wrapper es un script POSIX mínimo privado, versionado y de modo `0700`, sin
`eval`, sin `pipefail` no portable, sin `source` de contenido generado y sin
secretos en la línea de Cron. `prepare` crea el directorio de trabajo con
nombre único, captura archivos si aplica y deja el estado `dump_pending` con
plan privado `work/<job>/dump-plan.env`; el wrapper no interpreta JSON generado,
valida cada valor de formato `KEY=value` contra su lista blanca y comprueba
explícitamente cada código de salida. La contraseña se lee exclusivamente del
archivo de opciones `database.cnf` `0600`; nunca se pasa como argumento, no se
imprime y `stderr` del dump no se registra en logs ni en la salida del wrapper.
Solo se admite un binario `/usr/bin/mariadb-dump` o `/usr/local/bin/mariadb-dump`
en producción; los ejecutables simulados solo se permiten bajo
`BACKUP_SENTINEL_TEST_MODE=1` y dentro de `BACKUP_SENTINEL_TEST_ROOT`.

El wrapper de shell es una dependencia a validar en 10.3.2/10.3.4. Si no se
puede ejecutar de forma compatible desde Cron, la alternativa es un comando
directo de Cron para `mariadb-dump` con opciones fijas y una fase PHP posterior
de finalización; no se usará `proc_open` ni una función de proceso no
confirmada. No se implementa en 10.3.2 un comando de ruptura automática de
locks; la recuperación de un lock obsoleto es manual y auditada.

## 10. Protocolo de respaldo y publicación

### 10.1 Identificador y árbol publicado

Formato: `backup-sentinel-neubox-agent/1`.

> **Estado 10.3.3.3:** el árbol `ready/<backup_id>/` se crea únicamente en un
> `transfer_root` temporal de laboratorio mediante `publish`, que valida el
> paquete sellado y lo promueve con rename atómico en el mismo filesystem. El
> paquete cifrado y firmado permanece también en `staging/<backup_id>/sealed/`
> con las mismas entradas, modo `0700`/`0600` y `publishable=false`. No existe
> backend FTPS ni publicación de producción.

```text
ready/
└── <backup_id>/                    # UUIDv4 canónico en minúsculas
    ├── files.zip.enc               # solo si backup_type es FILES o FULL
    ├── database.sql.enc            # solo si backup_type es DATABASE o FULL
    ├── manifest.json               # JSON canónico; último marcador de disponibilidad
    └── manifest.sig                # Ed25519 detached, 64 bytes
```

Reglas:

- El directorio `ready/<backup_id>/` contiene exactamente los nombres esperados
  para su `backup_type`; cualquier entrada adicional o ausente se rechaza.
- Ningún ZIP, SQL, log, clave o configuración se publica en claro en el
  directorio de transferencia.
- `manifest.json` y `manifest.sig` son metadatos no confidenciales: no incluyen
  rutas absolutas, nombres de tablas, contraseñas ni contenido de archivos.
- No se admite un `.part` dentro de `ready/<backup_id>/`. El staging vive en el
  directorio privado.
- El directorio de transferencia es desechable para el atacante: puede borrar o
  sustituir objetos. Su disponibilidad no es una garantía de custodia. En
  10.3.3.3 los únicos destinos permitidos son un `transfer_root` `0700` dentro
  de `sys_get_temp_dir()` o `/dev/shm` local; `ready/<backup_id>/` se crea al
  publicar y recibe los artefactos cifrados, `manifest.json` y `manifest.sig`
  juntos mediante el rename del directorio candidato.

### 10.2 Secuencia de publicación

> **Estado 10.3.3.3:** los pasos 1–8 están implementados mediante `prepare` →
> captura/`finalize` → `seal`, con preverificación y promoción a
> `staging/<backup_id>/sealed/`. Los pasos 9–11 están implementados para el
> backend local `shared_directory_lab` mediante `publish`: copia verificada a
> `.publishing.<id>.<hex>/`, verificación del candidato, `rename()` same-FS a
> `ready/<backup_id>/` y verificación posterior. No hay backend FTPS ni
> publicación de producción.

1. Adquirir lock; comprobar capacidad y configuración.
2. Crear `staging/<backup_id>/` privado con `0700`; generar `backup_id` UUIDv4.
3. Capturar archivos y/o preparar SQL según `backup_type`.
4. Construir artefactos internos en staging privado; calcular tamaños y hashes.
5. Cifrar cada artefacto en streaming con clave aleatoria por artefacto; obtener
   `ciphertext_sha256` y `ciphertext_size_bytes`.
6. Construir `manifest.json` canónico con el estado `complete`.
7. Firmar el manifiesto con Ed25519 y escribir `manifest.sig`.
8. Validar el paquete completo en staging (incluida la verificación de firma).
9. Publicar el paquete en `ready/<backup_id>/` solo bajo el gate de
   laboratorio: copiar las entradas cifradas, `manifest.json` y `manifest.sig`
   a un candidato oculto, verificar el candidato, crear `ready/` si falta y
   promover con un único `rename()` de directorio en el mismo filesystem. Todas
   las entradas se hacen visibles juntas; no hay `.part` en el destino.
10. Verificar el destino publicado, reconciliar/reintentar de forma idempotente
    si el destino ya existe y es válido, registrar auditoría `job.published` y
    transicionar a `published`; el lock permanece hasta `cleanup`. El staging
    privado y el paquete sellado se conservan.
11. Si falla cualquier paso anterior al rename, no dejar un objeto aceptable en
    `ready/`, eliminar solo el candidato propio y conservar estado
    `sealed_private`, lock y evidencia mínima para diagnóstico. Un fallo
    posterior al rename deja el destino válido para reconciliación idempotente;
    un destino incompatible se conserva y produce `publish_target_exists`.

La publicación implementada en 10.3.3.3 es un backend de directorio compartido
**de laboratorio**: staging privado y `ready/` en el mismo filesystem, bajo lock
propio, `transfer_root` temporal `0700` y rename de directorio. **PHP estándar
no ofrece `RENAME_NOREPLACE`**; el código comprueba el destino antes y después
del rename, reconcilia un destino ya válido y rechaza colisiones con
`publish_target_exists`, pero queda una ventana TOCTOU residual frente a un
atacante con el mismo UID. No se afirma atomicidad equivalente a
`sentinel_core/durable.py` ni durabilidad ante corte de energía (no se hace
`fsync` del directorio padre). La alternativa de subida FTPS
(`Publish/FtpsUpload.php`) queda reservada y gateada a una prueba de capacidades
y a una autorización posterior; subiría nombres parciales y publicaría el
manifiesto al final, sin declarar atomicidad de servidor FTP.

### 10.3 Secuencia de descarga y verificación local

El futuro `sentinel_neubox/worker.py` debe:

1. Listar únicamente directorios `ready/<uuid>/` y limitar el número de
   candidatos. No descargar directorios con nombres no UUID.
2. Descargar `manifest.json` y `manifest.sig` con límites estrictos de tamaño.
3. Verificar que `manifest.json` es canónico y que la firma Ed25519 detached
   es válida con una clave pública fijada para `(site_id, source_id, agent_id)`.
4. Validar identidad: `site_id`, `source_id`, `agent_id`, `backup_id` y
   `signing_key_id` deben coincidir con la cuenta local configurada.
5. Aplicar anti-replay: consultar journal por `(site_id, source_id, backup_id)`
   y `(site_id, source_id, agent_id, sequence_number)`. Duplicado exacto firmado
   es idempotente; una secuencia ya aceptada con otro manifiesto, una secuencia
   menor o un identidad distinta se rechaza. Huecos de secuencia se registran
   como alerta/reconciliación, no se asumen normales.
6. Verificar la lista exacta de artefactos y límites de tamaño antes de
   descargar; descargar en streaming a `.incomplete/`, reanudando solo con
   offset persistido y validación de que el manifiesto no cambió.
7. Comprobar `ciphertext_sha256` y `ciphertext_size_bytes` contra el manifiesto.
8. Descifrar solo en staging local, con la clave privada X25519 offline; el
   proceso local de descarga no debe tener la clave privada de firma remota ni
   la identidad de recuperación si no es necesario.
9. Verificar la estructura interna del ZIP y del SQL, y publicar en el
   repositorio local con el mecanismo durable existente o su adaptación.
10. Escribir un ACK local firmado con `disposition=stored_verified` y
    `cleanup_authorized=false`; nunca borrar el remoto a partir de este ACK.

### 10.4 ACK local propuesto

Formato `backup-sentinel-neubox-ack/1`, independiente del ACK v1:

```json
{
  "format": "backup-sentinel-neubox-ack/1",
  "receipt_id": "3a6c0d1e-6e5e-4d3a-9d1d-0b4c7c8f0a11",
  "site_id": "site_demo",
  "source_id": "web_demo",
  "agent_id": "neubox_demo",
  "backup_id": "c0ffee00-1111-4222-8333-444455556666",
  "manifest_sha256": "64 hex",
  "artifact_sha256": ["..."],
  "verified_at": "2026-12-17T00:00:00Z",
  "disposition": "stored_verified",
  "cleanup_authorized": false
}
```

`cleanup_authorized` es siempre `false` en 10.3.x. La retención remota no se
activa en las subfases de implementación/pruebas offline.

## 11. Manifiesto versionado

### 11.1 Forma canónica

Perfil normativo propio: **`backup-sentinel-canonical-json/1`**. Es un
subconjunto documentado y versionado, no una afirmación de conformidad plena
con RFC 8785. Reglas obligatorias:

- documento UTF-8 sin BOM, un único valor raíz objeto o lista, sin datos
  posteriores; el documento canónico termina en un único `\n`;
- sin espacios ni saltos de línea fuera de cadenas; separadores `,` y `:`;
- claves de objeto ordenadas por code point Unicode (equivalente a ordenar
  por bytes UTF-8) y únicas; el parser propio rechaza duplicados incluso si
  llegan con escapes distintos (`"a"` y `"\u0061"`);
- cadenas con escape mínimo: `"`, `\`, controles con `\b \f \n \r \t` o
  `\u00xx`; caracteres `0x7F..0xFFFF` y pares sustitutos de planos astrales se
  escapan como `\uXXXX` (equivalente a `ensure_ascii=True` de Python); `/` no
  se escapa;
- solo enteros seguros en `[-9007199254740991, 9007199254740991]`; se rechazan
  floats, exponentes, `-0`, enteros fuera de rango, `NaN`/`Infinity`;
- booleanos y `null` reales; sin campos implícitos ni coerción de tipos; el
  `{}` vacío se distingue de `[]` mediante el tipo `JsonObject`;
- los esquemas de consumidores son cerrados: campos desconocidos o faltantes
  se rechazan en configuración, plan, estado, índice y metadatos privados.

La verificación de firma se hace sobre los **bytes exactos recibidos** del
manifiesto, sin reserializar. Hasta 10.3.2 el perfil se aplicaba solo a estado,
índice y metadatos privados; en 10.3.3.2 se aplica también a `manifest.json` y
a la AAD. Los bytes canónicos PHP y Python deben ser idénticos byte a byte,
incluido el `\n` final; cualquier diferencia se rechaza. El manifiesto privado
se firma con Ed25519 detached usando el dominio
`"backup-sentinel-neubox-manifest/1\n"` y la firma se guarda en
`sealed/manifest.sig` (64 bytes).

### 11.2 Campos obligatorios

| Campo | Tipo y validación |
|---|---|
| `schema_version` | Entero `1` |
| `manifest_format` | Constante `backup-sentinel-neubox-manifest/1` |
| `agent_version` | Versión semántica acotada, p. ej. `1.0.0` |
| `backup_id` | UUIDv4 canónico en minúsculas; coincide con el directorio |
| `site_id` | Identificador `[A-Za-z0-9_][A-Za-z0-9_-]{0,62}` |
| `source_id` | Identificador con la misma regla |
| `agent_id` | Identificador con la misma regla |
| `sequence_number` | Entero `1..9007199254740991`; único por sitio/fuente/agente; suministrado a `seal` bajo lock |
| `created_at_utc` | ISO 8601 UTC con sufijo `Z`; no futuro más de 120 s en local |
| `completed_at_utc` | UTC con `Z`; `>= created_at_utc` |
| `backup_type` | `FILES`, `DATABASE` o `FULL` |
| `status` | `complete` (nunca se publica `failed` ni `incomplete`) |
| `artifacts` | Lista cerrada de 1 o 2 artefactos exactos según `backup_type`, sin duplicados |
| `encryption` | Cerrado: `artifact_suite`, `encryption_key_id`, `key_envelope_suite`; sin claves en claro |
| `signature` | `algorithm=Ed25519`, `key_id`, `signed_object=manifest.json`, dominio |
| `restore` | Alcance y notas de restauración no sensibles |
| `warnings` | Lista de cadenas acotadas (máx. 64, 512 bytes cada una) |
| `errors` | Lista vacía cuando `status=complete` |
| `tools` | Versiones no sensibles de PHP, ZipArchive y utilidades usadas |

### 11.3 Artefactos

Cada elemento de `artifacts` es un objeto cerrado:

| Campo | Descripción |
|---|---|
| `name` | Nombre fijo: `files.zip.enc` (`FILES`) o `database.sql.enc` (`DATABASE`) |
| `kind` | `FILES` o `DATABASE`, coherente con `name` |
| `plaintext_format` | `zip` o `mariadb-dump-sql` |
| `ciphertext_size_bytes` | Fórmula exacta de Secretstream: `24 + frames×4 + plaintext + frames×17` |
| `ciphertext_sha256` | 64 hex minúsculas del archivo cifrado completo |
| `plaintext_size_bytes` | Entero `0..8589934592` (máximo 8 GiB) |
| `encryption` | Objeto cerrado: `format`, `encryption_key_id`, `chunk_size_bytes=1048576`, `header_bytes=24`, `aad_format`, `aad_sha256` y `key_envelope` |

`FILES` contiene exactamente `files.zip.enc`; `DATABASE` exactamente
`database.sql.enc`; `FULL` ambos. La clave de contenido nunca aparece en claro
en el manifiesto ni en logs. `key_envelope` es cerrado (`format`,
`recipient_key_id`, `sealed_key_base64`); `sealed_key_base64` es Base64 canónico
de 80 bytes y `recipient_key_id` debe coincidir con `encryption_key_id`.
`aad_sha256` se recalcula desde la AAD canónica y debe coincidir.

### 11.4 Ejemplo sintético

Vista indentada de ejemplo (los bytes canónicos no llevan indentación, ordenan
las claves por code point y terminan en `\n`):

```json
{
  "schema_version": 1,
  "manifest_format": "backup-sentinel-neubox-manifest/1",
  "agent_version": "0.1.0",
  "backup_id": "c0ffee00-1111-4222-8333-444455556666",
  "site_id": "site_demo",
  "source_id": "web_demo",
  "agent_id": "neubox_demo",
  "sequence_number": 42,
  "created_at_utc": "2026-12-17T00:00:00Z",
  "completed_at_utc": "2026-12-17T00:01:00Z",
  "backup_type": "FULL",
  "status": "complete",
  "artifacts": [
    {
      "name": "files.zip.enc",
      "kind": "FILES",
      "plaintext_format": "zip",
      "ciphertext_size_bytes": 12045,
      "ciphertext_sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
      "plaintext_size_bytes": 12000,
      "encryption": {
        "format": "sodium-secretstream-xchacha20poly1305/v1",
        "encryption_key_id": "local-recovery-x25519-v1",
        "chunk_size_bytes": 1048576,
        "header_bytes": 24,
        "aad_format": "backup-sentinel-secretstream-aad/1",
        "aad_sha256": "f6f6ea9291fc98ad79f8369424c35c7d978585268cdb65e4e0a569ca91138559",
        "key_envelope": {
          "format": "sodium-box-seal-x25519-xsalsa20poly1305/v1",
          "recipient_key_id": "local-recovery-x25519-v1",
          "sealed_key_base64": "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8gISIjJCUmJygpKissLS4vMDEyMzQ1Njc4OTo7PD0+P0BBQkNERUZHSElKS0xNTk8="
        }
      }
    },
    {
      "name": "database.sql.enc",
      "kind": "DATABASE",
      "plaintext_format": "mariadb-dump-sql",
      "ciphertext_size_bytes": 22045,
      "ciphertext_sha256": "fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210",
      "plaintext_size_bytes": 22000,
      "encryption": {
        "format": "sodium-secretstream-xchacha20poly1305/v1",
        "encryption_key_id": "local-recovery-x25519-v1",
        "chunk_size_bytes": 1048576,
        "header_bytes": 24,
        "aad_format": "backup-sentinel-secretstream-aad/1",
        "aad_sha256": "4b411892031e0ee8ea881e0e6247679ef21ad5fca9a9910d7aea5632632bd226",
        "key_envelope": {
          "format": "sodium-box-seal-x25519-xsalsa20poly1305/v1",
          "recipient_key_id": "local-recovery-x25519-v1",
          "sealed_key_base64": "AQIDBAUGBwgJCgsMDQ4PEBESExQVFhcYGRobHB0eHyAhIiMkJSYnKCkqKywtLi8wMTIzNDU2Nzg5Ojs8PT4/QEFCQ0RFRkdISUpLTE1OT1A="
        }
      }
    }
  ],
  "encryption": {
    "artifact_suite": "sodium-secretstream-xchacha20poly1305/v1",
    "encryption_key_id": "local-recovery-x25519-v1",
    "key_envelope_suite": "sodium-box-seal-x25519-xsalsa20poly1305/v1"
  },
  "signature": {
    "algorithm": "Ed25519",
    "key_id": "site-demo-signing-v1",
    "signed_object": "manifest.json",
    "signature_domain": "backup-sentinel-neubox-manifest/1"
  },
  "restore": {
    "scope": "site",
    "requires_isolated_target": true,
    "files_consistency": "live-filesystem-best-effort",
    "database_consistency": "single-transaction-innodb-when-supported"
  },
  "warnings": [],
  "errors": [],
  "tools": {
    "php": "8.3.6",
    "ziparchive": "available",
    "mariadb_dump": "configured"
  }
}
```

Los valores `aad_sha256` y `ciphertext_sha256` de este ejemplo son sintéticos y
solo ilustran el formato; los `sealed_key_base64` son Base64 canónico de 80
bytes de ejemplo, no claves reales. `manifest.sig` es la firma Ed25519 detached
(64 bytes) sobre `"backup-sentinel-neubox-manifest/1\n"` concatenado con los
bytes canónicos exactos de `manifest.json`. El dominio evita reutilizar firmas
de otros formatos. El receptor verifica la firma antes de validar el esquema o
descifrar o procesar el contenido.

### 11.5 Límites

- Tamaño máximo de `manifest.json`: **64 KiB**; `manifest.sig`: exactamente 64
  bytes.
- Cantidad exacta de artefactos: uno para `FILES`/`DATABASE` y dos para `FULL`;
  no se admiten nombres fuera de `files.zip.enc` y `database.sql.enc`.
- `backup_id` no se reutiliza. `sequence_number` se suministra a `seal` bajo
  lock; un fallo antes de completar el paquete puede dejar un hueco, que se
  registra como advertencia de reconciliación y no autoriza reutilizar el ID.
- Un manifiesto con `warnings` puede ser válido; un manifiesto con `errors` no
  es publicable. Los warnings no pueden contener contenido de archivos, SQL,
  contraseñas, rutas absolutas ni claves.
- Los campos `tools` y versiones son informativos y no se usan como sustituto
  de la capability local.

## 12. Modelo de amenazas

Activos: contenido de archivos, datos SQL, integridad del respaldo, identidad
del sitio, claves privadas de descifrado, clave de firma remota, credenciales
SQL/FTPS, disponibilidad de la copia y auditabilidad.

| Amenaza | Vector | Control de diseño | Riesgo residual |
|---|---|---|---|
| Sustracción o borrado en FTP | Cuenta FTP usada por tercero | Copia local oportuna, firma/manifiesto, alertas por objeto esperado ausente y retención local; no confiar en ACK | DoS y pérdida de copias remotas si no se descargó; no se puede impedir con FTP |
| Sustitución de respaldo y checksum | Escritura en `ready/` | Firma Ed25519 sobre manifiesto, hashes de ciphertext y verificación local; un atacante sin clave no puede forjar | Clave de firma remota comprometida puede firmar hasta revocación |
| Replay / rollback | Reutilizar objeto antiguo | Identidad `site_id/source_id/agent_id`, journal de `(backup_id)` y secuencia, rechazo de secuencias antiguas y detección de huecos | Borrado de histórico remoto puede ocultar ausencia; alertas y custodia local |
| Confusión de sitio/origen | Copiar paquete entre cuentas | Vinculación de identidad y clave pública por cuenta local; rechazo de discrepancias | Error de configuración local; validar en preflight |
| Interceptación de transporte | Red/Proxy | FTPS explícito pasivo, TLS, CA y hostname verificados; sin FTP claro | Compromiso del host/proveedor; no se confía en el host para autenticidad |
| Compromiso del agente PHP | UID del hosting o dependencia | Clave de firma limitada al sitio; no hay clave privada de descifrado; clave remota fuera de FTP; rotación/revocación | Puede leer datos de origen y firmar paquetes falsos mientras esté activo; detectar por integridad de código/auditoría y rotar |
| Fuga de credenciales SQL/FTPS | argv, logs, permisos, web | Archivos `0600`/`0700`, sin secretos en Cron, logs sanitizados, fuera de `public_html`, sin endpoint web | Acceso al UID del hosting; limitar privilegios y rotar |
| Robo de clave privada local | Disco/PC local | Clave offline cifrada en custodia; no está en central activa ni en hosting; separar roles | Pérdida/robo físico; custodia externa y prueba de recuperación |
| Paquete malicioso / ZIP bomba | Productor comprometido o error | Verificación de firma/hash, límites de tamaño/expansión/miembros/rutas, sin symlinks, extracción controlada | Aún se ejecuta SQL confiable solo en instancia aislada; no importar paquetes de origen no confiable |
| SQL con objetos/privilegios insuficientes | Dump parcial o fallo | Inventario previo de objetos, opciones explícitas, fail-closed si faltan privilegios/rutinas/eventos, validación local | Consistencia entre archivos y BD no es atómica; limitaciones de InnoDB |
| Path traversal/symlink | Config o archivos de origen | Allowlist de directorios, normalización canónica, rechazo de `..`/absolutos/symlinks, no seguir enlaces | Sitios que dependen de symlinks requerirán política futura probada |
| Disco lleno/cuota | Presupuesto desconocido | Chequeo de espacio y límites antes/durante; staging acotado; no reserva `posix-fallocate`; fallo sin publicar | Cuota real no medida; gate de medición antes de piloto |
| Caída/corte durante captura | Proceso interrumpido | Staging privado, lock persistente, limpieza de parciales propios, manifiesto al final, sin auto-promoción | Lock obsoleto y temporales residuales; requieren inspección/limpieza autorizada |
| Pérdida de claves | Pérdida de custodia offline | Dos copias offline independientes, IDs de clave, pruebas de descifrado con histórico | Sin custodia real, datos irrecuperables; no hay backdoor |
| Error operativo | Configuración incorrecta | Validación estricta, preflight, salida de códigos, auditoría, ensayos con fixture | Operador con acceso al hosting puede degradar el servicio |

El modelo no asume que el proveedor o la cuenta FTP sean honestos. La
autenticidad descansa en la clave de firma remota y el pin local; la
confidencialidad descansa en la clave pública de recuperación local y en el
cifrado autenticado antes de publicar.

## 13. Estrategia criptográfica

### 13.1 Primitivas propuestas

- **Cifrado de artefactos:** libsodium `secretstream` XChaCha20-Poly1305
  (`sodium_crypto_secretstream_xchacha20poly1305_*`), con clave aleatoria de 32
  bytes por artefacto, cabecera estándar de 24 bytes, bloques de 1 MiB y tag
  final. No se implementan primitivas propias ni se sustituye por
  `openssl_encrypt`, XOR, Base64 o compresión sola.
- **Protección de clave de contenido:** `sodium_crypto_box_seal` con clave
  pública X25519 de recuperación local. El hosting solo dispone de la clave
  pública; la clave privada nunca se copia al hosting ni al FTP.
- **Autenticidad del manifiesto:** Ed25519 detached
  (`sodium_crypto_sign_detached`/`verify_detached`), clave de firma remota
  propia del agente fuera del directorio FTP; clave pública fijada en el trust
  store local por `(site_id, source_id, agent_id, key_id)`.
- **Separación de dominios:** el mensaje firmado incluye el prefijo exacto
  `backup-sentinel-neubox-manifest/1\n`; las claves de cifrado y firma son
  distintas y tienen IDs independientes.
- **Integridad de metadatos:** SHA-256 de ciphertext y tamaños dentro del
  manifiesto firmado. SHA-256 por sí solo no se usa como autenticación.

### 13.2 Formato del artefacto cifrado (implementado en 10.3.3.2)

`files.zip.enc` y `database.sql.enc` usan el contenedor binario implementado en
`Crypto/SecretStream.php` y validado en `sentinel_neubox/`; el contrato
normativo completo está en
[protocolo criptográfico 10.3.3.2](../security/phase-10.3.3.2-crypto-protocol.md):

1. **Cabecera:** bloque `H` de 24 bytes exactos producido por `init_push`;
   cualquier archivo con menos de 24 bytes o cabecera inválida se rechaza.
2. **Registro:** cada frame de libsodium se encapsula como
   `uint32_be(frame_len) || frame_bytes`; el prefijo de longitud **no** forma
   parte del frame que recibe libsodium. Endianness fijo: big-endian, 4 bytes.
3. **Tamaños:** `frame_len` entre 17 y `1048576 + 17`; todos los frames no
   finales tienen plaintext de `1048576` bytes exactos (frame de 1 MiB + 17
   bytes de tag); el frame final tiene plaintext de `0..1048576` bytes y usa
   `TAG_FINAL`. `TAG_MESSAGE` solo se permite en frames no finales no vacíos.
   El ciphertext mide `24 + frames×4 + plaintext + frames×17`, con
   `frames = floor(plaintext/1048576) + 1`; plaintext máximo 8 GiB.
4. **AAD:** bytes UTF-8 de un objeto canónico cerrado con `schema_version=1`,
   `aad_format="backup-sentinel-secretstream-aad/1"`, `backup_id`,
   `artifact_name`, `key_id`, `plaintext_format` y `plaintext_size_bytes`. El
   manifiesto guarda `aad_format` y `aad_sha256`, que se recalcula y compara.
   No se usa AAD vacío implícito ni se concatena texto libre.
5. **Casos límite:** archivo vacío = cabecera + un frame final con plaintext
   vacío (`frame_len=17`, `TAG_FINAL`); un archivo de exactamente `N*1 MiB`
   termina con un frame final vacío adicional (no se admite un frame de
   `TAG_MESSAGE` sin final); nunca se aceptan frames después de `TAG_FINAL`.
6. **Rechazo:** truncamiento en cabecera/prefijo/frame/tag, longitud cero o
   fuera de rango, `frame_len` que exceda el límite, bytes extra tras el tag
   final, `TAG_FINAL` ausente o repetido, `TAG_PUSH` desconocido, tag inválido
   o AAD/clave incorrectos. La autenticación fallida se distingue del framing
   inválido. El descifrador lee hasta EOF, exige exactamente un final y no
   publica plaintext fuera de un directorio de salida autorizado; memoria
   acotada a un frame más buffers de streaming.
7. **Vectores de interoperabilidad:** `tests/test_phase10332_crypto.py` y
   `agent/php/tests/run.php` cubren PHP 8.3.6 ↔ Python 3.12.3/PyNaCl 1.6.2 con
   vacío, 1 byte, `1 MiB-1`, `1 MiB`, `1 MiB+1` y corrupción de cabecera,
   cuerpo, tag, prefijo, longitud declarada, clave y AAD. La ausencia de Sodium
   sigue siendo gate bloqueante y no se sustituye por otro AEAD.

### 13.3 Claves, versionado y rotación

| Material | Dónde vive | Quién lo usa | Regla |
|---|---|---|---|
| Clave pública de recuperación X25519 | Hosting (config) y entorno local | Agente PHP / trabajador local | ID versionado; rotación con IDs nuevos |
| Clave privada de recuperación X25519 | Custodia offline, nunca hosting/FTP/API | Recuperación local | `0600`, dos copias offline independientes |
| Clave privada de firma Ed25519 | Directorio privado del hosting `0600` | Agente PHP | Nunca en FTP, logs, argv ni Git; rotación y revocación |
| Claves públicas de firma | Trust store local por cuenta | Verificador local | Pin histórico por `key_id`; no aceptar claves no registradas |
| Credenciales SQL | Archivo de opciones `0600` privado | Wrapper `mariadb-dump` | Mínimo privilegio, sin argv, rotación |
| Credenciales FTPS | Archivo secreto `0600` privado (si aplica) | Cliente FTPS del agente o worker local | Nunca en URL/logs/Cron |

Una clave antigua se conserva mientras existan respaldos históricos que la
requieran. No se recifran ni sobrescriben históricos silenciosamente. La pérdida
total de claves privadas de recuperación hace irrecuperables los datos; no hay
puerta trasera.

### 13.4 Gates criptográficos

1. `extension_loaded('sodium')` y todas las funciones secretstream, box_seal y
   sign_detached disponibles en PHP CLI de NEUBOX.
2. La extensión OpenSSL/ZipArchive confirmada no se considera sustituto de
   Sodium para AEAD; si Sodium falta, **no se publica**.
3. **PyNaCl:** `PyNaCl>=1.6,<2` está registrado en `requirements-local.txt`,
   fijado como `pynacl==1.6.2` en `requirements-local.lock` y `pip check`
   informa que no hay requisitos rotos. La interop PHP 8.3.6 ↔ Python
   3.12.3/PyNaCl 1.6.2 está validada offline; no se instalaron paquetes en esta
   fase.
4. Vectores de prueba: ciphertext con clave correcta/incorrecta, alteración de
   un byte en cabecera/cuerpo/tag, truncamiento en cada posición límite,
   archivo vacío, chunk de 1 MiB y final tag ausente, manifiesto con firma
   inválida, clave rotada y dominio de firma incorrecto. Cubiertos en
   `tests/test_phase10332_crypto.py`, `agent/php/tests/run.php` y el informe
   10.3.3.1; los vectores nuevos de esta fase están en la matriz 10.3.3.2.
5. La ausencia de Sodium no se compensa con otro algoritmo ni con texto claro.
   Cualquier alternativa requiere una decisión y una fase nuevas. La
   compatibilidad con el Sodium de PHP 8.2/NEUBOX sigue pendiente.

## 14. Estrategia de compatibilidad NEUBOX

### 14.1 Evidencia actualizada

La siguiente tabla recoge la evidencia experimental suministrada para esta
fase. No fue obtenida por una conexión de este repositorio. Las filas
`UNVERIFIED`/`UNSUPPORTED` no se cubren con suposiciones y son gates para
10.3.2–10.3.4 y para cualquier piloto posterior.

| Capacidad | Estado | Consecuencia de diseño |
|---|---|---|
| cPanel 138.0 build 40 | CONFIRMED (suministrado) | Administración manual; no hay shell interactiva asumida |
| Apache 2.4.71 | CONFIRMED (suministrado) | No se usa como runtime del agente |
| PHP CLI 8.2.36 en `/usr/local/bin/php` | CONFIRMED (suministrado) | Runtime objetivo; no hay PHP 8.2 local |
| MariaDB 11.4.13 | CONFIRMED (suministrado) | Motor de origen; la versión del cliente no garantiza privilegios |
| `mariadb-dump` en `/usr/bin/mariadb-dump` | CONFIRMED (suministrado) | Exportación SQL mediante wrapper/Cron; no desde PHP con procesos |
| ZipArchive, OpenSSL, PDO MySQL | CONFIRMED (suministrado) | Base para ZIP, TLS y validación SQL; no acredita AEAD |
| Cron Jobs funcional | CONFIRMED (suministrado) | Único disparador; requiere wrapper y lock validados |
| `memory_limit=512 MB`, `max_execution_time=0` | CONFIRMED (suministrado) | Permite diseño acotado, no elimina cuotas/CPU del proveedor |
| `proc_open` | UNSUPPORTED (suministrado) | PHP no ejecuta comandos; wrapper de shell en dos fases |
| `exec`, `shell_exec`, `system`, `passthru` | UNVERIFIED | No se usan ni se prueban para eludir restricciones |
| `flock` | UNVERIFIED | Lock con `mkdir`/apertura exclusiva; sin asumir `flock` |
| Extensión Sodium | UNVERIFIED | Gate criptográfico bloqueante; sin fallback |
| Tokens/API de cPanel | UNVERIFIED | No se usan; no hay endpoints web |
| SSH, Git, Python, Node.js, Docker, root, procesos residentes | UNSUPPORTED (suministrado) | Descartados para el agente |
| `open_basedir`, `disable_functions`, PATH de Cron | UNVERIFIED | Probe en 10.3.2; sin desactivarlos |
| Cuota, inodos, CPU/RAM, ventana de Cron | UNVERIFIED | Presupuesto y gate de medición antes de piloto |
| FTPS explícito puerto 21, pasivo, TLS 1.3, CA/hostname validados | CONFIRMED (suministrado) | Transporte del trabajador local/agente según backend; nunca FTP claro |
| Hostname `<HOSTING_HOSTNAME>` observado | CONFIRMED (suministrado) | Configurable por sitio; no hardcodear |
| Cuenta FTP con lectura, escritura y borrado | CONFIRMED (suministrado) | Zona no confiable; firma y hash locales; no impedir borrado remoto |
| Jail FTP: inicio en directorio asignado; `..` permanece en raíz; 550 en privados | CONFIRMED (suministrado) | Secretos y scripts fuera de la jaula; verificar en despliegue |
| Respaldo de archivos ZIP + SHA-256 + FTPS + restauración local | CONFIRMED (suministrado) | Base funcional de captura/verificación |
| Respaldo SQL PDO + `mariadb-dump` por Cron + restauración local | CONFIRMED (suministrado) | Base SQL; opciones y cobertura de objetos a validar |
| Restauración local de SQL 11.4.13 en MariaDB 10.11.14 aislada | CONFIRMED (suministrado) | Prueba de compatibilidad de dump; no de producción |
| `age` en hosting | UNVERIFIED | No se usa en el nuevo protocolo PHP |

### 14.2 Opciones SQL y cobertura de objetos (corrección 4.3)

La evidencia suministrada incluye una exportación válida mediante Cron y una
restauración local con `--single-transaction --quick --skip-lock-tables
--skip-add-locks --skip-add-drop-table --skip-triggers --no-tablespaces
--default-character-set=utf8mb4`. Esa combinación se toma como base para
tablas InnoDB, **no** como cobertura universal.

Perfiles cerrados de 10.3.2 (sin `--force`, sin elevar privilegios):

- `mariadb-dump-basic-v1`: `--defaults-file`, `--single-transaction`,
  `--quick`, `--skip-lock-tables`, `--hex-blob`, `--skip-triggers`,
  `--databases <base>`.
- `mariadb-dump-full-v1`: `--defaults-file`, `--single-transaction`, `--quick`,
  `--skip-lock-tables`, `--hex-blob`, `--triggers`, `--routines`, `--events`,
  `--databases <base>`.

Cobertura y estados obligatorios:

- El inventario esperado se declara por categoría (tablas, vistas, triggers,
  rutinas, eventos y secuencias) y se compara con un inventario observado cuya
  visibilidad debe ser demostrada (`visibility_complete=true`). Un inventario
  vacío con privilegios insuficientes **no** prueba ausencia: se rechaza con
  `database_inventory_incomplete`.
- En 10.3.2 el único inventario observable es un fixture privado en perfil
  `fixture`; en producción no hay inventario verificado y el agente falla
  cerrado con `database_inventory_unverified` antes de crear el dump. No se
  declara cobertura completa si es desconocida.
- Diferencias entre esperado y observado fallan con
  `database_inventory_mismatch`; objetos de secuencia no soportados fallan de
  forma explícita (`database_inventory_mismatch`/inventario no válido), nunca
  se omiten en silencio.
- Tablas no InnoDB declaradas en `non_transactional_tables` con
  `require_innodb=true` fallan con `database_non_transactional_unsupported`;
  no se promete consistencia transaccional de DDL, rutinas o eventos.
- `--hex-blob` cubre columnas binarias en el texto SQL; el inventario fixture
  no puede declarar objetos que el perfil elegido no exporte.
- Usuario SQL independiente de mínimo privilegio, sin `SUPER`, `GRANT` ni
  permisos globales innecesarios; nunca se eleva ni se prueba a elevar
  privilegios. La contraseña solo vive en `database.cnf` privado `0600`.
- El wrapper valida exit code 0, `dump.job` igual al trabajo, tamaño positivo
  y `<= max_dump_bytes`, y marcador final `-- Dump completed on YYYY-MM-DD
  HH:MM:SS` con salto de línea. `DumpResult` revalida además hash, límites,
  cobertura y mueve el SQL solo tras todas las comprobaciones; el marcador
  final por sí solo no basta. Un dump vacío, truncado o con error no se
  empaqueta. No se usa `--force`.

### 14.3 Perfil de captura de archivos (corrección 4.5)

- Raíz de origen absoluta y canónica; **todas** las raíces web configuradas
  (`web_roots`) se validan y ninguna ruta privada, config, secreto, log, plan,
  dump o staging puede estar dentro de ellas ni contener componentes web
  conocidos (`public_html`, `www`, `htdocs`, `httpdocs`, `webroot`).
- Directorios permitidos relativos sin `..`, sin rutas absolutas, sin
  backslashes, sin controles y sin colisiones; cada uno debe existir y resolver
  dentro de `source_root`. `private_root`, `transfer_root` y `source_root` no
  se solapan; `transfer_root` tampoco es web ni contiene configuración.
- Exclusiones relativas validadas sin metacaracteres glob; nunca se incluye el
  directorio de respaldo, staging, `ready/`, logs ni claves, aunque estén
  dentro de la raíz. La comparación es por componente de ruta.
- Solo archivos y directorios regulares; por defecto se rechazan symlinks,
  sockets, FIFOs y dispositivos, incluso si el objeto está excluido cuando se
  encuentra dentro del árbol permitido. No se sigue un enlace fuera de la raíz.
  Se comprueba que cada ancestro y el archivo no sean symlink antes y durante
  la lectura (mitigación TOCTOU; el filesystem sin openat/NOFOLLOW de PHP deja
  una ventana residual documentada). Los archivos regulares con `nlink > 1` se
  rechazan por defecto con `hardlink_rejected` (`PRECONDITION`) tanto en
  `SourcePlanner` como en `ZipCapture` (antes y después de leer), sin intentar
  localizar el otro enlace ni deduplicar por inodo; los directorios con
  `nlink > 1` son normales. Un hardlink dentro de la raíz, hacia una exclusión
  o hacia un archivo externo se rechaza igual. La concurrencia externa también
  se detecta por cambios de stat/hash. La limitación residual es que sitios con
  hardlinks legítimos fallarán la captura y deberán reemplazarlos por copias
  independientes; no se preservan relaciones de enlace al restaurar.
- Límites configurables de número de archivos, tamaño por archivo, total,
  miembros ZIP, bytes descomprimidos, profundidad, manifiesto, memoria,
  duración y `chunk_size_bytes=1048576`; se aplican en planificación y captura.
- Un archivo o directorio no legible hace fallar la captura
  (`source_unreadable`) para no producir un respaldo silenciosamente
  incompleto; `policy.on_unreadable` es `fail` y `symlink_policy` es `reject`.
- Cada archivo se copia a un temporal privado mientras se calcula SHA-256 y se
  comparan tamaño/mtime/ctime/inode antes y después; si cambia se falla con
  `source_changed` (`on_changed=fail`) o se registra warning y `consistent=false`
  (`on_changed=warn`), sin prometer consistencia transaccional del filesystem.
  El ZIP se crea en temporal privado, se cierra, se valida con `ZipArchive`
  (`CHECKCONS`, número/nombres/tamaños) y solo entonces se mueve a staging. El
  índice privado registra hashes y totales reales; no se almacenan rutas
  absolutas ni contenido de archivos en logs.
- Los archivos de configuración, opciones SQL, inventario y secretos están
  dentro de `private_root`, son regulares sin symlink y POSIX `0600`; los
  directorios privados son `0700`. Cualquier excepción se traduce a códigos
  sanitizados sin rutas de usuario, contraseñas ni contenido SQL.

## 15. Gestión de credenciales y configuración

### 15.1 Configuración

Archivo privado `0600` fuera de `public_html` y de la raíz FTP. Esquema
versionado `backup-sentinel-neubox-config/1` implementado con campos superiores
cerrados, salvo `crypto`, que es opcional:

- `schema_version=1`, `config_profile`, `agent_version`, `runtime_profile`
  (`production` o `fixture`; `fixture` exige modo de prueba explícito);
- identidad: `site_id`, `source_id`, `agent_id`;
- rutas: `private_root`, `source_root`, `web_roots`, `transfer_root` (fuera de
  web y sin solapes), `allowed_directories` y `exclusions`;
- `limits`: `max_files`, `max_file_bytes`, `max_total_bytes`,
  `max_zip_members`, `max_uncompressed_bytes`, `max_manifest_bytes`,
  `max_depth`, `max_duration_seconds`, `max_memory_bytes`,
  `chunk_size_bytes=1048576`;
- `policy`: `symlink_policy=reject`, `on_unreadable=fail`,
  `on_changed=fail|warn`;
- `database`: `enabled`, `name`, `options_file`, `dump_binary`,
  `options_profile`, `max_dump_bytes`, `inventory_file`,
  `expected_objects` (tablas, vistas, triggers, rutinas, eventos, secuencias) y
  `require_innodb`;
- `audit`: `log_file` bajo `private_root/logs` y `max_bytes`;
- `crypto` (opcional, cerrado): `encryption_key_id`,
  `encryption_public_key_file`, `signing_key_id`,
  `signing_private_key_file`, `signing_public_key_file`. Los tres archivos son
  regulares sin symlink, dentro de `private_root`, modo `0600`, con 32 bytes y
  propietario actual; los IDs deben ser distintos. La clave pública Ed25519
  debe corresponder a la semilla privada. Ausencia de `crypto` es válida para
  captura/probe, pero `seal` falla con `crypto_not_configured`.

No existen en el esquema implementado `work_root`, `staging_root`,
`max_pending`, `max_temp_bytes`, `transfer_backend` ni una sección de
publicación: las rutas de trabajo/staging derivan de `private_root` y la
publicación local 10.3.3.3 usa el `transfer_root` existente con `ready/`
derivado, sin campo de backend configurable. La configuración no contiene
contraseñas ni claves privadas embebidas: usa referencias a archivos `0600` con
propietario verificado. El archivo de opciones SQL (`[client]`) solo admite
opciones de conexión mínimas y la contraseña; no se aceptan directivas
arbitrarias ni interpolación.

### 15.2 Credenciales SQL y FTPS

- SQL: usuario dedicado por sitio/BD con permisos mínimos; si faltan permisos
  para objetos requeridos, se falla y se documenta el requisito. La contraseña
  no aparece en `ps`, Cron, JSON de logs ni auditoría.
- FTPS: la cuenta de transferencia solo debe acceder al directorio de
  transferencia. La contraseña, si el backend la necesita, se lee de un archivo
  `0600` y nunca se incluye en la URL ni en argumentos. La cuenta FTP actual
  permite escritura/borrado; por ello es una cuenta de transferencia, no una
  cuenta de custodia confiable.
- El agente PHP no debe exponer configuración, logs ni endpoints por HTTP. La
  entrada CLI comprueba `PHP_SAPI === 'cli'`; si se invoca por web, termina sin
  procesar ni revelar rutas.
- No se almacenan secretos en `public_html`, `ready/`, staging público,
  variables de entorno visibles, auditoría ni notificaciones.

## 16. Publicación, limpieza y retención

### 16.1 Lock y concurrencia (corrección 4.4)

Sin asumir `flock`: se usa `mkdir(state/run.lock, 0700)` atómico y archivos
`job_id`, `token`, `created_at`, `type` en modo `0600`. El lock contiene un
token aleatorio de 64 hex y se adquiere en `prepare`; **permanece retenido**
durante toda la captura de archivos, el dump externo, `finalize`, `seal`,
`publish` o `fail`, la verificación y la limpieza. Solo `cleanup` lo libera tras
verificar que propietario/token son idénticos y que el estado es
`capture_complete_private`, `sealed_private`, `published` o `failed` (en
`failed` solo con el lock propio del trabajo). `seal`, `publish`, `finalize`,
`fail` y `cleanup` exigen `--job` y `--token` y comprueban el lock propio antes
de mutar nada; un trabajo no puede tener dos finalizaciones, dos sellados, dos
publicaciones ni dos limpiezas simultáneas. Si el proceso muere o el wrapper se
interrumpe, el lock queda como evidencia y **no** se rompe automáticamente por
pid, timeout ni edad: la recuperación es manual, auditada, tras comprobar que
no hay dump ni proceso activo. La política de Cron evita solapamientos; el lock
es la última defensa. Un lock es un directorio real sin symlinks; entradas
inesperadas bloquean la limpieza en lugar de borrarse.

### 16.2 Staging, estados y limpieza de parciales (corrección 4.6)

Estados persistidos en `state/jobs/<uuid>/state.json` canónico: `prepared`,
`files_captured`, `dump_pending`, `capture_complete_private`, `sealed_private`,
`published`, `failed`. Transiciones permitidas: `prepare` crea `prepared`,
captura archivos a `files_captured`, planifica dump a `dump_pending` o completa
archivos a `capture_complete_private`; `finalize` solo desde `dump_pending` a
`capture_complete_private`; `seal` solo desde `capture_complete_private` a
`sealed_private` con lock propio, tipo coincidente, `crypto` válida, captura
verificada y presupuesto suficiente; `publish` desde `sealed_private` a
`published` con lock propio, tipo coincidente, gate de laboratorio, captura y
paquete sellado verificados, presupuesto, mismo filesystem y destino atómico
(idempotente si ya está `published` y el destino verifica); `fail` desde
`prepared`/`files_captured`/`dump_pending` a `failed` (idempotente si ya falló);
`cleanup` desde `capture_complete_private`, `sealed_private`, `published` o
`failed`. Cualquier otra transición falla con `state_conflict`. Las
transiciones de estado se escriben de forma atómica.

- Todo trabajo nuevo usa `staging/<uuid>/` privado; nunca se construye
  directamente en `ready/` hasta que la copia candidata está completa y
  verificada. Hasta 10.3.2 solo existe captura privada y
  `private-metadata.json` con `capture_state=capture_complete_private`,
  `visibility=private_only`, `publishable=false`, `encrypted=false`,
  `signed=false`. En 10.3.3.2 `seal` crea `staging/<uuid>/sealed/` (directorio
  `0700`; entradas `0600` exactas `files.zip.enc`, `database.sql.enc` según
  tipo, `manifest.json` y `manifest.sig`) y transiciona a `sealed_private`; el
  resumen de estado del sello se contrasta en `verify`. En 10.3.3.3 `publish`
  crea un candidato `.publishing.<uuid>.<hex>/` en staging, lo verifica y lo
  renombra a `ready/<uuid>/` en un `transfer_root` temporal de laboratorio;
  `ready/<uuid>/` contiene las mismas entradas `0600` en directorio `0700`.
  No hay backend FTPS ni destino de producción; el paquete publicado conserva
  `publishable=false` en el payload de estado y salida del CLI.
- `private-metadata.json` solo se escribe cuando la captura de archivos y/o la
  validación del dump han terminado; un trabajo `dump_pending` o `failed` no
  tiene metadatos de captura completa. `files.zip`/`database.sql` permanecen
  en staging privado `0700`; su hash y tamaño se verifican de nuevo al leerlos.
  El paquete sellado se construye en un temporal `.sealing.<hex>/` privado, se
  preverifica con `PackageVerifier` (incluida la firma) y se promueve con
  `rename()` a `sealed/` si el destino no existe; si aparece antes, falla con
  `sealed_package_exists` (`CONFLICT`). El plaintext original no se borra al
  sellar. La publicación crea `ready/` solo después de verificar el candidato y
  falla cerrada ante colisión incompatible (`publish_target_exists`); un
  destino válido equivalente devuelve `already_published=true`.
- `cleanup` verifica primero la captura completada y, en `sealed_private` o
  `published`, el paquete `sealed/`; en `published` verifica además el destino
  `ready/<uuid>/` y el resumen persistido. Un artefacto o manifiesto manipulado
  bloquea `verify` y `cleanup` con `package_verification_failed` (o
  `publication_verification_failed` según el caso) sin liberar el lock. Después
  elimina solo `work/<uuid>/` propio (plan, opciones SQL `0600`, dump, stderr,
  exit/job markers); en `failed`, elimina también el `staging/<uuid>/` parcial
  propio; en `capture_complete_private`, `sealed_private` y `published` conserva
  el staging privado, el paquete sellado y el destino publicado. Nunca borra
  origen, staging de otro trabajo, respaldos publicados ni `ready/`. Después
  actualiza estado, libera el lock propio y deja evidencia sanitizada. No sigue
  symlinks: si encuentra uno falla con `cleanup_refused_symlink` y no libera el
  lock. La limpieza automática por edad/retención remota no se implementa.
- Un fallo de captura no borra el origen ni respaldos ya publicados. Deja
  evidencia mínima sanitizada y elimina temporales propios según política.
- No se puede garantizar borrado seguro físico en SSD/cuotas; la limpieza es
  lógica y debe reflejarse en la documentación operativa.

### 16.3 Presupuesto y límites

- Antes de capturar se comprueba espacio libre con `disk_free_space`/equivalente;
  se exige margen para ZIP/SQL interno, ciphertext, staging y logs. El valor no
  demuestra la cuota real del hosting: si no se conoce, el presupuesto debe ser
  conservador y el piloto queda bloqueado hasta medirla.
- `StorageBudget::requiredSealingBytes()` estima antes de `seal` el ciphertext
  según la fórmula de Secretstream para cada artefacto (o el límite configurado
  si el tamaño no se conoce), más 64 KiB de manifiesto, 64 bytes de firma y
  1 MiB de buffer temporal. `assertSealingAvailable()` comprueba
  `disk_free_space` y falla cerrado con `insufficient_space` (`PRECONDITION`);
  es una estimación lógica y no reserva física.
- `StorageBudget::requiredPublicationBytes(packageBytes)` suma el tamaño exacto
  del paquete verificado (manifiesto, firma y artefactos cifrados) más
  `PUBLICATION_BUFFER_BYTES=1048576`; `assertPublicationAvailable()` comprueba
  `disk_free_space(transfer_root)` o una sonda inyectada y falla cerrado con
  `insufficient_space` (`PRECONDITION`). La publicación exige además que
  staging y transferencia compartan `st_dev` (`publication_cross_device`) y
  vuelve a comprobar el filesystem entre candidato y `ready/`.
- No se dispone de `posix-fallocate` en PHP estándar; no se declara reserva
  física equivalente. Se usan límites lógicos y comprobaciones de espacio, con
  riesgo residual de cuota agotada.
- `max_execution_time=0` no elimina límites del proveedor ni garantiza CPU;
  las capturas deben acotar tamaño/tiempo y poder fallar sin publicar.

### 16.4 Retención remota

Hasta 10.3.3.3 **no se implementa borrado remoto automático**; la publicación
local no toca ningún servidor remoto. La cuenta FTP permite borrar, pero un ACK
local no se considera autorización suficiente y puede ser sustituido o no estar
asociado a una descarga autenticada. Cualquier retención remota futura requiere:

1. política explícita y aprobada por sitio/objeto;
2. ACK firmado por una clave local confiable y ligado a `backup_id`,
   `manifest_sha256` y hashes de artefactos;
3. comprobación de que existe copia local verificada y quizá secundaria;
4. comando separado, con auditoría y sin borrar el último objeto sano.

La custodia principal a corto plazo es la copia local independiente; la
retención remota no sustituye esa custodia.

## 17. Integración futura con FastAPI/React

### 17.1 Backend actual y brecha de ingesta

El backend actual es una API administrativa local y simulada: `REAL` se rechaza,
no hay daemon, el tick es manual y `/api/v1/agents` solo lee agentes. Los
modelos existentes `Agent`, `BackupArtifact`, `BackupCopy`, `StorageLocation`,
`AuditEvent`, `BackupPolicy` y `JobQueueItem` sirven como destino de metadatos,
pero no existe todavía un adaptador de ingesta del protocolo PHP.

### 17.2 Módulo local

Implementado en 10.3.3.2 y pendiente para fases posteriores:

```text
sentinel_neubox/
├── __init__.py       # API pública del módulo
├── protocol.py       # constantes, JSON canónico, AAD, manifiesto y firma (implementado)
├── verify.py         # verificación de paquete, hashes, framing y descifrado controlado (implementado)
├── decrypt.py        # Secretstream + Box Seal X25519 con clave local offline (implementado)
├── worker.py         # descarga FTPS, staging, reintentos, commit (pendiente fase posterior)
└── repository.py     # journal, replay, publicación local y ACK (pendiente fase posterior)
```

La verificación/descifrado offline no publica en repositorio ni escribe ACK; el
worker, journal y adaptador de repositorio siguen pendientes. El módulo
reutilizará `sentinel_core/durable.py`, `cryptography` y los patrones de
`sentinel_pull/repository.py`, pero no comparte el esquema `jobs` ni el
protocolo `payload.age` sin una migración explícita. Debe tener su propia
tabla/estado y una clave de firma local para ACK cuando esa fase se autorice.

### 17.3 Mapeo de catálogo y API

| Dato del manifiesto | Destino futuro |
|---|---|
| `backup_id` | Referencia externa/ID de artefacto o campo nuevo versionado |
| `site_id`, `source_id`, `agent_id` | Relación con `System`/`Agent`; validar contra configuración local |
| `sequence_number`, `created_at_utc`, `completed_at_utc` | Metadatos de artefacto/ingesta y auditoría |
| `backup_type`, `status` | `JobType`/estado de catálogo, sin marcar `REAL` |
| `artifacts[]` | `BackupArtifact`/`BackupCopy` y verificaciones de integridad |
| `signing_key_id`, `recipient_key_id` | `Agent.public_key_ids`/registro de claves histórico |
| `warnings`, `errors` | Alertas/notificaciones y eventos de auditoría sanitizados |

La migración de esquema y los endpoints de registro/ingesta son trabajo de una
fase posterior; no se crean ahora. Deben mantener RBAC denegado por defecto,
auditoría append-only y `execution_mode=REAL` bloqueado. La ingesta es una
operación local explícita, no un scheduler real.

### 17.4 Frontend

No se modifica la apariencia ni se añaden componentes visuales en 10.3.x de
implementación. Cuando exista API real, se ampliarán los tipos de
`frontend/src/types/api.ts` y el cliente de `frontend/src/api/client.ts` para
mostrar metadatos ya verificados. La UI no debe ofrecer acciones de borrado
remoto, descifrado ni ejecución real fuera de un flujo autorizado.

## 18. Matriz de pruebas

La evidencia vigente está en
[matriz de pruebas 10.3.3.3](../testing/phase-10.3.3.3-test-matrix.md); la
matriz de [10.3.3.2](../testing/phase-10.3.3.2-test-matrix.md) conserva la
evidencia criptográfica y el contrato histórico está en
[phase-10.3.1-test-matrix.md](../testing/phase-10.3.1-test-matrix.md). Resumen:

| Área | Fase | Estado y carácter |
|---|---|---|
| Configuración, permisos, CLI, capability probe | 10.3.2/10.3.2.2 | Implementado y aprobado en PHP 8.3.6; 20 casos core, 15 pruebas en runner PHP |
| Captura ZIP, exclusiones, symlinks, hardlinks, cambios, límites | 10.3.2/10.3.3.2 | Aprobado con fixtures sintéticos y nativos; hardlinks rechazados con `hardlink_rejected` |
| Wrapper SQL, opciones, fallos, dump truncado | 10.3.2.2 | Aprobado con dump simulado; privilegios/NEUBOX sin validar |
| Manifiesto canónico, AAD, límites y vectores PHP/Python | 10.3.3.2 | Implementado y aprobado; paridad byte a byte y 13 casos criptográficos |
| Secretstream, Box Seal, Ed25519, manipulación, interop | 10.3.3.1/10.3.3.2 | Aprobado offline PHP 8.3.6 ↔ Python 3.12.3/PyNaCl 1.6.2 |
| Paquete `sealed_private`, `verify`, `decrypt`, `cleanup`, presupuesto | 10.3.3.2 | Aprobado en fixtures; sin `ready/` en esa fase |
| Publicación local `shared_directory_lab`, `publish`, idempotencia, colisión, atomicidad, concurrencia, gate | 10.3.3.3 | Aprobado offline en `/tmp` (y rechazo cross-device con `/dev/shm`); sin backend FTPS/producción |
| FTPS, journal, replay, ACK, worker, retención remota | Posterior | Pendiente; no implementado ni simulado |
| Restauración aislada real de archivos/SQL | 10.3.4+ | Pendiente; solo descifrado/verificación offline |
| PHP 8.2 y NEUBOX | gate | Pending / NO-GO; solo PHP 8.3.6 local y escaneo estático |

Resultado de la suite de cierre consolidada 10.3.3.3: **99 passed** en 17.71 s
(20 core + 3 units + 23 native + 9 wrapper + 7 wrapper_native + 13 crypto + 24
publication) y runner PHP **15 tests, 0 failures**. Cada fila pendiente debe
registrar estado y evidencia antes de declarar PASS; no se permite declarar PASS
sin evidencia.

## 19. Riesgos y capacidades no verificadas

| ID | Riesgo/capacidad no verificada | Nivel | Mitigación/gate |
|---|---|---|---|
| R-01 | Sodium y funciones AEAD no confirmadas en PHP 8.2 | Bloqueante | Probe y prueba local/hosting autorizada; sin fallback |
| R-02 | Wrapper shell/Cron y permisos de `mariadb-dump` no probados en el agente | Alto | Validar wrapper en 10.3.2/10.3.4; si falla, comando Cron directo en dos fases |
| R-03 | Privilegios SQL para vistas/rutinas/eventos/triggers | Alto | Inventario de objetos y fail-closed; no omitir |
| R-04 | `flock` no confirmado | Medio | Lock con `mkdir`/exclusión atómica y recuperación manual auditada |
| R-05 | `posix-fallocate`/`renameat2` no disponibles en PHP | Alto | Publicación local 10.3.3.3 exige mismo filesystem y usa rename de directorio con pre/post-checks; no hay `RENAME_NOREPLACE` ni `fsync` de directorio; queda TOCTOU residual y backend de producción/FTPS gateado |
| R-06 | Cuota, inodos, CPU/RAM y ventana Cron desconocidos | Alto | Medición previa a piloto; límites conservadores |
| R-07 | Sodium de PHP 8.2/NEUBOX no validado; interop local sí resuelta | Alto | PyNaCl 1.6.2 registrado/fijado e interop PHP 8.3.6↔Python PASS; falta gate de Sodium/permisos en hosting |
| R-08 | Cuenta FTP con escritura/borrado | Alto | Tratar como no confiable; firma, descarga oportuna y custodia local |
| R-09 | No hay ingesta/API real en el backend | Medio | Adaptador `sentinel_neubox/` y migración en fase posterior |
| R-10 | SQL y archivos no tienen consistencia atómica | Medio | Documentar warnings; ventana estable y pruebas de restauración |
| R-11 | Sin RTO/RPO ni restauración de producción | Bloqueante | Mantener NO-GO hasta piloto autorizado |
| R-12 | Sin evidencia de cuota/hostilidad del proveedor | Alto | No prometer disponibilidad; monitorizar y custodiar localmente |
| R-13 | Publicación solo validada en laboratorio; backend FTPS/producción no implementado | Bloqueante para producción | Mantener backend `shared_directory_lab` gateado a `fixture`/tmp; autorizar y validar backend real, worker/journal/ACK y filesystem NEUBOX por separado |

Las capacidades no verificadas no se convierten en requisitos satisfechos por
documentación. Si un gate falla durante 10.3.2–10.3.4, se detiene la rama
correspondiente y se documenta el bloqueo.

## 20. Plan detallado por subfases

### 10.3.2 — Núcleo del agente PHP

Objetivo: construir la base ejecutable en staging privado, sin publicación
real en FTP ni conexión a NEUBOX.

- CLI `probe`, `run`, `prepare`, `finalize`, `fail`, `verify`, `cleanup` con
  `declare(strict_types=1)`, guardia `PHP_SAPI=cli`, opciones `--key=value`
  estrictas, códigos de salida documentados y errores JSON sanitizados.
- Carga estricta de configuración versionada (`backup-sentinel-neubox-config/1`),
  JSON propio sin duplicados/floats/BOM, campos cerrados, IDs, límites,
  archivos de opciones SQL `[client]` en lista blanca, secretos `0600`,
  propietario POSIX y rutas canónicas; rechazo de webroot/symlinks/solapes.
- Capability probe local: PHP, SAPI, ZipArchive, PDO MySQL, OpenSSL, Sodium,
  hash/json/zlib, funciones (no ejecuta procesos), límites; reporte sanitizado
  y sin declarar compatibilidad NEUBOX.
- Lock atómico `mkdir` con token retenido durante todo el ciclo; `JobStore`
  con estados canónicos, staging privado y transiciones verificadas.
- `SourcePlanner` + `ZipCapture` con allowlist, exclusiones, límites, rechazo
  de symlinks/especiales, copia temporal privada, detección de cambios y ZIP
  validado con `CHECKCONS` antes de mover a staging.
- `DumpPlan` + `DumpResult` + `InventoryCoverage` y wrapper `run-cron.sh` de
  dos fases; plan/options privados, validación de exit code, job id, tamaño,
  marcador final, hash y cobertura; sin `proc_open` ni elección libre de
  binario en producción.
- `PrivateMetadata` y `CaptureVerifier` estructurales (sin criptografía, sin
  firmas, sin `ready/`): el máximo estado es `capture_complete_private` con
  `publishable=false`, `encrypted=false`, `signed=false`; no se produce
  manifiesto publicable. El perfil canónico es
  `backup-sentinel-canonical-json/1` y se contrasta con Python.
- En 10.3.2 el contrato Secretstream/AAD quedó documentado para una fase
  posterior; 10.3.2 no implementa ni simula criptografía (sí lo hace 10.3.3.2).
  Pruebas unitarias/integración locales descritas en la matriz; no se requiere
  NEUBOX, Docker ni MariaDB de laboratorio salvo autorización. Limitación
  local de entonces: PHP 8.5.1 Windows no permitía validar modos POSIX reales ni
  PHP 8.2; si esas pruebas críticas quedaban bloqueadas, el veredicto era
  `IMPLEMENTATION COMPLETE — RUNTIME VALIDATION BLOCKED` (superado por 10.3.2.2).

Salida: agente PHP que prepara y valida una captura privada, sin cifrado,
firma, publicación ni cambio funcional en backend/agente actual. Si Sodium no
está disponible en local, `crypto` queda como gate y no se avanza a publicación.

### 10.3.2.2 — Validación nativa Linux y endurecimiento POSIX

Objetivo: cerrar la validación runtime de 10.3.2 en un host Linux nativo con
PHP CLI y sin iniciar criptografía ni publicación de 10.3.3.

- Runners de prueba migrados a PHP Linux nativo, sin fallback Windows;
  identidad del intérprete y extensión Sodium verificadas en ejecución.
- Endurecimiento fail-closed de propietario y modos POSIX (`0600`/`0700`),
  `umask(0077)` en artefactos privados, rechazo de symlinks en secretos y
  directorios privados, y validación de propietario en el wrapper.
- Pruebas de integración nativas para concurrencia de lock, lock obsoleto,
  desincronización metadata/estado, dump truncado, cleanup con symlinks,
  archivos FIFO/socket/controles, hardlinks (documentados entonces y
  rechazados con `hardlink_rejected` desde 10.3.3.2), `disable_functions`/
  `open_basedir` y wrapper POSIX con dump simulado y PHP real.
- Probe Sodium limitado a disponibilidad y round-trips aislados en memoria;
  `publication_crypto_ready=false` y sin componentes de publicación.
- PHP 8.2 runtime y compatibilidad NEUBOX continúan pendientes; 10.3.3 no se
  inicia hasta autorización expresa.

### 10.3.3.1 — Interoperabilidad criptográfica (histórico)

Se auditaron los artefactos candidatos y se validaron de forma aislada las
primitivas Secretstream, Box Seal y Ed25519 entre PHP Sodium y Python PyNaCl:
**30/30 comprobaciones**, con rechazos negativos y separación entre errores de
libsodium y de protocolo. No se implementó el protocolo definitivo. Ver
[informe 10.3.3.1](../releases/phase-10.3.3.1-report.md) e
[interoperabilidad](../security/phase-10.3.3.1-crypto-interoperability.md).

### 10.3.3.2 — Protocolo criptográfico y paquete privado (IMPLEMENTADO)

Objetivo: cifrar y firmar un paquete privado verificable offline, sin publicar
en `ready/`, FTPS ni NEUBOX.

- Implementado en PHP: `Crypto/CryptoKeys`, `SecretStream`, `KeyEnvelope`,
  `Signer`, `ArtifactAad`, `PackageSealer`, `PackageVerifier`;
  `Manifest/ManifestBuilder`, `ManifestValidator`; `Config/CryptoConfig.php`.
- Implementado en Python: `sentinel_neubox/{protocol,verify,decrypt}.py`, con
  verificación de firma/manifiesto/hash/framing y descifrado controlado en
  memoria o `output_dir` local autorizado.
- CLI `seal` desde `capture_complete_private` a `sealed_private`, con
  preverificación y promoción atómica a `staging/<id>/sealed/`;
  `verify`/`cleanup` ampliados al estado sellado, con preservación del paquete
  y rechazo si está manipulado. Sin `ready/` y con `publishable=false`.
- Hardlinks regulares rechazados con `hardlink_rejected` en planificación y
  captura; presupuesto de sellado en `StorageBudget`.
- `PyNaCl>=1.6,<2` registrado en `requirements-local.txt`, `pynacl==1.6.2` en
  el lock y `pip check` sin problemas. Sin instalación de paquetes.
- Evidencia: **75 tests Python passed**, runner PHP **14 tests, 0 failures**.
  Veredictos: **CRYPTO PROTOCOL OFFLINE VALIDATION — PASS; PRIVATE ENCRYPTED
  PACKAGE — PASS; SECURE PUBLICATION — PENDING; PHP 8.2 RUNTIME COMPATIBILITY —
  PENDING; NEUBOX DEPLOYMENT — NO-GO; PRODUCTION — NO-GO**.
- Referencias: [protocolo](../security/phase-10.3.3.2-crypto-protocol.md),
  [matriz](../testing/phase-10.3.3.2-test-matrix.md),
  [informe](../releases/phase-10.3.3.2-report.md).

### 10.3.3.3 — Publicación segura local (IMPLEMENTADA, SOLO LABORATORIO)

Objetivo: llevar el paquete privado verificado a `ready/<backup_id>/` de forma
atómica, idempotente y segura dentro de un entorno local autorizado, sin NEUBOX,
FTPS real ni backend de producción.

- Implementado en PHP: `Publish/SecurePublisher.php` con backend
  `shared_directory_lab`; ampliaciones de `Cli/Application.php`
  (`publish`, payload, auditoría `job.published`, `verify`/`cleanup` en estado
  `published`), `State/JobStore.php` (`published`), `Metadata/CaptureVerifier.php`
  y `Support/StorageBudget.php` (`PUBLICATION_BUFFER_BYTES=1048576`,
  `requiredPublicationBytes()`, `assertPublicationAvailable()`).
- Gate de laboratorio fail-closed: `runtime_profile=fixture`, modo de prueba
  explícito, POSIX, `transfer_root` real `0700` sin symlinks y dentro de una
  raíz temporal (`sys_get_temp_dir()` o `/dev/shm` para la prueba cross-device).
- Flujo: verificar captura y paquete sellado → presupuesto y mismo filesystem →
  copiar a `.publishing.<id>.<hex>/` con hash/tamaño y revalidar →
  crear `ready/` si falta → comprobar destino/colisión → `beforePromote` (hook
  de pruebas) → `rename()` same-FS → verificar destino → transición a
  `published`. Los fallos previos a la promoción eliminan el candidato y no
  crean `ready/`; los destinos existentes incompatibles se conservan y producen
  `publish_target_exists`; los equivalentes son idempotentes.
- `verify` y `cleanup` aceptan `published`; `cleanup` verifica también el
  destino publicado, conserva staging, `sealed/` y `ready/`, y libera el lock.
  El lock no se libera en `publish`; tras `cleanup` un nuevo `publish` devuelve
  `lock_missing`.
- Límites documentados: sin `RENAME_NOREPLACE`, sin `fsync` de directorio,
  TOCTOU residual con mismo UID, sin backend FTPS/producción, sin worker,
  journal anti-replay, ACK, retención remota ni ingesta/restauración.
- Evidencia: **24 tests nuevos de publicación; 99 tests Python passed** en la
  suite consolidada; runner PHP **15 tests, 0 failures**; `php -l`, `compileall`,
  `ruff check`, `pip check` y `sh -n` OK. Veredictos: **SECURE PUBLICATION
  OFFLINE VALIDATION — PASS; ATOMIC PUBLICATION — PASS; PUBLISHED PACKAGE
  VERIFICATION — PASS; PHP 8.2 RUNTIME COMPATIBILITY — PENDING; NEUBOX
  DEPLOYMENT — NO-GO; PRODUCTION — NO-GO**.
- Referencias: [publicación segura local](../security/phase-10.3.3.3-secure-publication.md),
  [matriz 10.3.3.3](../testing/phase-10.3.3.3-test-matrix.md),
  [informe 10.3.3.3](../releases/phase-10.3.3.3-report.md).

### 10.3.4 — Pruebas offline y cierre (PENDIENTE)

Objetivo: demostrar el contrato completo en entorno local y dejar criterios
para un futuro piloto, incluyendo restauración aislada real de archivos y SQL
sintéticos con MariaDB local solo si se autoriza, FTPS loopback con TLS y
revisión de logs/permisos. Mantener producción NO-GO.

## 21. Criterios GO/NO-GO

| Ámbito | Veredicto vigente (10.3.3.3) | Condición para avanzar |
|---|---|---|
| Diseño técnico 10.3.1 | **GO de diseño (histórico)** | Documentos revisados y trazabilidad de 20 entregables |
| Núcleo privado 10.3.2/10.3.2.2 | **IMPLEMENTADO — VALIDACIÓN NATIVA LINUX PASS (PHP 8.3.6)** | Suite consolidada 10.3.3.3; PHP 8.2/NEUBOX siguen pendientes |
| Interoperabilidad 10.3.3.1 | **CRYPTO PRIMITIVE INTEROPERABILITY — PASS** | 30/30 comprobaciones aisladas; no era el protocolo definitivo |
| Protocolo y paquete privado 10.3.3.2 | **CRYPTO PROTOCOL OFFLINE VALIDATION — PASS; PRIVATE ENCRYPTED PACKAGE — PASS** | 13 tests criptográficos en la suite consolidada; `sealed_private` verificado |
| Publicación segura local 10.3.3.3 | **SECURE PUBLICATION OFFLINE VALIDATION — PASS; ATOMIC PUBLICATION — PASS; PUBLISHED PACKAGE VERIFICATION — PASS** | 24 tests nuevos, 99 tests en suite consolidada, runner 15/0; solo backend `shared_directory_lab` en temporal local; FTPS/producción fuera de alcance |
| FTPS, journal/replay, ACK, worker y retención remota | **PENDIENTE** | Requieren autorización separada; no implementados ni simulados |
| Pruebas offline 10.3.4 | **PENDIENTE** | Incluye restauración aislada real y FTPS loopback; no iniciado |
| PHP 8.2 runtime | **PHP 8.2 RUNTIME COMPATIBILITY — PENDING** | Solo revisión estática; falta ejecución en PHP 8.2 real |
| Piloto NEUBOX | **NEUBOX DEPLOYMENT — NO-GO** | Autorización separada, cuota/ventana, Sodium confirmado, wrapper/Cron validado y claves reales fuera de Git |
| Producción | **PRODUCTION — NO-GO** | Restauración real, RTO/RPO, custodia independiente, backend de publicación/FTPS de producción, monitorización y aceptación formal |

El veredicto de 10.3.1 fue **DISEÑO DOCUMENTADO — IMPLEMENTACIÓN NO INICIADA —
HOSTING COMPATIBILITY NOT_YET_PILOTED — PRODUCTION NO-GO**. Tras 10.3.2 fue
**IMPLEMENTATION COMPLETE — RUNTIME VALIDATION BLOCKED — PRODUCTION NO-GO**.
Tras 10.3.3.3 los veredictos vigentes son **SECURE PUBLICATION OFFLINE
VALIDATION — PASS; ATOMIC PUBLICATION — PASS; PUBLISHED PACKAGE VERIFICATION —
PASS; PHP 8.2 RUNTIME COMPATIBILITY — PENDING; NEUBOX DEPLOYMENT — NO-GO;
PRODUCTION — NO-GO**.

## 22. Archivos creados/modificados en 10.3.1 (histórico)

Creados en 10.3.1:

- `docs/architecture/neubox-php-agent-design.md` (este documento).
- `docs/testing/phase-10.3.1-test-matrix.md`.
- `docs/releases/phase-10.3.1-report.md`.

No se modificó código fuente funcional ni documentación histórica. El detalle
de Git antes/después, pruebas ejecutadas y confirmaciones de restricciones está
en el [informe de la fase](../releases/phase-10.3.1-report.md).

## 23. Cambios de la Fase 10.3.3.2 en el árbol de trabajo (histórico)

Sin commit ni staging; `HEAD` sigue en `ce9e8c0`:

- **PHP nuevo:** `src/Crypto/{CryptoKeys,SecretStream,KeyEnvelope,Signer,ArtifactAad,PackageSealer,PackageVerifier}.php`,
  `src/Manifest/{ManifestBuilder,ManifestValidator}.php`,
  `src/Config/CryptoConfig.php`, `tests/crypto_helper.php`.
- **PHP modificado:** `Cli/Application.php` (`seal`, sellado privado,
  verificación/limpieza), `Config/AgentConfig.php`, `Config/ConfigLoader.php`,
  `Files/SourcePlanner.php`, `Files/ZipCapture.php` (hardlinks),
  `Metadata/CaptureVerifier.php`, `State/JobStore.php`,
  `Support/StorageBudget.php`, `tests/run.php`.
- **Python nuevo:** `sentinel_neubox/__init__.py`, `protocol.py`, `verify.py`,
  `decrypt.py`; `tests/test_phase10332_crypto.py` (13 casos).
- **Pruebas/dependencias modificadas:** `tests/test_phase1032_php_native.py`
  (+2 casos de hardlink), `tests/test_phase1032_php_units.py`,
  `requirements-local.txt`, `requirements-local.lock`, `scripts/lock_local.py`.
- **Documentación:** nuevos `docs/security/phase-10.3.3.2-crypto-protocol.md`,
  `docs/testing/phase-10.3.3.2-test-matrix.md`,
  `docs/releases/phase-10.3.3.2-report.md`; corregido detalle en
  `docs/security/phase-10.3.3.1-crypto-interoperability.md`; actualizado este
  diseño.
- **Preservados sin incluir:** `typescript`, `frontend/tsconfig.tsbuildinfo`.
- **Limpieza:** temporales `/tmp/bs10332_*` y `sentinel_neubox/__pycache__`
  eliminados antes del cierre.

## 24. Cambios de la Fase 10.3.3.3 en el árbol de trabajo

Sin commit ni staging; `HEAD` sigue en `ce9e8c0`:

- **PHP nuevo:** `src/Publish/SecurePublisher.php`,
  `tests/publication_helper.php`.
- **PHP modificado:** `Cli/Application.php` (`publish`, payload, auditoría
  `job.published`, `verify`/`cleanup` en `published`),
  `State/JobStore.php` (`published`), `Metadata/CaptureVerifier.php`
  (`published`), `Support/StorageBudget.php` (buffer y presupuesto de
  publicación), `tests/run.php` (15 pruebas).
- **Pruebas Python:** nuevo `tests/test_phase10333_publication.py` (24 casos);
  `tests/test_phase1032_php_units.py` actualizado al runner de 15 pruebas y
  `check=False`; `tests/test_phase10332_crypto.py` y
  `tests/test_phase10333_publication.py` limpiados con Ruff.
- **Lint y limpieza:** `sentinel_neubox/{protocol,verify}.py` sin avisos de Ruff;
  temporales `/tmp/bs1032_*`, `/tmp/bs1033_*`, `/dev/shm/bs1033_*` y
  `__pycache__` propios eliminados; `RESOURCE-HOLD` intacto y MariaDB inactivo.
- **Documentación:** nuevos `docs/security/phase-10.3.3.3-secure-publication.md`,
  `docs/testing/phase-10.3.3.3-test-matrix.md`,
  `docs/releases/phase-10.3.3.3-report.md`; actualizado este diseño.
- **Preservados sin incluir:** `typescript`, `frontend/tsconfig.tsbuildinfo`.

## Referencias

- [Publicación segura local 10.3.3.3](../security/phase-10.3.3.3-secure-publication.md)
- [Matriz de pruebas 10.3.3.3](../testing/phase-10.3.3.3-test-matrix.md)
- [Informe final 10.3.3.3](../releases/phase-10.3.3.3-report.md)
- [Protocolo criptográfico y paquete privado 10.3.3.2](../security/phase-10.3.3.2-crypto-protocol.md)
- [Matriz de pruebas 10.3.3.2](../testing/phase-10.3.3.2-test-matrix.md)
- [Informe final 10.3.3.2](../releases/phase-10.3.3.2-report.md)
- [Informe 10.3.3.1](../releases/phase-10.3.3.1-report.md)
- [Interoperabilidad criptográfica 10.3.3.1](../security/phase-10.3.3.1-crypto-interoperability.md)
- [Informe 10.3.2.2](../releases/phase-10.3.2.2-report.md)
- [Matriz de pruebas 10.3.2.2](../testing/phase-10.3.2.2-test-matrix.md)
- [Estado y plan 10.3 histórico](../releases/phase-10.3-adaptation-plan.md) — plan previo
  de 10.2; esta fase lo sustituye únicamente en el alcance de diseño autorizado.
- [Informe final 10.2](../releases/phase-10.2-report.md)
- [Informe de compatibilidad 10.2](../releases/phase-10.2-compatibility-report.md)
- [Matriz de dependencias NEUBOX](../architecture/neubox-dependency-matrix.md)
- [Arquitectura local-first](../architecture/local-first-architecture.md)
- [Protocolo pull FTPS](../architecture/pull-transfer-protocol.md)
- [Modelo criptográfico](../security/cryptography-model.md)
- [Gestión de claves](../security/key-management.md)
- [API administrativa](../architecture/central-management-api.md)
- [Matriz de pruebas 10.3.1](../testing/phase-10.3.1-test-matrix.md)
- [Informe 10.3.1](../releases/phase-10.3.1-report.md)
