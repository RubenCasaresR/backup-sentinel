# Informe de pruebas — Backup Sentinel Fase 1

Ejecución real UTC: **2026-12-03T19:30:27.741819+00:00**.

**PASS: 39 · FAIL: 0 · BLOCKED: 0**.

Generado por `python3 scripts/report.py` a partir de `.lab/test-results.json`; no vuelve a ejecutar ni altera resultados.

| ID | Prueba ejecutada | Estado | Duración (s) |
|---|---|---|---:|
| 1 | Dependencias presentes y ausentes | PASS | 0.963 |
| 2 | Configuración válida | PASS | 0.481 |
| 3 | Configuración inválida e inyección inerte | PASS | 0.296 |
| 4 | Respaldo de archivos | PASS | 0.238 |
| 5 | Respaldo de base de datos | PASS | 0.238 |
| 6 | Archivos ocultos | PASS | 0.259 |
| 7 | Binarios conservados | PASS | 0.221 |
| 8 | Espacios y caracteres especiales | PASS | 0.230 |
| 9 | Exclusiones | PASS | 0.220 |
| 10 | Rutas autorizadas | PASS | 0.275 |
| 11 | Rechazo de enlaces peligrosos | PASS | 3.208 |
| 12 | Manifiesto estructurado | PASS | 0.000 |
| 13 | SHA-256 y gzip | PASS | 0.709 |
| 14 | Corrupción detectada | PASS | 0.962 |
| 15 | Origen inexistente | PASS | 0.395 |
| 16 | Credenciales incorrectas | PASS | 0.646 |
| 17 | Base no disponible | PASS | 14.059 |
| 18 | Destino sin permisos | PASS | 0.921 |
| 19 | Fallo durante generación | PASS | 1.664 |
| 20 | Interrupción y limpieza de procesos | PASS | 1.547 |
| 21 | Bloqueo concurrente | PASS | 0.422 |
| 22 | Preservación de respaldos | PASS | 2.998 |
| 23 | Restauración y comparación de archivos | PASS | 2.067 |
| 24 | Restauración de base de datos | PASS | 0.000 |
| 25 | Registros y claves foráneas | PASS | 1.737 |
| 26 | Vistas, triggers, rutinas y eventos | PASS | 1.833 |
| 27 | Traversal, rutas absolutas y enlaces de paquete | PASS | 4.911 |
| 28 | Rechazo de restauración sobre origen | PASS | 1.342 |
| 29 | Ausencia de secretos en logs y manifiestos | PASS | 0.225 |
| 30 | Respaldos incompletos rechazados | PASS | 1.461 |
| 31 | Integral backup verify restore | PASS | 6.999 |
| 32 | ShellCheck | PASS | 0.804 |
| 33 | Sintaxis Bash | PASS | 0.298 |
| 34 | Rechazo de tablas no transaccionales | PASS | 1.151 |
| 35 | Rechazo de secretos con permisos abiertos | PASS | 0.337 |
| 36 | Fallo del productor SQL en pipeline | PASS | 2.326 |
| 37 | Escape indirecto mediante symlinks | PASS | 1.394 |
| 38 | SQL alterado no ejecuta comandos locales | PASS | 9.496 |
| 39 | Recuperación sin archivos, BD ni credenciales del origen | PASS | 8.480 |

## Evidencia de respaldo y recuperación

- Respaldo inicial conservado: `/backups/demo/65a3dd91-1aa4-4b21-a76a-511eca57d844`.
- Segundo respaldo distinto: `/backups/demo/1ea39ecb-a5d6-42f0-8557-744e2325b77e`.
- Último respaldo integral: `/backups/demo/7fe3f44f-5ad4-4ca7-b71a-e73fca980a3b`.
- Inicio: `2026-12-03T19:30:12Z`; fin de creación: `2026-12-03T19:30:14.058757Z`.
- Duración declarada por manifiesto: **2.058757 s** (inicio con resolución de un segundo; excluye preflight y verificación/publicación finales).
- Tamaño de los cinco archivos del directorio: **7050 bytes**.
- Archivos regulares: **11**, directorios: **5**, symlinks: **1**; bytes originales de archivos: **33231**.
- El motor comparó bytes/permisos contra el tar y registros/metadatos SQL contra el inventario del manifiesto. La suite comparó además archivos y registros contra los orígenes ficticios.

