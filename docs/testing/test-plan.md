# Plan de pruebas — Fase 1

## Reproducción

Seguir inicio rápido del README y ejecutar `python3 tests/run.py`, luego `python3 scripts/report.py`. La suite usa solo el proyecto fijo `backup-sentinel-lab`. Requiere Docker disponible, usuario 1000 y laboratorio saludable. Datos exclusivamente ficticios.

`tests/run.py` concentra categorías unitarias/de contrato, integración, seguridad y recuperación en una única suite para compartir un fixture real. No se crean directorios vacíos. Cada caso ejecuta operaciones reales o inspecciona los artefactos realmente generados, no mocks del respaldo exitoso. Los casos de fallo de procesos sustituyen binarios únicamente en el PATH de esa ejecución, fuera del código del motor. El tmpfs del agente es noexec; los wrappers de prueba se ubican en el volumen privado, no se relaja esa protección.

## Matriz y oráculos

| IDs | Categoría | Oráculo |
|---|---|---|
| 1–3 | Dependencias/configuración | Doctor exitoso, PATH incompleto con código 10, config inválida con 11 |
| 4–9 | Archivos | Tar real, bytes esperados de binarios, ocultos, especiales y cache excluido |
| 10–11 | Seguridad de origen | Raíz no autorizada y symlink externo rechazados |
| 12–14 | Integridad | JSON esperado, hashes/CRC, corrupción rechazada con 30 |
| 15–18 | Fallos de preflight | Origen ausente, contraseña incorrecta, servicio detenido, permisos denegados |
| 19–21 | Fallos de ejecución | Productor falla, SIGTERM termina grupo y conserva failure.json, lock ocupado rechaza |
| 22 | Preservación | Nuevo UUID y manifiesto anterior idéntico/verificable |
| 23–26 | Recuperación | Bytes/permisos contra tar, bytes contra origen, inventarios iguales, FK sin huérfanos, consultas de vista/procedimiento iguales, trigger ejecutado dentro de rollback, FK inválida rechazada |
| 27–30 | Seguridad de recuperación | Paquetes maliciosos con hashes recalculados, origen/destino no autorizado, búsqueda de contraseñas/tokens en logs y manifests, parciales rechazados |
| 31 | Integral | Nuevo backup, verify, restore y comparación SQL/objetos |
| 32–33 | Estático | ShellCheck y bash -n sobre la CLI Bash |
| 34–39 | Adicionales | MyISAM rechazado, secreto 0644 rechazado, fallo de dump en pipeline, escape indirecto, comando local SQL no ejecutado, recuperación con origen/credenciales ausentes |

Las pruebas de objetos verifican un evento DISABLED y scheduler OFF; no se habilita el programador ni se ejecuta el evento. La validación de eventos es estructural/estado. Los triggers sí se ejercitan en una transacción revertida. La verificación del core compara registros por hashes y FK por anti-joins; los tests también consultan ambos servidores directamente.

## Estados

- **PASS**: operación y oráculo ejecutados satisfactoriamente.
- **FAIL**: fallo real o discrepancia; conserva causa, exige corrección.
- **BLOCKED**: requisito previo de backup/restauración faltante. No se contabiliza como PASS. Un fallo operativo fuera del alcance autorizado se documenta sin ampliar permisos.

`tests/run.py` termina con código no cero si existe FAIL/BLOCKED. Escribe `.lab/test-results.json`. `scripts/report.py` genera informe y evidencia a partir de esa ejecución y consulta versiones/estado del mismo laboratorio; no transforma fallos en éxitos. La versión final publicada registra 39 pruebas. No hay pruebas de proveedor/cloud: son pendientes de otra fase y están bloqueadas por alcance, no forman parte del total de pruebas locales.

## Efectos controlados y limpieza

Se detiene `source-db` para probar fallo de conexión y se reinicia en finally. Los casos MyISAM y enlaces peligrosos se limpian en finally. Se resetea el esquema de la instancia de recuperación antes de importar. Se conservan respaldos anteriores, parciales y publicaciones alteradas de pruebas de seguridad, identificadas con prefijo `security-`; no deben considerarse respaldos de confianza. La última prueba deja una recuperación válida y scheduler OFF. Los artefactos de prueba permanecen en volúmenes locales, nunca en Git.

## Alcance no medido

Rendimiento empresarial, fallos físicos de disco, agotamiento de cuota real, pérdida eléctrica, concurrencia de DDL/DML de aplicación, compatibilidad NEUBOX, transferencias SCP/HTTPS, retención e inmutabilidad. No se extrapolan tiempos del fixture pequeño a los tamaños del hosting real.
