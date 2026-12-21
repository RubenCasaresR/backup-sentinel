# Auditoría y regresión Fase 1 — Etapa 2A

## Línea base y lectura

Se leyeron íntegramente los 27 archivos iniciales: código Bash/Python, SQL, Compose/Dockerfile, configuraciones de ejemplo, documentos, informe y evidencia JSON históricos. `git status`, `git diff` y `git diff --cached` confirmaron `main` sin commits, archivos sin seguimiento y ambos diffs vacíos. Un diff vacío no significa repositorio vacío: los archivos eran untracked.

Antes de modificar el núcleo se preservaron hashes en [phase-1-baseline.json](phase-1-baseline.json) y una copia de esos archivos en `.lab/phase1-baseline.tar.gz`. No contiene configuraciones privadas generadas. SHA-256 del archivo: `86f3710320dc23052d4c90795efccb6e51e84c9e276475dda10a6f695137ec30`.

| Archivo original | SHA-256 |
|---|---|
| agent/bin/backup-sentinel | `76d879de908e5b1992cc246413a2d412122df50dcde4934d99e1062fa8a1e2a8` |
| agent/lib/sentinel.py | `5eb72119eb77ed8fdd4d2f42141b6c550dc50fdeebfe6099829c5699887015f5` |
| tests/run.py | `4df2148aedb346cddc6b1bc20e1f5480cd65dfcbefe90d74978b42730967818f` |

La suite original y la evidencia histórica no se redujeron ni reescribieron. El reporte de Fase 2 publica también los hashes del código actual.

## Regresión realmente intentada

Se ejecutó `python3 tests/run.py` antes de incorporar transporte. Resultado bruto: **0 PASS, 19 FAIL, 20 BLOCKED**. Docker Desktop no tenía daemon disponible; WSL notificó que Docker no estaba integrado. El cliente Windows confirmó que no existía el named pipe del engine. Los 19 fallos corresponden a comandos de laboratorio que no llegaron a ejecutarse; no son evidencia de regresiones funcionales del motor. Tampoco pueden considerarse PASS. El gate de regresión de los 39 casos sigue **BLOCKED por infraestructura**.

El intento se conserva en `.lab/test-results.json` y su matriz se resume en phase-2-evidence.json. No se arrancó ni reconfiguró globalmente Docker, ni se modificaron otros recursos. El veredicto de aceptación de Fase 2 es NO-GO hasta repetir satisfactoriamente estos casos sobre el núcleo modificado.

## Hallazgos y correcciones implementadas

| Área | Auditoría | Corrección / límite |
|---|---|---|
| Exclusiones | .lab, secretos SQL, logs y backups ya ignorados | Se añadieron claves, cifrados, SQLite y caches a Git/contexto Docker |
| Lock | flock mantiene inode persistente; no se elimina | Se conserva. El remitente usa fcntl y no pisa estado si no adquiere lock |
| Publicación | rename sin fsync ni no-replace garantizado ante carrera | Primitivas compartidas fsync + renameat2 RENAME_NOREPLACE; prueba real de carrera y fallo de fsync |
| Rutas | No seguía symlinks de tar; validaba escapes por componentes | Se rechazan también alias no canónicos; límites de 100000 miembros, ruta 4096 y expansión 4 GiB |
| Señales | Grupos de procesos y pipefail explícitos | Se mantienen; se añadió prueba de reinicio real del remitente y reconciliación de recepción |
| Pipelines | Dump/gzip con pipefail y errores comprobados | Se preserva y se prueba error de normalizador seguido por gzip; nunca éxito por el último proceso |
| DEFINER | Sustitución por prefijo podía alterar una línea dentro de literal/cuerpo SQL | Normalizador con estado de comillas/comentarios/delimitador; prueba adversarial y rechazo de SQL incompleto |
| Consistencia | Inventarios independientes y snapshot InnoDB, sin snapshot web/BD | No se amplía la garantía ni se oculta la limitación |
| Restauración | Independiente de origen, con scheduler OFF | Se conserva; SQL completo nuevo sigue pendiente de Docker |
| Inicializador | Recorría chmod/chown de respaldos/recuperaciones existentes | Solo inicializa permisos de sus raíces; no recorre históricos |

Las pruebas de fallo de Fase 1 sí sustituyen binarios reales y esperan códigos concretos; no son mocks del caso exitoso. Algunos casos, como manifiesto o comparación de inventarios, son aserciones sobre el trabajo real realizado previamente y muestran duración casi cero. Los tests 23–26 comparan archivos/registros, ejecutan vista/procedimiento/trigger y rechazan FK inválida; los eventos se validan desactivados, no se ejecutan. Los casos de simultaneidad prueban un lock ocupado; las pruebas nuevas añaden carreras de publicación y solicitudes concurrentes.

## Privilegios MariaDB

La versión de **cliente** mariadb-dump no demuestra la del servidor. La documentación oficial de [GRANT](https://mariadb.com/docs/server/reference/sql-statements/account-management-sql-statements/grant) sitúa SHOW CREATE ROUTINE desde MariaDB 11.3.0 y permite alcance de base/rutina. `init.sql` utiliza ahora `GRANT SHOW CREATE ROUTINE ON demo.*`, eliminando el acceso global a metadatos vía mysql.proc.

`scripts/migrate_lab_privileges.py` consulta VERSION() del servidor ficticio, intenta el grant de alcance limitado y revoca SELECT sobre mysql.proc si estaba concedido. No concede privilegios globales ni usa un fallback automático. Su ejecución y la exportación real con ese nuevo grant están **BLOCKED** en esta sesión. No se declara que el proveedor tenga MariaDB 11.3+ ni que permita concederlo.

El normalizador conserva SQL SECURITY y el cuerpo, pero cambia la identidad de ejecución a la cuenta de recuperación; no reproduce permisos ni cuentas originales. Esa cuenta sigue limitada al esquema aislado. Un agente comprometido puede firmar SQL dañino dentro de su alcance: la firma autentica origen, no vuelve inocuo al SQL. LOCAL INFILE y comandos locales del cliente permanecen desactivados.

## Durabilidad

Las primitivas nuevas realizan fsync de archivos, directorio de staging, rename sin reemplazo y fsync de ambos padres. Se probaron syscall real, carrera, rechazo de colisión y fallo antes de publicación. El receptor además usa SQLite WAL + synchronous FULL y reconciliación si el rename ocurrió antes del commit del journal. Se ejercitó esa frontera mediante una excepción de prueba después del rename real. No se simularon cortes eléctricos ni fallos del hardware de Docker; esas garantías físicas permanecen sin demostrar.