| Artefacto | Bytes | SHA-256 |
|---|---:|---|
| files.tar.gz | 1253 | `b02dbc8e6301e100d7d9925bbae60c658c8847109fb7724810c0bebb5a58b9ad` |
| database.sql.gz | 1909 | `afd908ef1c653442b6fc51e8b11ad58526ac932ad4703ffc86617e09e5bb1e0d` |
| execution.log | 411 | `0a5325c70149b0168fdf6e9de5b6792568e8f3c28bea5022f347fab6519b8a0f` |

Informes de recuperación presentes en el volumen:

- `/restore/e2e-626662ff-d869-41bc-a2cd-b21837699002/recovery-report.json`

Recuperación adicional sin origen disponible:

- Directorios de origen ausentes, source-db detenido y archivo de credenciales del origen inexistente.
- Resultado: `restored`; inventario SQL idéntico al respaldo inicial.
- Informe: `/restore/offline-c26b12bb-440a-4448-90be-bfd5bd75e87a/recovery-report.json`.
- El servidor de origen y sus directorios se repusieron al terminar la prueba.


| Tabla restaurada | Registros | Hash de registros |
|---|---:|---|
| audit | 3 | `6349724fc76d570a6945938081db8ba3e6515e0b0c01891f387186ff9611b51c` |
| customers | 2 | `dbb17d92341a3dd44892376fdf634386994f85816b3a1fe564f227f9fc1f8ddc` |
| orders | 3 | `9f0f97068f8a1c933817b96602e512d215b095c0c9ae5d1a030c9049c1748cb2` |

Objetos SQL verificados: 1 vista, 1 trigger, 1 procedimiento, 1 evento desactivado y 1 FK. La prueba ejecutó vista/procedimiento y trigger con rollback; una inserción con FK inválida fue rechazada. Scheduler OFF antes y después; el evento no se ejecutó.

## Versiones efectivas

| Herramienta | Versión registrada |
|---|---|
| bash | GNU bash, version 5.2.21(1)-release (x86_64-pc-linux-gnu) |
| python3 | Python 3.12.3 |
| jq | jq-1.7 |
| tar | tar (GNU tar) 1.35 |
| gzip | gzip 1.12 |
| mariadb | mariadb from 11.4.14-MariaDB, client 15.2 for debian-linux-gnu (x86_64) using  EditLine wrapper |
| mariadb-dump | mariadb-dump from 11.4.14-MariaDB, client 10.19 for debian-linux-gnu (x86_64) |
| sha256sum | sha256sum (GNU coreutils) 9.4 |
| flock | flock from util-linux 2.39.3 |
| curl | curl 8.5.0 (x86_64-pc-linux-gnu) libcurl/8.5.0 OpenSSL/3.0.13 zlib/1.3 brotli/1.1.0 zstd/1.5.5 libidn2/2.3.7 libpsl/0.21.2 (+libidn2/2.3.7) libssh/0.10.6/openssl/zlib nghttp2/1.59.0 librtmp/2.3 OpenLDAP/2.6.10 |
| docker | Docker version 29.4.3, build 055a478 |
| compose | Docker Compose version v5.1.3 |
| git | git version 2.43.0 |
| source_server | 11.4.14-MariaDB-ubu2404 |
| restore_server | 11.4.14-MariaDB-ubu2404 |

ShellCheck:
```text
ShellCheck - shell script analysis tool
version: 0.9.0
license: GNU General Public License, version 3
website: https://www.shellcheck.net
```

## Defectos encontrados y correcciones

