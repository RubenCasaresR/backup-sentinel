# Runbook — recuperación integral 9.3

- Ámbito: `LOCAL_LAB` aislado, sistema ficticio `phase93-integral-001`
- Estado: **procedimiento validado físicamente el 2026-12-11**; no usar con
  datos reales, producción, NEUBOX ni servicios persistentes
- Dependencia: `RESOURCE-HOLD` activo y autorización explícita por operación
- Regla: no ejecutar `git add`, `git commit` ni `git push`

## 1. Precondiciones

- `.lab/venv` operativo.
- `.lab/tools/mariadb` con MariaDB 10.11.14 portátil y wrappers.
- Root preservado `.lab/phase93`; no borrar datadirs, reportes ni sets.
- Una sola instancia MariaDB activa a la vez.
- Sockets Unix privados y `--skip-networking`; nunca abrir puertos.
- Autorización explícita para cada paso físico.
- No exponer contraseñas en shell, logs, reportes ni historial.
- No usar `127.0.0.1` en los CNF con `protocol=socket`: usar `host=localhost`.
  MariaDB selecciona el socket de forma fiable con `localhost`.

Variables:

```bash
ROOT=.lab/phase93
LAB=.lab/tools/mariadb
SOCK_ORIGIN=$ROOT/capture/database/database-origin/mariadb.sock
SOCK_RECOVERY=$ROOT/recovery/database/database-recovery/mariadb.sock
CNF_ORIGIN=$ROOT/capture/database/database-origin/client.cnf
CNF_RECOVERY=$ROOT/recovery/database/database-recovery/client.cnf
```

## 2. Preflight

```bash
test -f .lab/phase21/RESOURCE-HOLD
pgrep -ax mariadbd || true
test ! -S "$SOCK_ORIGIN"
test ! -S "$SOCK_RECOVERY"
ss -ltn | grep -E ':3318|:3319' || true
ss -lx | grep phase93 || true
free -m
df -h .
```

Debe haber hold, ninguna instancia ni socket 9.3 y ningún listener en los
puertos metadata. Registrar el preflight en `.lab/phase93/logs/`.

## 3. Preparar y capturar archivos

```bash
PYTHONPATH=. .lab/venv/bin/python -m backend.app.lab.phase93 \
  --root "$ROOT" prepare --authorized
PYTHONPATH=. .lab/venv/bin/python -m backend.app.lab.phase93 \
  --root "$ROOT" capture-files --authorized
```

Revisar `status: PREPARED`, `maria_instances_started: 0` y que el reporte de
captura tenga `status: COMPLETED`, `files: 5`, `bytes: 1077`.

## 4. Inicializar datadirs

Sólo si no existen datos; si `data/mysql` existe, no reinicializar.

```bash
mkdir -p -m 700 "$ROOT/instances/origin/tmp" "$ROOT/instances/recovery/tmp"
"$LAB/bin/mariadb-install-db" --no-defaults \
  --basedir="$LAB/runtime/usr" --datadir="$ROOT/instances/origin/data" \
  --auth-root-authentication-method=normal --skip-test-db --user="$USER"
"$LAB/bin/mariadb-install-db" --no-defaults \
  --basedir="$LAB/runtime/usr" --datadir="$ROOT/instances/recovery/data" \
  --auth-root-authentication-method=normal --skip-test-db --user="$USER"
```

El aviso de `chown` sobre el plugin PAM es esperado sin `sudo`; la instalación de
las tablas del sistema debe terminar en `OK`.

## 5. Configurar endpoints privados

```bash
export SENTINEL_PHASE93_DB_PASSWORD="<password-sintetica-no-mostrada>"
PYTHONPATH=. .lab/venv/bin/python -m backend.app.lab.phase93 \
  --root "$ROOT" configure-database \
  --source-port 3318 --recovery-port 3319 --authorized
unset SENTINEL_PHASE93_DB_PASSWORD
```

Verificar que los cuatro CNF existan con modo `0600`. `host` debe ser
`localhost`; `protocol=socket`; cada socket debe quedar dentro de su workspace.

## 6. Arrancar origen y preparar la base

Arrancar **sólo** el origen con datadir, socket y PID propios:

```bash
"$LAB/bin/mariadbd" --no-defaults \
  --basedir="$LAB/runtime/usr" \
  --datadir="$ROOT/instances/origin/data" \
  --plugin-dir="$LAB/runtime/usr/lib/mysql/plugin" \
  --socket="$SOCK_ORIGIN" \
  --pid-file="$ROOT/instances/origin/mariadb.pid" \
  --log-error="$ROOT/instances/origin/mariadb.err" \
  --tmpdir="$ROOT/instances/origin/tmp" \
  --user="$USER" \
  --skip-networking --skip-log-bin --skip-name-resolve \
  --local-infile=0 --event-scheduler=OFF --performance-schema=OFF \
  --innodb-buffer-pool-size=64M --max-connections=10 &
```

Esperar el socket y verificar identidad antes de cualquier SQL:

```bash
"$LAB/bin/mariadb" --no-defaults --protocol=socket --socket="$SOCK_ORIGIN" \
  --user=root --batch --skip-column-names \
  --execute="SELECT @@version, @@datadir, @@socket, @@port, @@skip_networking;"
```

