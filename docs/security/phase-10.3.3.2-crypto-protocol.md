# Protocolo criptográfico y paquete privado — Fase 10.3.3.2

- Fecha: 2026-12-17
- Base Git: `ce9e8c0` (`feat: add NEUBOX PHP agent core and native validation`, `main`)
- Estado: **CRYPTO PROTOCOL OFFLINE VALIDATION — PASS; PRIVATE ENCRYPTED PACKAGE — PASS; SECURE PUBLICATION — PENDING; PHP 8.2 RUNTIME COMPATIBILITY — PENDING; NEUBOX DEPLOYMENT — NO-GO; PRODUCTION — NO-GO**
- Restricción: `RESOURCE-HOLD` activo; sin NEUBOX, FTPS real, MariaDB, Docker, credenciales, datos reales, claves persistentes, instalación de paquetes, sudo ni publicación.
- Documentos asociados: [Matriz de pruebas 10.3.3.2](../testing/phase-10.3.3.2-test-matrix.md), [Informe 10.3.3.2](../releases/phase-10.3.3.2-report.md), [Diseño del agente PHP](../architecture/neubox-php-agent-design.md).

## 1. Alcance y frontera de seguridad

Esta fase implementa el protocolo criptográfico **privado** entre el agente PHP y
el verificador offline Python:

- cifrado autenticado de `files.zip` y `database.sql` con Secretstream
  XChaCha20-Poly1305;
- protección de cada clave de contenido con Box Seal X25519 hacia la clave
  pública de recuperación local;
- manifiesto canónico cerrado y firma Ed25519 detached;
- paquete privado `staging/<backup_id>/sealed/` y estado `sealed_private`;
- verificación estructural, de firma, hashes, tamaños, AAD y framing;
- descifrado offline controlado en Python y publicación atómica únicamente en un
  directorio de salida local autorizado.

No se implementa ni se simula publicación segura: no se escribe en `ready/`, no
existe backend `SharedDirectory`, no hay `FtpsUpload`, retención remota,
`worker.py`, journal de replay, ACK, ingesta en backend ni restauración SQL/ZIP
real. El agente PHP solo dispone de la clave **pública** X25519; la clave privada
de recuperación se usa únicamente en el entorno local offline.

## 2. Suites y primitivas normativas

| Capa | Identificador | Primitiva | Parámetros |
|---|---|---|---|
| Cifrado de artefactos | `sodium-secretstream-xchacha20poly1305/v1` | libsodium Secretstream XChaCha20-Poly1305 | clave 32 B por artefacto; header 24 B; overhead AEAD 17 B; frames de 1 MiB |
| Clave de contenido | `sodium-box-seal-x25519-xsalsa20poly1305/v1` | libsodium `crypto_box_seal` X25519 | mensaje 32 B; sobre 48 B; salida 80 B |
| Firma | `Ed25519` | libsodium detached / `nacl.signing` | firma 64 B; clave pública 32 B; semilla privada 32 B |
| AAD | `backup-sentinel-secretstream-aad/1` | JSON canónico UTF-8 con `\n` final | 7 campos cerrados; SHA-256 en el manifiesto |
| Manifiesto | `backup-sentinel-neubox-manifest/1` | JSON canónico cerrado + firma | máximo 64 KiB; profundidad máxima 24 |

No existe fallback a `openssl_encrypt`, Base64, compresión sin cifrado, texto
plano ni primitivas propias. Si Sodium no está disponible, el agente falla
cerrado con `crypto_unavailable` (`PRECONDITION`).

## 3. Secretstream y AAD

### 3.1 Formato binario

Cada artefacto cifrado (`files.zip.enc` o `database.sql.enc`) usa este wire:

```text
header (24 bytes)
frame*
frame = uint32_be(len(ciphertext)) || ciphertext
```

- `header` es la cabecera de 24 bytes de
  `sodium_crypto_secretstream_xchacha20poly1305_init_push`.
- Cada frame lleva prefijo big-endian de 4 bytes con la longitud del ciphertext
  (plaintext + 17 bytes de overhead). El prefijo no se pasa a libsodium.
