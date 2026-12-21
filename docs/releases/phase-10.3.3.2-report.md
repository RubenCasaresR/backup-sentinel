# Informe final — Fase 10.3.3.2

- Fecha: 2026-12-17
- Base Git: `ce9e8c0` (`feat(agent): add NEUBOX PHP agent core and native validation`, `main`)
- Alcance: protocolo criptográfico PHP-Sodium/Python-PyNaCl, paquete privado `sealed_private`, verificación/descifrado offline, hardlinks y registro de dependencias
- Restricción: `RESOURCE-HOLD` activo; sin NEUBOX, FTPS real, MariaDB, Docker, XAMPP, credenciales, datos reales, claves persistentes, instalación de paquetes, sudo, `ready/`, publicación, `ExecutionMode.REAL` ni protocolo v1
- Estado: **CRYPTO PROTOCOL OFFLINE VALIDATION — PASS; PRIVATE ENCRYPTED PACKAGE — PASS; SECURE PUBLICATION — PENDING; PHP 8.2 RUNTIME COMPATIBILITY — PENDING; NEUBOX DEPLOYMENT — NO-GO; PRODUCTION — NO-GO**

## 1. Resumen ejecutivo

Se implementó el protocolo criptográfico privado de Backup Sentinel para el
agente PHP y su verificador/descifrador offline Python. El agente cifra
`files.zip` y `database.sql` con Secretstream XChaCha20-Poly1305, envuelve cada
clave de contenido con Box Seal X25519 hacia la clave pública de recuperación
local, construye un manifiesto canónico cerrado y lo firma con Ed25519 detached.
El paquete se preverifica y se promueve de forma atómica a
`staging/<backup_id>/sealed/` con estado `sealed_private`.

La verificación final ejecutó **75 pruebas Python: 75 aprobadas, 0 fallidas**,
y el runner PHP nativo **14 pruebas, 0 fallos**. `pip check` y el lint
PHP/Python pasaron. No se creó `ready/`, no se publicó nada, no se usó NEUBOX ni
datos reales, no se instalaron paquetes y no se hizo commit ni staging.

La evidencia permite declarar **CRYPTO PROTOCOL OFFLINE VALIDATION — PASS** y
**PRIVATE ENCRYPTED PACKAGE — PASS**. No permite declarar publicación segura ni
compatibilidad PHP 8.2/NEUBOX: **SECURE PUBLICATION — PENDING**, **PHP 8.2
RUNTIME COMPATIBILITY — PENDING**, **NEUBOX DEPLOYMENT — NO-GO** y **PRODUCTION
— NO-GO**.

## 2. Objetivo y alcance

Objetivos de la fase:

1. Implementar el protocolo de cifrado, envelope de claves, AAD, manifiesto y
   firma en PHP sin dependencias externas ni ejecución de procesos.
2. Implementar la verificación estructural, de firma, hashes, tamaños y framing
   en Python, junto con descifrado offline controlado.
3. Integrar `seal`, `sealed_private`, `verify` y `cleanup` en el agente PHP,
   incluyendo presupuesto de sellado y rechazo de hardlinks.
4. Registrar PyNaCl en los requisitos locales y en el lock reproducible.
5. Probar la interoperabilidad y los casos negativos con fixtures sintéticos y
   documentar protocolo, matriz y resultados.

Fuera de alcance, no implementado ni simulado: publicación `SharedDirectory`,
`ready/`, FTPS, `FtpsUpload`, retención/borrado remoto, worker de descarga,
journal de replay, ACK, ingesta en backend, restauración real ZIP/SQL/MariaDB,
custodia de claves, KMS/HSM, rotación y piloto NEUBOX.

## 3. Restricciones respetadas

- `RESOURCE-HOLD` permanece activo en `.lab/phase21/RESOURCE-HOLD`; no se
  modificó ni eliminó.
- No se inició Docker, MariaDB, XAMPP ni ningún servicio; no se contactó
  NEUBOX, cPanel, FTPS real ni se usó una base de datos real.
- No se usaron credenciales, archivos, bases de datos, respaldos, correos ni
  datos reales de clientes. Las claves y plaintexts fueron efímeros y sintéticos.
- No se instalaron ni actualizaron paquetes; se usó el entorno `.lab/venv`
  existente con PyNaCl 1.6.2. No se usó sudo ni se modificó configuración
  global.
- No se alteraron `frontend/`, `backend/`, `sentinel_pull/`, `sentinel_remote/`,
  `agent/lib/`, protocolo v1, `ExecutionMode.REAL` ni `RESOURCE-HOLD`.
- No se escribió en `ready/`, no se publicó en FTP ni se generó evidencia de
  producción.
