# Laboratorio de respaldo y recuperación lógica MariaDB — Fase 9.2

- Fecha: 2026-12-10
- Ámbito: `LOCAL_LAB` aislado, base ficticia `ventas_demo`
- Estado: **Etapa A y Etapa B física verificadas**; producción e integración
  empresarial **NO-GO**
- Dependencia: `RESOURCE-HOLD` activo y autorización explícita por operación

## 1. Antes de empezar

Este procedimiento describe el flujo de la Fase 9.2. No debe usarse con datos
reales, producción, Docker, NEUBOX ni servicios persistentes.

Requisitos:

- Autorización explícita del usuario para cada operación física.
- Hold activo: no retirar `.lab/phase21/RESOURCE-HOLD`.
- `.lab/venv` con las dependencias del proyecto.
- `.lab/tools/usr/bin/age` y `.lab/tools/usr/bin/age-keygen`.
- Root nuevo o preservado bajo `.lab/phase92*`, con espacio libre suficiente.
- Distribución portátil MariaDB extraída en `.lab/tools/mariadb/runtime` y
  wrappers en `.lab/tools/mariadb/bin`.
- Una sola instancia MariaDB activa a la vez: origen o recuperación.
- Archivos de opciones privados `0600` por instancia.
- Base `ventas_demo` creada en el origen a partir del fixture.
- No ejecutar `git add`, `git commit` ni `git push`.

La Etapa B se ejecutó con MariaDB `10.11.14-MariaDB-0ubuntu0.24.04.1` portátil.
Los paquetes oficiales, firmas y hashes están en `.lab/tools/mariadb/packages`
y `.lab/tools/mariadb/manifests`. No se usó `sudo`, `apt install`, `dpkg -i`,
Docker, XAMPP, NEUBOX, systemd ni un servicio global. El preflight sanitizado
sigue en `.lab/phase92/preflight/phase92b-preflight.txt`.

Los binarios se invocan mediante wrappers que limitan `LD_LIBRARY_PATH` al
proceso. No se exporta esa variable globalmente.

Variables de referencia:

```bash
ROOT=.lab/phase92
```

## 2. Comprobar el hold y el estado del repositorio

```bash
cat .lab/phase21/RESOURCE-HOLD
git status --short
ss -ltnp 2>/dev/null | grep -E ':3306|:3307|:3308' || true
```

El hold debe seguir presente. Las instancias del laboratorio usan sockets Unix y
`--skip-networking`; no deben aparecer puertos `3306`/`3307`/`3308` escuchando.
Si no hay autorización expresa, detenerse.

## 3. Preparar el workspace

```bash
.lab/venv/bin/python -m backend.app.lab.phase92 --root "$ROOT" prepare --authorized
```

La salida debe indicar `status: PREPARED`, `maria_instances_started: 0` y las
claves de firma y cifrado del laboratorio. La preparación no conecta con
MariaDB. El literal estático `physical_stage_b` del CLI no se actualiza; la
evidencia física está en reportes y checkpoints.

Comprobar dependencias y límites:

```bash
.lab/venv/bin/python -m backend.app.lab.phase92 --root "$ROOT" deps
.lab/venv/bin/python -m backend.app.lab.phase92 --root "$ROOT" limits
```

`deps` debe mostrar los wrappers portátiles de `mariadb` y `mariadb-dump`, y
`limits` los límites de 16 MiB comprimido, 64 MiB expandido, 50 tablas y
250.000 filas.

## 4. Crear la configuración privada

Copiar la plantilla y editarla:

```bash
cp .lab/phase92/config/database.example.json \
   .lab/phase92/config/database.json
chmod 600 .lab/phase92/config/database.json
```

Ejemplo usado en la validación física:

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

Crear cada archivo de opciones con modo `0600` y una única sección `[client]`:

```ini
[client]
host=localhost
protocol=socket
socket=/ruta/backup-sentinel/.lab/phase92/database-origin/mariadb.sock
port=3306
user=lab
password=REEMPLAZAR_EN_ARCHIVO_PRIVADO
```

Para recuperación, usar un socket distinto en `database-recovery` y puerto
`3307`. Reglas que se validan:

- Sólo se aceptan `host`, `user`, `password`, `protocol`, `port` y `socket`.
- `protocol=tcp` o `protocol=socket`; con socket, la ruta debe ser absoluta y
  llamarse `mariadb.sock` dentro del mismo directorio privado que el CNF.
