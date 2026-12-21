# Publicación segura local — Fase 10.3.3.3

- Fecha: 2026-12-18
- Base Git: `ce9e8c0` (`feat(agent): add NEUBOX PHP agent core and native validation`, `main`)
- Estado: **SECURE PUBLICATION OFFLINE VALIDATION — PASS; ATOMIC PUBLICATION — PASS; PUBLISHED PACKAGE VERIFICATION — PASS; PHP 8.2 RUNTIME COMPATIBILITY — PENDING; NEUBOX DEPLOYMENT — NO-GO; PRODUCTION — NO-GO**
- Restricción: `RESOURCE-HOLD` activo; sin NEUBOX, FTPS real, MariaDB, Docker, credenciales, datos reales, claves persistentes, instalación de paquetes, sudo, backend/frontend ni publicación fuera de un directorio temporal de laboratorio.
- Documentos asociados: [Matriz de pruebas 10.3.3.3](../testing/phase-10.3.3.3-test-matrix.md), [Informe 10.3.3.3](../releases/phase-10.3.3.3-report.md), [Protocolo criptográfico 10.3.3.2](phase-10.3.3.2-crypto-protocol.md), [Diseño del agente PHP](../architecture/neubox-php-agent-design.md).

## 1. Alcance y frontera de seguridad

Esta fase implementa el motor de publicación segura **solo para el entorno de
laboratorio local**: recibe un paquete cifrado y firmado en
`staging/<backup_id>/sealed/`, vuelve a verificar su captura, manifiesto, firma,
hashes, tamaños, entradas y permisos, construye una copia candidata privada y la
promueve con un único `rename()` de directorio al mismo filesystem hacia
`ready/<backup_id>/`.

En alcance:

- backend local `shared_directory_lab` con `transfer_root` dentro de una raíz
  temporal de laboratorio;
- validación previa del paquete sellado y de su resumen persistido;
- prevención de sobrescritura, rechazo de colisiones incompatibles y reintento
  idempotente;
- publicación atómica por rename de directorio en el mismo filesystem;
- verificación posterior al rename de la copia publicada;
- transición de estado `sealed_private` → `published` y comando `publish`;
- ampliación de `verify` y `cleanup` al estado `published`;
- presupuesto de publicación y rechazo de cross-device;
- auditoría sanitizada `job.published`.

Fuera de alcance, no implementado ni simulado en esta fase:

- backend de producción `SharedDirectory`, subida FTPS real (`FtpsUpload.php`),
  retención/borrado remoto, servidor FTP o publicación en NEUBOX;
- `sentinel_neubox/worker.py`, descarga FTPS, journal anti-replay, ACK firmado,
  ingesta en backend, restauración real de ZIP/SQL y custodia de claves;
- cualquier publicación en `production` o fuera de un `transfer_root` temporal
  autorizado.

El único backend implementado es `shared_directory_lab`. El paquete publicado
conserva el manifiesto canónico y la firma que ya tenía el paquete privado; no
se crea un formato de manifiesto nuevo ni se modifica el protocolo
criptográfico de 10.3.3.2.

## 2. Gate de laboratorio

`SecurePublisher::assertLabEnvironment()` se ejecuta al inicio de `publish()` y
`verifyPublished()` y falla cerrado si no se cumple alguna condición:

| Condición | Error | Salida |
|---|---|---:|
| `runtime_profile === "fixture"` | `publication_test_only` | 5 |
| `Platform::testMode()` activo (`BACKUP_SENTINEL_TEST_MODE=1`) y POSIX | `publication_test_only` / `fixture_mode_not_allowed` según el punto de entrada | 5 / 3 |
| `transfer_root` existe, es directorio real `0700`, sin symlinks y con propietario válido | `publication_path_invalid` | 3 |
| `transfer_root` está dentro de `sys_get_temp_dir()` real o de `/dev/shm` real | `publication_test_only` | 5 |
| `ready/` no es symlink ni ruta no canónica | `publication_path_invalid` | 3 |

