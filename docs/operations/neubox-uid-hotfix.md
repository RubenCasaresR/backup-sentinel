# Hotfix NEUBOX de verificación de UID en cPanel

- Fecha: 2026-12-21
- Base: paquete `backup-sentinel-agent-0.1.0-pilot.tar.gz` del commit `13847d9`.
- Motivo: el preflight real en NEUBOX falló con `platform_permissions_unverified`
  antes de conectar con MariaDB. PHP 8.2.36 tenía la extensión `posix` cargada,
  pero `posix_geteuid()`, `posix_getuid()` y `posix_getegid()` estaban
  deshabilitadas; `fileowner()`, `fileperms()`, `stat()`, `lstat()` y
  `/proc/self/status` sí estaban disponibles, con UID real, efectivo, guardado y
  de sistema de archivos del hosting (UID omitido).
- Alcance: solo verificación de propietario/UID y su reporte en `probe`; no se
  modifican captura, cifrado, firma, publicación, base de datos ni cron.

## 1. Cambios

- `src/Support/Platform.php`:
  - `effectiveUid()` usa `posix_geteuid()` cuando está disponible.
  - Si `posix_geteuid()` está deshabilitado en Linux, lee exclusivamente
    `/proc/self/status`; falla cerrado si no es legible, está mal formado o no
    contiene exactamente una línea `Uid:` con cuatro valores decimales.
  - Exige UID efectivo igual al UID de sistema de archivos y rechaza valores
    ausentes, duplicados, no numéricos, negativos, incompletos, con campos extra
    o fuera de rango.
  - No usa variables de entorno, UIDs del caller, `getmyuid()`, propietario del
    script ni UIDs fijos.
  - Mantiene las comprobaciones de `0700`/`0600`, propietario, symlinks y
    aislamiento de rutas; si faltan `fileperms()`/`fileowner()`, falla con
    `platform_permissions_unverified`.
- `src/Capability/CapabilityProbe.php`:
  - Reporta `posix_filesystem`, `posix_extension_available`,
    `posix_geteuid_available`, `proc_self_status_available`,
    `fileowner_available`, `owner_verification_available` y
    `owner_verification_source`.
  - `posix_verifiable` representa la disponibilidad efectiva de verificación de
    propietario, no solo la carga de la extensión `posix`.

## 2. Artefactos y hashes

Todos los artefactos nuevos están en `.lab/phase3-uid-hotfix-dist/`; el paquete
original en `.lab/phase3-dist/` no se tocó.

| Artefacto | SHA-256 |
|---|---|
| Paquete original `.lab/phase3-dist/backup-sentinel-agent-0.1.0-pilot.tar.gz` | `<SHA256_OMITIDO>` |
| Paquete actualizado `.lab/phase3-uid-hotfix-dist/backup-sentinel-agent-0.1.0-pilot.tar.gz` (48 archivos, 61 067 bytes) | `<SHA256_OMITIDO>` |
| Parche mínimo `.lab/phase3-uid-hotfix-dist/backup-sentinel-agent-0.1.0-uid-hotfix.patch.tar.gz` | `<SHA256_OMITIDO>` |
| Manifiesto del parche `.lab/phase3-uid-hotfix-dist/backup-sentinel-agent-0.1.0-uid-hotfix.patch.tar.gz.manifest.json` | `<SHA256_OMITIDO>` |
| Checksum del parche `.lab/phase3-uid-hotfix-dist/backup-sentinel-agent-0.1.0-uid-hotfix.patch.tar.gz.sha256` | `<SHA256_OMITIDO>` |

Hashes de los dos únicos archivos del parche:

| Archivo dentro del agente | Original | Nuevo |
|---|---|---|
| `src/Support/Platform.php` | `<SHA256_OMITIDO>` | `<SHA256_OMITIDO>` |
| `src/Capability/CapabilityProbe.php` | `<SHA256_OMITIDO>` | `<SHA256_OMITIDO>` |

El parche contiene únicamente esas dos rutas, relativas a la raíz del agente. El
paquete completo actualizado se conserva para instalaciones nuevas o validación
local; para un agente ya instalado use el parche, que no sobrescribe
`agent.json`, `database.cnf`, `keys/`, `logs/`, `state/` ni `staging/`.

## 3. Aplicación en cPanel/NEUBOX

Ejecute como el usuario de cPanel, sin `sudo`, sin servicios adicionales y sin
conectarse a MariaDB. Sustituya `PRIVATE` y `PATCH` por sus rutas reales; no
copie credenciales ni datos reales a tickets o documentación.