- No se ejecutaron commits, push, `git add`, `git add -A`, `git add -f`,
  amend, reset, clean ni operaciones Git destructivas. `git diff --cached` está
  vacío.
- No se ejecutaron benchmarks ni pruebas de carga.
- Los scripts temporales `/tmp/bs10332_*`, incluido el cálculo auxiliar de
  hashes, y `sentinel_neubox/__pycache__` se eliminaron al cierre.

## 4. Resultado técnico

### 4.1 Criptografía y manifiesto

- **Secretstream:** `sodium-secretstream-xchacha20poly1305/v1`, clave aleatoria
  de 32 bytes por artefacto, header de 24 bytes, frames
  `uint32_be(len) || ciphertext`, bloque de 1 MiB, overhead 17 bytes y
  `TAG_FINAL` obligatorio exactamente una vez. Límite de 8 GiB; archivo vacío y
  múltiplos exactos de 1 MiB incluyen frame final vacío.
- **Key Envelope:** `sodium-box-seal-x25519-xsalsa20poly1305/v1`; clave de
  contenido de 32 bytes sellada a 80 bytes y codificada en Base64 canónico
  estricto. El agente PHP solo usa la clave pública X25519.
- **Firma:** Ed25519 detached sobre
  `"backup-sentinel-neubox-manifest/1\n" || bytes_exactos_manifest.json`;
  `manifest.sig` contiene 64 bytes.
- **AAD:** objeto canónico cerrado con `schema_version`, `aad_format`,
  `backup_id`, `artifact_name`, `key_id`, `plaintext_format` y
  `plaintext_size_bytes`. El manifiesto incluye `aad_format` y `aad_sha256`,
  recalculado y verificado. Vector PHP↔Python:
  `50c255b887a5279d3b7e6cb36fc0c53db8dbb4f5ec57c4aef78cc5bae8cbf4b3`.
- **Manifiesto:** 19 claves superiores cerradas, máximo 64 KiB, JSON canónico
  `backup-sentinel-canonical-json/1`, artefactos cerrados `files.zip.enc` /
  `database.sql.enc`, suites fijas, hashes SHA-256 y tamaños coherentes con la
  fórmula de Secretstream. La firma se verifica sobre los bytes exactos antes
  de validar esquema y contenido.

### 4.2 Paquete privado, estados y CLI

- `seal` exige lock propio, estado `capture_complete_private`, tipo
  coincidente, captura verificada, configuración `crypto` válida y presupuesto
  de sellado suficiente.
- El paquete se construye en `.sealing.<hex>/`, se preverifica (incluida la
  firma) y se promueve mediante `rename()` a `staging/<backup_id>/sealed/` con
  modo `0700` y entradas `0600`. Si `sealed/` ya existe, falla con
  `sealed_package_exists` (`CONFLICT`) sin sobrescribir.
- La transición final es a `sealed_private`. El plaintext original permanece en
  `staging/<backup_id>/`; **no se crea `ready/` y el paquete no es publicable**.
- `verify` acepta `capture_complete_private` y `sealed_private`; en este último
  valida captura y paquete y devuelve en `verification` `capture_state`,
  `encrypted=true`, `signed=true`, `publishable=false` y `sealed.verified=true`.
- `cleanup` acepta `capture_complete_private`, `sealed_private` y `failed`.
  Verifica antes de borrar; si el paquete está manipulado falla con
  `package_verification_failed` sin liberar el lock. Elimina solo `work/<job>/`
  y, en `failed`, el staging parcial; conserva staging y paquete en los estados
  privados completos. Después libera el lock propio.
- `StorageBudget::requiredSealingBytes()`/`assertSealingAvailable()` estiman el
  ciphertext, manifiesto, firma y buffer temporal y fallan cerrados con
  `insufficient_space`.

### 4.3 Verificador y descifrador offline

`sentinel_neubox/{protocol,verify,decrypt}.py` implementa:

- JSON canónico y AAD con rechazo de duplicados, floats, rangos inválidos, BOM,
  surrogates y bytes no canónicos;
- `ManifestVerifier` con resolución de clave en trust store local (por tupla
  `(site_id, source_id, agent_id, key_id)`, `key_id`, identidad, clave directa
  o callable), sin aceptar claves públicas embebidas en el paquete;
- `ArtifactVerifier` y `PackageVerifier` con entradas exactas, permisos POSIX,
  firma, esquema, hashes, tamaños y framing;
- `SecretStreamDecryptor` y `KeyEnvelopeDecoder` para descifrado con clave
  X25519 offline, validando AAD, tag final y tamaño;
- `verify_and_decrypt()` en memoria/temporal (sin salida) o en un `output_dir`
  local nuevo/vacío con permisos privados y rollback si falla.

### 4.4 Hardlinks y dependencias

