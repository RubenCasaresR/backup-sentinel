# Informe final — Fase 10.3.3.1

- Fecha: 2026-12-17
- Base Git: `b9460cc2f0b3220bf4801f3c69e5c1e9c3bc11ac` (`main`)
- Alcance: auditoría precommit y validación aislada de interoperabilidad PHP-Sodium ↔ Python-PyNaCl
- Restricción: `RESOURCE-HOLD` activo; sin NEUBOX, PHP 8.2, MariaDB, Docker, datos reales ni claves persistentes
- Estado: **CRYPTO PRIMITIVE INTEROPERABILITY — PASS; GIT CHECKPOINT — READY FOR REVIEW; PHP 8.2 RUNTIME COMPATIBILITY — PENDING; NEUBOX DEPLOYMENT — NO-GO; PRODUCTION — NO-GO**

## 1. Resumen ejecutivo

Se completó el preflight del host, la auditoría de los 63 artefactos no
trackeados existentes, la prueba experimental de interoperabilidad entre PHP
Sodium y Python PyNaCl y la revisión de la política de hardlinks. La validación
criptográfica ejecutó **30 comprobaciones: 30 aprobadas, 0 fallidas**, en ambas
direcciones para Secretstream, Box Seal y Ed25519, incluyendo los rechazos
negativos requeridos.

No se modificó código, configuración, pruebas, dependencias, lockfiles ni
documentación histórica. Los únicos archivos permanentes nuevos son este informe
y `docs/security/phase-10.3.3.1-crypto-interoperability.md`. Los scripts y
resultados temporales del harness se eliminaron. No se creó commit, no se hizo
staging efectivo y no se inició el protocolo criptográfico definitivo.

## 2. Objetivo y alcance

La fase tenía dos objetivos acotados:

1. Auditar los artefactos candidatos a un futuro checkpoint Git: contenido real,
   secretos, archivos generados, dependencias y necesidad de los documentos
   históricos de 10.1/10.2.
2. Validar de forma aislada y experimental la interoperabilidad de primitivas
   entre PHP Sodium y Python PyNaCl, sin implementar el protocolo de publicación
   definitivo.

Se incluyó la evaluación documental de la política de hardlinks y la propuesta
de registro de PyNaCl. No se implementó cifrado de paquetes, firma de catálogo,
manifiesto publicable, KeyEnvelope, `ready/`, publicación FTPS ni retención
remota.

## 3. Restricciones respetadas

- `RESOURCE-HOLD` presente y activo; no se eliminó ni modificó.
- No se inició Docker ni Docker Desktop; MariaDB permaneció detenido y no se
  detectó proceso MariaDB/mysqld; no se usó XAMPP.
- No se contactó NEUBOX, no se abrió cPanel, no se usó FTPS real y no se usaron
  credenciales, archivos, bases de datos, respaldos ni datos reales de clientes.
- No se instalaron ni actualizaron paquetes; PyNaCl 1.6.2 ya estaba en
  `.lab/venv`. No se usó sudo ni se modificó configuración global.
- No se modificaron `frontend/`, `backend/`, `sentinel_pull/`, protocolo v1,
  `ExecutionMode.REAL`, `agent/php/`, pruebas ni documentos existentes.
- No se escribió en `ready/`, no se publicó nada, no se generó cifrado de
  producción ni firma de producción.
- No se ejecutaron commits, push, `git add .`, `git add -A`, `git add -f` ni
  operaciones Git destructivas. Solo se realizó una comprobación
  `git add --dry-run` después de la auditoría.
- No se ejecutaron benchmarks ni pruebas de carga.
- Los scripts, claves, resultados y archivos temporales de esta fase se
  mantuvieron fuera del repositorio y se eliminaron al finalizar.

## 4. Preflight del entorno y versiones criptográficas

Comando de preflight ejecutado con el Python del venv local; el script temporal
se eliminó después:

```text
PHP: /usr/bin/php, 8.3.6 CLI NTS, Linux, extensiones sodium y posix cargadas
libsodium PHP: 1.0.18
Python: 3.12.3 CPython
PyNaCl: 1.6.2; pip check: No broken requirements found.
MariaDB: sin procesos detectados
```