`/dev/shm` se admite únicamente para poder validar el rechazo cross-device
contra `/tmp` en tmpfs local distinto; no es un destino de producción. El gate
no tiene bypass por configuración: una configuración `production`, un
`transfer_root` fuera de las raíces temporales, un `ready/` symlink o permisos
inseguros bloquean la operación antes de crear el candidato o `ready/`.

## 3. Entradas, precondiciones y verificación previa

El comando `publish` exige `--config`, `--job` y `--token`; el lock debe ser
propio y el tipo de trabajo debe coincidir con el del lock. El estado debe ser
`sealed_private` (o `published` para el camino idempotente del CLI).

Antes de crear `ready/`, `SecurePublisher::publish()` realiza:

1. `CaptureVerifier::verify()` sobre `staging/<job_id>/`, `private-metadata.json`,
   archivos/base de datos y el resumen sellado persistido;
2. comprobación de que el resumen sellado contiene los campos esperados:
   identidad, secuencia, claves, tamaños y SHA-256 de manifiesto, firma y
   artefactos; los nombres de artefactos deben ser los del esquema
   (`files.zip.enc` y/o `database.sql.enc`) y no puede haber duplicados;
3. inspección exacta de `staging/<job_id>/sealed/`: directorio real `0700`,
   entradas esperadas exactas (`manifest.json`, `manifest.sig` y artefactos
   cifrados del tipo), nombres válidos de hasta 128 bytes sin controles ni
   separadores, archivos regulares `0600` del usuario efectivo, sin symlinks,
   sin archivos especiales y sin hardlinks (`nlink > 1` → `hardlink_rejected`,
   salida 5);
4. cálculo del tamaño total del paquete y presupuesto
   `StorageBudget::assertPublicationAvailable()` con
   `requiredPublicationBytes(packageBytes) = packageBytes + 1048576` sobre
   `transfer_root`; un valor `false` o insuficiente falla con
   `insufficient_space` (salida 5);
5. comprobación de que `stagingRoot()` y `transferRoot` comparten `st_dev`; si
   no, falla con `publication_cross_device` (salida 5) antes de crear `ready/`.

Los fallos de captura, manifiesto, firma, entradas, permisos, hardlinks,
presupuesto o filesystem dejan el estado en `sealed_private`, conservan el lock
y no crean `ready/` ni dejan candidatos.

## 4. Flujo de publicación

Estados y layout relevante:

```text
staging/<backup_id>/                  # privado 0700, se conserva
├── sealed/                           # paquete origen verificado 0700
│   ├── manifest.json                 # 0600
│   ├── manifest.sig                  # 0600, 64 bytes
│   └── files.zip.enc / database.sql.enc
└── .publishing.<backup_id>.<hex>/    # candidato temporal 0700, se elimina o promueve

transfer_root/                        # directorio temporal del laboratorio 0700
└── ready/                            # 0700, creado al promover si no existe
    └── <backup_id>/                  # 0700, publicado atómicamente
        ├── manifest.json             # 0600
        ├── manifest.sig              # 0600
        └── files.zip.enc / database.sql.enc  # 0600
```

Secuencia exacta:

1. Validar gate, lock/estado/tipo y verificar captura y paquete sellado.
2. Comprobar presupuesto y mismo filesystem `stagingRoot` ↔ `transferRoot`.
3. Si `ready/` ya existe, validar que sea privada y, si ya existe
   `ready/<backup_id>/`, reconciliar el destino antes de copiar:
   - si es un paquete válido equivalente al resumen sellado, devolver
     `already_published=true` sin modificarlo;
   - si es inválido, symlink, directorio no esperado o contenido distinto,
     fallar con `publish_target_exists` (salida 7) sin sobrescribirlo.
4. Crear el candidato oculto `.publishing.<backup_id>.<hex>/` dentro de
   `staging/<backup_id>/` con `mkdir(..., 0700)`; nunca se usa un nombre
   predecible ni se escribe directamente en `ready/`.
