# Database Backup & Recovery Engine — Fase 9.2

- Fecha: 2026-12-10
- Estado: **Etapa A y Etapa B física verificadas en LOCAL_LAB**; producción e
  integración empresarial **NO-GO**
- Ámbito: respaldo lógico MariaDB 10.11.14 y recuperación lógica independiente
  en `LOCAL_LAB`, sobre el sistema ficticio `ventas_demo`

## 1. Propósito

La Fase 9.2 añade un motor de respaldo lógico MariaDB y recuperación en una
instancia local separada. El respaldo usa `mariadb-dump` normalizado, comprime,
declara un inventario antes/después, cifra y firma el paquete con el flujo
seguro de la Fase 8.x. La recuperación valida la copia, descifra, importa en la
instancia de recuperación y comprueba inventario y consultas funcionales.

La Etapa A respondió la pregunta de diseño sin tocar una base real. La Etapa B
se ejecutó después con una distribución portátil de MariaDB extraída dentro del
proyecto, sockets Unix exclusivos y dos instancias ficticias aisladas. La
recuperación física se completó sobre `ventas_demo`; sigue sin probarse una base
empresarial, una aplicación real o producción.

## 2. Límites y garantías

Incluido:

- Exportación lógica de una única base fixtura autorizada.
- Distribución portátil MariaDB 10.11.14 verificada por checksums y extraída en
  `.lab/tools/mariadb`, sin instalación global.
- Opciones de cliente privadas, endpoint de recuperación independiente y
  destinos aislados bajo `recovery/<database>`.
- Conexión por socket Unix con `--skip-networking`; no se abre ningún puerto
  MariaDB.
- Validación de dump comprimido y expandido: tamaño, gzip, marcador final,
  `CREATE TABLE` y comandos de cliente prohibidos.
- Inventario de tablas, filas, columnas, vistas, triggers, rutinas, eventos y
  claves foráneas.
- Paquete cifrado y firmado con manifiesto interior exacto y checksums.
- Recuperación sin contacto con el origen: no se consultan sus tablas, sus
  credenciales ni su instancia durante el proceso.
- Verificación de firma, autenticidad, descifrado, checksums, inventario
  recuperado y consultas funcionales de sólo lectura.
- Reportes, checkpoints, auditoría y reconciliación de sólo lectura.
- Importación parcial nunca informada como éxito.

Excluido:

- Instalar o actualizar paquetes a nivel global, usar `sudo`, `dpkg -i`, apt,
  systemd, Docker o servicios persistentes.
- Dump en caliente con réplica, GTID, PITR, binlogs o recuperación punto en el
  tiempo.
- Bases reales, datos personales, producción, `REAL` o restauración de la
  aplicación empresarial.
- Renombrado de esquema durante la recuperación.
- Restauración de la aplicación empresarial, de su configuración o del sistema
  operativo.
- API pública, interfaz visual, programación automática completa o HA.

## 3. Componentes

| Componente | Ruta | Responsabilidad |
|---|---|---|
| Workspace | `backend/app/lab/database_workspace.py` | Layout aislado, límites y validación del root |
| Herramientas | `backend/app/lab/database_tools.py` | Configuración, endpoints, opciones, comandos, dump, inventario y checks |
| Paquete seguro | `backend/app/lab/database_secure.py` | Manifiesto interior, bundle cifrado, descifrado y verificación |
| Motor | `backend/app/lab/database_engine.py` | Preparación, job, backup, solicitud, recuperación, reportes y reconciliación |
| CLI | `backend/app/lab/phase92.py` | Operación one-shot con salida JSON |
| Seguridad base | `backend/app/lab/secure.py` | Firma, age, publicación y verificación reutilizadas |
| Modelo | `backend/app/models/entities.py` | `DatabaseBackupMetadata` y `DatabaseRecoveryMetadata` |
| Migración | `backend/migrations/versions/a2b3c4d5e6f7_phase92_database_recovery.py` | Tablas aditivas de metadatos |
| Fixture | `backend/app/lab/fixtures/phase92_ventas_demo.sql` | Base ficticia de 6 tablas y 23 filas |
| Inventario esperado | `backend/app/lab/fixtures/phase92_ventas_demo.expected.json` | Conteos y consultas funcionales |
| Runtime portátil | `.lab/tools/mariadb/runtime` | MariaDB 10.11.14 extraído con `dpkg-deb -x` |
| Paquetes y manifiestos | `.lab/tools/mariadb/packages`, `manifests/` | Procedencia, versiones, tamaños y hashes |
| Wrappers | `.lab/tools/mariadb/bin/` | `mariadb`, `mariadb-dump`, `mariadbd`, `mariadb-install-db` con `LD_LIBRARY_PATH` local |
| Pruebas | `backend/tests/test_phase92_database_backup.py` | 20 pruebas focalizadas |