```bash
umask 077
PRIVATE="$HOME/private/backup-sentinel"
PATCH="$HOME/private/backup-sentinel-uid-hotfix/backup-sentinel-agent-0.1.0-uid-hotfix.patch.tar.gz"
EXPECTED_PATCH_SHA="<SHA256_OMITIDO>"
```

1. Verifique el parche y su contenido antes de extraer:

```bash
printf '%s  %s\n' "$EXPECTED_PATCH_SHA" "$PATCH" | sha256sum -c -
tar -tzf "$PATCH"
```

La lista debe mostrar exactamente:

```text
src/Capability/CapabilityProbe.php
src/Support/Platform.php
```

2. Compruebe que los archivos instalados son los originales del paquete
`0.1.0`; si no coinciden, deténgase y no aplique el parche:

```bash
sha256sum \
  "$PRIVATE/src/Support/Platform.php" \
  "$PRIVATE/src/Capability/CapabilityProbe.php"
```

Debe obtener los dos hashes originales de la tabla anterior.

3. Guarde una copia privada para rollback:

```bash
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
ROLLBACK="$HOME/private/backup-sentinel-uid-rollback-$STAMP"
install -d -m 700 "$ROLLBACK/src/Support" "$ROLLBACK/src/Capability"
cp -p "$PRIVATE/src/Support/Platform.php" "$ROLLBACK/src/Support/Platform.php"
cp -p "$PRIVATE/src/Capability/CapabilityProbe.php" "$ROLLBACK/src/Capability/CapabilityProbe.php"
```

4. Aplique el parche y verifique los hashes nuevos:

```bash
tar -xzf "$PATCH" -C "$PRIVATE"
sha256sum \
  "$PRIVATE/src/Support/Platform.php" \
  "$PRIVATE/src/Capability/CapabilityProbe.php"
```

Debe obtener los dos hashes nuevos de la tabla anterior.

5. Confirme que los datos del piloto siguen presentes y con sus permisos:

```bash
test -f "$PRIVATE/agent.json"
test -f "$PRIVATE/database.cnf"
test -d "$PRIVATE/keys"
test -d "$PRIVATE/logs"
test -d "$PRIVATE/state"
stat -c '%a %U %n' "$PRIVATE" "$PRIVATE/agent.json" "$PRIVATE/database.cnf"
```

6. Repita el preflight con el mismo PHP/INI privado usado en el piloto:

```bash
/usr/local/bin/php "$PRIVATE/bin/backup-sentinel-agent.php" probe --config="$PRIVATE/agent.json"
```

Resultado esperado en NEUBOX: `permissions.owner_verification_available` es
`true`, `permissions.posix_verifiable` es `true` y
`permissions.owner_verification_source` es `proc_self_status`. El error
`platform_permissions_unverified` no debe volver a aparecer. No continúe con
`db-inventory` ni con capturas hasta revisar el resultado completo del `probe` y
contar con autorización para el piloto real.

## 4. Rollback

Si el preflight empeora o el parche no es el esperado, restaure los dos archivos
desde la copia privada:

```bash
cp -p "$ROLLBACK/src/Support/Platform.php" "$PRIVATE/src/Support/Platform.php"
cp -p "$ROLLBACK/src/Capability/CapabilityProbe.php" "$PRIVATE/src/Capability/CapabilityProbe.php"
sha256sum \
  "$PRIVATE/src/Support/Platform.php" \
  "$PRIVATE/src/Capability/CapabilityProbe.php"
```

Los hashes deben volver a ser los originales. No borre `$ROLLBACK`, `keys/`,
`logs/`, `state/`, `staging/` ni `TRANSFER/`; no reinicie servicios ni modifique
MariaDB. El rollback no requiere tocar datos del piloto.

## 5. Validación local realizada

- `php -l` de todos los PHP del agente, sin errores; comprobación estática
  `check_php82_compat.py`: 43 archivos, sin errores.
- `php agent/php/tests/uid_hotfix_units.php`: 11/11, también con
  `-d disable_functions=posix_geteuid`.
- `tests/test_uid_hotfix.py`: 7/7; incluye modo nativo, modo sin
  `posix_geteuid`, `/proc/self/status` real, `open_basedir` sin `/proc`,
  propietario incorrecto, permisos y symlinks.
- Regresión no-Docker focalizada (agente, probe, publicación, criptografía y
  piloto): 144/144.
- Simulación de instalación y rollback del parche sobre el paquete original:
  datos auxiliares intactos y hashes nuevos/originales correctos.
- Limitación: no se ejecutó PHP 8.2 ni cPanel/NEUBOX reales; la aplicación real
  queda pendiente de autorización. PHP 8.3.6 local y
  `disable_functions=posix_geteuid` se usan solo como laboratorio.
