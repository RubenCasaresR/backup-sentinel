# Plan de pruebas Fase 2.1 — Local-First

## Objetivo

Verificar que el sitio local puede descargar, autenticar, almacenar y restaurar
un respaldo sin que el hosting remoto inicie la transferencia ni pueda leer el
contenido, sin borrado remoto y sin exponer puertos entrantes en el sitio local.

## Gates de aceptación

1. Regresión de Fase 1 intacta: `tests/run.py`, 39 casos, 0 FAIL.
2. Suite de Fase 2 con Docker: 0 FAIL; un skip se reporta BLOCKED, nunca PASS.
3. Suite local-first `tests/test_phase21.py`: 35 casos, 0 FAIL; los casos Docker
   se ejecutan de verdad, no se sustituyen por fixtures.
4. Casos Docker SQL 25/26/30 con restauración MariaDB real y evidencia JSON.
5. Benchmark SQL completo 10/100/500 MiB y 1 GiB con restauración verificada.
6. Sin regresiones de seguridad: TLS obligatorio, firmas, anti-replay, cuotas,
   aislamiento de claves y `cleanup` deshabilitado.
7. Repetición final tras cualquier cambio y tras resolver el incidente de
   estabilidad del equipo.

## Casos locales (`tests/test_phase21.py`)

| ID | Escenario | Estado antes de la pausa |
|---|---|---|
| 01 | FTPS válido con CA de laboratorio | PASS |
| 02 | FTP claro rechazado | PASS |
| 03 | Certificado no confiable rechazado | PASS |
| 04 | Identidad de servidor incorrecta | PASS |
| 05 | Credenciales incorrectas | PASS |
| 06 | Separación entre sistemas/agentes | PASS |
| 07 | Descarga completa y publicación | PASS |
| 08 | Descarga interrumpida deja estado incompleto | PASS |
| 09 | Reanudación segura desde offset durable | PASS |
| 10 | Duplicado idempotente | PASS |
| 11 | Objeto remoto incompleto rechazado | PASS |
| 12 | Descriptor manipulado rechazado | PASS |
| 13 | Firma inválida rechazada | PASS |
| 14 | Secuencia repetida rechazada | PASS |
| 15 | Objeto cambiado durante la descarga | PASS |
| 16 | Presupuesto remoto agotado | PASS |
| 17 | Presupuesto local agotado | PASS |
| 18 | Reinicio del proceso trabajador | PASS |
| 19 | Simulación de apagado del equipo local | PASS |
| 20 | Disco externo desconectado | PASS |
| 21 | Publicación durable | PASS |
| 22 | Recuperación tras fallo de escritura | PASS |
| 23 | Preservación de históricos | PASS |
| 24 | Restauración de archivos desde cifrado local | PASS |
| 25 | Restauración MariaDB desde cifrado local | BLOCKED (requiere Docker) |
| 26 | Restauración sin hosting disponible | BLOCKED (requiere Docker) |
| 27 | Sin credenciales en logs | PASS |
| 28 | ACK autenticado | PASS |
| 29 | Limpieza no autorizada rechazada | PASS |
| 30 | Captura completa FTPS + restauración | BLOCKED (requiere Docker) |
| 31 | Canal de datos claro rechazado | PASS |
| 32 | Servidor sin REST reinicia sin corromper | PASS |
| 33 | Credencial revocada rechazada | PASS |
| 34 | Corrupción local detectada | PASS |
| 35 | Lock de productor y presupuesto desconocido | PASS |

Resultado de la última ejecución antes de la pausa: **32 PASS, 3 BLOCKED**.
Los tres BLOCKED son exactamente los casos que exigen Docker/MariaDB y deben
ejecutarse con `tests/docker_phase21.py`; no cuentan como aprobados.

## Casos Docker

```bash
docker compose -p backup-sentinel-lab --profile local up -d --wait
.lab/venv/bin/python tests/docker_phase21.py --case 25
.lab/venv/bin/python tests/docker_phase21.py --case 26
.lab/venv/bin/python tests/docker_phase21.py --case 30
```

Cada caso captura un objeto real con `sentinel-publish`, lo descarga con el
trabajador, detiene los servicios de hosting cuando aplica, descifra en
`local-recovery` y restaura archivos/SQL. La evidencia queda en
`.lab/phase21/docker-case-N.json`. El caso 26 detiene `ftps`, `source-db` y
`publisher-a` durante la recuperación; el 30 recorre el flujo completo.

## Rendimiento

- Benchmark de archivos/HTTPS local: 4/4 PASS hasta 1 GiB (histórico previo).
- Benchmark Docker SQL: 10, 100 y 500 MiB PASS con restauración MariaDB real en
  `.lab/phase2/performance-docker.json`; 1 GiB pendiente.
- No se ejecutará ningún benchmark mientras `.lab/phase21/RESOURCE-HOLD` exista.
  Al reanudar, usar espacio libre real del volumen de respaldo y la supervisión
  de `scripts/benchmark_job.py`.

## Condiciones de la pausa

El equipo se apaga por completo durante las pruebas y requiere desconectar la
corriente. No se reproducirá la carga hasta revisar alimentación/refrigeración
y obtener autorización. Procedimiento en
[operación en modo ligero](../operations/light-mode.md) y contexto en
[registro del incidente](phase-2.1-resource-incident.md).

## Evidencia

La aceptación final requiere repetir todas las suites después de los cambios y
guardar JUnit/JSON, salidas reales y resultados de benchmark. No se reemplazan
evidencias históricas. Un caso omitido o no ejecutado se reporta BLOCKED.