PHP dispone de todas las funciones requeridas para Secretstream, Box Seal y
Ed25519, incluidas `sodium_crypto_sign_detached` y
`sodium_crypto_sign_verify_detached`. Las constantes de tamaños observadas son
las esperadas: clave Secretstream 32, header 24, overhead AEAD 17, Box Seal 48,
clave pública Ed25519 32 y firma 64.

En PyNaCl 1.6.2 no existe `nacl.secret.SecretStream` ni helpers
`crypto_sign_detached`/`crypto_sign_verify_detached` en `nacl.bindings`. Se usó
la API de bajo nivel `nacl.bindings.crypto_secretstream_xchacha20poly1305_*`
para Secretstream y la API documentada `nacl.signing.SigningKey`/`VerifyKey`
para Ed25519 detached. Box Seal está expuesto en `nacl.bindings`. El detalle
está en `docs/security/phase-10.3.3.1-crypto-interoperability.md`.

El host disponible es PHP 8.3.6 Linux, no PHP 8.2; por tanto el preflight no
acredita compatibilidad runtime con PHP 8.2 ni con NEUBOX.

## 5. Metodología experimental y manejo de claves

Se usaron un helper PHP y un runner Python temporales en `/tmp`. Las claves
efímeras se generaron en memoria y circularon únicamente por `stdin`/`stdout`
del proceso hijo. El único argumento de `argv` fue el nombre de la operación; no
se usaron claves en `argv`, variables de entorno, archivos del repositorio ni
logs, y los resultados no imprimieron material criptográfico. El entorno del
proceso PHP se limitó a `PATH` y `LANG`.

Secretstream usó un framing exclusivo de prueba: header de 24 bytes seguido de
frames `uint32_be` + ciphertext, AAD de prueba no vacío, bloques de 1024 bytes y
`TAG_FINAL` únicamente en el último frame. El plaintext sintético fue de 4364
bytes en 5 frames. El descifrador de prueba aplicó comprobaciones explícitas de
framing, truncamiento, tag final y contenido extra. Box Seal usó un mensaje
sintético de 50 bytes y claves X25519 efímeras de 32 bytes. Ed25519 usó una
semilla efímera de 32 bytes y un mensaje sintético de 38 bytes, con firmas
separadas de 64 bytes y claves públicas raw de 32 bytes.

Estas convenciones no constituyen el formato de publicación de Backup Sentinel;
solo permiten comparar interoperabilidad de primitivas y documentar qué capa
detecta cada fallo.

## 6. Resultados de interoperabilidad

| Primitiva | Resultado PHP → Python | Resultado Python → PHP |
|---|---|---|
| Secretstream XChaCha20-Poly1305 | PASS: 5 frames, 4364 bytes exactos, último tag `TAG_FINAL` | PASS: 4364 bytes exactos, `exit 0` |
| Box Seal X25519 | PASS: mensaje de 50 bytes recuperado exacto; sellado de 98 bytes | PASS: mensaje de 50 bytes recuperado exacto; sellado de 98 bytes |
| Ed25519 detached | PASS: firma de 64 bytes verificada por Python | PASS: firma de 64 bytes aceptada por PHP, `exit 0` |

Resumen del runner: **30 comprobaciones, 30 PASS, 0 FAIL**. Secretstream produjo
un wire de 4493 bytes en ambas direcciones. La prueba de igualdad se aplicó al
plaintext descifrado; el ciphertext de Secretstream es aleatorio y no se espera
idéntico entre ejecuciones. No se persiguieron claves ni se incluyó material
criptográfico en este informe.

## 7. Pruebas negativas y separación libsodium/protocolo

