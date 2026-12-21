# Guía práctica del piloto Sede Demo — agente PHP cPanel + consumidor local

- Fecha: 2026-12-18
- Estado: **preparado y validado en laboratorio ficticio; ejecución real pendiente de autorización**
- Sustituye al runbook preliminar de Fase 10.1, que describía el agente Python/age anterior.
- Base técnica: [informe del Bloque 3](../releases/phase-3-pilot-report.md),
  [diseño del agente PHP](../architecture/neubox-php-agent-design.md) y
  [modelo criptográfico](../security/phase-10.3.3.3-secure-publication.md).

## 1. Alcance y límites

El piloto demuestra únicamente:

- captura de archivos autorizados y/o base MariaDB mediante el agente PHP en un
  directorio privado de cPanel;
- exportación lógica `mariadb-dump-basic-v1` de tablas y vistas InnoDB;
- cifrado y firma del paquete, publicación privada y consumo FTPS de solo lectura;
- verificación de firma/hash, ACK local y recuperación de archivos en un destino
  aislado; descifrado de `database.sql` para restauración SQL separada.

No demuestra ni autoriza: producción, `ExecutionMode.REAL`, borrado remoto,
retención automática, inmutabilidad, alta disponibilidad, KMS/HSM, restauración
SQL real sin ventana separada, captura de triggers/rutinas/eventos/secuencias,
ni elevación de privilegios en el hosting.

Mientras exista `.lab/phase21/RESOURCE-HOLD`, no se arrancan MariaDB ni Docker,
no se conecta con NEUBOX ni con Sede Demo y no se usan credenciales reales sin
autorización escrita y ventana aprobada.

## 2. Convenciones y datos que no van a Git

Use marcadores; no copie valores reales a este documento ni a tickets:

| Marcador | Uso |
|---|---|
| `PRIVATE` | `/home/<CPANEL_USER>/private/backup-sentinel` (modo `0700`) |
| `TRANSFER` | `/home/<CPANEL_USER>/private/backup-sentinel-transfer` (modo `0700`) |
| `WEB` | raíz web autorizada, por ejemplo `/home/<CPANEL_USER>/public_html` |
| `CONSUMER` | directorio privado local del consumidor, fuera de Git y del repo |
| `PACKAGE` | `backup-sentinel-agent-0.1.0-pilot.tar.gz` y su `.sha256` |

Nunca guarde en Git, logs, argumentos de proceso, historial de shell ni
documentación: contraseñas FTP/SQL, claves privadas, `database.cnf`, `agent.json`
real, inventario real con nombres de negocio, paquetes descifrados ni evidencia
con datos de clientes.

## 3. Construir y verificar el paquete localmente

Desde la raíz del repositorio:

```bash
.lab/venv/bin/python scripts/check_php82_compat.py
.lab/venv/bin/python scripts/phase3_package.py --output-dir .lab/phase3-dist
(cd .lab/phase3-dist && sha256sum -c backup-sentinel-agent-0.1.0-pilot.tar.gz.sha256)
```

El resultado esperado del verificador es
`static_compatible_runtime_82_pending` en el host actual (PHP 8.3.6): es una
comprobación estática, no una prueba de ejecución en PHP 8.2. El paquete de
referencia tiene 48 archivos, 59 821 bytes y SHA-256
`<SHA256_OMITIDO>`.
No copie `.lab/phase3-dist/` al hosting: copie solo el `tar.gz`, su manifiesto y
su `.sha256`, verificando el hash antes y después de subirlos.

## 4. Claves: generar en máquina confiable y custodia separada

Genere el material **fuera del repositorio**, con `umask 077`, en una máquina
confiable y sin imprimir claves privadas. El ejemplo usa `.lab/venv` solo como
intérprete local con PyNaCl:

```bash
umask 077
export PILOT_KEYS="$HOME/.backup-sentinel-pilot-keys"
install -d -m 700 "$PILOT_KEYS" "$PILOT_KEYS/agent" "$PILOT_KEYS/consumer"
.lab/venv/bin/python - "$PILOT_KEYS" <<'PY'
import os
import sys
from pathlib import Path
from nacl.public import PrivateKey
from nacl.signing import SigningKey

root = Path(sys.argv[1])

def write_new(path: Path, data: bytes) -> None:
    if path.exists():
        raise SystemExit(f"refusing to overwrite {path}")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)

recovery = PrivateKey.generate()
write_new(root / "consumer" / "recovery.x25519", recovery.encode())
write_new(root / "agent" / "recovery.x25519.pub", recovery.public_key.encode())

signing = SigningKey.generate()
write_new(root / "agent" / "agent-signing.seed", signing.encode())
write_new(root / "agent" / "agent-signing.pub", signing.verify_key.encode())
write_new(root / "consumer" / "agent-signing.pub", signing.verify_key.encode())

ack = SigningKey.generate()
write_new(root / "consumer" / "ack.key", ack.encode())

for path in sorted(root.rglob("*")):
    if path.is_file():
        print(path.relative_to(root), path.stat().st_size)
PY
```

