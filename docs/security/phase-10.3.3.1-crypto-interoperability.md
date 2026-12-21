# Interoperabilidad criptográfica PHP-Sodium ↔ Python-PyNaCl — Fase 10.3.3.1

- Fecha: 2026-12-17
- Base Git: `b9460cc2f0b3220bf4801f3c69e5c1e9c3bc11ac` (`main`)
- Estado: **CRYPTO PRIMITIVE INTEROPERABILITY — PASS** (prueba aislada de primitivas)
- Restricción: `RESOURCE-HOLD`; sin NEUBOX, PHP 8.2, MariaDB, Docker, datos reales ni claves persistentes

## 1. Propósito y límites

Esta validación comprueba que las primitivas criptográficas disponibles en PHP
Sodium y Python PyNaCl producen e interpretan los mismos formatos binarios en
las direcciones PHP → Python y Python → PHP:

- Secretstream XChaCha20-Poly1305.
- Box Seal X25519 (`crypto_box_seal`).
- Firmas Ed25519 separadas (detached).

El objetivo es reducir el riesgo de incompatibilidad de API y de formato antes
de diseñar el protocolo definitivo de publicación de 10.3.3. **No** se
implementa ni se simula el paquete cifrado final, el manifiesto publicable, el
protocolo v1, `ready/`, la publicación FTPS, el KeyEnvelope ni la firma del
catálogo. El framing descrito en §3 es exclusivo del harness de prueba.

## 2. Entorno y versiones

| Componente | Versión observada | Notas |
|---|---|---|
| PHP | `8.3.6` CLI NTS, Linux | `/usr/bin/php`; no es PHP 8.2 |
| Extensiones PHP | `sodium`, `posix` cargadas | libsodium `1.0.18` |
| Python | `3.12.3` CPython | `.lab/venv/bin/python` |
| PyNaCl | `1.6.2` | `pip check`: `No broken requirements found.` |
| MariaDB | Sin proceso detectado | No se inició ni se conectó |

PHP expone `sodium_crypto_secretstream_xchacha20poly1305_*`,
`sodium_crypto_box_seal*`, `sodium_crypto_sign_seed_keypair`,
`sodium_crypto_sign_detached`, `sodium_crypto_sign_verify_detached` y las
constantes de tamaños esperadas (`KEYBYTES=32`, `HEADERBYTES=24`, `ABYTES=17`,
`SEALBYTES=48`, firma `64`, clave pública Ed25519 `32`).

En PyNaCl 1.6.2 se observó:

- No existe la clase de alto nivel `nacl.secret.SecretStream`; se usó la API
  de bajo nivel `nacl.bindings.crypto_secretstream_xchacha20poly1305_*`, que
  mantiene el estado en `crypto_secretstream_xchacha20poly1305_state`.
- No existe el binding `crypto_sign_detached`/`crypto_sign_verify_detached`; para
  Ed25519 se usó la API documentada `nacl.signing.SigningKey` y `VerifyKey`
  (`sign(...).signature` y `verify(message, signature)`), que produce y consume
  firmas separadas de 64 bytes.
- `nacl.bindings` expone `crypto_box_seal` y `crypto_box_seal_open`; las claves
  raw X25519 de 32 bytes son compatibles con PHP.
- No se encontró un binding `sodium_version_string` en `nacl.bindings`.

No se instalaron ni actualizaron paquetes durante esta fase. PyNaCl 1.6.2 ya
estaba presente en `.lab/venv`; su registro en los archivos de dependencias es
solo una propuesta en el informe final.

## 3. Metodología experimental y manejo de claves

Se usaron dos archivos temporales fuera del repositorio:

- `/tmp/bs10331_crypto_helper.php`: helper PHP que recibe la operación como
  único argumento no secreto y lee entradas binarias por `stdin`, escribiendo
  solo resultados por `stdout`.
- `/tmp/bs10331_crypto_runner.py`: runner Python que orquesta ambos lados y
  valida resultados y rechazos.