La CLI se ejecuta como módulo:

```bash
.lab/venv/bin/python -m backend.app.lab.phase92 --root .lab/phase92 status
```

El root debe ser un directorio directo `.lab/phase92*`. El workspace declara
`phase = "9.2"` y `agent_version = "9.2"`; el agente 8.3 no produce estos
paquetes.

## 4. Layout

```text
.lab/phase92/
  config/database.json            # configuración autorizada (0600)
  config/database.example.json    # plantilla, sin credenciales
  database-origin/
    ventas_demo.sql               # fixture ficticio
    expected-inventory.json       # conteos y checks funcionales
    client.cnf                    # opciones privadas del origen (0600, no versionado)
    mariadb.sock                  # socket Unix efímero del origen
  database-recovery/
    client.cnf                    # opciones privadas de recuperación (0600)
    mariadb.sock                  # socket Unix efímero de recuperación
  instances/
    origin/                       # datadir, pid, log y tmp del origen
    recovery/                     # datadir, pid, log y tmp de recuperación
  keys/                           # firma, confianza e identidad age del laboratorio
  staging/                        # run, dump comprimido y descifrado temporal
  repository/<artifact_id>/       # bundle cifrado publicado
  restored/recovery/ventas_demo/  # destino lógico publicado
  quarantine/                     # material rechazado, si aplica
  reports/<id>.json               # reportes de backup y recuperación
  state/admin.sqlite3             # catálogo, jobs, solicitudes y auditoría
  state/checkpoints/<id>.json     # progreso durable
```

Los directorios `database-origin` y `database-recovery` contienen configuración,
fixture y sockets. Los datadirs viven en `instances/`. Sólo se mantiene una
instancia MariaDB activa en cada momento; el origen se detiene antes de iniciar
la recuperación.

## 5. Configuración

`config/database.json` tiene un conjunto cerrado de campos:

```json
{
  "schema_version": 1,
  "engine": "MariaDB",
  "engine_version": "10.11.14-MariaDB-0ubuntu0.24.04.1",
  "source": {
    "host": "localhost",
    "port": 3306,
    "database": "ventas_demo",
    "options_file": "database-origin/client.cnf"
  },
  "recovery": {
    "host": "localhost",
    "port": 3307,
    "database": "ventas_demo",
    "options_file": "database-recovery/client.cnf"
  },
  "tools": {
    "mariadb": "/ruta/backup-sentinel/.lab/tools/mariadb/bin/mariadb",
    "mariadb_dump": "/ruta/backup-sentinel/.lab/tools/mariadb/bin/mariadb-dump"
  }
}
```

Reglas:

- Hosts permitidos: `127.0.0.1`, `localhost` o `::1`.
- Origen y recuperación deben ser instancias distintas (host/puerto).
- La base debe ser un identificador simple y coincidir con `ventas_demo`; el
  renombrado de esquema no está soportado.
- Las opciones deben ser archivos regulares, propiedad del usuario actual,
  modo exacto `0600`, con una única sección `[client]` y sólo las claves
  `host`, `user`, `password`, `protocol`, `port`, `socket`.
- Se acepta `protocol=tcp` o `protocol=socket`. Con socket, `socket` debe ser
  una ruta absoluta a `mariadb.sock` dentro del mismo directorio privado que el
  archivo de opciones; no se aceptan sockets de otras instancias.
- El host de las opciones debe coincidir con la configuración. Para la
  validación física se usa `localhost`, que evita que el cliente prefiera TCP
  cuando existe `host=127.0.0.1`.