Distribución de archivos:

| Archivo generado | Destino | Custodia |
|---|---|---|
| `agent/recovery.x25519.pub` | `PRIVATE/keys/recovery.x25519.pub` | Público; se copia al agente |
| `agent/agent-signing.seed` | `PRIVATE/keys/agent-signing.seed` | Privado; solo agente, modo `0600` |
| `agent/agent-signing.pub` | `PRIVATE/keys/agent-signing.pub` y `CONSUMER/agent-signing.pub` | Público; el consumidor lo fija en `signing_keys` |
| `consumer/recovery.x25519` | Fuera de cPanel; custodia offline | Privado; nunca se copia al hosting |
| `consumer/ack.key` | `CONSUMER/ack.key` | Privado del consumidor, modo `0600` |

No reutilice estas claves de laboratorio en un piloto real. Para un piloto real,
genere nuevas claves en el entorno autorizado y mantenga copias offline de
recuperación y del trust store en ubicaciones distintas del repositorio y del
hosting. Una clave `signing.seed` comprometida permite firmar paquetes falsos con
la identidad del agente.

## 5. Instalación en cPanel

### 5.1 Directorios y extracción

```bash
export PRIVATE="$HOME/private/backup-sentinel"
export TRANSFER="$HOME/private/backup-sentinel-transfer"
install -d -m 700 "$PRIVATE" "$PRIVATE/keys" "$PRIVATE/logs" "$PRIVATE/state" "$TRANSFER"
tar -xzf /ruta/al/backup-sentinel-agent-0.1.0-pilot.tar.gz --strip-components=1 -C "$PRIVATE"
chmod 700 "$PRIVATE/bin/run-cron.sh" "$PRIVATE/bin/run-pilot.sh"
```

Requisitos de ubicación:

- `PRIVATE`, `TRANSFER`, `WEB` y el origen no deben solaparse.
- `TRANSFER` debe estar fuera de `WEB` y de `PRIVATE`, con propietario actual y
  modo `0700`; el agente publica en `TRANSFER/ready/<backup_id>`.
- `PRIVATE` debe ser un directorio regular, sin symlinks, propietario actual y
  modo exacto `0700`.
- El archivo `agent.json` debe ser regular, sin symlink, modo exacto `0600`.
- No ejecute como root ni instale Cron en esta fase; la orden se ejecuta manual
  en la ventana autorizada.

Copie los archivos públicos/privados del agente a `PRIVATE/keys/` y fije
`chmod 600` para todos ellos (el agente exige `0600` en secretos). Copie
`PRIVATE/keys/recovery.x25519.pub` como `PRIVATE/keys/recovery.x25519.pub`,
`PRIVATE/keys/agent-signing.seed` como semilla privada y
`PRIVATE/keys/agent-signing.pub` como pública.

### 5.2 Configuración del agente

Parta de `PRIVATE/config/agent.pilot.example.json`, cópielo a `PRIVATE/agent.json`
y edite los marcadores. Campos críticos:

```json
{
  "runtime_profile": "pilot",
  "publication": {"backend": "cpanel_private_directory_v1"},
  "site_id": "sede_demo_lab",
  "source_id": "cpanel_public_site",
  "agent_id": "sede_demo_pilot_01",
  "private_root": "/home/CPANEL_USER/private/backup-sentinel",
  "web_roots": ["/home/CPANEL_USER/public_html"],
  "transfer_root": "/home/CPANEL_USER/private/backup-sentinel-transfer",
  "source_root": "/home/CPANEL_USER/public_html",
  "crypto": {
    "encryption_key_id": "recovery-pilot-01",
    "encryption_public_key_file": "/home/CPANEL_USER/private/backup-sentinel/keys/recovery.x25519.pub",
    "signing_key_id": "agent-pilot-01",
    "signing_private_key_file": "/home/CPANEL_USER/private/backup-sentinel/keys/agent-signing.seed",
    "signing_public_key_file": "/home/CPANEL_USER/private/backup-sentinel/keys/agent-signing.pub"
  }
}
```

Reglas que aplica el agente:

- `runtime_profile` debe ser exactamente `pilot`; `fixture` exige modo de prueba
  y `production` rechaza `publication`.
- `publication.backend` debe ser exactamente `cpanel_private_directory_v1`.
- `site_id`, `source_id` y `agent_id` deben coincidir exactamente con la cuenta
  del consumidor; `signing_key_id` debe coincidir con la clave del mapa
  `signing_keys` del consumidor.
- `private_root`, `web_roots`, `source_root`, `transfer_root` y
  `allowed_directories` deben ser rutas reales, disjuntas y sin symlinks.
- `limits` y `policy` deben ser coherentes con el tamaño real medido; no
  aumente límites para ocultar fallos.

### 5.3 Base de datos y `database.cnf`

Para `DATABASE`/`FULL`, copie `database.cnf.example` a `PRIVATE/database.cnf`
(modo `0600`) y complete el usuario SQL de solo lectura y su contraseña:

```ini
[client]
user=CPANELUSER_bs_reader
password=CONTRASENA_PRIVADA_REAL
host=localhost
```

En `PRIVATE/agent.json`:

```json
"database": {
  "enabled": true,
  "name": "CPANELUSER_bs_lab",
  "options_file": "/home/CPANEL_USER/private/backup-sentinel/database.cnf",
  "dump_binary": "/usr/bin/mariadb-dump",
  "options_profile": "mariadb-dump-basic-v1",
  "max_dump_bytes": 67108864,
  "expected_objects": {
    "tables": [], "views": [], "triggers": [],
    "routines": [], "events": [], "sequences": []
  },
  "inventory_file": "/home/CPANEL_USER/private/backup-sentinel/database-inventory.json",
  "require_innodb": true
}
```

En NEUBOX el binario auditado fue `/usr/bin/mariadb-dump`; el perfil de piloto
solo admite `/usr/bin/mariadb-dump` o `/usr/local/bin/mariadb-dump` fuera de
modo de prueba. `options_profile` debe ser `mariadb-dump-basic-v1`, los objetos
`triggers`, `routines`, `events` y `sequences` esperados deben estar vacíos, y
`inventory_file` debe estar dentro de `PRIVATE`.

### 5.4 Diagnóstico previo e inventario

```bash
PHP=/usr/local/bin/php
"$PHP" "$PRIVATE/bin/backup-sentinel-agent.php" probe --config="$PRIVATE/agent.json"
"$PHP" "$PRIVATE/bin/backup-sentinel-agent.php" db-inventory --config="$PRIVATE/agent.json"
```

`probe` no imprime contraseñas ni claves. Verifique que `sodium`, `zip`,
`pdo_mysql`, `posix` y la versión PHP sean los esperados; `publication_backend`
debe ser `cpanel_private_directory_v1`.

Si `probe` devuelve `platform_permissions_unverified` en un hosting Linux sin
`posix_geteuid()`, aplique el [hotfix de UID para NEUBOX](neubox-uid-hotfix.md)
antes de continuar. El hotfix usa `/proc/self/status` solo si `posix_geteuid()`
no está disponible y mantiene el fallo cerrado.

`db-inventory` escribe `PRIVATE/database-inventory.json` en modo `0600` y devuelve
un resumen con `objects_count`, `non_transactional_tables`,
`innodb_requirement_met` y `expected_objects_match`. En la primera ejecución
`expected_objects_match` puede ser `false`:

1. Lea el inventario privado (`tables` y `views`) sin copiarlo a tickets.
2. Copie únicamente los nombres de tablas y vistas a `expected_objects.tables` y
   `expected_objects.views` en `agent.json`.
3. Repita `db-inventory` hasta obtener `expected_objects_match: true`.
4. Si `innodb_requirement_met` es `false`, o hay triggers/rutinas/eventos, no
   continúe: están fuera de alcance del piloto o bloquean la captura.

`db-inventory` falla con `lock_busy` si hay un trabajo activo. No lo ejecute
mientras `run-pilot.sh` esté en curso.

### 5.5 Ejecución manual del piloto

```bash
/bin/sh "$PRIVATE/bin/run-pilot.sh" \
  --config="$PRIVATE/agent.json" \
  --private-root="$PRIVATE" \
  --type=FULL
```

Use `--type=DATABASE` o `--type=FULL`; `run-pilot.sh` siempre publica. En éxito
el comando sale con código `0` sin salida estándar; el paquete queda en
`TRANSFER/ready/<backup_id>/` con `manifest.json`, `manifest.sig`, artefactos
`.enc` y estado `published`. `state/sequence.json` registra la secuencia
monotónica; nunca edite ni reinicie ese archivo manualmente.