5. Copiar cada entrada esperada en streaming con buffer de 64 KiB, apertura
   exclusiva (`xb`), `umask(0077)`, `chmod 0600`, `fflush`, `fsync` si está
   disponible, verificando `fstat`/`lstat`, tamaño y SHA-256 de cada entrada
   contra el resumen sellado. Cualquier error elimina el archivo parcial y el
   candidato propio.
6. Reinspeccionar el candidato completo y ejecutar `PackageVerifier::verify()`
   sobre él; comparar el resumen resultante con el resumen sellado persistido.
   Un candidato alterado o incompleto falla con
   `publication_verification_failed` o el error de paquete correspondiente y se
   elimina.
7. Crear `ready/` con `ensurePrivateDirectory` si aún no existe (por lo que los
   fallos de copia/verificación previos no crean `ready/`), comprobar de nuevo
   `st_dev` entre candidato y `ready/`.
8. Comprobar de nuevo si existe `ready/<backup_id>/`; si existe, reconciliar y
   eliminar el candidato. El hook opcional `beforePromote` (solo pruebas)
   permite pausar o inyectar una interrupción antes del rename; tras el hook se
   repite la comprobación de destino.
9. Ejecutar un único `rename(candidate, target)` al mismo filesystem. El
   directorio publicado aparece completo de una vez; no hay archivos
   temporales ni `.part` dentro de `ready/<backup_id>/`.
10. Verificar el destino publicado con `PackageVerifier` e inspección exacta de
    entradas, permisos y resumen. Devolver `already_published=false` y el
    resumen `publication`.
11. El CLI persiste la transición a `published` con el resumen `publication` y
    registra `job.published`. Si la transición encuentra una carrera con otro
    proceso que ya publicó, recarga el estado, verifica el destino y devuelve
    `already_published` sin corromper el estado.

El paquete sellado privado `staging/<backup_id>/sealed/` no se elimina al
publicar; sigue siendo la fuente verificable hasta que una política autorizada
decida otra cosa. `cleanup` tampoco elimina `ready/` ni `sealed/`.

## 5. Atomicidad, concurrencia y límites de la garantía

La promoción usa un rename de directorio dentro del mismo filesystem. En un
filesystem POSIX local que soporte rename atómico de directorio, los lectores
ven o el objeto completo o nada; el manifiesto, la firma y los artefactos se
hacen visibles en el mismo rename. Esto satisface la validación offline de esta
fase y la matriz de publicación concurrente.

Límites que se documentan explícitamente:

- **Sin `RENAME_NOREPLACE`:** PHP estándar no expone `renameat2`/
  `RENAME_NOREPLACE`. El código comprueba el destino antes del rename, durante
  el hook de pruebas y tras el rename, y reconcilia un destino ya válido. Un
  atacante con el mismo UID podría introducir un directorio vacío en la ventana
  entre la comprobación y el rename; el rename podría reemplazar un directorio
  vacío. El riesgo residual TOCTOU no se puede eliminar con PHP/POSIX sin
  primitivas adicionales.
- **Durabilidad ante corte de energía:** se hace `fflush`/`fsync` de cada
  archivo cuando la extensión está disponible, pero no se hace `fsync` del
  directorio padre; la evidencia demuestra visibilidad atómica en ejecución
  normal, no durabilidad tras fallo físico del filesystem.
- **Mismo filesystem obligatorio:** si `staging/` y `ready/` están en
  filesystems distintos se falla con `publication_cross_device`; no se hace
  copia entre dispositivos ni se finge atomicidad.
- **Colisión:** un destino existente incompatible se conserva intacto y se
  informa `publish_target_exists`; un destino válido equivalente es idempotente.
- **Concurrencia:** varios publicadores pueden copiar candidatos; solo uno
  gana el rename y los demás reconcilian el destino válido y devuelven
  `already_published=true`. El CLI coordina además la transición de estado; los
  helpers de prueba que llaman al publicador directamente no transicionan ni
  auditan.

## 6. Resumen `publication`, estado y auditoría

`publication` contiene:

| Campo | Valor |
|---|---|
| `verified` | `true` tras verificar el destino |
| `backend` | `shared_directory_lab` |
| `publication_dir` | `ready/<backup_id>` |
| `backup_id` | UUID del trabajo |
| `sequence_number` | Secuencia del manifiesto |
| `manifest_sha256` / `signature_sha256` | SHA-256 del manifiesto y de la firma |
| `artifacts` | Lista reducida con `name`, `ciphertext_size_bytes`, `ciphertext_sha256` |
| `published_at` | UTC `YYYY-MM-DDTHH:MM:SSZ` |
| `encrypted` / `signed` | `true` / `true` |

La salida de `publish` incluye `ok=true`, `command="publish"`, `job_id`, `type`,
`state="published"`, `already_published`, `publication`, `sealed`, `metadata`,
`files`, `database`, `publishable=false`, `encrypted=true`, `signed=true`. No
incluye plaintext, claves, contraseñas ni rutas privadas.

Auditoría: evento `job.published` con `job_id`, `type`, `already_published`,
`sequence_number`, número de `artifacts`, `manifest_sha256` y `backend`. No
registra contenido de archivos, SQL, claves ni rutas completas.

### 6.1 `publish`

```text
php agent/php/bin/backup-sentinel-agent.php publish \
  --config=<agent.json> --job=<uuid> --token=<64 hex>
```

- Exige lock propio y tipo coincidente.
- Si el estado es `sealed_private`, publica y transiciona a `published`.
- Si el estado ya es `published`, verifica el destino y el resumen persistido,
  registra `job.published` con `already_published=true` y devuelve el mismo
  resumen persistido; no modifica el destino.
- No libera el lock; el lock permanece hasta `cleanup`.
- Si el estado es cualquier otro, falla con `state_conflict` (salida 7).
- Un error de token devuelve `lock_not_owned` (salida 4).

### 6.2 `verify` y `cleanup`

- `verify` acepta `capture_complete_private`, `sealed_private` y `published`.
  En `published` valida la captura privada, `sealed/` y además el destino
  publicado y el resumen persistido; el resultado incluye
  `capture_state="published"` y `publication.verified=true`.
- `cleanup` acepta `capture_complete_private`, `sealed_private`, `published` y
  `failed`. En estado `published` verifica captura, paquete sellado y destino
  publicado antes de borrar; si el destino o el resumen no verifican, falla sin
  liberar el lock. Después elimina solo `work/<job>/`, conserva staging,
  `sealed/` y `ready/<job>/`, actualiza el estado y libera el lock.
- Tras `cleanup`, un nuevo `publish` falla con `lock_missing` (salida 5); el
  destino publicado sigue intacto.

## 7. Presupuesto y límites de recursos

- `StorageBudget::PUBLICATION_BUFFER_BYTES = 1048576` (1 MiB).
- `requiredPublicationBytes(packageBytes)` suma el tamaño exacto de las entradas
  esperadas del paquete (manifiesto, firma y artefactos cifrados) más el buffer;
  satura a `PHP_INT_MAX` en caso de desbordamiento y rechaza negativos.
- `assertPublicationAvailable()` usa `disk_free_space(transfer_root)` o una
  sonda inyectada en pruebas; falla cerrado con `insufficient_space` (salida 5)
  si el valor no es numérico o es inferior al requerido.
- Es una estimación lógica, no una reserva física; la cuota real del hosting
  NEUBOX no se midió y sigue siendo un gate de producción.

## 8. Códigos de error de publicación

