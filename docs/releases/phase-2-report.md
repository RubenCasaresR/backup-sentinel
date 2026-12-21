# Entrega Fase 2 — Secure Remote Transfer Engine 0.2.0

## Veredicto

**NO-GO para considerar aceptada la Fase 2 o pasar a Fase 3.** Se implementó y verificó funcionalmente la capa remota en WSL, pero Docker Desktop está detenido y la integración WSL no está disponible. No se pudo aprobar la regresión original, el aislamiento efectivo de mounts ni la recuperación/benchmark MariaDB actuales. Esos gates no se sustituyen por fixtures ni resultados históricos. Producción: NO-GO.

## Trabajo realizado

- Lectura íntegra y snapshot verificable de 27 archivos de Fase 1, sin commits ni pérdida de evidencia histórica.
- Intento real de los 39 casos originales: 0 PASS, 19 FAIL de infraestructura, 20 BLOCKED. Detalles en [auditoría](../testing/phase-1-regression-review.md).
- Estabilización: fsync/no-replace, estado léxico de DEFINER, límites de paquetes, verificación offline y preservación de históricos en inicialización.
- Perfil compartido y subperfil de transporte, inventario exhaustivo y diagnóstico Bash sin red/credenciales/escrituras.
- age autenticado del paquete completo; firma Ed25519 por agente, claves versionadas y recuperación histórica; identidad privada de recuperación separada.
- Protocolo HMAC/TLS versionado, receptor FastAPI, cuotas, tamaño, replay, sesiones, cancelación, reanudación, idempotencia y confirmación de ciphertext.
- Repositorio cifrado separado por agente/sistema/UUID, publicación durable y reconciliación después de crash.
- Dos identidades y recuperación independiente en Compose; scripts de recuperación SQL/benchmark preparados, no declarados ejecutados.
- Pruebas reales de cURL/HTTPS, age, OpenSSL, SQLite, reinicios/crashes y recuperación de archivos a escala.

Resultados exactos y código de referencia: [informe](../testing/phase-2-test-report.md), [evidencia JSON](../testing/phase-2-evidence.json) y [rendimiento](../testing/performance-report.md). La suite nueva contiene los 38 escenarios obligatorios y diez casos adicionales. Los skips se muestran como BLOCKED.

## Archivos y decisiones

Nuevos módulos `sentinel_core/`, `sentinel_remote/`, `receiver/`, `storage/`; nuevos ejecutables `sentinel-remote` y `neubox-preflight`; herramientas `scripts/bootstrap_phase2.py`, `setup_phase2.py`, `security_review.py`, `phase2_report.py`, benchmarks, fixtures/migración y tests remotos. Se extiende Compose y el Dockerfile sin borrar volúmenes ni reemplazar el núcleo. La lista exacta de archivos nuevos/modificados respecto a la línea base y sus hashes está en la evidencia.

Se usa age en vez de crear criptografía, y Ed25519 separada para autenticar origen. HMAC solo autentica solicitudes. No se da a receiver una identidad age. Se preserva el formato local y se agrega un sobre independiente. Transferencia usa cURL, sin bibliotecas HTTP adicionales en hosting; Python stdlib ya era requisito y reemplaza dependencias extra de transporte con primitivas equivalentes. Captura conserva sus dependencias y controles originales.

SHOW CREATE ROUTINE puede limitarse por base en MariaDB compatible. No se concede globalmente ni se presupone versión de servidor del proveedor. Sin Docker, la prueba real de su efecto en dump/metadatos permanece bloqueada.

## Evidencia de recuperación y rendimiento

Las ejecuciones locales transfirieron ciphertext a una raíz distinta, verificaron firma/hash, descifraron con identidad separada y restauraron archivos con el motor existente, comparando contenido. El caso de 1 GiB utilizó datos mixtos, no un archivo vacío altamente comprimible. Se registran tamaño original/comprimido/cifrado, tiempos de creación/cifrado/transporte/verificación/descifrado/restauración, RSS máximo por proceso y bytes del conjunto de trabajo.

No se presenta una recuperación SQL sintética como una restauración MariaDB exitosa. Los escenarios de SQL remoto y ausencia del origen están programados contra el laboratorio real y se clasifican BLOCKED. La pérdida de la plataforma central se resuelve operativamente con copias offline de identidades históricas y públicas fijadas, no mediante una contraseña recuperable en la misma plataforma.

## Defectos y revisiones

Se corrigieron publicación no durable, normalización de literales SQL, permisos excesivos de rutinas en init, bootstrap del PATH de herramientas privadas, estado local que podía alterarse sin adquirir lock, reserva de temporales concurrentes y reconciliación de fsync posterior al rename. Se evitó preexec_fn en procesos multihilo, aplicando límites en un ejecutable Python nuevo antes de exec age. Se deshabilitan defaults de MariaDB/cURL en el diagnóstico pasivo para no leer secretos implícitos.

pip-audit detectó 14 entradas de advisories (con IDs repetidos) en cryptography 49.0.0 y pip 24.0. Se actualizaron a 50.0.2 y 26.3 y se repitió la auditoría sin avisos conocidos. El benchmark se repitió tras actualizar, reutilizando **solo en lectura** los archivos de origen y conservando los históricos previos. Bandit no se silenció: sus avisos de subprocess/SQL se conservan con triage; no hay findings HIGH, pero no es un escaneo limpio.

## Riesgos y bloqueos pendientes

1. Docker/WSL: restaurar disponibilidad por el operador, ejecutar migración y regresión original, levantar/inspeccionar nuevos servicios y repetir gates SQL/benchmark completos.
2. Compatibilidad NEUBOX UNVERIFIED: Python, age, jq, util-linux, cliente MariaDB, OpenSSL/Ed25519, features cURL, syscalls y cuota. Ninguna conexión real fue realizada.
3. Presupuesto de captura en un hosting casi lleno: no se implementa streaming directo captura→cifrado→red ni se conoce la cuota efectiva. El motor no borra fuentes para hacer espacio.
4. Sin otra región/fallo físico, retención, WORM/Object Lock, HSM, copias externas reales de claves o ensayo de pérdida eléctrica. Esta simulación no es inmutabilidad empresarial.
5. La firma no garantiza calidad del origen; un agente comprometido puede firmar datos malos. El SQL sigue siendo código y requiere destino aislado.
6. No hay snapshot simultáneo web/BD ni prueba de grandes inventarios SQL; RSS informado no equivale a consumo agregado de todos los procesos.
7. Servicio receptor pequeño, con límites globales, sin HA ni equidad distribuida de recursos entre agentes. Limpieza de huérfanos requiere revisión manual y no elimina históricos.

## Operación y siguiente paso

El [README](../../README.md) incluye preparación, comandos Docker, seal/send/status/cancel, recuperación offline y repetición de pruebas. Los comandos futuros no se ejecutaron contra producción. No iniciar Fase 3 hasta cerrar los gates pendientes de Fase 2. Después, priorizar pruebas de fallo de almacenamiento, custodia offline efectiva, límites de inventarios y decisión Restic/S3/deduplicación antes de una API administrativa.

Rama main sin commits; archivos sin seguimiento y cambios respecto al snapshot documentados. No se hizo commit, push, sudo, prune, cambio global de Docker/Git ni operación empresarial. Los servicios locales de test se detienen al terminar; los datos y fuentes ficticias se conservan dentro del proyecto.