| Caso negativo | PHP | Python | Capa que detecta |
|---|---|---|---|
| Secretstream ciphertext alterado | `exit 2`, `libsodium_error` | `nacl.exceptions.RuntimeError` en `pull` | Autenticación libsodium |
| Secretstream header alterado | `exit 2`, `libsodium_error` | `RuntimeError` en `pull` | Autenticación libsodium |
| Secretstream clave incorrecta | `exit 2`, `libsodium_error` | `RuntimeError` en `pull` | Autenticación libsodium |
| Secretstream AAD incorrecto | `exit 2`, `libsodium_error` | `RuntimeError` en `pull` | Autenticación libsodium |
| Secretstream frame truncado | `exit 3`, `protocol_error` | `ProtocolError: truncated_frame_ciphertext` | Framing/EOF del harness |
| Secretstream sin `TAG_FINAL` | `exit 3`, `protocol_error` | `ProtocolError: missing_final` | Capa de protocolo del harness |
| Secretstream con frame posterior a `TAG_FINAL` | `exit 3`, `protocol_error` | `ProtocolError: frame_after_final` | Capa de protocolo del harness |
| Box Seal con clave privada incorrecta | `exit 2`, `libsodium_error` | `nacl.exceptions.CryptoError` | libsodium |
| Ed25519 mensaje alterado | `exit 20`, `signature_rejected` | `nacl.exceptions.BadSignatureError` | libsodium/NaCl |
| Ed25519 firma alterada | `exit 20`, `signature_rejected` | `BadSignatureError` | libsodium/NaCl |
| Ed25519 clave pública incorrecta | `exit 20`, `signature_rejected` | `BadSignatureError` | libsodium/NaCl |

`nacl.exceptions.RuntimeError` hereda de `nacl.exceptions.CryptoError`; ese es el
tipo concreto lanzado por el binding de Secretstream de PyNaCl 1.6.2.

Hallazgo relevante: libsodium **no** impone por sí solo que el último frame sea
`TAG_FINAL` ni que no exista contenido posterior. En el harness, un bucle Python
directo de libsodium descifró frames válidos sin `TAG_FINAL` y un frame adicional
válido posterior a `TAG_FINAL`, mientras las capas de protocolo del helper PHP y
del validador Python rechazaron ambos casos con `exit 3`/`ProtocolError`. El
futuro protocolo deberá comprobar explícitamente EOF, delimitación de frames,
presencia de `TAG_FINAL` al final y rechazo de contenido posterior.

## 8. Límites de la validación

- **No implementa el protocolo definitivo:** no hay formato `.enc`, manifiesto,
  KeyEnvelope, firma de catálogo, publicación FTPS, `ready/` ni retención.
- **No valida PHP 8.2:** el entorno es PHP 8.3.6 Linux. La compatibilidad runtime
  con PHP 8.2 sigue **PENDING**.
- **No valida NEUBOX:** sin acceso, cPanel, Cron real, cuotas, extensiones ni
  permisos del hosting. El despliegue en NEUBOX sigue **NO-GO**.
- **No valida custodia de claves:** las claves eran efímeras; no se probaron
  generación persistente, KMS/HSM, backup/restauración de claves ni rotación.
- **No equivale a pentest ni certificación:** es una prueba funcional aislada de
  interoperabilidad de primitivas con versiones concretas.
- **No cambia `SourcePlanner`:** la política de hardlinks se evaluó únicamente a
  nivel documental.

## 9. Revisión de la política de hardlinks

No se modificó código. El comportamiento actual de `SourcePlanner` es:

- Un hardlink es un archivo regular (`is_file` verdadero); no se rechaza como
  symlink ni como archivo especial.
- Cada ruta se añade al plan con `lstat` (`size`, `mtime`, `ctime`, `ino`), se
  archiva como copia independiente en el ZIP y se registra en el índice con su
  propio SHA-256.
- No se comprueba `nlink`, no se deduplica por inodo y no se detecta un enlace
  duro con destino externo a la raíz permitida. La prueba
  `test_hardlinks_follow_documented_regular_file_policy` fija actualmente este
  comportamiento: 5 archivos, dos entradas en ZIP y mismo SHA-256.

Evaluación:

- **Beneficios de rechazar `nlink > 1` por defecto:** impide capturar
  silenciosamente contenido de un inodo enlazado desde fuera de las raíces
  permitidas (por ejemplo, un archivo privado/configuración enlazado dentro de
  `public_html`); evita duplicaciones no previstas, consumo de cuota, confusión
  en `max_files`/`max_total_bytes` y restauraciones sin relación de enlace;
  mantiene un comportamiento fail-closed más simple y coherente con el rechazo
  de symlinks.
