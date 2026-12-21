# Plan de pruebas Fase 2

## Gates

1. Preservar línea base y ejecutar sin reducir los 39 casos de `tests/run.py`.
2. Auditar código, permisos, rutas, normalización y publicación.
3. Ejecutar los 38 escenarios nuevos; IDs 01–38 de `tests/test_phase2.py` corresponden a la lista solicitada. Casos 39–48 son controles adicionales.
4. Capturar evidencia de rendimiento y análisis estático/dependencias, corregir hallazgos y repetir comprobaciones afectadas.
5. Emitir GO solo si regresión, SQL, mounts y rendimiento completo están verificados. Un skip de pytest se reporta como BLOCKED, nunca PASS.

## Ejecución local real

La suite arranca el mismo FastAPI/Uvicorn por HTTPS en loopback con certificados de laboratorio. cURL realiza solicitudes reales; no usa TestClient ni sustituye verificación TLS. age/OpenSSL, archivos y SQLite son reales. Las claves de dos agentes, dos versiones y credenciales revocables son material ficticio privado.

Los paquetes de prueba locales son **fixtures sintéticos schema 1**, claramente marcados como no exportados de SQL. Permiten probar criptografía, transporte, rutas, integridad y recuperación del paquete. No demuestran restauración MariaDB. Los casos 35/36/38 usan `tests/docker_phase2.py` con bases reales; no tienen una alternativa ficticia para marcarse aprobados. El caso 10 comprueba directorios de claves y exige Docker para afirmar aislamiento de mounts. El 37 exige benchmark Docker/SQL completo.

La interrupción provoca indisponibilidad real de conexión; se verifica offset durable y reanudación. Se ejecuta SIGKILL al receptor y al grupo de un remitente real. El ACK final se pierde cerrando una conexión TLS sin leer su respuesta. La prueba de frontera de publicación usa archivos/SQLite reales e inyecta una excepción únicamente en el test después de un rename durable, comprobando reconciliación. No hay interruptores de fallo en la API.

## Matriz obligatoria

| IDs | Escenarios |
|---|---|
| 01–02 | Dependencia ausente y perfil incompatible |
| 03–09 | Cifrado/descifrado, clave incorrecta, AEAD, firma alterada, rotación e histórico |
| 10 | Ausencia de identidad privada age en el agente, incluido mount real |
| 11–16 | Auth válida/inválida/revocada, replay, acceso cruzado y certificado no confiable |
| 17–24 | Transferencia completa/interrumpida/reanudada, duplicados, alteración/faltantes, concurrencia y sobrescritura |
| 25–30 | Rutas, tamaño, cuota, permisos, crash y reinicio |
| 31–34 | ACK perdido, históricos, parciales y secretos en logs |
| 35–38 | Restauración remota SQL, sin origen, rendimiento progresivo e integral completo |
| 39–48 | No-replace concurrente, DEFINER con estado, poco spool, credencial v2, reinicio de remitente, reconciliación, lock local, fsync fallido, error de pipeline y rechazo de plaintext incluso firmado |

## Reproducción Docker pendiente

Seguir README: preparar material, construir `agent receiver`, iniciar solo `backup-sentinel-lab`, migrar privilegios ficticios y repetir `python3 tests/run.py`. Ejecutar `scripts/performance_docker.py --host-free-bytes ESPACIO_REAL`, luego la suite nueva con venv y basetemp nuevo. No ejecutar performance completo si la reserva de disco no se cumple. Los scripts preservan fuentes e históricos; no hay prune ni down -v.

## Rendimiento y seguridad

Se miden 10/100/500 MiB y 1 GiB con 50% ceros, 25% texto repetido y 25% binario aleatorio. Benchmark de archivos local: gzip/tar real, age, HTTPS/HMAC/firma, descifrado, verify y extracción del núcleo con comparación de bytes. El benchmark Docker preparado añade tablas InnoDB ficticias progresivas, dump y recuperación SQL real. Una ejecución no sustituye a la otra.

Memoria: high-water RSS del proceso más grande mediante getrusage/GNU time, **no suma de memoria concurrente ni cgroup peak**. Disco: bytes del conjunto de trabajo muestreados y snapshot final; incluye fuentes retenidas, por lo que no es solo espacio descartable. Se documenta alcance de cada métrica.

ShellCheck, bash -n, AST de todo Python, Ruff de corrección con configuración aislada, Bandit sin supresiones y pip-audit se guardan con códigos reales. E402 se exceptúa solo por el bootstrap explícito de sys.path dentro del repositorio; no se desactiva un control de seguridad. Los findings Bandit se conservan para triage, no se maquillan como escaneo limpio.
