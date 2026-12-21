# Informe final — Fase 10.3.1

- Fecha: 2026-12-17
- Base Git: `b9460cc` (`feat: complete database and integral disaster recovery engines`)
- Alcance: **auditoría y diseño técnico exclusivamente**
- Veredicto: **DISEÑO DOCUMENTADO — IMPLEMENTACIÓN NO INICIADA — HOSTING COMPATIBILITY NOT_YET_PILOTED — PRODUCTION NO-GO**
- Restricción: `RESOURCE-HOLD` activo; sin conexiones a NEUBOX, sin credenciales, archivos ni datos reales.

## 1. Resumen ejecutivo

Se completó la Fase 10.3.1 con tres documentos nuevos:

1. [`docs/architecture/neubox-php-agent-design.md`](../architecture/neubox-php-agent-design.md):
   diseño completo del agente remoto PHP CLI, protocolo, manifiesto,
   criptografía, publicación, integración futura, riesgos y plan por subfases.
2. [`docs/testing/phase-10.3.1-test-matrix.md`](../testing/phase-10.3.1-test-matrix.md):
   matriz de pruebas de diseño con estados `pendiente`; ninguna prueba de
   implementación se ha ejecutado.
3. Este informe.

No se modificó código fuente funcional, no se creó el agente PHP, no se alteró
el protocolo pull v1, no se tocó el frontend y no se habilitó ninguna operación
`REAL` en el backend. Los 20 entregables solicitados están trazados en la
sección 0 del documento de diseño.

La recomendación es autorizar una futura **10.3.2** únicamente para implementar
el núcleo PHP en staging privado, sin publicación remota ni conexión a NEUBOX.
La producción continúa **NO-GO**.

## 2. Hallazgos de la auditoría

- La evidencia de campo suministrada para esta fase confirma PHP CLI 8.2.36 en
  `/usr/local/bin/php`, cPanel 138.0 build 40, Apache 2.4.71, MariaDB 11.4.13,
  `mariadb-dump` en `/usr/bin/mariadb-dump`, ZipArchive/OpenSSL/PDO MySQL,
  Cron funcional, `memory_limit=512 MB`, `max_execution_time=0`, FTPS
  explícito pasivo con TLS 1.3 y CA/hostname validados, y respaldos de archivos
  y SQL con restauración local de laboratorio.
- Esta evidencia **no fue reproducida por el repositorio en 10.3.1**: no se
  abrió cPanel, no se usó FTPS real, no se ejecutó PHP 8.2 ni se accedió a
  datos del cliente. Los documentos 10.2 conservan su veredicto histórico.
- `proc_open` está confirmado como no disponible. `exec`, `shell_exec`,
  `system`, `passthru`, `flock`, Sodium y los tokens de API de cPanel no están
  confirmados; el diseño no los asume ni intenta eludir restricciones.
- La cuenta FTP escribe y borra en su directorio asignado y tiene jail en esa
  raíz; las rutas privadas devuelven error 550. El diseño trata el directorio
  FTP como zona **no confiable** y no almacena allí secretos ni archivos claros.
- El agente remoto actual depende de Python/Bash; `backend/README.md` confirma
  operaciones reales deshabilitadas, sin daemon y tick manual. `dispatcher.py`
  rechaza `ExecutionMode.REAL` con `real_operations_disabled`.
- `sentinel_pull/protocol.py` define el flujo v1 con `payload.age`,
  `transfer.json/sig` y `publication.json/sig`; depende de age/Ed25519 y no es
  ejecutable por PHP sin una implementación equivalente. Se propone un
  protocolo nuevo `backup-sentinel-neubox-agent/1` en lugar de fingir paridad.
- No existe registro/ingesta real de agentes: `/api/v1/agents` solo expone
  lectura. La integración con catálogo, API y frontend queda documentada como
  trabajo posterior, manteniendo RBAC, auditoría y `REAL` bloqueado.
- La lección de integridad de los ensayos SQL se incorpora al diseño: cada
  respaldo debe tener identidad única inmutable y manifiesto autenticado propio;
  nunca se asocia un checksum antiguo a un archivo sobrescrito.

## 3. Decisiones de diseño

- Agente PHP CLI, sin endpoints web ni funciones de proceso; `mariadb-dump` se
  orquesta mediante un wrapper POSIX de dos fases invocado por Cron, no desde
  PHP.