- **Falsos positivos:** sitios con hardlinks legítimos internos (árboles de
  despliegue, assets deduplicados, snapshots, herramientas de empaquetado o
  cPanel) fallarían la captura. Si se necesita compatibilidad, haría falta una
  política opt-in explícita o que el sitio reemplace esos hardlinks por copias
  independientes antes del respaldo.
- **Limitaciones:** PHP/POSIX expone `nlink` e `ino`, pero no una forma portátil
  de obtener el destino de un hardlink; un archivo con `nlink > 1` no permite
  distinguir por sí solo si el otro enlace está dentro, fuera, en un directorio
  excluido o en otro montaje. Existe una ventana TOCTOU entre la comprobación y
  la lectura; el control de `stat`/hash antes y después ya detecta cambios, pero
  no elimina toda carrera. La comprobación tampoco preserva relaciones de enlace
  al restaurar.
- **Impacto legítimo:** un rechazo por defecto puede interrumpir respaldos de
  sitios que usan hardlinks legítimos; el coste se mitiga con diagnóstico
  previo, exclusión/traslado de snapshots fuera de `source_root` o una política
  opt-in documentada, no con una aceptación silenciosa.

Recomendación: **rechazar por defecto los archivos regulares con `nlink > 1`**
con un código sanitizado específico (por ejemplo `hardlink_rejected`) y tratar
la captura independiente como compatibilidad opt-in solo si se documenta y se
prueba el impacto en cuota, conteo y restauración. No se recomienda mantener el
comportamiento actual como política de seguridad por defecto.

Pruebas necesarias antes de cambiar la política: archivo regular `nlink=1`
aceptado; hardlink interno rechazado por defecto; hardlink desde un archivo
privado/configuración rechazado; hardlink cuyo otro enlace está fuera de la raíz
o en un directorio excluido rechazado; hardlink cambiado entre plan y captura
detectado como cambio/rechazo; actualización de
`test_hardlinks_follow_documented_regular_file_policy`; si se implementa opt-in,
verificar copias independientes con mismo hash sin superar límites; y pruebas
nativas Linux con `os.link` y limpieza de fixtures temporales. Cualquier cambio
requiere una fase y autorización separadas.

## 10. Auditoría de archivos candidatos y secretos

Antes de crear estos dos documentos se auditaron **63 archivos no trackeados**:
34 bajo `agent/php/` (código, configuración de ejemplo, wrapper y pruebas PHP),
1 diagnóstico PHP de 10.2, 18 documentos, 8 scripts/pruebas Python y 2 generados.
Todos son texto UTF-8, sin symlinks; el wrapper `run-cron.sh` es el único con
modo `0700` y el resto `0644`. Los archivos de 10.1/10.2 se inspeccionaron y se
conservan como evidencia histórica; no contienen credenciales ni datos reales,
solo marcadores como `/home/example/...` o `/home/USUARIO/...` y referencias
documentales a `.lab/`.

Se buscaron marcadores de clave privada, certificados, tokens AWS/GitHub, JWT,
Bearer, URLs con credenciales, asignaciones de contraseña/secreto, rutas home
absolutas, referencias `.lab`, correos, cadenas base64/hex largas y marcadores
de tareas pendientes. No aparecieron hallazgos de secretos, credenciales,
correos ni marcadores de trabajo pendiente. Las únicas coincidencias fueron:

- 12 rutas home absolutas: ejemplos sintéticos en `agent.example.json`
  (`/home/example/...`), documentación con `/home/USUARIO/...` y descripciones
  de pruebas; no son rutas de producción ni secretos.
- 14 referencias `.lab/`: rutas documentales de comandos/evidencia locals, no
  archivos de claves ni credenciales.
- 7 coincidencias base64-like y 2 hex largas: rutas de código, SHA de commits y
  hashes sintéticos de manifiesto; no material criptográfico.

Tras crear los dos documentos nuevos se repitió el escaneo sobre 65 archivos no
trackeados; los nuevos solo añadieron referencias documentales esperadas a
`.lab/`, rutas de ejemplo y nombres de archivo. No aparecieron secretos,
credenciales, correos ni bloques de clave.

