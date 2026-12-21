# Repositorio local — diseño y límites

## Propósito

El repositorio local conserva los paquetes **cifrados** descargados del hosting,
junto con su journal de admisión, staging, ACK y eventos. No contiene el origen
ni claves de firma del productor. La recuperación se realiza aparte con la
identidad age privada.

Clasificación: **IMPLEMENTED** y **STATICALLY VERIFIED**; **RUNTIME VERIFIED**
en la suite local antes de la pausa. El montaje de un disco externo físico y un
corte eléctrico real no están verificados en ejecución.

## Estructura

```text
<root>/
  .volume.json                 # identidad de volumen (format=1, volume_id)
  journal.sqlite (+WAL/SHM)    # admisión, offsets y estado por objeto
  events.log                   # líneas JSON de eventos operativos
  worker.lock                  # flock exclusivo por ciclo del trabajador
  .incomplete/<token>/         # staging privado de descargas en curso
  systems/<system>/<fecha>/<agent>/<object_id>/
    payload.age
    transfer.json
    transfer.sig
    publication.json
    publication.sig
  acks/<cuenta>-<object_id>.json
  acks/<cuenta>-<object_id>.sig
```

- `<token>` y el destino se derivan de UUID; no se aceptan nombres arbitrarios.
- El directorio publicado contiene exactamente los cinco archivos del bundle.
- Los metadatos y el historial no se reemplazan: la publicación usa
  `renameat2(RENAME_NOREPLACE)`.

## Journal

Tabla `jobs` con clave primaria `(account, object_id)` y restricciones únicas
`(agent, system, object_id)` y `(agent, system, sequence)`. Columnas: identidad,
secuencia, `pub_hash`, descriptor, publicación, firmas, tamaño, offset, estado,
ruta relativa y error.

SQLite se abre con `synchronous=FULL` y WAL. `admit` ejecuta `BEGIN IMMEDIATE` y
comprueba:

- Igualdad byte a byte de descriptor, publicación y firmas con una admisión
  previa; cualquier diferencia se trata como replay o colisión.
- Cuota lógica: suma de `size + 64 KiB` por trabajo contra `max_bytes`.
- Espacio libre real con `statvfs`: payload + `reserve_bytes` + 64 KiB.
- Unicidad de identidad y secuencia.

La ruta de destino se calcula a partir de identidad validada y fecha de
publicación, nunca de una ruta remota.

## Identidad de volumen

`VolumeGuard` admite dos tipos:

- `wsl`: el repositorio vive en el filesystem de la distribución.
- `external`: exige un `mountpoint` absoluto que sea realmente un punto de
  montaje, que el repositorio esté dentro de él y que comparta `st_dev`.

En ambos casos debe existir `.volume.json` y coincidir con el `volume_id`
configurado. `initialize` comprueba el montaje **antes** de crear directorios,
para que un disco desconectado no genere un repositorio vacío alternativo en el
filesystem local. `check()` se invoca durante las operaciones y detecta cambios
de dispositivo en ejecución.

**Límite**: un disco externo desconectado a mitad de una escritura no se ha
probado físicamente; la suite solo simula la ausencia inicial del montaje.

## Staging y descarga

- El staging está en `.incomplete/`, con modo 0700 y validación de propietario.
- Los metadatos se escriben con `atomic_bytes` (temporal, `fsync`, rename,
  `fsync` del directorio).
- El payload parcial se escribe en `payload.age.part`; cada 1 MiB se hace
  `flush` + `fsync` y se actualiza el offset en el journal.
- Al completar se verifica tamaño, SHA-256, formato de cabecera age y estructura
  del bundle antes de mover el archivo a `payload.age`.
- Si ya existe `payload.age` en staging tras una interrupción, se valida y se
  intenta el commit, sin volver a descargar.
- Nunca se publica un parcial.

## Commit y recuperación tras fallo

`commit` valida el staging, crea los directorios padre con permisos privados,
sincroniza el árbol y publica con `RENAME_NOREPLACE`; después actualiza el
journal a `verified` y registra el evento. Si el proceso muere entre el rename y
la actualización, el siguiente ciclo detecta el objeto ya publicado, lo revalida
y reconcilia el journal.

La prueba de crash después del rename se ejecuta con una inyección del test; no
simula un fallo físico del disco ni del VHDX.

## ACK

Cada objeto verificado genera un ACK firmado con la clave Ed25519 del trabajador.
El ACK es local, idempotente por hash de publicación y siempre indica
`cleanup_authorized=false`. No se envía al hosting ni provoca borrado.

## Cuotas, retención y limpieza

- `max_bytes` limita el tamaño lógico acumulado; `reserve_bytes` protege espacio
  libre. Un objeto que no cabe se rechaza antes de descargar.