La exportación básica usa `--skip-triggers` y no incluye rutinas, eventos ni
secuencias. El manifiesto llevará la advertencia
`database_capture_scope_tables_views_only`; es intencional y debe revisarse
antes de aceptar el paquete. Si la base contiene objetos no InnoDB o el dump
supera límites, el flujo falla de forma cerrada sin publicar un éxito parcial.

Para verificar sin publicar de nuevo:

```bash
"$PHP" "$PRIVATE/bin/backup-sentinel-agent.php" verify \
  --config="$PRIVATE/agent.json" --job="<backup_id>"
```

No hay Cron remoto instalado. Si se autoriza más adelante, deberá revisarse el
perfil de permisos, la ventana y la política de fallos antes de programarlo.

## 6. Configurar el consumidor local

### 6.1 Estructura privada y configuración

Cree `CONSUMER` fuera del repositorio y de cualquier raíz web, con modo `0700`.
Coloque allí `ack.key` y `agent-signing.pub`; la contraseña FTPS debe estar en un
archivo propio `0600` (solo la contraseña, sin salto final problemático) y el
bundle de CA del servidor en `ca_file`. El repositorio local de paquetes será
`CONSUMER/repository` (modo `0700`, en un volumen distinto al del agente).

`CONSUMER/worker.json` debe ser JSON estricto con todos y solo estos campos
(sin comentarios ni claves extra):

```json
{
  "format": 1,
  "repository": {
    "root": "/ruta/privada/consumer/repository",
    "max_bytes": 8589934592,
    "reserve_bytes": 268435456,
    "volume_id": "lab-consumidor-local"
  },
  "accounts": [
    {
      "id": "sede-demo-pilot",
      "site_id": "sede_demo_lab",
      "source_id": "cpanel_public_site",
      "agent_id": "sede_demo_pilot_01",
      "host": "hosting.ejemplo.invalid",
      "port": 21,
      "username": "bs_probe",
      "password_file": "/ruta/privada/consumer/ftps.password",
      "ca_file": "/ruta/privada/consumer/ca.pem",
      "remote_root": "/ready",
      "signing_keys": {
        "agent-pilot-01": "/ruta/privada/consumer/agent-signing.pub"
      },
      "max_package_bytes": 67108864,
      "max_artifact_bytes": 67108864,
      "block_bytes": 4096,
      "attempts": 2,
      "timeout": 30,
      "max_age_seconds": 86400
    }
  ],
  "concurrency": 1,
  "ack_private_key": "/ruta/privada/consumer/ack.key"
}
```

Notas imprescindibles:

- `host`, `username`, `password_file`, `ca_file`, `remote_root` y `signing_keys`
  son marcadores: no se dispone de credenciales reales del consumidor local en el repo.
- `remote_root` es una ruta POSIX absoluta vista desde la sesión FTPS y debe
  coincidir con el inicio de sesión de la cuenta. Si la cuenta entra en
  `TRANSFER`, use `/ready`; si entra en `$HOME` de la cuenta cPanel, use la ruta
  relativa visible equivalente a `TRANSFER/ready`. Debe ser canónica y permitir
  `cwd()`.
- `password_file`, `ca_file` y `ack.key` deben ser propiedad del usuario actual;
  password/ack exactamente `0600`; CA y clave pública sin escritura de grupo ni
  otros.
- `signing_keys` asocia el `signing_key_id` del agente con la clave pública
  Ed25519. El ID debe coincidir; no use el ID de fixture en un piloto real.
- `repository.root` debe ser un directorio real existente, sin symlink, fuera del
  repositorio de paquetes del agente y con espacio/cuota medidos. `reserve_bytes`
  es margen de seguridad, no una estimación de cuota.
- La cuenta FTPS debe ser de solo lectura y con TLS obligatorio en control y
  datos. No pruebe escrituras/borrados en producción; verifique permisos y jail
  con el responsable del hosting.

### 6.2 Validación y sincronización manual

Desde la raíz del repositorio con el entorno local:

```bash
.lab/venv/bin/python -m sentinel_neubox \
  --config "$CONSUMER/worker.json" settings-check
.lab/venv/bin/python -m sentinel_neubox \
  --config "$CONSUMER/worker.json" once
.lab/venv/bin/python -m sentinel_neubox \
  --config "$CONSUMER/worker.json" status
.lab/venv/bin/python -m sentinel_neubox \
  --config "$CONSUMER/worker.json" verify-local
```