Los dos archivos generados se excluyen del checkpoint:

- `typescript`: 156 bytes, transcripción de `script(1)` del 2026-12-09 con una
  ejecución vacía de `echo`; sin valor funcional.
- `frontend/tsconfig.tsbuildinfo`: caché generado de TypeScript; no es fuente.

La auditoría se repitió después de crear estos dos documentos para confirmar que
solo añaden referencias documentales locales esperadas y ningún secreto. No se
puede garantizar ausencia absoluta de secretos con patrones; la conclusión se
limita a las categorías y archivos revisados.

Nota de permisos: Git no conserva el modo POSIX `0700` ni la propiedad del
usuario. Aunque `run-cron.sh` esté en `0700` en el árbol de trabajo, tras un
checkout o despliegue debe verificarse propietario y modo (`0700` para el
wrapper, `0600` para configuración/secretos y `0700` para directorios privados)
antes de ejecutarlo.

## 11. Propuesta de dependencias Python

Estado observado, sin modificar archivos:

- `requirements-local.txt` declara `pyftpdlib>=2,<3`, `pyOpenSSL>=26,<27` y
  `cryptography>=50,<51`.
- `requirements-local.lock` no contiene PyNaCl; incluye `cffi==2.1.1`,
  `cryptography==50.0.2`, `pip==26.3`, `pyasynchat==1.0.5`,
  `pyasyncore==1.0.5`, `pycparser==3.12`, `pyftpdlib==2.2.0`,
  `pyopenssl==26.5.1` y `typing-extensions==4.16.0`.
- `scripts/lock_local.py` calcula el cierre desde las raíces
  `('pyftpdlib','pyOpenSSL','cryptography','pip')`.
- `scripts/bootstrap_local.py` instala `requirements-local.txt` y guarda un
  freeze completo en `.lab/phase21/requirements-resolved.txt`.
- El venv contiene PyNaCl 1.6.2, pero también paquetes adicionales no incluidos
  en el lock (por ejemplo SQLAlchemy, alembic, httpx y argon2-cffi); no se tocó
  el entorno.

Propuesta para una autorización posterior:

1. Añadir `PyNaCl>=1.6,<2` a `requirements-local.txt` (PyNaCl es una dependencia
   local de validación criptográfica, no del hosting remoto).
2. Añadir `PyNaCl` a las raíces de `scripts/lock_local.py` y regenerar
   `requirements-local.lock`; se espera fijar `pynacl==1.6.2` y conservar
   `cffi`/`pycparser` ya presentes. Revisar el diff del lock antes de aceptarlo.
3. No es necesario cambiar `scripts/bootstrap_local.py`, que ya instala el
   archivo de requisitos local.
4. Si se prefiere aislar la herramienta criptográfica del runtime FTPS, podría
   crearse un archivo de requisitos separado, pero introduce una convención
   nueva; no se recomienda sin autorización expresa.

No se modificaron `requirements-local.txt`, `requirements-local.lock`,
`scripts/lock_local.py` ni `scripts/bootstrap_local.py`.

## 12. Propuesta de checkpoint Git

El checkpoint propuesto incluye los 63 archivos reales (61 candidatos previos
más los dos documentos nuevos) y excluye únicamente los dos generados. Los
artefactos 10.1/10.2 se incluyen porque los informes y el diseño de 10.3 los
enlazan y porque `agent/bin/neubox-diagnose.php`,
`scripts/neubox_ftps_check.py` y `tests/test_phase102_hosting_tools.py` forman
la evidencia ejecutable del baseline 10.2. `pilot-cpanel-runbook.md` es un
documento histórico con marcadores y sin datos/credenciales; si la política
trata el nombre del piloto como sensible, debe deferirse explícitamente antes
de añadirlo.

Comando selectivo propuesto (solo debe ejecutarse tras revisión y autorización):