- `SourcePlanner` y `ZipCapture` rechazan archivos regulares con `nlink > 1`
  mediante `hardlink_rejected` (`PRECONDITION`), incluyendo hardlinks desde
  exclusiones, desde fuera de la raíz y hacia el árbol privado. La comprobación
  se repite antes/después de leer para reducir carreras. Los directorios con
  `nlink > 1` son normales.
- `requirements-local.txt` declara `PyNaCl>=1.6,<2`; `scripts/lock_local.py`
  incluye `PyNaCl` y `requirements-local.lock` fija `pynacl==1.6.2`. `pip
  check` devuelve `No broken requirements found.`.

## 5. Evidencia de pruebas

### 5.1 Regresión y runner

```text
$ .lab/venv/bin/python -m pytest -q \
    tests/test_phase1032_php_core.py \
    tests/test_phase1032_php_units.py \
    tests/test_phase1032_php_native.py \
    tests/test_phase1032_wrapper.py \
    tests/test_phase1032_wrapper_native.py \
    tests/test_phase10332_crypto.py
75 passed in 9.50s

$ /usr/bin/php agent/php/tests/run.php
14 tests, 0 failures

$ bash /tmp/bs10332_lint.sh
LINT_OK

$ .lab/venv/bin/pip check
No broken requirements found.
```

Una ejecución previa de la misma suite completa dio `75 passed in 8.89s`; el
cambio entre tiempos es variación de entorno sin cambios de código.

### 5.2 Desglose

| Suite | Casos | Resultado |
|---|---:|---|
| `tests/test_phase1032_php_core.py` | 20 | PASS |
| `tests/test_phase1032_php_units.py` | 3 | PASS |
| `tests/test_phase1032_php_native.py` | 23 | PASS |
| `tests/test_phase1032_wrapper.py` | 9 | PASS |
| `tests/test_phase1032_wrapper_native.py` | 7 | PASS |
| `tests/test_phase10332_crypto.py` | 13 | PASS |
| **Total** | **75** | **PASS** |

### 5.3 Cobertura criptográfica nueva

- Paridad canónica PHP↔Python y vector AAD; rechazo de JSON no canónico.
- Secretstream en `0`, `1`, `1048575`, `1048576` y `1048577` bytes; rechazo de
  payload, clave, AAD, truncamiento, byte extra, prefijo manipulado y header
  incompleto.
- Box Seal en ambos sentidos, sobre de 80 bytes, Base64 canónico y rechazo de
  clave o longitud inválida.
- Ed25519 en ambos sentidos, separación de dominio y rechazo de firma o
  mensaje alterados.
- Paquete `FILES`, `DATABASE` y `FULL`: manifiesto, firma, hash, framing,
  descifrado exacto, permisos, `verify`/`cleanup` y ausencia de `ready/`.
- Manipulación de manifiesto/firma/artefacto/entradas, vínculos incorrectos,
  identidad, AAD, hash, timestamp, secuencia, tipo, clave desconocida y
  autenticación fallida al descifrar.
- CLI `seal`: secuencia inválida, token incorrecto, doble sellado, paquete
  existente, ausencia de `crypto`, cleanup posterior y paquete manipulado.
- Hardlinks desde rutas excluidas, externas y árbol privado, en planner y
  captura nativa.

El detalle por caso está en
[matriz de pruebas 10.3.3.2](../testing/phase-10.3.3.2-test-matrix.md).

## 6. Estado Git y archivos

`HEAD` permanece en `ce9e8c0`; sin commits, sin staging efectivo y con
`RESOURCE-HOLD` intacto.

**Modificados (16):**

- PHP: `agent/php/src/Cli/Application.php`,
  `src/Config/{AgentConfig,ConfigLoader}.php`,
  `src/Files/{SourcePlanner,ZipCapture}.php`,
  `src/Metadata/CaptureVerifier.php`, `src/State/JobStore.php`,
  `src/Support/StorageBudget.php`, `tests/run.php`.
- Pruebas y dependencias: `tests/test_phase1032_php_native.py`,
  `tests/test_phase1032_php_units.py`, `requirements-local.txt`,
  `requirements-local.lock`, `scripts/lock_local.py`.
- Documentación: `docs/architecture/neubox-php-agent-design.md`,
  `docs/security/phase-10.3.3.1-crypto-interoperability.md` (corrección de
  detalle).

**Nuevos (19 reales, sin trackear):**

- PHP: `src/Config/CryptoConfig.php`,
  `src/Crypto/{ArtifactAad,CryptoKeys,KeyEnvelope,PackageSealer,PackageVerifier,SecretStream,Signer}.php`,
  `src/Manifest/{ManifestBuilder,ManifestValidator}.php`,
  `tests/crypto_helper.php`.