- `TAG_MESSAGE = 0`; `TAG_FINAL = 3`.
- Todos los frames no finales tienen exactamente `1048576` bytes de plaintext y
  usan `TAG_MESSAGE`. El frame final tiene `0..1048576` bytes y usa `TAG_FINAL`.
- Un archivo vacío produce un único frame final de 17 bytes de ciphertext. Un
  archivo de exactamente `N × 1 MiB` produce `N` frames completos y un frame
  final vacío adicional.
- Máximo de plaintext por artefacto: `8589934592` bytes (8 GiB).
- Fórmula determinista:
  `ciphertext_size = 24 + frames × 4 + plaintext_size + frames × 17`, con
  `frames = floor(plaintext_size / 1048576) + 1`.

El descifrado y la validación estructural rechazan truncamiento de cabecera,
prefijo, frame o tag; longitudes fuera de rango; tags incorrectos; frames
completos con tag distinto de `TAG_MESSAGE`; ausencia o repetición de
`TAG_FINAL`; frames o bytes después de `TAG_FINAL`; tamaños que no cumplen la
fórmula; y discrepancias de tamaño del archivo durante la validación. Los
errores de autenticación de libsodium se traducen a
`crypto_authentication_failed` en PHP y `CryptoError` en Python; los errores de
estructura se traducen a `crypto_protocol_error` / `ProtocolError`.

### 3.2 AAD canónica

La AAD es el documento JSON canónico UTF-8 con salto de línea final:

```json
{"aad_format":"backup-sentinel-secretstream-aad/1","artifact_name":"files.zip.enc","backup_id":"11111111-1111-4111-8111-111111111111","key_id":"recovery-v1","plaintext_format":"zip","plaintext_size_bytes":225,"schema_version":1}
```

Campos cerrados: `schema_version=1`, `aad_format`, `backup_id`,
`artifact_name`, `key_id`, `plaintext_format` y `plaintext_size_bytes`.
`ArtifactAad::build()` y `artifact_aad_bytes()` generan los mismos bytes. El
manifiesto incluye `aad_sha256` y el verificador lo recalcula a partir del
`backup_id`, nombre, `key_id`, formato y tamaño de plaintext; una discrepancia
produce `manifest_invalid`/`ManifestError`.

Vector sintético comprobado en PHP y Python:
`backup_id=11111111-1111-4111-8111-111111111111`, `files.zip.enc`,
`recovery-v1`, `zip`, `225` bytes →
`aad_sha256=50c255b887a5279d3b7e6cb36fc0c53db8dbb4f5ec57c4aef78cc5bae8cbf4b3`.

### 3.3 Límites de memoria y streaming

La implementación de archivos cifra y descifra en streaming con un frame de
tamaño acotado y calcula SHA-256 del ciphertext durante la escritura o lectura.
Las variantes `encryptString`/`decryptString` y `decrypt_bytes` están limitadas
explícitamente a 8 GiB de plaintext y rechazan entradas por encima del límite.
La estructura del ciphertext se valida antes de descifrar y de nuevo durante el
descifrado.

## 4. Key Envelope X25519

Cada artefacto genera una clave de contenido aleatoria de 32 bytes. Esa clave se
sella con la clave pública X25519 de recuperación mediante
`sodium_crypto_box_seal` (equivalente `nacl.bindings.crypto_box_seal`):

- mensaje: 32 bytes;
- sobre: 32 + 48 = 80 bytes;
- representación en manifiesto: Base64 estándar canónica de esos 80 bytes.

`sealed_key_base64` debe ser Base64 canónico: sin espacios ni saltos de línea,
padding obligatorio cuando corresponda, longitud máxima 256 caracteres y
re-codificación idéntica a la entrada. Se rechazan longitudes distintas de 80
bytes con `key_envelope_invalid` / `KeyEnvelopeError`.

El objeto de envelope es cerrado:

```json
{
  "format": "sodium-box-seal-x25519-xsalsa20poly1305/v1",
  "recipient_key_id": "recovery-v1",
  "sealed_key_base64": "<Base64 canónico de 80 bytes>"
}
```