```bash
git add -- \
  agent/bin/neubox-diagnose.php \
  agent/php \
  docs/architecture/neubox-dependency-matrix.md \
  docs/architecture/neubox-integration.md \
  docs/architecture/neubox-php-agent-design.md \
  docs/operations/neubox-compatibility-checklist.md \
  docs/operations/neubox-cpanel-diagnostic-runbook.md \
  docs/operations/pilot-cpanel-runbook.md \
  docs/releases/phase-10.1-readiness.md \
  docs/releases/phase-10.2-compatibility-report.md \
  docs/releases/phase-10.2-report.md \
  docs/releases/phase-10.3-adaptation-plan.md \
  docs/releases/phase-10.3.1-report.md \
  docs/releases/phase-10.3.2-report.md \
  docs/releases/phase-10.3.2.2-report.md \
  docs/releases/phase-10.3.3.1-report.md \
  docs/security/phase-10.2-risk-analysis.md \
  docs/security/phase-10.3.3.1-crypto-interoperability.md \
  docs/testing/phase-10.2-acceptance-criteria.md \
  docs/testing/phase-10.3.1-test-matrix.md \
  docs/testing/phase-10.3.2-test-matrix.md \
  docs/testing/phase-10.3.2.2-test-matrix.md \
  scripts/neubox_ftps_check.py \
  tests/php_native.py \
  tests/test_phase102_hosting_tools.py \
  tests/test_phase1032_php_core.py \
  tests/test_phase1032_php_native.py \
  tests/test_phase1032_php_units.py \
  tests/test_phase1032_wrapper.py \
  tests/test_phase1032_wrapper_native.py
```

Excluidos expresamente: `typescript`, `frontend/tsconfig.tsbuildinfo`, `.lab/`
y cualquier secreto, base, respaldo, clave o archivo de entorno fuera del árbol
versionado. No se usó `git add .` ni `git add -A`.

Mensaje de commit propuesto (no ejecutado):

```text
feat(agent): add NEUBOX PHP agent core and native validation
```

## 13. Verificaciones ejecutadas y reproducibilidad

Comandos y resultados principales (desde WSL Ubuntu 24.04, con el entorno local
ya existente; los scripts temporales se eliminaron después):

```text
# Preflight PHP/Sodium/PyNaCl y ausencia de MariaDB
wsl.exe -d Ubuntu-24.04 -- bash -lc 'cd <repo> && .lab/venv/bin/python /tmp/bs10331_preflight2.py'
Resultado: PHP 8.3.6 CLI NTS Linux, Sodium 1.0.18, posix disponible,
Python 3.12.3, PyNaCl 1.6.2, pip check PASS, MariaDB sin procesos.

# Suite nativa existente (revalidación; sin cambios de código)
wsl.exe -d Ubuntu-24.04 -- bash -lc 'cd <repo> && .lab/venv/bin/python -m pytest tests/test_phase1032_php_core.py tests/test_phase1032_php_units.py tests/test_phase1032_php_native.py tests/test_phase1032_wrapper.py tests/test_phase1032_wrapper_native.py -q'
Resultado: 61 passed in 6.44s.

# Harness criptográfico temporal
wsl.exe -d Ubuntu-24.04 -- bash -lc 'cd <repo> && .lab/venv/bin/python /tmp/bs10331_crypto_runner.py'
Resultado: all_checks_passed=true; total=30; passed=30; failed=0.

# Auditoría de contenido/secretos
wsl.exe -d Ubuntu-24.04 -- bash -lc 'cd <repo> && .lab/venv/bin/python /tmp/bs10331_audit.py'
Resultado: 63 archivos previos auditados; sin secretos; solo falsos positivos
documentados en §10.

# Estado y comprobación no destructiva de staging
git status --short --untracked-files=all
git diff --stat
git diff --cached --name-status
git add --dry-run -- <lista selectiva de §12>
```

La comprobación `git add --dry-run` se ejecutó después de crear estos dos
documentos; confirmó que la lista selectiva añade exactamente los 63 archivos
propuestos y ningún artefacto generado. No modificó el índice. Los archivos
temporales (`/tmp/bs10331_*`) fueron eliminados y no quedó nada fuera de estos
dos documentos nuevos.

## 14. Estado Git y archivos creados/modificados