- Python: `sentinel_neubox/{__init__,protocol,verify,decrypt}.py`.
- Pruebas: `tests/test_phase10332_crypto.py`.
- Documentación: `docs/security/phase-10.3.3.2-crypto-protocol.md`,
  `docs/testing/phase-10.3.3.2-test-matrix.md`, este informe.

**Preservados sin incluir:** `typescript`, `frontend/tsconfig.tsbuildinfo`.
**Eliminados:** `/tmp/bs10332_*` y `sentinel_neubox/__pycache__`.

## 7. Límites, riesgos residuales y observaciones

- **Publicación segura pendiente:** no existe `ready/`, backend de publicación,
  FTPS, journal anti-replay, ACK, worker ni retención remota. El paquete es
  privado y `publishable=false`.
- **PHP 8.2/NEUBOX pendientes:** la validación runtime es PHP 8.3.6 Linux con
  libsodium 1.0.18. El escaneo estático PHP 8.2 no sustituye la ejecución real
  en el hosting ni confirma Sodium, permisos, cuota o Cron de NEUBOX.
- **Restauración no validada:** el descifrado offline verifica framing, hashes
  y plaintext, pero no restaura un ZIP ni importa SQL en MariaDB real.
- **Custodia de claves:** solo se usaron claves efímeras de fixture; no se
  probaron generación persistente, KMS/HSM, respaldo/recuperación ni rotación.
- **Compatibilidad PyNaCl:** Secretstream usa bindings de bajo nivel; la
  versión está fijada en el lock local a 1.6.2 para evitar cambios de API.
- **Trust store:** se recomienda fijar la tupla
  `(site_id, source_id, agent_id, key_id)`; verificar solo por `key_id` es una
  comodidad de fixture y no fija identidad por sí misma.
- **Hardlinks:** los sitios con hardlinks legítimos fallarán la captura con
  `hardlink_rejected`; no se preservan relaciones de enlace al restaurar.
- **TOCTOU:** las comprobaciones repetidas de permisos/symlinks/hardlinks y
  `fstat`/`lstat` reducen la ventana, pero PHP/POSIX sin `openat`/`NOFOLLOW` no
  ofrece garantía absoluta frente a un atacante con el mismo UID.
- **Observaciones menores no bloqueantes:** `ConfigLoader::parseCrypto()`
  acepta `"crypto": null` como ausencia de configuración (no habilita un bypass:
  `seal` sigue fallando con `crypto_not_configured`); `PackageSealer` confía en
  el UUID ya validado por el lock/job; `exactKeysWithOptional()` es funcional y
  podría simplificarse en una limpieza futura.

## 8. Veredictos y recomendación

- **CRYPTO PROTOCOL OFFLINE VALIDATION — PASS**
- **PRIVATE ENCRYPTED PACKAGE — PASS**
- **SECURE PUBLICATION — PENDING**
- **PHP 8.2 RUNTIME COMPATIBILITY — PENDING**
- **NEUBOX DEPLOYMENT — NO-GO**
- **PRODUCTION — NO-GO**

Se recomienda revisar y autorizar por separado: (a) la Fase 10.3.3.3 de
publicación segura, backend, journal/replay, ACK y worker; (b) una validación
controlada en PHP 8.2/NEUBOX con claves y datos de prueba; y (c) la estrategia de
custodia de claves y restauración aislada real. Hasta entonces no se recomienda
publicar, desplegar en NEUBOX ni declarar producción. No se realizó commit ni
push.

## 9. Criterios de parada, referencias y confirmación

Criterios de parada cumplidos: la suite y el runner PHP pasan; el lint y
`pip check` pasan; no se creó `ready/`; no se publicó; no se usó NEUBOX, FTPS,
MariaDB, Docker ni datos reales; no se instalaron paquetes; no se modificaron
backend, frontend, protocolo v1 ni `RESOURCE-HOLD`; no se hizo commit ni push; y
los temporales se eliminaron. La ejecución se detiene aquí; la Fase 10.3.3.3 no
se inicia sin autorización expresa.

Referencias:

- [Protocolo criptográfico y paquete privado 10.3.3.2](../security/phase-10.3.3.2-crypto-protocol.md)
- [Matriz de pruebas 10.3.3.2](../testing/phase-10.3.3.2-test-matrix.md)
- [Diseño del agente PHP para NEUBOX](../architecture/neubox-php-agent-design.md)
- [Informe 10.3.3.1](phase-10.3.3.1-report.md)
- [Interoperabilidad criptográfica 10.3.3.1](../security/phase-10.3.3.1-crypto-interoperability.md)
- [Informe 10.3.2.2](phase-10.3.2.2-report.md)
- [Matriz de pruebas 10.3.2.2](../testing/phase-10.3.2.2-test-matrix.md)
- [Informe final 10.2](phase-10.2-report.md)