`recipient_key_id` debe coincidir con `encryption_key_id`. Python deriva la
clave pública desde la clave secreta X25519 (`derive_public_key`) o acepta una
clave pública explícita que debe coincidir; una clave privada incorrecta, un
envelope manipulado o un `recipient_key_id` distinto fallan cerrado. PHP incluye
`openRaw()` para pruebas aisladas, pero el agente no recibe ni persiste la clave
privada de recuperación.

## 5. Firma y manifiesto

### 5.1 Firma de dominio

`manifest.sig` contiene exactamente 64 bytes de firma Ed25519 detached sobre:

```text
"backup-sentinel-neubox-manifest/1\n" || bytes_exactos_de_manifest.json
```

El dominio evita reutilizar firmas de otros formatos. PHP firma con
`sodium_crypto_sign_detached`; Python verifica con `VerifyKey.verify` sobre los
bytes exactos recibidos, sin reserializar el manifiesto. Una firma de 64 bytes
sobre el manifiesto sin dominio, una firma alterada, un mensaje alterado o una
clave distinta producen `signature_invalid` / `SignatureError`.

### 5.2 Manifiesto cerrado

`manifest.json` usa `backup-sentinel-canonical-json/1`: UTF-8 sin BOM, claves
ordenadas por code point, sin espacios, enteros seguros
`[-9007199254740991, 9007199254740991]`, sin floats, `NaN`, `-0` ni claves
duplicadas, y salto de línea final. Tamaño máximo 64 KiB; profundidad máxima 24.
El perfil PHP y Python deben producir bytes idénticos.

Claves superiores obligatorias y cerradas (19):

- `schema_version=1`, `manifest_format`, `agent_version`;
- `backup_id` (UUIDv4 canónico en minúsculas, igual al job), `site_id`,
  `source_id`, `agent_id`, `sequence_number` (`1..9007199254740991`);
- `created_at_utc`, `completed_at_utc` (UTC estricto; `completed >= created`;
  no más de 120 s en el futuro), `backup_type` (`FILES`, `DATABASE`, `FULL`),
  `status="complete"`;
- `artifacts`, `encryption`, `signature`, `restore`, `warnings`, `errors`,
  `tools`.

Objetos cerrados:

- `encryption`: `artifact_suite`, `encryption_key_id`, `key_envelope_suite`.
- `signature`: `algorithm="Ed25519"`, `key_id`, `signed_object="manifest.json"`,
  `signature_domain="backup-sentinel-neubox-manifest/1"`.
- `restore`: `scope="site"`, `requires_isolated_target=true`,
  `files_consistency="live-filesystem-best-effort"`,
  `database_consistency="single-transaction-innodb-when-supported"`.
- `tools`: `php`, `ziparchive` (`available|unavailable|not_used`),
  `mariadb_dump` (`configured|not_used|unavailable`).
- `warnings`: máximo 64 cadenas de 1..512 bytes sin caracteres de control;
  `errors` debe ser `[]` para un manifiesto completo.

### 5.3 Artefactos

Cada artefacto tiene claves cerradas `name`, `kind`, `plaintext_format`,
`ciphertext_size_bytes`, `ciphertext_sha256`, `plaintext_size_bytes` y
`encryption`. Los nombres y formatos permitidos son fijos:

| `name` | `kind` | `plaintext_format` | Origen |
|---|---|---|---|
| `files.zip.enc` | `FILES` | `zip` | `staging/<job>/files.zip` |
| `database.sql.enc` | `DATABASE` | `mariadb-dump-sql` | `staging/<job>/database.sql` |

`FILES` exige exactamente `files.zip.enc`; `DATABASE` exige exactamente
`database.sql.enc`; `FULL` exige ambos. No se admiten duplicados, nombres
desconocidos ni artefactos extra. El objeto `encryption` de cada artefacto es
cerrado: `format`, `encryption_key_id`, `chunk_size_bytes=1048576`,
`header_bytes=24`, `aad_format`, `aad_sha256` y `key_envelope`. El tamaño de
ciphertext debe cumplir la fórmula de Secretstream y el SHA-256 debe ser 64 hex
en minúsculas.