| Momento | Estado |
|---|---|
| Antes | `main`, `HEAD=b9460cc`; 63 archivos no trackeados (incluidos 2 generados); sin cambios staged; `RESOURCE-HOLD` activo |
| Después | Mismo HEAD; 65 archivos no trackeados (63 candidatos reales + 2 generados); solo 2 documentos nuevos; sin cambios en trackeados; sin staging efectivo; sin commit/push |

Creados (únicos archivos permanentes nuevos):

- `docs/security/phase-10.3.3.1-crypto-interoperability.md`
- `docs/releases/phase-10.3.3.1-report.md` (este informe)

No modificados: código PHP, configuración, wrapper, pruebas, `requirements*`,
`scripts/lock_local.py`, `scripts/bootstrap_local.py`, documentación histórica,
backend, frontend, `sentinel_pull`, `sentinel_remote`, `agent/lib/`, protocolo v1
y `RESOURCE-HOLD`. Los scripts temporales y resultados del harness fueron
eliminados; no se persistieron claves ni fixtures criptográficos.

## 15. Riesgos residuales y bloqueos

- **PHP 8.2 runtime:** no disponible; la compatibilidad runtime sigue
  **PENDING** y no puede inferirse solo de PHP 8.3.6.
- **NEUBOX:** sin evidencia de hosting, Cron, cPanel, cuotas, extensiones reales
  ni permisos; despliegue **NO-GO**.
- **Producción:** **NO-GO**; faltan custodia de claves, formato/protocolo
  definitivo, publicación, restauración real, RTO/RPO y aceptación formal.
- **Dependencias:** PyNaCl no está registrado en `requirements-local.txt/lock`;
  el venv contiene paquetes adicionales fuera del lock. La reproducibilidad de
  la prueba depende de una actualización de dependencias autorizada en una fase
  posterior.
- **Hardlinks:** la política actual sigue sin detectar enlaces externos y el
  test existente fija el comportamiento heredado; cualquier endurecimiento
  requiere cambio de código y pruebas nuevas.
- **API PyNaCl:** Secretstream es de bajo nivel y no existe `SecretStream` de
  alto nivel ni helpers detached en los bindings; futuras implementaciones
  deben encapsular y fijar versiones.
- **Protocolo:** las pruebas no validan el formato cifrado final,
  `ready/`, FTPS, retención ni integración con backend/catálogo.

## 16. Veredictos y recomendación

- **CRYPTO PRIMITIVE INTEROPERABILITY — PASS** (30/30 comprobaciones aisladas)
- **GIT CHECKPOINT — READY FOR REVIEW** (auditoría completa; staging solo
  propuesto, sin commit)
- **PHP 8.2 RUNTIME COMPATIBILITY — PENDING**
- **NEUBOX DEPLOYMENT — NO-GO**
- **PRODUCTION — NO-GO**

Se recomienda revisar este informe y la documentación de seguridad, autorizar
por separado la actualización de dependencias/lock si se desea registrar
PyNaCl, y decidir el checkpoint Git sin incluir los artefactos generados. No se
recomienda implementar el protocolo definitivo ni publicar hasta resolver
PHP 8.2/hosting, custodia de claves y validaciones de restauración.

## 17. Criterios de parada, referencias y confirmación

Criterios de parada cumplidos: solo se creó documentación de esta intervención;
las pruebas requeridas pasaron; no se implementó el protocolo definitivo; no se
usaron secretos reales ni NEUBOX; no se instalaron paquetes; no se modificaron
archivos existentes; no se creó commit, push ni staging efectivo; y
`RESOURCE-HOLD` permanece intacto. La ejecución se detiene aquí a la espera de
autorización expresa para cualquier paso posterior.

Referencias:

- [Interoperabilidad criptográfica PHP-Sodium ↔ Python-PyNaCl](../security/phase-10.3.3.1-crypto-interoperability.md)
- [Diseño del agente PHP para NEUBOX](../architecture/neubox-php-agent-design.md)
- [Informe 10.3.2.2](phase-10.3.2.2-report.md)
- [Matriz de pruebas 10.3.2.2](../testing/phase-10.3.2.2-test-matrix.md)
- [Informe final 10.3.2](phase-10.3.2-report.md)
- [Plan 10.3 histórico](phase-10.3-adaptation-plan.md)
- [Informe final 10.2](phase-10.2-report.md)
