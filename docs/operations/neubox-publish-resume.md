# Reanudación segura de publicación NEUBOX (`resume-publish`)

- Fecha: 2026-12-21.
- Base instalada: paquete `backup-sentinel-agent-0.1.0-pilot.tar.gz` con hotfix UID
  (`<SHA256_OMITIDO>`). Los
  dos archivos runtime afectados no cambiaron entre `825996d` y `a1e561e`.
- Motivo: el job FULL `<JOB_ID_OMITIDO>` (secuencia `2`)
  terminó captura, cifrado y firma, pero la publicación falló con
  `publication_path_invalid` porque `transfer_root` estaba en `0755`. El cleanup
  conservó `state/` y `staging/` y liberó el bloqueo; el job quedó en
  `sealed_private`. `transfer_root` ya debe estar corregido a `0700`.
- Alcance: añadir el comando `resume-publish` y el bloqueo exclusivo de un job
  existente. No se modifica captura, cifrado, firma, `sequence.json`,
  `agent.json`, `database.cnf`, `keys/`, `logs/`, `state/`, `staging/` ni
  `TRANSFER/`. No se conecta a NEUBOX, MariaDB ni servicios del sitio.

## 1. Cambios

- `src/Cli/Application.php`:
  - Nuevo comando `resume-publish --config=<archivo> --job=<uuid>`, sin token,
    para jobs existentes en `sealed_private` o `published`.
  - Comparte con `publish` el flujo `publishUnderLock()`: verifica manifiesto,
    firma, identidad, secuencia, artefactos y destino mediante
    `SecurePublisher`/`CaptureVerifier`; publica de forma atómica y transiciona
    a `published`.
  - Reutiliza el paquete sellado y la secuencia existente; no recaptura, no
    recifra y no reinicializa el contador.
  - Si el destino válido ya fue promovido, reconcilia el estado de forma
    idempotente (`already_published: true`) sin sobrescribir.
  - Registra `job.published` con `resumed: true` en la auditoría privada y
    libera siempre el bloqueo en `finally`.
- `src/State/JobStore.php`:
  - `acquireExistingLock()` valida UUID, existencia, estado (`sealed_private` o
    `published`) y tipo (`DATABASE`, `FILES`, `FULL`) antes de crear un lock
    exclusivo para el job existente.
  - Usa `mkdir` atómico con modo `0700` y archivos internos `0600`; si ya hay un
    lock devuelve `lock_busy` sin reemplazarlo.
  - `createLock()` conserva el comportamiento del bloqueo de trabajos nuevos.

## 2. Artefactos y hashes

Todos los artefactos nuevos están en `.lab/phase3-publish-resume-dist/`; el
paquete original de `.lab/phase3-dist/` no se tocó.

| Artefacto | SHA-256 |
|---|---|
| Paquete instalado base (hotfix UID) | `<SHA256_OMITIDO>` |
| Paquete actualizado `.lab/phase3-publish-resume-dist/backup-sentinel-agent-0.1.0-pilot.tar.gz` (48 archivos, 61 457 bytes) | `<SHA256_OMITIDO>` |
| Parche mínimo `.lab/phase3-publish-resume-dist/backup-sentinel-agent-0.1.0-publish-resume.patch.tar.gz` | `<SHA256_OMITIDO>` |
| Manifiesto del parche `.lab/phase3-publish-resume-dist/backup-sentinel-agent-0.1.0-publish-resume.patch.tar.gz.manifest.json` | `<SHA256_OMITIDO>` |
| Checksum del parche `.lab/phase3-publish-resume-dist/backup-sentinel-agent-0.1.0-publish-resume.patch.tar.gz.sha256` | `<SHA256_OMITIDO>` |

Hashes de los dos únicos archivos del parche:

| Archivo dentro del agente | Original instalado | Nuevo |
|---|---|---|
| `src/Cli/Application.php` | `<SHA256_OMITIDO>` | `<SHA256_OMITIDO>` |
| `src/State/JobStore.php` | `<SHA256_OMITIDO>` | `<SHA256_OMITIDO>` |

El parche contiene únicamente esas dos rutas, relativas a la raíz del agente. El
paquete completo actualizado se conserva para instalaciones nuevas o validación
local; para el agente ya instalado use el parche, que no sobrescribe datos del
piloto. Los scripts de instalación incluidos usan las rutas absolutas de la
cuenta cPanel `<CPANEL_USER>` (`/home/<CPANEL_USER>/private/...`), igual que el hotfix UID
anterior; si la cuenta fuera otra, ajuste esas rutas antes de subirlos.

## 3. Instalación mediante Cron temporal en cPanel/NEUBOX