- Cifrado con libsodium `secretstream` XChaCha20-Poly1305 y protección de
  claves con `crypto_box_seal`; firma Ed25519 detached con dominio propio. Si
  Sodium falta, se bloquea la publicación y no hay fallback a texto claro ni a
  criptografía improvisada.
- Manifiesto JSON canónico versionado con identidad `site_id`/`source_id`/
  `agent_id`, `backup_id`, secuencia, artefactos, cifrado, firma, restauración y
  avisos. El manifiesto firmado es el último marcador de publicación.
- Publicación desde staging privado; sin afirmar atomicidad `renameat2` ni
  reserva `posix-fallocate` que PHP estándar no ofrece. Retención remota no se
  implementa en 10.3.2–10.3.4.
- Módulo local futuro `sentinel_neubox/` para verificar firma/hash, anti-replay,
  descifrar y registrar en catálogo; se apoya en patrones existentes sin
  modificar el protocolo v1.
- SQL con cobertura explícita de tablas, vistas, triggers, rutinas y eventos:
  si faltan privilegios u objetos, se falla; no se omiten silenciosamente.

## 4. Estado Git antes y después

| Momento | Estado |
|---|---|
| Antes | `main`, `HEAD=b9460cc`; artefactos de 10.1/10.2 sin trackear; sin cambios funcionales de 10.3.1 |
| Después | Mismo `HEAD`; tres documentos nuevos sin trackear; sin modificación de archivos existentes |
| Commit / push | No realizados |
| `git diff --stat` | Sin salida (no hay cambios en archivos trackeados) |
| `git diff --check` | Sin salida |

Los documentos históricos de 10.1/10.2, `agent/bin/neubox-diagnose.php`,
`scripts/neubox_ftps_check.py`, `tests/test_phase102_hosting_tools.py`,
`typescript` y `frontend/tsconfig.tsbuildinfo` siguen sin trackear y no se
modificaron.

## 5. Archivos inspeccionados y creados

Inspeccionados (lectura/auditoría):

- Repositorio y estado: raíz del repo, `README.md`, `backend/README.md`,
  `git status`, `git log`, `git diff --stat`, `git diff --check`,
  `.lab/phase21/RESOURCE-HOLD`.
- Documentación: `docs/architecture/agent-design.md`,
  `docs/architecture/backup-format.md`,
  `docs/architecture/local-first-architecture.md`,
  `docs/architecture/pull-transfer-protocol.md`,
  `docs/architecture/central-management-api.md`,
  `docs/architecture/neubox-runtime-profile.md`,
  `docs/architecture/neubox-compatibility.md`,
  `docs/architecture/neubox-dependency-matrix.md`,
  `docs/architecture/neubox-integration.md`,
  `docs/security/cryptography-model.md`, `docs/security/key-management.md`,
  `docs/releases/phase-10.2-report.md`,
  `docs/releases/phase-10.2-compatibility-report.md`,
  `docs/releases/phase-10.3-adaptation-plan.md` y el árbol de `docs/`.
- Agente y transporte: `agent/bin/neubox-diagnose.php`,
  `agent/lib/sentinel.py`, `agent/config/config.json.example`,
  `sentinel_pull/protocol.py`, `sentinel_pull/worker.py`,
  `sentinel_pull/repository.py`, `sentinel_pull/publisher.py`,
  `sentinel_pull/signatures.py`, `sentinel_remote/common.py`,
  `sentinel_remote/crypto.py`, `sentinel_core/durable.py`.
- Backend: `backend/README.md`, `backend/app/models/entities.py`,
  `backend/app/models/enums.py`, `backend/app/security/rbac.py`,
  `backend/app/services/dispatcher.py`, `backend/app/services/queue.py`,
  `backend/app/services/scheduler.py`, `backend/app/services/catalog.py`,
  `backend/app/services/audit.py`, `backend/app/services/security.py`,
  listado/estructura de `backend/app/api/v1/`, `backend/app/schemas/`,
  `backend/app/lab/` y `backend/tests/`.
- Frontend: `frontend/src/api/index.ts`, `frontend/src/api/client.ts`,
  `frontend/src/types/api.ts`, `frontend/src/app/ApiModeProvider.tsx` y
  listado de `frontend/src/components/`, `frontend/src/features/` y
  `frontend/tests/`.