- Origen y recuperación deben ser hosts/puertos distintos; el host de las
  opciones debe coincidir con el JSON.
- El archivo debe ser regular, propiedad del usuario, sin symlink y con modo
  exacto `0600`.
- La contraseña nunca se pasa por argumentos ni se guarda en reportes.

Validar sin conectar:

```bash
.lab/venv/bin/python -m backend.app.lab.phase92 --root "$ROOT" config
```

La salida debe mostrar `endpoints_isolated: true`,
`credentials_disclosed: false` y los hashes de endpoint. El literal estático
`physical_stage_b` puede seguir mostrando el marcador de política; no es una
medición del estado físico.

## 4.1 Instancias portátiles aisladas

Inicializar un datadir vacío por instancia, una sola vez:

```bash
LAB=.lab/tools/mariadb
"$LAB/bin/mariadb-install-db" --no-defaults \
  --basedir="$LAB/runtime/usr" \
  --datadir=".lab/phase92/instances/origin/data" \
  --auth-root-authentication-method=normal --skip-test-db --user="$USER"
```

Arrancar el origen con socket exclusivo y sin red; no usar `--defaults-file`
global:

```bash
"$LAB/bin/mariadbd" --no-defaults --basedir="$LAB/runtime/usr" \
  --datadir=".lab/phase92/instances/origin/data" \
  --plugin-dir="$LAB/runtime/usr/lib/mysql/plugin" \
  --socket=".lab/phase92/database-origin/mariadb.sock" \
  --pid-file=".lab/phase92/instances/origin/mariadb.pid" \
  --log-error=".lab/phase92/instances/origin/mariadb.err" \
  --tmpdir=".lab/phase92/instances/origin/tmp" --user="$USER" \
  --skip-networking --skip-log-bin --skip-name-resolve \
  --local-infile=0 --event-scheduler=OFF --performance-schema=OFF \
  --innodb-buffer-pool-size=64M --max-connections=10 &
```

Crear la base y el usuario limitado con `mariadb --socket=... --user=root`,
cargar el fixture con el usuario `lab` y detener el origen con
`mariadb-admin ... shutdown` antes de iniciar la recuperación. No mantener las
dos instancias activas. MariaDB exige un mínimo de `10` conexiones de servidor;
en recuperación se aplicó además `MAX_USER_CONNECTIONS 5` al usuario `lab`
mediante `ALTER USER ... WITH MAX_USER_CONNECTIONS 5`.

## 5. Crear y ejecutar el respaldo

```bash
.lab/venv/bin/python -m backend.app.lab.phase92 --root "$ROOT" \
  create-job --authorized
```

Guardar el `id` devuelto como `JOB_ID`. Ejecutar una sola vez:

```bash
.lab/venv/bin/python -m backend.app.lab.phase92 --root "$ROOT" \
  backup --job-id "$JOB_ID" --authorized
```

La salida debe llegar a `status: COMPLETED` con `database.tables: 6`,
`database.rows: 23` y el artefacto cifrado. En caso de fallo, el job queda
`FAILED`, se escribe un reporte y no se conserva dump plano.

Consultar el catálogo y verificar el paquete sin MariaDB:

```bash
.lab/venv/bin/python -m backend.app.lab.phase92 --root "$ROOT" artifacts
ARTIFACT_ID=<id-de-artefacto>
.lab/venv/bin/python -m backend.app.lab.phase92 --root "$ROOT" \
  verify --artifact-id "$ARTIFACT_ID"
```

`verify` debe devolver `status: VERIFIED`, el bloque `database` y
`maria_connected: false`.

Revisar el reporte:

```bash
.lab/venv/bin/python -m backend.app.lab.phase92 --root "$ROOT" \
  report --identifier "$ARTIFACT_ID"
```

## 6. Crear y ejecutar la recuperación

La recuperación sólo se permite en `recovery/ventas_demo` y exige atestación
explícita de que el origen está detenido. Detener primero el origen, inicializar
si hace falta el datadir de recuperación, arrancar una sola instancia de
recuperación con su propio socket y crear una base `ventas_demo` vacía. No se
conecta al origen durante la recuperación.

