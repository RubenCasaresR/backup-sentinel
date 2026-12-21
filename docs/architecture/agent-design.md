# Diseño del agente 0.1.0

## Módulos

`agent/bin/backup-sentinel`: interfaz, dependencias, bloqueo, procesos, tar/dump, logs, publicación y restauración. `agent/lib/sentinel.py`: parser JSON con claves duplicadas rechazadas, política, secretos, rutas, SHA-256, manifiesto, validación/extracción de tar y comparación SQL. `agent/config/`: plantillas de datos sin código ejecutable.

CLI definitiva:

```text
backup-sentinel doctor [--config FILE] [--policy FILE]
backup-sentinel backup [--config FILE] [--policy FILE]
backup-sentinel verify --backup DIRECTORY
backup-sentinel restore --backup DIRECTORY --target NEW_DIRECTORY [--config FILE] [--policy FILE]
backup-sentinel --version
backup-sentinel --help
```

## Flujo de respaldo

1. `set -Eeuo pipefail`, umask 077 y locale C. Verificación de binarios y configuración, sin `source` ni `eval`.
2. Rutas canónicas y raíces disjuntas; secretos privados, directorios legibles y destino escribible. Rechazo de archivos especiales y enlaces de origen que salen de la raíz. Configuración con identificadores simples y rutas relativas, sin saltos de línea ni opciones inyectables.
3. Lock por sistema con `flock -n` sobre inode persistente `.lock`. No se borra el lock al terminar, para evitar carreras por cambio de inode. Backup y restore comparten lock.
4. Comprobación SQL con timeout de conexión; solo tablas InnoDB. Se crea UUID y `.incomplete/UUID` privado después del preflight.
5. Inventario SQL inicial: cantidades y hashes deterministas de registros (HEX distingue NULL y binarios), metadatos seleccionados y detección de FK huérfanas.
6. GNU tar + gzip incluye ocultos, estructura, permisos y enlaces internos; `--hard-dereference` serializa hardlinks como archivos ordinarios, no sigue symlinks. Exclusiones configurables; no se archiva el destino porque la política impide raíces anidadas.
7. `mariadb-dump --single-transaction --quick --skip-lock-tables --routines --events --triggers --hex-blob`. Pipeline con pipefail. No se usa `--force`. stderr SQL no se copia a logs.
8. Normalizador en streaming de cabeceras DDL generadas por mariadb-dump: `DEFINER` pasa a `CURRENT_USER`. No modifica filas INSERT; no es un parser SQL universal. Así no se concede SET USER ni se depende de cuentas del origen en recuperación. Las identidades originales de DEFINER no se conservan; es una decisión explícita de este formato. Cabeceras no soportadas provocan un fallo de importación, no elevación de privilegios.
9. Segundo inventario SQL idéntico obligatorio, `gzip -t`, manifiesto y SHA-256. Verificación completa incluyendo fin del dump y seguridad del tar. Rename del directorio al espacio publicado, sin sobrescribir ni borrar anteriores.

Los inventarios se obtienen con consultas independientes; no constituyen un snapshot SQL adicional. El dump de InnoDB sí usa una transacción, pero DDL, rutinas, eventos y los archivos web no quedan congelados. La igualdad antes/después es una comprobación conservadora, no demuestra ausencia absoluta de cambios intermedios. Requiere ventana estable para resultados fiables.

## Recuperación

Valida antes de modificar destino. Exige instancia SQL diferente según política administrativa, mismo nombre de esquema, base vacía y scheduler OFF/DISABLED. Rechaza cualquier destino fuera de `restore_root`, el propio root, symlinks, rutas no canónicas y directorios existentes. Solo admite un hijo directo nuevo. No permite extracción sobre origen o destino de backups. El perfil de recuperación no requiere que existan los directorios ni las credenciales de origen y no consulta su servidor SQL; se probó con el origen ausente/detenido. El perfil de respaldo tampoco necesita disponer de las credenciales de restauración.

El validador rechaza rutas absolutas/`..`, duplicados, tipos especiales, hardlinks de archivo, bits setuid/setgid/sticky, symlinks absolutos, ciclos, dangling links, enlaces ascendentes peligrosos, escapes indirectos por expansión de componentes y miembros con ancestro symlink. La extracción manual crea primero archivos/directorios y después enlaces; no usa `extractall` con comportamiento implícito. Compara hashes de bytes y permisos contra el tar verificado.

La importación usa `--binary-mode=1 --local-infile=0`: comandos locales del cliente y LOCAL INFILE quedan deshabilitados. No hay `--force`. Después se comparan todos los registros y metadatos seleccionados con el inventario del manifiesto y se ejecutan anti-joins para todas las FK, incluidas las compuestas. La suite además compara con el origen, consulta la vista y rutina y ejecuta un trigger en transacción con rollback. El evento se valida por definición/estado y permanece desactivado; no se ejecuta su tarea programada.

## Errores y señales

| Código | Significado |
|---|---|
| 0 | Operación satisfactoria |
| 2 | Uso incorrecto / opciones incompletas |
| 10 | Dependencia ausente |
| 11 | Configuración, política, permisos o rutas rechazados |
| 12 | Otro proceso tiene el lock del sistema |
| 20 | Generación/publicación de archivos o fallo general de respaldo |
| 21 | Conexión/credenciales, motor SQL incompatible, dump o inventario SQL fallido |
| 30 | Integridad, formato o verificación fallida |
| 40 | Destino, importación o validación de recuperación fallida |
| 130 | SIGINT |
| 143 | SIGTERM / SIGHUP |

Los fallos inesperados usan el código de la etapa activa. Procesos productores se inician en grupos con setsid; al interrumpir se termina el grupo y se espera al hijo. Solo temporales propios del UUID pueden moverse a `failed/`; no se limpian rutas arbitrarias. `failure.json` y eventos JSON registran el fallo sin stderr sensible. Errores anteriores a crear staging se notifican por stderr estructurado y pueden capturarse en el log privado de Cron.

SIGKILL no es interceptable: el lock se libera al cerrar todos sus descriptores y puede quedar un directorio en `.incomplete`. Nunca se promueve automáticamente. Los logs exitosos no cambian después de calcular su checksum. `complete` significa artefactos íntegros y publicables, no prueba de durabilidad eléctrica; falta fsync para esa garantía.

## Límites actuales

Sin ACL, xattrs, restauración de UID/GID originales, dispositivos ni sockets; modos Unix y contenido sí se conservan. No se admiten nombres con saltos de línea en el paquete, ni superposición de scopes que produzca miembros duplicados. Inventarios cargan y ordenan registros en memoria: coste proporcional al tamaño de cada tabla; no probado para grandes bases. Sin límites fuertes contra bombas de descompresión, timeouts globales de jobs ni garantías contra un atacante que ya controle el UID del agente. Backup/restore solo para datos confiables del laboratorio aislado.

## Cambios de estabilización 0.2.0

Publicación con fsync y renameat2 NOREPLACE; validador con límites de expansión de 4 GiB, 100000 miembros y rutas 4096; normalización SQL con estado léxico; verify sin dependencia de cliente SQL. El transporte separado usa stdlib + age/OpenSSL/cURL y no elimina fuentes. El bloqueo y pipefail del núcleo se conservan. [Auditoría actual](../testing/phase-1-regression-review.md) y [CLI/protocolo remoto](transfer-protocol.md).