Las claves efímeras se generaron en memoria y se enviaron únicamente por tuberías
`stdin`/`stdout` controladas por el runner. No se pasaron claves por `argv`, no
se guardaron en variables de entorno, archivos del repositorio ni logs, y no se
imprimieron valores de claves, mensajes cifrados ni firmas en los resultados.
Los datos fueron sintéticos y deterministas salvo las claves y nonces aleatorios
de cada ejecución. El helper usó un entorno mínimo (`PATH`, `LANG`) para no
heredar variables innecesarias. Ambos archivos temporales y los resultados
intermedios se eliminaron al terminar.

### 3.1 Framing de prueba de Secretstream

El formato siguiente pertenece **solo** al harness y no debe interpretarse como
contrato de producción:

```text
header (24 bytes) || frame*
frame = uint32_be(len(ciphertext)) || ciphertext
```

- AAD de prueba: `bs-10331-aad` (12 bytes); el caso negativo usa
  `bs-10331-aad-wrong`.
- Tamaño de bloque de prueba: 1024 bytes.
- Mensaje sintético: 4364 bytes, dividido en 5 frames.
- Todos los frames llevan `TAG_MESSAGE` salvo el último, que lleva `TAG_FINAL`.
- El descifrador de prueba comprueba explícitamente: longitud de frame,
  truncamiento, una sola secuencia válida, `TAG_FINAL` en el último frame y
  ausencia de contenido posterior.

### 3.2 Box Seal y Ed25519

- Box Seal: mensaje sintético de 50 bytes; clave pública/privada X25519 efímera
  de 32 bytes cada una. PHP usa `sodium_crypto_box_seal` y
  `sodium_crypto_box_seal_open` con
  `sodium_crypto_box_keypair_from_secretkey_and_publickey`; Python usa
  `nacl.bindings.crypto_box_keypair`, `crypto_box_seal` y
  `crypto_box_seal_open`.
- Ed25519: mensaje sintético de 38 bytes; semilla efímera de 32 bytes. PHP usa
  `sodium_crypto_sign_seed_keypair`, `sodium_crypto_sign_detached` y
  `sodium_crypto_sign_verify_detached`; Python usa `SigningKey`/`VerifyKey`
  (`RawEncoder`, firma separada de 64 bytes, clave pública raw de 32 bytes).

## 4. Resultados positivos

| Prueba | Dirección | Resultado observado |
|---|---|---|
| Secretstream | PHP → Python | PASS: 5 frames, 4364 bytes descifrados exactos, último tag `TAG_FINAL` |
| Secretstream | Python → PHP | PASS: salida PHP de 4364 bytes idéntica al original, `exit 0` |
| Box Seal | Python → PHP | PASS: mensaje de 50 bytes recuperado exacto, sellado de 98 bytes, `exit 0` |
| Box Seal | PHP → Python | PASS: mensaje de 50 bytes recuperado exacto, sellado de 98 bytes, `exit 0` |
| Ed25519 detached | PHP → Python | PASS: firma de 64 bytes verificada por `VerifyKey` |
| Ed25519 detached | Python → PHP | PASS: firma de 64 bytes aceptada por PHP, `exit 0` |

El runner ejecutó **30 comprobaciones** en total; **30 aprobadas, 0 fallidas**.
El tamaño del wire de Secretstream fue 4493 bytes en ambas direcciones
(24 de header + 5 × 4 de longitud + 4364 de plaintext + 5 × 17 de overhead
AEAD). La igualdad de bytes se refiere al plaintext descifrado y a la integridad
del transporte; el ciphertext de Secretstream es aleatorio por diseño y no se
espera que dos ejecuciones produzcan el mismo wire.

## 5. Pruebas negativas y separación libsodium/protocolo

Todas las pruebas negativas de Secretstream se ejecutaron en ambas direcciones
cuando la dirección era aplicable. La columna «detección» distingue quién
rechaza el caso.