| Código | Salida | Significado |
|---|---:|---|
| `publication_test_only` | 5 | Gate de laboratorio no satisfecho o `transfer_root` fuera de raíces temporales |
| `publication_path_invalid` | 3 | `transfer_root`, `ready/` o candidato inválido, no privado o con symlink |
| `package_verification_failed` | 1 | Paquete incompleto, alterado, entradas incorrectas, permisos inseguros, symlink o archivo especial |
| `manifest_invalid` | 1 | Manifiesto inválido según el verificador criptográfico |
| `signature_invalid` | 1 | Firma de manifiesto ausente o incorrecta |
| `hardlink_rejected` | 5 | Entrada regular del paquete con `nlink > 1` |
| `insufficient_space` | 5 | Espacio libre insuficiente o no verificable |
| `publication_cross_device` | 5 | Staging y transferencia en filesystems distintos |
| `publication_write_failed` | 1 | Fallo de creación, copia, escritura o promoción |
| `publication_verification_failed` | 1 | Candidato o destino publicado no coincide con el resumen sellado o permisos inválidos |
| `publish_target_exists` | 7 | Destino existente inválido o incompatible; no se sobrescribe |
| `state_conflict` | 7 | Estado o tipo no válido para publicar/verificar |
| `lock_not_owned` / `lock_missing` | 4 / 5 | Lock ausente o no propiedad del job/token |
| `fixture_mode_not_allowed` | 3 | Falta el modo de prueba requerido por el perfil fixture |

## 9. Implementación y pruebas

Archivos principales:

- `agent/php/src/Publish/SecurePublisher.php`: motor de publicación local,
  verificación de publicación, gate, candidato, copia, reconciliación y
  resumen.
- `agent/php/src/Support/StorageBudget.php`: buffer y presupuesto de
  publicación.
- `agent/php/src/State/JobStore.php`: estado `published`.
- `agent/php/src/Metadata/CaptureVerifier.php`: verificación de captura en
  estado `published`.
- `agent/php/src/Cli/Application.php`: comando `publish`, salida, auditoría,
  `verify` y `cleanup` publicados.
- `agent/php/tests/publication_helper.php`: helper de pruebas con presupuesto,
  fallos, pausas, marcadores e interrupción antes de promover.
- `tests/test_phase10333_publication.py`: 24 pruebas de matriz, atomicidad,
  concurrencia, gate, seguridad y ciclo de vida.

La matriz completa, resultados y evidencia están en
[matriz de pruebas 10.3.3.3](../testing/phase-10.3.3.3-test-matrix.md).

## 10. Riesgos residuales y límites de la evidencia

- **Backend solo de laboratorio:** `shared_directory_lab` no es un backend de
  producción ni una implementación FTPS. No hay `FtpsUpload`, cuenta FTP,
  reintentos remotos, retención, worker, journal anti-replay, ACK, ingesta,
  restauración real ni despliegue NEUBOX.
- **TOCTOU / `RENAME_NOREPLACE`:** ver sección 5; la protección es fuerte frente
  a colisiones normales y carreras de publicadores, pero no frente a un
  atacante con el mismo UID en la ventana exacta del rename.
- **Durabilidad:** no hay `fsync` de directorios ni prueba de corte de energía;
  la evidencia es de ejecución normal sobre filesystems locales temporales.
- **Filesystem objetivo:** solo se validó en `/tmp` y `/dev/shm` de WSL Ubuntu
  24.04; el filesystem de NEUBOX y su comportamiento de rename/permisos/cuota
  no se probaron.
- **PHP 8.2/NEUBOX:** la ejecución fue PHP 8.3.6 Linux con Sodium; sigue
  pendiente la validación real en PHP 8.2/NEUBOX.
- **Custodia y restauración:** las claves son efímeras de fixture; el descifrado
  offline no restaura ZIP/SQL en un motor real. Producción sigue NO-GO.
- **Estado publicado en laboratorio:** `publishable=false` se conserva en
  metadatos/salida como indicador de que el paquete privado no es una publicación
  de producción; el resumen de publicación reporta `verified`, `encrypted` y
  `signed` para el destino local.

Referencias:

- [Matriz de pruebas 10.3.3.3](../testing/phase-10.3.3.3-test-matrix.md)
- [Informe 10.3.3.3](../releases/phase-10.3.3.3-report.md)
- [Protocolo criptográfico y paquete privado 10.3.3.2](phase-10.3.3.2-crypto-protocol.md)
- [Interoperabilidad criptográfica 10.3.3.1](phase-10.3.3.1-crypto-interoperability.md)
- [Diseño del agente PHP para NEUBOX](../architecture/neubox-php-agent-design.md)
- [Modelo criptográfico](cryptography-model.md)
- [Gestión de claves](key-management.md)