- Los comandos se construyen como listas de argumentos, sin shell, y nunca
  incluyen la contraseña en la línea de comandos.
- Los binarios deben ser rutas absolutas ejecutables o nombres resolubles en
  `PATH`. Los wrappers portátiles son rutas absolutas y limitan
  `LD_LIBRARY_PATH` al proceso.

## 6. Flujo de respaldo

1. `prepare` crea el workspace, copia el fixture, genera claves y crea el
   catálogo aislado con un sistema de tipo `DATABASE` y sin directorios
   autorizados de archivos.
2. `create-job` valida la configuración y autoriza únicamente la base fixture.
   Reutiliza el job LOCAL_LAB no terminal más reciente.
3. `backup` adquiere el lock exclusivo, consulta la versión y preflight del
   origen, toma el inventario previo y ejecuta `mariadb-dump` con
   `--single-transaction --quick --skip-lock-tables --routines --events
   --triggers --hex-blob`, normaliza `DEFINER` desde el helper existente y
   comprime a gzip con timeout.
4. Inspecciona el dump, toma el inventario posterior y exige que coincida con el
   previo; también exige los conteos del fixture y las rutinas separadas por
   tipo.
5. Construye el manifiesto interior, el tar exacto, el bundle cifrado age, las
   firmas Ed25519 y el `secure-manifest` con bloque `database` y `plaintext`.
6. Publica de forma atómica con límite de tamaño, re-verifica el paquete
   almacenado, registra el artefacto y los metadatos, y elimina el dump plano.
7. Cualquier fallo deja el job `FAILED`, escribe reporte y checkpoint, y no
   conserva plaintext.

Estados del job: `REQUESTED -> RUNNING -> ENCRYPTING -> TRANSFERRING ->
VERIFYING -> COMPLETED`, con `FAILED` como salida controlada.

## 7. Formato del paquete

Bundle externo, compatible con la cadena segura existente:

```text
payload.age
transfer.json
transfer.json.sig
publication.json
publication.json.sig
secure-manifest.json
secure-manifest.sig
```

Tar interior exacto:

```text
database.sql.gz
database-manifest.json
checksums.sha256
```

El `secure-manifest` declara `kind = "backup-sentinel-database-local-lab"` y un
bloque `database` con:

- `engine`, `engine_version`, `logical_name`, `source_instance_sha256`;
- `export_format = "mariadb-dump/gzip"`;
- `consistency = "single-transaction-innodb-no-ddl"`;
- `tables`, `rows`, `objects` (tablas, vistas, triggers, procedimientos,
  funciones, eventos y claves foráneas) e `inventory_sha256`.

El bloque `plaintext` declara tamaños y SHA-256 comprimido y descomprimido,
`manifest_sha256`, `checksums_sha256`, tablas y filas. Nada de esto contiene
credenciales.

## 8. Flujo de recuperación

1. `request` exige un artefacto LOCAL_LAB de tipo `DATABASE`, verificado,
   auténtico, cifrado y con metadatos. El único destino permitido es
   `recovery/<database>`. Si la solicitud anterior falló sin dejar datos
   parciales, se permite una solicitud nueva; el destino sigue sujeto a la
   comprobación física de vacío.
2. `execute` exige `--source-stopped`; es una atestación explícita del operador,
   no una comprobación del origen.
3. Re-verifica el bundle firmado y compara el manifiesto con el catálogo.
4. Descifra en staging, valida el tar y el manifiesto interior, y exige que el
   nombre lógico coincida con la instancia de recuperación.
5. Comprueba que el destino está vacío y que el event scheduler está `OFF`.
6. Descomprime el dump en memoria acotada y lo envía a
   `mariadb --binary-mode=1 --local-infile=0` por stdin. No se pasa el descriptor
   del archivo gzip al cliente; eso entregaría bytes comprimidos. No se consulta
   el origen.
7. Toma inventario y conteos de rutinas, exige igualdad exacta con el
   manifiesto y valida los conteos del fixture.
8. Ejecuta consultas `SELECT` de sólo lectura y exige que todas pasen.
9. Publica el resultado lógico, registra metadatos, reporte, checkpoint y
   auditoría, y elimina el descifrado temporal.

