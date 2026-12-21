# Replicación de copias secundarias — Fase 4

## Objetivo

Crear una copia verificada de un artefacto en otra ubicación administrada, sin
sobrescribir, sin borrar el origen y sin publicar archivos parciales. La
replicación es lógica y local; no demuestra independencia física real si ambas
ubicaciones comparten el mismo dispositivo.

## Modelo

`BackupCopy` relaciona un artefacto con una ubicación secundaria. La combinación
`(artifact_id, storage_location_id)` es única, al igual que
`(storage_location_id, storage_reference)`. Estados:

- `PENDING`: fila creada antes de copiar.
- `COPYING`: copia en curso.
- `VERIFIED`: copia publicada y comprobada.
- `FAILED`: error persistido con `last_error`.
- `MISSING`: una copia antes verificada ya no coincide o desapareció.

## Algoritmo

1. Cargar artefacto y ubicación destino.
2. Rechazar origen y destino iguales (`same_storage_location`).
3. Recalcular tamaño y SHA-256 del origen.
4. Comprobar que el destino permite escrituras.
5. Resolver la referencia segura `replicas/<artifact_id>/<filename>`.
6. Si ya existe una copia `VERIFIED`, validar el archivo y devolverla sin
   reescribir.
7. Si existe una copia fallida, reintentar sobre una referencia ya controlada.
8. Copiar a un temporal privado con `xb`, `flush` y `fsync`.
9. Verificar tamaño y SHA-256 del temporal.
10. Publicar con `os.link` sin sobrescritura; sincronizar el directorio.
11. Persistir `VERIFIED` y auditar `backup.replicate`.

El retorno interno `(copy, created)` distingue una copia nueva (`True`) de una
copia ya verificada reutilizada (`False`). Un fallo simulado o de E/S deja la
copia en `FAILED` y no publica el archivo parcial.

## API y visibilidad

No hay endpoint de escritura para replicación en Fase 4. La creación se realiza
mediante el servicio interno. La API expone las copias con:

```http
GET /api/v1/backups/{artifact_id}/copies
```

## Protecciones

- Referencias relativas, sin traversal ni symlinks.
- Destino distinto al origen.
- Escritura atómica y verificación antes de publicar.
- Sin sobrescritura de archivos existentes.
- Sin borrado del origen.
- Fallos persistidos para revisión.

## Restic (evaluación, no ejecución)

Restic no se instaló, ejecutó ni benchmarkeó en Fase 4. Una integración futura
podría usar un repositorio Restic como backend de paquetes, pero el catálogo y
las copias de esta fase son independientes y no deben presentarse como
compatibles sin una prueba de restauración real, gestión de claves y validación
de versiones.

## Limitaciones

- No se comprueba que origen y destino estén en discos físicos distintos.
- No se replica cifrado, firmas ni claves; solo los bytes catalogados.
- No hay programación automática, cuotas de réplica ni reparación automática.
- No se probó un disco externo real, desconexión física ni corte eléctrico.
- Una copia `VERIFIED` puede degradarse a `MISSING` si el archivo cambia; se
  requiere reconciliación manual.