- Pruebas y evidencias: estructura de `tests/`, `backend/tests/`,
  `frontend/tests/`; resultados 10.2 registrados en
  `docs/releases/phase-10.2-report.md`; `requirements-local.txt`,
  `requirements-local.lock` y estado de importaciones del `.lab/venv`.

Creados (solo documentación, sin trackear):

- `docs/architecture/neubox-php-agent-design.md`
- `docs/testing/phase-10.3.1-test-matrix.md`
- `docs/releases/phase-10.3.1-report.md`

No se creó `agent/php/` ni ningún archivo funcional.

## 6. Pruebas y verificaciones ejecutadas

No se ejecutaron pruebas de implementación porque no hay implementación PHP de
10.3.1. No se ejecutó pytest, PHP lint de agente ni pruebas de carga. Las
verificaciones realizadas fueron documentales y de estado:

| Verificación | Resultado |
|---|---|
| `git status --short` | Confirma solo archivos sin trackear; sin cambios en tracked |
| `git diff --stat` | Sin salida |
| `git diff --check` | Sin salida; sin errores de espacios en tracked |
| Comprobación de enlaces relativos de los documentos nuevos | **0 enlaces roto(s)**: 15 en diseño, 1 en matriz y 8 en informe |
| `test -f .lab/phase21/RESOURCE-HOLD` | Presente / activo |
| `pgrep -a mariadbd` y `pgrep -a mysqld` | Sin proceso de MariaDB detectado en la comprobación |
| `find agent/php` | No creado |
| Conteo de líneas de documentos nuevos | Diseño 1170, matriz 195, informe 215; no es una métrica de calidad |

La matriz de 10.3.1 queda como contrato de pruebas futuras; cada caso deberá
registrar evidencia y estado en 10.3.2–10.3.4.

## 7. Riesgos y capacidades pendientes

Riesgos bloqueantes o altos documentados en la sección 19 del diseño:

- Sodium/AEAD sin confirmar en PHP 8.2 de NEUBOX (R-01).
- Wrapper shell/Cron y permisos reales de `mariadb-dump` sin probar en el
  agente nuevo (R-02).
- Cobertura de vistas, triggers, rutinas y eventos con privilegios limitados
  (R-03).
- Ausencia de `flock`, `posix-fallocate` y `renameat2` en PHP estándar; cuota y
  atomicidad no demostradas (R-04, R-05, R-06).
- Sin libsodium/PyNaCl local para interop PHP↔Python (R-07).
- Cuenta FTP con escritura/borrado: disponibilidad no garantizada (R-08).
- Sin ingesta real en el backend ni restauración/RTO/RPO de producción
  (R-09, R-11).

Ninguno de estos riesgos se declara mitigado en producción por este diseño.

## 8. Confirmaciones de restricciones

- `RESOURCE-HOLD` presente y activo; no se eliminó ni modificó.
- Docker no se inició ni se usó.
- MariaDB no se inició; no se ejecutaron restauraciones ni se tocaron datos
  privados.
- Frontend sin cambios; no se modificó apariencia ni componentes visuales.
- No se contactó NEUBOX, no se abrió cPanel, no se usó FTPS real y no se usaron
  credenciales, archivos, bases ni respaldos reales.
- No se instalaron dependencias ni paquetes del sistema.
- No se creó commit ni push.
- Producción: **NO-GO**.

## 9. Recomendación para la siguiente fase

Solicitar autorización expresa para **10.3.2 (núcleo PHP)** con alcance acotado:
CLI, configuración/secretos, capability probe, lock, captura ZIP y wrapper SQL
en staging privado, sin publicar en FTP, sin conectar a NEUBOX y sin modificar
el backend. Antes de 10.3.3 deben resolverse los gates de Sodium y de
interoperabilidad local. Cualquier piloto real en NEUBOX requiere autorización
separada, cuota/ventana medidas, claves reales fuera de Git y una matriz de
campo propia.

## Referencias

- [Diseño del agente PHP](../architecture/neubox-php-agent-design.md)
- [Matriz de pruebas 10.3.1](../testing/phase-10.3.1-test-matrix.md)
- [Plan 10.3 histórico](phase-10.3-adaptation-plan.md)
- [Informe final 10.2](phase-10.2-report.md)
- [Informe de compatibilidad 10.2](phase-10.2-compatibility-report.md)
- [Matriz de dependencias NEUBOX](../architecture/neubox-dependency-matrix.md)
