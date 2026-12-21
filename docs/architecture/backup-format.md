# Formato de respaldo schema 1

```text
/backups/demo/
├── .lock
├── .incomplete/UUID/      # no publicado; puede contener temporales tras una caída
├── failed/UUID/           # datos parciales, execution.log, failure.json
└── UUID/
    ├── files.tar.gz
    ├── database.sql.gz
    ├── manifest.json
    ├── checksums.sha256
    └── execution.log
```

Directorios 0700; archivos creados con umask 077. No hay retención automática. Los cinco archivos enumerados son el contrato cerrado de una publicación schema 1. Contenido adicional, artefactos ausentes, symlinks de metadatos o estado distinto de complete hacen fallar la verificación. Los directorios bajo `.incomplete` y `failed` son rechazados por la CLI aunque contengan un manifiesto copiado.

## Manifiesto

JSON UTF-8, claves duplicadas rechazadas. Incluye:

- `schema_version: 1`, UUID, system_id, agent_id.
- `started_at`, `finished_at` UTC con Z, `duration_seconds` no negativo. El inicio se toma con resolución de un segundo; la duración es de creación hasta manifiesto, no benchmark completo de preflight/verificación/publicación.
- `type: files+database`, `status: complete`, `verification: passed`.
- Directorios relativos incluidos y lista cerrada de artefactos con nombre, tamaño y SHA-256.
- Versiones efectivas de herramientas, advertencias, errores y alcance de consistencia.
- Inventario SQL: hashes/cantidades por tabla y hashes/cantidades de columnas, vistas, triggers, rutinas, eventos y claves foráneas; `foreign_keys_valid`.

La muestra real completa está en [phase-1-evidence.json](../testing/phase-1-evidence.json). No se incluyen rutas de credenciales, contraseñas, argumentos SQL ni contenidos de .env. Los nombres de tablas y directorios sí forman parte del alcance y deberán tratarse como metadatos privados en un piloto.

## Checksums y verificación

`checksums.sha256` registra exactamente las tres entradas, en orden: files.tar.gz, database.sql.gz, execution.log. Cada hash se compara tanto con el manifiesto como con ese archivo; tamaños deben coincidir y ser positivos. Se descomprimen ambos gzip para comprobar CRC/finalización y se requiere la marca final de mariadb-dump. El tar se inspecciona y valida íntegramente antes de extraer. La recuperación compara archivos e inventario SQL con las expectativas verificadas.

El manifiesto y el archivo de checksums no son una firma ni están autenticados por una clave independiente. Un atacante con escritura puede modificar SQL, tar y manifiesto coordinadamente. Las pruebas de paquetes maliciosos recalculan los hashes para demostrar que la validación de rutas funciona aun así; el cliente SQL bloquea comandos locales, pero ejecutará SQL autorizado en la instancia aislada. **No importar respaldos de procedencia no confiable.** Cifrado y autenticación independiente del manifiesto son requisitos de una fase posterior antes de datos empresariales.

La publicación es rename dentro de un mismo filesystem y UUID nuevo. No modifica respaldos anteriores. Futuros adaptadores de almacenamiento deben consumir exclusivamente publicaciones ya verificadas; deben versionar cualquier cambio incompatible de formato.

## Encapsulado seguro Fase 2

El formato local schema 1 se conserva. El sobre transfer v1 cifra los cinco archivos con age y firma un descriptor exterior que vincula el ciphertext. No se añade una firma al directorio original ni se invalidan los backups históricos. La firma se comprueba antes de descifrar y el manifiesto local se valida después; ver [protocolo](transfer-protocol.md). Fsync/no-replace refuerzan publicación, sin afirmar durabilidad física ni inmutabilidad.