Suba a `/home/<CPANEL_USER>/private/backup-sentinel-publish-resume/` el parche, su
manifiesto y los tres scripts (el paquete completo es opcional para este
procedimiento):

- `backup-sentinel-agent-0.1.0-publish-resume.patch.tar.gz`
- `backup-sentinel-agent-0.1.0-publish-resume.patch.tar.gz.manifest.json`
- `apply-publish-resume-once.sh`
- `rollback-publish-resume-once.sh`
- `resume-publish-once.sh`

Ajuste permisos privados como el usuario de cPanel, sin `sudo`:

```bash
D=/home/<CPANEL_USER>/private/backup-sentinel-publish-resume
A=/home/<CPANEL_USER>/private/backup-sentinel
chmod 700 "$D" "$D/apply-publish-resume-once.sh" \
  "$D/rollback-publish-resume-once.sh" "$D/resume-publish-once.sh"
chmod 600 "$D/backup-sentinel-agent-0.1.0-publish-resume.patch.tar.gz" \
  "$D/backup-sentinel-agent-0.1.0-publish-resume.patch.tar.gz.manifest.json"
test ! -e "$A/state/run.lock" && test ! -L "$A/state/run.lock"
```

1. En cPanel, cree un **Cron Job temporal** programado para el siguiente minuto
   (una sola ejecución) con el comando:

   ```sh
   /bin/sh /home/<CPANEL_USER>/private/backup-sentinel-publish-resume/apply-publish-resume-once.sh
   ```

2. Espere a que se ejecute y **elimine o deshabilite inmediatamente el Cron Job**.
   El script usa el lock de una sola ejecución `apply-once.lock`, verifica el
   SHA-256 del parche y su manifiesto, exige los hashes originales instalados, no
   permite un `run.lock` activo, guarda rollback privado, extrae solo esas dos
   rutas, valida hashes nuevos, ejecuta `php -l`, instala y ejecuta `probe`.
   No ejecuta `resume-publish`, no conecta con MariaDB y no altera el estado.

3. Revise el resultado y los hashes instalados:

   ```bash
   cat "$D/apply-result.txt"
   sha256sum \
     "$A/src/Cli/Application.php" \
     "$A/src/State/JobStore.php"
   ```

   El resultado debe contener `PUBLISH_RESUME_PATCH_APPLIED`,
   `NEUBOX_PUBLISH_RESUME_PATCH_OK` y `EXIT_CODE=0`; los hashes deben ser los
   nuevos de la tabla. Si `EXIT_CODE` no es `0`, no ejecute `resume-publish`:
   revise `apply-result.txt`. Si el parche no se aplicó, los hashes seguirán
   siendo los originales; si se aplicó pero `probe` falló, los hashes serán los
   nuevos y puede usar rollback o revisar el fallo antes de continuar.

## 4. Rollback

El rollback solo restaura los dos archivos PHP; no toca `state/`, `staging/`,
`logs/`, `keys/`, `TRANSFER/`, `sequence.json` ni MariaDB.

Método mediante Cron temporal (una ejecución):

1. Cree un Cron Job temporal con:

   ```sh
   /bin/sh /home/<CPANEL_USER>/private/backup-sentinel-publish-resume/rollback-publish-resume-once.sh
   ```

2. Espere la ejecución y elimine o deshabilite el Cron Job. El script exige que
   los archivos instalados sean los nuevos, restaura la copia privada
   `rollback-original/` y verifica los hashes originales.

3. Revise `$D/rollback-result.txt` (`EXIT_CODE=0` y
   `PUBLISH_RESUME_PATCH_ROLLED_BACK`) y confirme los hashes originales:

   ```bash
   sha256sum \
     "$A/src/Cli/Application.php" \
     "$A/src/State/JobStore.php"
   ```

Método manual equivalente (solo si hay acceso a terminal y los hashes
instalados son los nuevos):

```bash
cp -p "$D/rollback-original/src/Cli/Application.php" \
  "$A/src/Cli/Application.php"
cp -p "$D/rollback-original/src/State/JobStore.php" \
  "$A/src/State/JobStore.php"
sha256sum "$A/src/Cli/Application.php" "$A/src/State/JobStore.php"
```

Si el rollback se hace antes de reanudar, el job permanece en `sealed_private`.
Si se hace después de publicar, el estado sigue siendo `published` y los
artefactos publicados no se borran ni se revierten automáticamente.

## 5. Reanudación exacta del job

Precondiciones, todas obligatorias antes de ejecutar:

```bash
A=/home/<CPANEL_USER>/private/backup-sentinel
D=/home/<CPANEL_USER>/private/backup-sentinel-publish-resume
TRANSFER=/home/<CPANEL_USER>/private/backup-sentinel-transfer
test ! -e "$A/state/run.lock" && test ! -L "$A/state/run.lock"
stat -c '%a %U %n' "$TRANSFER" "$A" "$A/agent.json" "$A/database.cnf"
sha256sum "$A/src/Cli/Application.php" "$A/src/State/JobStore.php"
```