Si una solicitud anterior falló sin dejar datos parciales, se puede crear una
solicitud nueva; si dejó datos, hay que limpiar el destino del laboratorio. En
ambos casos `execute` vuelve a comprobar que el destino esté vacío.

```bash
REQUEST_JSON=$(.lab/venv/bin/python -m backend.app.lab.phase92 --root "$ROOT" \
  request --artifact-id "$ARTIFACT_ID" --authorized)
printf '%s\n' "$REQUEST_JSON"
REQUEST_ID=$(printf '%s' "$REQUEST_JSON" | .lab/venv/bin/python \
  -c 'import json,sys; print(json.load(sys.stdin)["id"])')
```

Ejecutar:

```bash
.lab/venv/bin/python -m backend.app.lab.phase92 --root "$ROOT" \
  execute --request-id "$REQUEST_ID" --source-stopped --authorized
```

La salida debe ser `COMPLETED` / `VERIFIED`, con `tables_restored: 6`,
`rows_restored: 23`, verificación de firma, descifrado, dump, inventario y
checks funcionales. Un fallo después de iniciar la importación debe indicar
`partial_database_retained: true`; nunca es éxito.

Verificar y reconciliar:

```bash
.lab/venv/bin/python -m backend.app.lab.phase92 --root "$ROOT" \
  report --identifier "$REQUEST_ID"
.lab/venv/bin/python -m backend.app.lab.phase92 --root "$ROOT" \
  reconcile
```

`reconcile` es de sólo lectura: detecta solicitudes y reportes sin mutar el
destino ni el catálogo.

## 7. Clasificación de fallos

| Código / situación | Significado | Acción |
|---|---|---|
| `hold_active` | No hay autorización con el hold activo | Solicitar autorización y repetir con `--authorized` |
| `database_config_missing` | Falta `config/database.json` | Crear desde la plantilla |
| `database_options_permissions` | Opciones no están en `0600` | Corregir permisos, no el contenido |
| `database_tool_missing` | Falta `mariadb` o `mariadb-dump` | Etapa B bloqueada; no instalar sin autorización |
| `database_dump_incomplete` | Falta el marcador final del dump | No reutilizar; investigar la exportación |
| `database_dump_expanded_size` | Dump expandido fuera de límite | Revisar fixture y límites |
| `database_sql_client_command_rejected` | Dump contiene `\!`, `system` u otro comando | Tratar como hostil; no importar |
| `source_stopped_attestation_required` | Falta `--source-stopped` | Detener el origen y atestiguar |
| `artifact_not_recoverable` | Artefacto no elegible o no verificado | Ejecutar `verify` y revisar catálogo |
| `recovery_database_not_empty` | La instancia de recuperación no está limpia | Limpiar sólo el destino del laboratorio |
| `database_import_failed` | Importación rechazada o payload incompleto | Mantener fallo; inspeccionar y limpiar si hubo datos |
| `recovered_inventory_mismatch` | Inventario distinto tras la importación | Mantener fallo; no publicar éxito |
| `functional_check_failed` | Una consulta de validación falló | Mantener fallo; revisar reporte |
| `recovery_interrupted` | Solicitud `RUNNING` obsoleta | Inspeccionar y crear una solicitud nueva |
| `destination_requires_cleanup` | Fallo previo con datos parciales | Limpiar el destino antes de reintentar |

## 8. Inspección

```bash
.lab/venv/bin/python -m backend.app.lab.phase92 --root "$ROOT" status
.lab/venv/bin/python -m backend.app.lab.phase92 --root "$ROOT" \
  inspect --job-id "$JOB_ID"
.lab/venv/bin/python -m backend.app.lab.phase92 --root "$ROOT" \
  inspect --request-id "$REQUEST_ID"
```

Los checkpoints y reportes son append-only en la práctica: no se editan para
simular éxito. Si un estado es inconsistente, se documenta y se crea una
solicitud nueva cuando el flujo lo permita.

## 9. Cierre

- Mantener el hold activo.
- Detener cualquier instancia MariaDB al terminar; no dejar procesos activos.
- No borrar reportes, checkpoints, bundles ni evidencia.
- No promover el laboratorio a producción.
- No declarar recuperación empresarial: sólo se validó la base ficticia
  `ventas_demo`.
- La Etapa B física quedó validada localmente; el resultado de fase es
  **PASS LOCAL_LAB**, no un cierre de producción.