El `datadir` y el `socket` deben coincidir con el origen; `@@skip_networking`
debe ser `1`. Crear la base y el usuario `lab` con la contraseña de los CNF, los
grants de `ventas_demo`, `PROCESS` y `SELECT` sobre `mysql.proc`. Importar el
fixture y comprobar 6 tablas base y 23 filas.

Capturar la base:

```bash
PYTHONPATH=. .lab/venv/bin/python -m backend.app.lab.phase93 \
  --root "$ROOT" capture-database --authorized
```

## 7. Detener el origen

```bash
LD_LIBRARY_PATH="$LAB/runtime/usr/lib/x86_64-linux-gnu" \
  "$LAB/runtime/usr/bin/mariadb-admin" --no-defaults \
  --protocol=socket --socket="$SOCK_ORIGIN" --user=root shutdown
```

Esperar la salida del PID y confirmar que el socket desapareció. No arrancar la
recuperación hasta que no quede ningún `mariadbd`.

## 8. Construir, verificar y copiar el set

```bash
PYTHONPATH=. .lab/venv/bin/python -m backend.app.lab.phase93 \
  --root "$ROOT" build-set --authorized
PYTHONPATH=. .lab/venv/bin/python -m backend.app.lab.phase93 \
  --root "$ROOT" verify-set --set-id <SET_ID>
```

El resultado debe ser `VERIFIED`, con exactamente los roles `files` y
`database`, el mismo `system_id`, pin
`be6688cc16808f1c3693c333abec4d2be5ef5d95bd0d70213c0fcae9d2573450` y copia en
`isolated-copy/<SET_ID>`.

## 9. Preparar la instancia de recuperación

Crear el layout de recuperación y un CNF destino con `host=localhost`,
`protocol=socket` y `socket=$SOCK_RECOVERY`. No reutilizar el socket de captura.
El flujo oficial reescribe este archivo al ejecutar `recover_database`.

Arrancar sólo la instancia de recuperación:

```bash
"$LAB/bin/mariadbd" --no-defaults \
  --basedir="$LAB/runtime/usr" \
  --datadir="$ROOT/instances/recovery/data" \
  --plugin-dir="$LAB/runtime/usr/lib/mysql/plugin" \
  --socket="$SOCK_RECOVERY" \
  --pid-file="$ROOT/instances/recovery/mariadb.pid" \
  --log-error="$ROOT/instances/recovery/mariadb.err" \
  --tmpdir="$ROOT/instances/recovery/tmp" \
  --user="$USER" \
  --skip-networking --skip-log-bin --skip-name-resolve \
  --local-infile=0 --event-scheduler=OFF --performance-schema=OFF \
  --innodb-buffer-pool-size=64M --max-connections=10 &
```

Verificar identidad con la misma consulta, pero exigiendo el datadir y socket de
recuperación. Crear `ventas_demo` **vacía** y el usuario `lab` con la misma
contraseña y grants; comprobar que hay 0 tablas base. Un destino no vacío debe
abortar la operación.

## 10. Recuperación integral

```bash
PYTHONPATH=. .lab/venv/bin/python -m backend.app.lab.phase93 \
  --root "$ROOT" recover-integral --set-id <SET_ID> --authorized
```

Debe devolver `PASS_LOCAL_LAB`, archivos `COMPLETED/VERIFIED`, base
`COMPLETED/VERIFIED`, 6 tablas, 23 filas y los cuatro controles de consistencia
en PASS. Comprobar en los reportes:

- `source_database_contacted: false`;
- `origin_private_signing_key_required: false`;
- `source_files_used_for_recovery: false`;
- `cross_engine_transaction_claimed: false`;
- `partial_database_retained: false`.

## 11. Verificación y cierre

Verificar por SQL de sólo lectura los conteos, las 6 tablas, la vista, el trigger,
las dos rutinas, el evento, los productos, el total del pedido 1 y el inventario.
Comprobar que los CNF de recuperación apuntan sólo a `$SOCK_RECOVERY` y que no
contienen rutas de `capture/database`.

Detener la recuperación:

```bash
LD_LIBRARY_PATH="$LAB/runtime/usr/lib/x86_64-linux-gnu" \
  "$LAB/runtime/usr/bin/mariadb-admin" --no-defaults \
  --protocol=socket --socket="$SOCK_RECOVERY" --user=root shutdown
```

Confirmar: ningún `mariadbd`, ningún socket 9.3, ningún listener 3318/3319,
hold presente y evidencia intacta.

## 12. Fallo y preservación

Si falla la captura o la recuperación:

- detener sólo la instancia del laboratorio;
- no borrar datadirs, reportes, sets, copias ni logs;
- no ejecutar limpieza destructiva ni reintentar sobre una base parcial;
- conservar `partial_database_retained` y el checkpoint;
- registrar el código de error y la hora;
- no declarar éxito ni modificar evidencia de fases anteriores.

## 13. Límites del procedimiento

- Copia aislada en el mismo dispositivo: no es independencia física.
- Consistencia lógica y detenida: no es transaccional entre filesystem y BD.
- RTO medido para el fixture; no extrapolable a producción.
- Sin NEUBOX, `REAL`, Docker, PostgreSQL, KMS/HSM ni integración empresarial.
- Sin commit/push mientras el hold siga activo.