- `transfer_root` debe ser el configurado en `agent.json` y mostrar modo `0700`
  (aquí se asume la ruta del piloto; ajústela si la configuración real usa otra).
- No debe existir `state/run.lock` ni otro proceso de captura/publicación activo.
- Los hashes de los dos PHP deben ser los nuevos de la tabla.
- No edite `sequence.json` ni cree un trabajo nuevo para este incidente; la
  secuencia esperada del job es `2`.

### Opción A: terminal de cPanel

```bash
A=/home/<CPANEL_USER>/private/backup-sentinel
export PHP_INI_SCAN_DIR=":/home/<CPANEL_USER>/private/backup-sentinel-install/php-cli.d"
/usr/local/bin/php "$A/bin/backup-sentinel-agent.php" resume-publish \
  --config="$A/agent.json" \
  --job="<JOB_ID_OMITIDO>"
```

### Opción B: Cron temporal (si no hay terminal)

Cree un Cron Job temporal de una ejecución con:

```sh
/bin/sh /home/<CPANEL_USER>/private/backup-sentinel-publish-resume/resume-publish-once.sh
```

El script usa por defecto el job exacto
`<JOB_ID_OMITIDO>`, verifica los hashes nuevos y la ausencia
de `run.lock`, y guarda la salida privada en `resume-result.json`,
`resume-result.err`, `resume-status.txt` y `resume-script.log` dentro de `$D`.
Espere la ejecución y elimine o deshabilite el Cron Job inmediatamente. Revise:

```bash
cat "$D/resume-status.txt"
cat "$D/resume-result.json"
cat "$D/resume-result.err"
```

Resultado esperado del comando o del wrapper:

- Código de salida `0` (`EXIT_CODE=0`).
- JSON con `"ok": true`, `"command": "resume-publish"`,
  `"job_id": "<JOB_ID_OMITIDO>"`,
  `"state": "published"`, `"already_published": false` en la primera ejecución y
  `publication.sequence_number` igual a `2`.
- El mismo `backup_id`, manifiesto, firma y artefactos del paquete sellado; no se
  recaptura ni se recifra nada.
- `test ! -e "$A/state/run.lock" && test ! -L "$A/state/run.lock"` debe pasar
  después de terminar, incluso si hubo error.
- Una segunda ejecución tras el éxito es idempotente y devuelve
  `"already_published": true` sin sobrescribir el destino.

Verificación posterior sin publicar de nuevo:

```bash
A=/home/<CPANEL_USER>/private/backup-sentinel
export PHP_INI_SCAN_DIR=":/home/<CPANEL_USER>/private/backup-sentinel-install/php-cli.d"
/usr/local/bin/php "$A/bin/backup-sentinel-agent.php" verify \
  --config="$A/agent.json" \
  --job="<JOB_ID_OMITIDO>"
```

Si falla, no reintente en bucle ni borre `state/`, `staging/`, `logs/` o el
destino. El comando libera el lock también en error: `publication_path_invalid`
indica revisar de nuevo el modo `0700` de `transfer_root`; `lock_busy` indica
esperar o investigar otro proceso, nunca borrar `state/run.lock` a ciegas;
`package_verification_failed` o errores de firma/identidad/secuencia exigen
detenerse, conservar evidencia y revisar la auditoría privada. El evento
`job.published` de una reanudación exitosa incluye `resumed: true`. No use un
trabajo nuevo para reemplazar este job sin autorización.

## 6. Validación local realizada

- `tests/test_publish_resume.py`: 10/10; incluye la reproducción exacta del
  incidente FULL con secuencia `2` y `transfer_root` `0755` corregido a `0700`.
- Regresión no-Docker focalizada (agente, UID, publicación, criptografía,
  piloto, hosting, archivo, backend NEUBOX y E2E): 165/165.
- `ruff check` sobre las pruebas de publicación y reanudación: PASS.
- `check_php82_compat.py`: 43 archivos, `static_compatible_runtime_82_pending`,
  sin errores; `php -l` de todos los PHP del agente: sin errores (PHP 8.3.6
  local).
- `sh -n` de los tres scripts y simulación local de instalación, ejecución del
  wrapper de reanudación (con PHP simulado) y rollback: hashes nuevos/originales
  correctos y datos auxiliares intactos.
- Limitación: no se ejecutó PHP 8.2, cPanel/NEUBOX reales ni `probe`/`verify`
  reales; la aplicación en NEUBOX queda pendiente de autorización. No se conectó
  con NEUBOX ni se arrancaron Docker/MariaDB.