`settings-check` valida la configuración y los archivos privados sin descargar.
`once` realiza una pasada one-shot: lista, verifica manifiesto/firma/hashes,
descarga por FTPS, publica el paquete en el repositorio local, escribe el ACK
(`cleanup_authorized=false`) y actualiza el journal SQLite. Reejecutarlo con el
mismo paquete es idempotente y no debe duplicar ni reescribir el ACK.
`verify-local` vuelve a comprobar los paquetes verificados sin red.

El trabajador no descifra ni restaura archivos automáticamente. El descifrado
offline usa la clave `recovery.x25519` custodiada fuera de cPanel y un proceso
aislado con `PackageVerifier.verify_and_decrypt(...)` (ver las pruebas
`tests/test_phase3_pilot.py` y `tests/test_neubox_end_to_end.py` como referencia
de API y de expectativas de identidad/secuencia). Para el catálogo y la
restauración de archivos del laboratorio aislado puede usarse
`backend.app.lab.neubox` bajo `.lab/neubox*` con autorización explícita; ese CLI
es de laboratorio y no sustituye un despliegue de producción.

### 6.3 Restauración SQL aislada (pendiente de autorización)

`database.sql` descifrado solo debe importarse en una instancia MariaDB nueva,
sin red (`--skip-networking`) y con socket privado. No se arrancó MariaDB en esta
entrega. El procedimiento de referencia es
[`docs/operations/local-database-recovery-lab.md`](local-database-recovery-lab.md):
inicializar datadir vacío con `.lab/tools/mariadb/bin/mariadb-install-db`,
arrancar una sola instancia con `mariadbd --skip-networking`, importar con
`mariadb --socket=...` y verificar inventario/filas. Nunca mantenga origen y
recuperación activos a la vez ni use datos reales fuera de la ventana aprobada.

## 7. Lista de comprobación antes de ejecutar en real

- [ ] Autorización escrita, ventana, responsable y criterio de aborto.
- [ ] `sha256sum -c` correcto del paquete y del manifiesto.
- [ ] `probe` en PHP del hosting: extensión `sodium`, `zip`, `pdo_mysql` y
      `posix` cargadas; verificación de propietario disponible
      (`posix_geteuid` o `/proc/self/status`) y `disable_functions` compatible.
- [ ] Rutas reales, propietario/modos `0700`/`0600`, sin symlinks ni solapes.
- [ ] FTPS con CA/hostname válidos, TLS en control/datos, solo lectura y jail.
- [ ] Cuenta SQL `SELECT` limitada, base correcta, espacio/cuota medidos.
- [ ] `db-inventory` con `expected_objects_match=true`,
      `innodb_requirement_met=true` y sin objetos fuera de alcance.
- [ ] Claves nuevas offline, `recovery.x25519` fuera de cPanel, IDs de firma
      coincidentes, trust del consumidor revisado.
- [ ] `settings-check` correcto y `verify-local` correcto tras la primera
      sincronización.
- [ ] Paquete con advertencia de alcance revisada y evidencia sanitizada.
- [ ] Plan de rollback comunicado y probado en laboratorio.

## 8. Fallos, rollback y conservación de evidencia

- Si falla `run-pilot.sh`: no reintente en bucle ni borre `state/`, `staging/`,
  `logs/` o `TRANSFER/ready/`. Anote el código sanitizado (`seal_failed`,
  `publish_failed`, `database_inventory_mismatch`,
  `database_non_transactional_unsupported`, etc.), revise la auditoría privada y
  corrija la causa. Si la captura y firma terminaron en `sealed_private` y solo
  falló la publicación, no use un trabajo nuevo ni edite `sequence.json`: use el
  procedimiento autorizado de
  [`neubox-publish-resume.md`](neubox-publish-resume.md). Para fallos anteriores
  al sellado, use un trabajo nuevo.
- Si falla el consumidor: conserve `repository/`, journal y paquetes parciales
  bajo `.incomplete`; no publique manualmente un paquete no verificado ni borre
  evidencia. `status` y `verify-local` son de solo lectura.
- Rollback en cPanel: detenga la ejecución manual; deshabilite cualquier Cron
  creado fuera de esta entrega; revoque la cuenta FTPS de lectura; retire/rote
  claves solo tras preservar evidencia y con autorización. El agente no modifica
  el sitio ni la base; archive el paquete y elimine únicamente los directorios
  privados/de transferencia cuando se autorice.
- Rollback local: detenga nuevas ejecuciones `once`; conserve el repositorio
  local, ACK, journal y claves bajo custodia. No borre el paquete remoto: el ACK
  no autoriza cleanup.
- Cualquier incidente de exposición de claves invalida el piloto: rote claves,
  revoque cuentas y repita la validación desde cero.