Estados: `REQUESTED -> VALIDATING -> READY -> RUNNING -> COMPLETED`, con
`FAILED` como salida controlada. Si la importación empezó y luego falla, se
marca `partial_database_retained=true`; nunca se informa éxito parcial.

## 9. Seguridad y separación de modos

- Todo se ejecuta en `ExecutionMode.LOCAL_LAB`; `REAL` sigue bloqueado.
- El hold `.lab/phase21/RESOURCE-HOLD` se respeta en cada operación física.
- Un lock exclusivo impide dos operaciones simultáneas en el workspace.
- El workspace no autoriza directorios de archivos; sólo la base fixture.
- Las credenciales viven en archivos privados fuera de Git y no se copian a
  reportes, manifiestos, checkpoints ni SQLite.
- La recuperación no usa claves privadas del origen, FTPS, ni la instancia de
  origen.
- El destino no se sobrescribe. Una recuperación fallida bloquea el reintento
  si conserva datos parciales; si el fallo ocurrió antes de importar y no dejó
  datos, se puede crear una nueva solicitud, pero `execute` vuelve a comprobar
  que el destino esté vacío y con el scheduler `OFF`.
- La integración con scheduler/dispatcher acepta `BACKUP_DATABASE` como tarea
  LOCAL_LAB y la mapea a `JobType.DATABASE`, pero el ejecutor automático 8.3
  sigue siendo de archivos. La ejecución automática de base de datos por esa
  vía no está validada; el camino operativo actual es la CLI 9.2.

## 10. Validación física y limitaciones

La Etapa B se ejecutó el 2026-12-10 con una distribución portátil oficial de
Ubuntu 24.04: MariaDB `10.11.14-MariaDB-0ubuntu0.24.04.1`. Se descargaron diez
paquetes `.deb`, se verificaron firmas `InRelease` y hashes SHA-256/SHA-512, y
se extrajeron con `dpkg-deb -x` en `.lab/tools/mariadb/runtime`. No se usó
`sudo`, `apt install`, `dpkg -i`, Docker, XAMPP, systemd ni un servicio global.

La demostración física produjo:

- backup `a10d8b6c-eea2-4257-b741-85a7db2d57e9`, estado `COMPLETED`,
  `6` tablas, `23` filas, paquete cifrado de `10.440` bytes y dump
  descomprimido de `14.878` bytes;
- recuperación `109fa891-f917-432a-ba8d-5a973944aa83`, estado `COMPLETED`,
  `6` tablas, `23` filas, inventario idéntico, hashes de tabla idénticos,
  `4` FKs válidas y `6/6` consultas funcionales;
- verificación del paquete sin MariaDB: `VERIFIED`;
- cierre limpio: sin procesos `mariadbd` ni sockets, material temporal de
  depuración eliminado y workspace final de `237.712.619` bytes.

Hallazgos corregidos durante la validación:

1. `gzip.open(..., mtime=0)` no acepta `mtime`; se sustituyó por
   `gzip.GzipFile` determinista.
2. Pasar un `GzipFile` como `stdin` hacía que el cliente recibiera bytes
   comprimidos; ahora se descomprime el payload acotado y se envía por stdin.
3. El bloqueo de reintento era absoluto tras un fallo sin datos parciales; se
   permite una solicitud nueva sólo si no se retuvieron datos, manteniendo la
   comprobación física de destino vacío.

Limitaciones vigentes:

- sólo se probó el fixture ficticio pequeño, no una base empresarial;
- MariaDB impone un mínimo de `10` conexiones al servidor; en recuperación el
  usuario `lab` se limitó a `5` conexiones. En origen no se fijó el atributo y
  sólo se ejecutó un cliente;
- no se probaron concurrencia, bloqueos, caída del proceso, PITR, réplica,
  binlogs, una segunda versión del servidor ni renombrado de esquema;
- no se restauró la aplicación empresarial ni se habilitó `REAL`;
- los campos estáticos `physical_stage_b` del CLI conservan el literal
  `BLOCKED_PENDING_AUTHORIZATION` como marcador de política de código; la
  evidencia física de esta ejecución es la de los reportes y checkpoints, no
  ese literal.