1. MariaDB rechazó el privilegio MySQL SHOW ROUTINE: se utilizó lectura de mysql.proc para rutinas, sin privilegios administrativos.
2. mariadb-dump 11.4.14 no soporta --skip-definer: normalizador acotado de cabeceras DDL hacia CURRENT_USER.
3. Importación inicial falló por DEFINER en cabecera versionada de evento: se añadió el patrón efectivo, manteniendo la cuenta de restore sin SET USER.
4. Renombrar el esquema no es seguro para referencias calificadas de vistas/rutinas: se exige el mismo nombre en instancia independiente.
5. Los wrappers iniciales de fallos estaban en tmpfs noexec y no sustituían el ejecutable: pruebas corregidas para usar un volumen privado ejecutable, sin relajar tmpfs.
6. Revisión de symlinks detectó riesgo en resolver .. antes de expandir enlaces: se implementó resolución por componentes y prueba adversarial con hashes recalculados.
7. Se deshabilitaron comandos locales del cliente MariaDB y LOCAL INFILE; prueba de SQL alterado demuestra que no crea el archivo de ejecución.
8. Secretos root del laboratorio separados del mount de configuración del agente.

9. El preflight de restauración inicialmente dependía de archivos/credenciales de origen: se separó el perfil de recuperación y se probó con origen ausente/detenido.

Historial: primera suite completa de 34 casos: 28 PASS y 6 FAIL; tras correcciones, 36/36; revisión de seguridad, 38/38; revisión DR final, 39/39. El resultado anterior no se presenta como válido.

## Pendientes fuera del alcance local

| Verificación | Estado | Causa |
|---|---|---|
| Compatibilidad efectiva NEUBOX/JailShell | BLOCKED | Conexión al proveedor prohibida en esta fase |
| SCP, almacenamiento cloud, inmutabilidad | BLOCKED | No implementados ni autorizados en Fase 1 |
| Cifrado/autenticación para datos reales | BLOCKED | Requisito previo a un futuro piloto, fuera del core local de esta entrega |

Estos pendientes no se incluyen en las 39 pruebas locales. No hubo operaciones de producción. Los tiempos de este fixture pequeño no son una estimación de RTO/RPO empresarial.

## Evidencia reproducible

Ver [plan](test-plan.md), [README](../../README.md) y [JSON completo](phase-1-evidence.json). El JSON conserva manifiestos, inventarios, informes y hashes del core ejecutado. Los secretos y artefactos binarios permanecen fuera de Git.

## Estado del proyecto Docker

```text
NAME                               IMAGE                                                                                  COMMAND                  SERVICE      CREATED          STATUS                     PORTS
backup-sentinel-lab-agent-1        backup-sentinel-lab-agent:phase1                                                       "sleep infinity"         agent        4 minutes ago    Up 3 minutes               3306/tcp
backup-sentinel-lab-restore-db-1   mariadb:11.4@sha256:221c31c85c2243416cd7067326bc803694243bcf1d1edd3e655bee3e3124a476   "docker-entrypoint.s…"   restore-db   13 minutes ago   Up 13 minutes (healthy)    3306/tcp
backup-sentinel-lab-seed-1         backup-sentinel-lab-agent:phase1                                                       "python3 /opt/sentin…"   seed         4 minutes ago    Exited (0) 3 minutes ago
backup-sentinel-lab-source-db-1    mariadb:11.4@sha256:221c31c85c2243416cd7067326bc803694243bcf1d1edd3e655bee3e3124a476   "docker-entrypoint.s…"   source-db    13 minutes ago   Up 2 minutes (healthy)     3306/tcp
```

## Estado de Git al generar el informe

```text
## No commits yet on main
?? .dockerignore
?? .env.example
?? .gitattributes
?? .gitignore
?? README.md
?? agent/
?? compose.yaml
?? docs/
?? infrastructure/
?? scripts/
?? tests/
```

No se crearon commits ni se hizo push. Los archivos nuevos permanecen sin seguimiento hasta una revisión y commit expresamente solicitados.

**Veredicto de pruebas: GO para continuar desarrollo local; no apto para producción.**