- No existe retención automática, deduplicación ni borrado. Los históricos se
  conservan deliberadamente.
- `cleanup` remoto no está implementado y la CLI lo rechaza.
- La limpieza local, si se autoriza, es manual: inspeccionar estados
  `incomplete`/`rejected`, verificar que no sean históricos necesarios y retirar
  únicamente temporales propios identificados. No se han ejecutado limpiezas en
  esta fase.

## Integridad y reparación

`verify-local` recorre los trabajos `verified` y revalida estructura, firmas,
hash y formato del cifrado. Si un objeto local fue corrompido o falta, el ciclo
falla en cerrado y no sobrescribe el destino. La reparación es una decisión
manual del operador: preservar el objeto corrupto como evidencia, restaurar desde
otra copia o volver a descargar a un destino nuevo. No hay comando automático de
reparación.

Si existe contenido en `systems/` sin journal, la apertura del repositorio falla
y exige reconciliación manual; no se inventa un journal.

## At-rest y privilegios

El repositorio contiene ciphertext age y metadatos (identidades, fechas,
secuencias). No contiene plaintext de archivos ni SQL. Los permisos son 0700 en
directorios y 0600 en archivos; el trabajador corre con UID 1000 y el
recovery lo monta en solo lectura. El journal no está cifrado.

## Límites conocidos

- La durabilidad lógica (`fsync` + rename) no demuestra resistencia a pérdida
  eléctrica, corrupción del VHDX o fallo del disco.
- No hay WORM, Object Lock, retención GFS ni protección nativa contra
  ransomware.
- No hay compaction del journal ni política de archivado.
- La cuota se apoya en `statvfs`; el espacio compartido con el host Windows
  puede cambiar fuera del control del trabajador.
- El rendimiento de fsync en WSL2 depende del almacenamiento subyacente.

Ver [protocolo pull](../architecture/pull-transfer-protocol.md) y
[modelo de amenazas local](../security/local-threat-model.md).

## Motor administrativo de almacenamiento (Fase 4)

Fase 4 añade un motor **distinto** del repositorio cifrado local-first. El
journal de Fase 2.1 sigue siendo la fuente de verdad de los paquetes cifrados y
sus offsets; el motor de Fase 4 administra metadatos de ubicaciones, catálogo de
artefactos, muestras de capacidad, copias secundarias, alertas y planes de
retención.

Componentes:

- `StorageRootPolicy`: resuelve raíces autorizadas y rechaza traversal,
  symlinks, escapes y rutas absolutas.
- `CapacityMonitor` y `ExternalDiskDetector`: calculan capacidad medida o
  simulada, aplican umbrales y bloquean escrituras.
- `BackupCatalogService`: registra archivos pequeños dentro de una ubicación y
  calcula tamaño/SHA-256.
- `RetentionEngine`: genera un plan dry-run con ventanas diaria/semanal/mensual,
  mínimo de copias, último respaldo y pins.
- `StorageReconciliationService`: informa archivos ausentes, hashes distintos,
  huérfanos, duplicados y copias dañadas sin reparar automáticamente.
- `ReplicationService`: publica copias verificadas en otra ubicación sin
  sobrescribir ni borrar el origen.
- `StorageAlertService`: crea alertas de capacidad/estado y las expone por API.

Configuración de raíces:

```bash
export SENTINEL_STORAGE_ROOTS='primary=/ruta/absoluta/primary;secondary=/ruta/absoluta/secondary'
```

`SENTINEL_STORAGE_MINIMUM_FREE_BYTES` añade una reserva efectiva global (64 MiB
por defecto). `SENTINEL_STORAGE_WARNING_PERCENT`, `..._CRITICAL_PERCENT` y
`..._BLOCK_PERCENT` definen los umbrales por defecto; cada ubicación puede
sobrescribirlos.

```text
<root-alias>/
  <location_reference>/
    <artifact_reference>             # archivo catalogado
    replicas/<artifact_id>/<file>    # copia secundaria
```

Estados de almacenamiento: `AVAILABLE`, `OFFLINE`, `READ_ONLY`, `LOW_SPACE`,
`FULL`, `UNVERIFIED`, `ERROR` y valores legacy de Fase 3. `capacity_verified`
solo es verdadero cuando se midió una ruta local autorizada; los escenarios de
salud son deterministas y no tocan discos externos.

La retención no borra. La replicación no sustituye una copia en otro fallo
físico. La API no acepta rutas absolutas ni `operation_mode=REAL`. Detalle en
[catálogo](backup-catalog.md), [retención](retention-engine.md),
[replicación](storage-replication.md), [guía externa](../operations/external-storage-guide.md)
y [seguridad](../security/storage-security-model.md).