La verificación de firma ocurre **antes** de validar el esquema y el contenido.
El verificador Python resuelve la clave de confianza desde el trust store local
y nunca acepta una clave pública incluida en el paquete. El trust store admite:
mapeo por tupla `(site_id, source_id, agent_id, key_id)`, por `key_id`, por
identidad `(site_id, source_id, agent_id)`, `signing_public_key` directo o
callables; si varias fuentes resuelven claves distintas se produce
`SignatureError`. Para producción se recomienda la tupla completa; verificar
solo por `key_id` es una comodidad de fixture.

`PackageVerifier.verify()` comprueba entradas exactas, permisos POSIX, firma,
esquema, hashes, tamaños y framing. Devuelve `encrypted=true`, `signed=true`,
`publishable=false` y `decryption_verified=false`; no implica descifrado.

## 6. Paquete privado, estado y CLI

### 6.1 Layout

```text
staging/<backup_id>/
├── files.zip                 # plaintext privado, si FILES/FULL
├── database.sql              # plaintext privado, si DATABASE/FULL
├── private-metadata.json
├── .sealing.<hex>/           # temporal privado de sellado
└── sealed/                   # paquete final, 0700
    ├── files.zip.enc         # 0600, si FILES/FULL
    ├── database.sql.enc      # 0600, si DATABASE/FULL
    ├── manifest.json         # 0600
    └── manifest.sig          # 0600, 64 bytes
```

El paquete se construye en `.sealing.<hex>/`, se preverifica con
`PackageVerifier` (incluida la firma) y se promueve con `rename()` al directorio
`sealed/` inexistente. Si el destino aparece antes de la promoción se devuelve
`sealed_package_exists` (`CONFLICT`); si falla cualquier paso se elimina el
temporal propio sin tocar el staging existente. El paquete conserva el
plaintext en `staging/<backup_id>/` para la verificación de captura y tiene
`publishable=false`. **No se crea `ready/` ni se publica nada.**

### 6.2 `seal`

```text
php agent/php/bin/backup-sentinel-agent.php seal \
  --config=<agent.json> --job=<uuid> --token=<64 hex> --sequence=<1..9007199254740991>
```

Secuencia de comprobaciones:

1. `--sequence` decimal positivo dentro del rango de entero seguro;
2. configuración `crypto` presente y válida;
3. lock propio (`--job`/`--token`), estado `capture_complete_private` y tipo
   coincidente con el lock;
4. `CaptureVerifier` sobre staging y `private-metadata.json`;
5. presupuesto de sellado disponible (`StorageBudget::assertSealingAvailable`);
6. `PackageSealer::seal()`: claves, tamaño de plaintext esperado, cifrado por
   artefacto, envelope, manifiesto, firma y preverificación;
7. transición atómica a `sealed_private` con el resumen `sealed`.

La salida JSON incluye `state="sealed_private"`, `encrypted=true`, `signed=true`
y `publishable=false`; también registra el evento sanitizado `job.sealed` sin
claves ni contenido. Un error de secuencia devuelve `usage_invalid` (exit 2), un
token incorrecto `lock_not_owned` (exit 4), ausencia de `crypto`
`crypto_not_configured` (exit 3) y un estado o paquete ya existente
`state_conflict`/`sealed_package_exists` (exit 7), preservando lock y staging.

### 6.3 `verify` y `cleanup`

- `verify` acepta `capture_complete_private` y `sealed_private` (no exige
  `--token`). En este último valida captura y `sealed/`, comparando el resumen
  persistido con el resultado de `PackageVerifier`; devuelve en `verification`
  `verified=true`, `capture_state="sealed_private"`, `encrypted=true`,
  `signed=true`, `publishable=false` y `sealed.verified=true`.
- `cleanup` acepta `capture_complete_private`, `sealed_private` y `failed`. En
  estados privados exige verificación previa (incluido el paquete sellado si
  existe), elimina solo `work/<job>/`, conserva `staging/<job>/` y el paquete
  `sealed/`, libera el lock y registra `job.cleanup`. En `failed` elimina el
  staging parcial. Un paquete manipulado bloquea `verify` y `cleanup` con
  `package_verification_failed` sin liberar el lock.

## 7. Verificador y descifrador offline Python

Módulo `sentinel_neubox/`:

- `protocol.py`: constantes, JSON canónico/estricto, AAD, validación de
  manifiesto y verificación de firma.
- `verify.py`: `ManifestVerifier`, `ArtifactVerifier`, `PackageVerifier`,
  `verify_package()`, comprobaciones de entradas, permisos POSIX, hashes,
  framing y descifrado controlado.
- `decrypt.py`: `derive_public_key`, `KeyEnvelopeDecoder`,
  `SecretStreamDecryptor`.

`PackageVerifier.verify_and_decrypt()` exige la clave secreta X25519 de 32 bytes
y, si se indica, una clave pública que debe coincidir con la derivada. Vuelve a
verificar el paquete completo, abre cada envelope, descifra cada artefacto en un
directorio temporal privado comprobando AAD, tamaño y SHA-256 de ciphertext, y
solo publica el plaintext según el modo solicitado:

- `output_dir=None`: descifra y verifica en memoria/temporal, devuelve
  `decryption_verified=true`, `restored=false` y elimina el temporal;
- `output_dir` ausente: crea la salida mediante rename atómico desde el
  temporal; los archivos quedan `0600` y el directorio `0700`;
- `output_dir` existente: debe ser un directorio vacío, propiedad del usuario
  actual, sin symlinks; se ajusta a `0700` y se mueven los archivos con
  `os.replace`, con rollback de archivos movidos y temporales si falla.

Los artefactos descifrados se llaman `files.zip` y `database.sql`. Un fallo de
envelope, autenticación, framing o hash no deja un paquete parcial publicado en
un directorio de salida nuevo; un directorio existente puede conservar su
estado vacío original. En POSIX, el paquete debe ser directorio `0700` y todas
sus entradas archivos regulares `0600` propiedad del usuario efectivo; se
rechazan symlinks, nombres con separadores/controles o mayores de 128 bytes y
entradas no esperadas.

## 8. Configuración, presupuesto y hardlinks

### 8.1 Configuración `crypto`

`crypto` es un campo superior opcional y, si existe, objeto cerrado:

```json
{
  "encryption_key_id": "recovery-v1",
  "encryption_public_key_file": "<private_root>/keys/recovery.pub",
  "signing_key_id": "manifest-v1",
  "signing_private_key_file": "<private_root>/keys/manifest.signing.seed",
  "signing_public_key_file": "<private_root>/keys/manifest.signing.pub"
}
```

Los IDs cumplen la regla de identificador del agente y deben ser distintos. Los
tres archivos contienen exactamente 32 bytes, están dentro de `private_root`,
son regulares sin symlink y tienen propietario actual y modo `0600` en POSIX.
La clave pública Ed25519 debe derivar de la semilla privada; una pareja
incoherente devuelve `key_file_invalid`. La clave pública X25519 no se compara
contra una privada porque el agente no la posee. La ausencia de `crypto` es
válida para captura/probe, pero `seal` falla con `crypto_not_configured`.

### 8.2 Presupuesto de sellado

`StorageBudget::requiredSealingBytes()` suma el ciphertext esperado según la
fórmula de Secretstream para cada artefacto (o el límite configurado si no se
conoce el tamaño), más 64 KiB de manifiesto, 64 bytes de firma y 1 MiB de
buffer temporal. `assertSealingAvailable()` comprueba `disk_free_space` antes de
sellar y falla cerrado con `insufficient_space` (`PRECONDITION`). Es una
estimación lógica; la cuota real del hosting sigue sin medirse.

### 8.3 Política de hardlinks

Los archivos regulares con `nlink > 1` se rechazan por defecto con
`hardlink_rejected` (`PRECONDITION`) en `SourcePlanner` y de nuevo durante
`ZipCapture` (antes y después de leer cada archivo, cubriendo la carrera entre
plan y captura). Los directorios con `nlink > 1` son normales. La comprobación
no intenta localizar el otro enlace ni deduplicar por inodo: un hardlink dentro
de la raíz, uno hacia un archivo excluido y uno hacia un archivo externo se
rechazan por igual. La limitación residual es que sitios con hardlinks
legítimos fallarán la captura y deberán reemplazarlos por copias independientes
o esperar una política opt-in futura; no se preservan relaciones de enlace al
restaurar.