| Caso | PHP (helper) | Python (runner) | Detección |
|---|---|---|---|
| Ciphertext alterado | `exit 2`, `libsodium_error` | `nacl.exceptions.RuntimeError` en `pull` (subclase de `CryptoError`) | Autenticación libsodium |
| Header alterado (misma longitud) | `exit 2`, `libsodium_error` | `RuntimeError` en `pull` | Autenticación libsodium |
| Clave de stream incorrecta | `exit 2`, `libsodium_error` | `RuntimeError` en `pull` | Autenticación libsodium |
| AAD incorrecto | `exit 2`, `libsodium_error` | `RuntimeError` en `pull` | Autenticación libsodium |
| Frame truncado (último byte eliminado) | `exit 3`, `protocol_error` | `ProtocolError: truncated_frame_ciphertext` | Framing/EOF del harness; no libsodium |
| Ausencia de `TAG_FINAL` | `exit 3`, `protocol_error` | `ProtocolError: missing_final` | Capa de protocolo del harness |
| Frame adicional después de `TAG_FINAL` | `exit 3`, `protocol_error` | `ProtocolError: frame_after_final` | Capa de protocolo del harness |
| Box Seal con clave privada incorrecta | `exit 2`, `libsodium_error` | `nacl.exceptions.CryptoError` | libsodium |
| Ed25519 mensaje alterado | `exit 20`, `signature_rejected` | `nacl.exceptions.BadSignatureError` | libsodium/NaCl |
| Ed25519 firma alterada | `exit 20`, `signature_rejected` | `BadSignatureError` | libsodium/NaCl |
| Ed25519 clave pública incorrecta | `exit 20`, `signature_rejected` | `BadSignatureError` | libsodium/NaCl |

Los errores `RuntimeError` de PyNaCl en `crypto_secretstream_xchacha20poly1305_pull`
son instancias de `nacl.exceptions.RuntimeError`, que heredan de
`nacl.exceptions.CryptoError`; se listan así porque ese es el tipo efectivamente
lanzado por el binding de PyNaCl 1.6.2.

Dos observaciones son importantes para el diseño futuro:

1. **Ausencia de `TAG_FINAL`:** un bucle que llame directamente a `pull` de
   libsodium sobre frames válidos sin `TAG_FINAL` descifra todos los frames y
   devuelve `TAG_MESSAGE` como último tag. El helper PHP rechazó el caso solo
   porque el chequeo de protocolo comprueba el tag final; libsodium no lo exige.
2. **Contenido posterior a `TAG_FINAL`:** un frame adicional válido cifrado
   después de `TAG_FINAL` fue descifrado por un bucle Python directo de
   libsodium (`plaintext + extra-after-final`). Tanto el helper PHP como el
   validador Python rechazaron el stream antes de aceptar el contenido extra.
   libsodium no implementa por sí solo la delimitación de EOF ni la regla de que
   `TAG_FINAL` sea el último frame.

Por tanto, el futuro protocolo de Backup Sentinel debe imponer en su capa de
protocolo: longitudes y límites de frame, EOF exacto, exactamente un `TAG_FINAL`
al final, rechazo de frames posteriores, política de tags desconocidos y
versionado/negociación de formato. Estas pruebas no sustituyen esa validación.

## 6. Riesgos residuales y no afirmaciones

- **No es el protocolo definitivo:** no se define ni se implementa el formato
  `.enc`, el manifiesto, el KeyEnvelope, la firma del catálogo, la rotación de
  claves, la deduplicación ni la publicación atómica.
- **PHP 8.2 no validado:** el entorno disponible es PHP 8.3.6 Linux; no hay
  evidencia runtime de PHP 8.2 ni de las extensiones/limitaciones de NEUBOX.
- **NEUBOX y producción:** no se contactó el hosting; el despliegue en NEUBOX y
  producción siguen **NO-GO**.
- **API de PyNaCl:** Secretstream de bajo nivel y la ausencia de
  `SecretStream`/helpers detached implican que futuras implementaciones deben
  fijar y probar la versión de PyNaCl y encapsular estas APIs; no se debe
  asumir una API de alto nivel inexistente.
- **Secretos:** las claves de esta prueba eran efímeras y se descartaron; no se
  validó custodia, generación persistente, KMS/HSM, backups de claves ni
  recuperación.

## 7. Referencias

- [Diseño del agente PHP para NEUBOX](../architecture/neubox-php-agent-design.md)
- [Informe 10.3.2.2](../releases/phase-10.3.2.2-report.md)
- [Matriz de pruebas 10.3.2.2](../testing/phase-10.3.2.2-test-matrix.md)
- [Informe 10.3.3.1](../releases/phase-10.3.3.1-report.md)
- [Modelo criptográfico existente](cryptography-model.md)