## 9. Errores y compatibilidad

| Código PHP | Salida | Significado | Python |
|---|---:|---|---|
| `crypto_unavailable` | 5 | Sodium o primitiva requerida ausente | `ImportError`/error de binding |
| `crypto_not_configured` | 3 | Configuración `crypto` ausente | no aplica (configuración solo PHP) |
| `secret_file_insecure` | 3 | Clave fuera de `private_root`, symlink o modo incorrecto | no aplica (configuración solo PHP) |
| `key_file_invalid` | 3 | Clave de longitud incorrecta o pareja Ed25519 incoherente | no aplica (configuración solo PHP) |
| `crypto_authentication_failed` | 1 | Falla AEAD o Box Seal | `CryptoError` |
| `crypto_protocol_error` | 1 | Framing/AAD/tamaño inválido | `ProtocolError`/`PackageError` |
| `key_envelope_invalid` | 1 | Formato Base64/longitud/ID de envelope inválido | `KeyEnvelopeError` |
| `signature_invalid` | 1 | Firma Ed25519 ausente, alterada o clave distinta | `SignatureError` |
| `manifest_invalid` | 1 | Esquema, identidad, tiempo, AAD o campos inválidos | `ManifestError` |
| `package_verification_failed` | 1 | Entradas, permisos, hash, tamaño o estructura del paquete inválidos | `PackageError` |
| `sealing_failed` | 1 | Fallo de escritura, cifrado, preverificación o promoción | `PackageError`/`CryptoError` |
| `sealed_package_exists` | 7 | `staging/<job>/sealed/` ya existe | no aplica al verificador offline |
| `hardlink_rejected` | 5 | Archivo regular con `nlink > 1` | no aplica al verificador offline |
| `state_conflict` / `lock_not_owned` | 7 / 4 | Estado o lock no válido para la operación | no aplica al verificador offline |

La interoperabilidad comprobada en esta fase es PHP 8.3.6 + libsodium 1.0.18
hacia Python 3.12.3 + PyNaCl 1.6.2 (y retornos de firma/envelope). La
compatibilidad con PHP 8.2 y con el Sodium de NEUBOX sigue siendo un gate no
verificado.

## 10. Límites, riesgos residuales y referencias

- **Publicación segura pendiente:** no hay `ready/`, `SharedDirectory`, FTPS,
  journal, ACK, worker ni retención. El paquete es privado y no publicable.
- **PHP 8.2/NEUBOX pendientes:** no se ejecutó en el runtime objetivo ni en
  cPanel; el entorno validado es Linux/PHP 8.3.6 con Sodium.
- **Custodia de claves:** las pruebas usan claves efímeras en fixtures privados;
  no se probaron generación persistente, KMS/HSM, backup, restauración ni
  rotación.
- **Restauración:** el descifrado offline verifica hashes, framing y plaintext,
  pero no restaura ZIP/SQL en una instancia real ni ejecuta extracción segura
  completa.
- **API PyNaCl:** Secretstream usa bindings de bajo nivel y estado explícito;
  la versión está fijada en el lock local para evitar cambios de API.
- **Confianza del verificador:** usar preferentemente trust store por tupla
  `(site_id, source_id, agent_id, key_id)`; un mapeo solo por `key_id` no fija
  identidad por sí mismo.
- **Carrera TOCTOU:** las comprobaciones de permisos/symlinks/hardlinks y los
  `fstat`/`lstat` reducen ventanas de carrera, pero PHP/POSIX sin `openat`/
  `NOFOLLOW` no ofrecen una garantía absoluta frente a un atacante con el mismo
  UID.

Referencias:

- [Matriz de pruebas 10.3.3.2](../testing/phase-10.3.3.2-test-matrix.md)
- [Informe 10.3.3.2](../releases/phase-10.3.3.2-report.md)
- [Interoperabilidad de primitivas 10.3.3.1](phase-10.3.3.1-crypto-interoperability.md)
- [Diseño del agente PHP](../architecture/neubox-php-agent-design.md)
- [Modelo criptográfico](cryptography-model.md)
- [Gestión de claves](key-management.md)
