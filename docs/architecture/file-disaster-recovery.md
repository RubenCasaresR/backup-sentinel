# File Disaster Recovery Engine — Fase 9.1

- Fecha: 2026-12-10
- Estado: **PASS técnico local**; producción e integración empresarial **NO-GO**
- Ámbito: `LOCAL_LAB`, recuperación física de archivos desde una copia de
  evidencia cifrada de Fase 8.3

## 1. Propósito

La Fase 9.1 añade un motor de recuperación física de archivos que trabaja con
una copia del artefacto cifrado generado por la Fase 8.3. El motor valida la
autenticidad de la evidencia, descifra el payload con la identidad receptora,
verifica el archivo interno, extrae los archivos en un área de staging privada,
valida el árbol extraído y publica el resultado sin sobrescribir destinos.

El flujo responde a una pregunta concreta: «¿puedo recuperar los archivos de
este respaldo sin el sistema de origen, sin su servidor FTPS y sin sus claves
privadas?». La respuesta se limita a la recuperación física de archivos. No se
declara recuperación de la aplicación ni de la base de datos.

## 2. Límites y garantías

Incluido:

- Copia de sólo lectura de un bundle 8.3 ya verificado.
- Validación de firma Ed25519 y de la cadena de confianza copiada.
- Descifrado age con la identidad receptora del laboratorio.
- Verificación de checksums del archivo interno y de cada archivo extraído.
- Extracción segura sin traversal, symlinks, hardlinks ni entradas no previstas.
- Publicación atómica en `restored/restore/<destino>` sin reemplazo.
- Reporte JSON con evidencia, hashes, permisos, tiempos y limitaciones.
- Reconciliación de sólo lectura entre solicitudes, reportes y destinos.

Excluido:

- Contacto con el sistema de origen, FTPS de origen, base de datos de origen o
  claves privadas del origen.
- Restauración de MariaDB, SQL, aplicación o configuración del sistema operativo.
- Modo `REAL`, API pública de recuperación, producción, HA, retención o
  deduplicación.
- Sustitución de un plan de continuidad de negocio o de una prueba de
  recuperación empresarial.
- Integración visual o nuevas pantallas.

## 3. Componentes

| Componente | Ruta | Responsabilidad |
|---|---|---|
| Workspace 9.1 | `backend/app/lab/recovery_workspace.py` | Layout aislado, límites y validación del root |
| Motor | `backend/app/lab/recovery_engine.py` | Preparación, solicitud, ejecución, verificación, reportes y reconciliación |
| CLI | `backend/app/lab/phase91.py` | Operación one-shot y salida JSON |
| Primitivas seguras | `backend/app/lab/secure.py` | Verificación de bundle, descifrado, records y copia segura |
| Archivo | `backend/app/lab/archive.py` | Manifiesto interno, records, directorios y extracción segura |
| Workspace base | `backend/app/lab/workspace.py` | Hold, lock, límites, `safe_relative` y publicación durable |
| Modelo | `backend/app/models/entities.py` | `RestoreRequest` con metadatos físicos |
| Migración | `backend/migrations/versions/9d4e5f607182_phase91_file_recovery.py` | Columnas aditivas para la recuperación |

El workspace 9.1 declara `phase = "9.1"` pero `agent_version = "8.3"`. El
segundo valor es deliberado: los manifiestos y bundles de entrada pertenecen al
agente 8.3 y deben validarse con ese contrato, no simularse como si hubieran
sido producidos por un agente 9.1 inexistente.

## 4. Entradas y layout

Entrada principal: un artefacto cifrado 8.3 con `payload.age`,
`publication.json/.sig`, `secure-manifest.json/.sig` y `transfer.json/.sig`.
La preparación copia también la confianza pública y la identidad receptora
necesaria para descifrar. La clave privada de firma del origen no se copia.

```text
.lab/phase91/
  repository/<artifact_id>/     # copia de evidencia cifrada
  keys/receiver/                # identidad age del receptor
  keys/trust/                   # clave pública de firma confiable
  staging/                      # descifrado y extracción temporal
  restored/restore/<destino>/   # resultado publicado
  quarantine/                   # material rechazado, si aplica
  reports/<request_id>.json     # reporte de recuperación
  state/admin.sqlite3           # catálogo y solicitudes
  state/checkpoints/            # progreso durable
  logs/                         # logs del laboratorio
```

La preparación usa el directorio fuente sólo para copiar y validar. Una vez
preparado el workspace, la ejecución no requiere acceso al repositorio fuente ni
al sistema de origen. El test de independencia elimina la copia fuente temporal
antes de ejecutar la recuperación.

## 5. Flujo

### 5.1 Preparación

1. Valida que el root sea un hijo directo de `.lab` con prefijo `phase91`.
2. Exige autorización puntual por el `RESOURCE-HOLD` activo.
3. Localiza el bundle 8.3 exacto y verifica su SHA-256 contra el valor confiado.
4. Copia el bundle, la confianza pública y la identidad receptora con permisos
   privados.
5. Verifica la autenticidad del bundle copiado antes de registrar el artefacto.
6. Registra el artefacto en el catálogo aislado con procedencia `LOCAL_LAB`.

### 5.2 Solicitud

1. Valida el UUID del artefacto y que sea un artefacto local cifrado elegible.
2. Exige un destino con la forma exacta `restore/<un-segmento>`; rechaza rutas
   absolutas, `..`, segmentos vacíos, separadores adicionales y symlinks.
3. Rechaza un destino ya existente o ya asignado a otra solicitud.
4. Reutiliza una solicitud completada para el mismo artefacto y destino; una
   solicitud fallida obliga a elegir un destino nuevo.
5. Registra la solicitud, la transición y una entrada de auditoría.

### 5.3 Ejecución

1. Verifica de nuevo el bundle copiado y la metadata firmada contra el catálogo.
2. Comprueba los límites de archivos, bytes, capacidad y tiempo.
3. Descifra en un staging privado con la identidad receptora.
4. Valida el manifiesto interno, el alcance, los checksums y el archivo interno.
5. Extrae de forma segura y verifica rutas, tipos, tamaños, hashes y permisos.
6. Publica el árbol en `restored/` con `RENAME_NOREPLACE`, sin sobrescritura.
7. Verifica el árbol publicado.
8. Escribe un checkpoint final y un reporte JSON; actualiza la solicitud.

La finalización física no usa la finalización de la restauración simulada. El
predicado administrativo `artifact_is_recoverable()` sigue excluyendo
`LOCAL_LAB`, de modo que la API no abre una recuperación física por accidente.
La capa 9.1 comprueba la transición permitida con `can_transition()` y completa
el registro local de forma explícita.

## 6. Estados e idempotencia

```text
REQUESTED -> VALIDATING -> READY -> RUNNING -> COMPLETED
                                      \-> FAILED
```

- `COMPLETED`: existe un reporte y un destino verificado. Ejecutar de nuevo la
  misma solicitud devuelve `reused = true` y `executed = false`.
- `FAILED`: no se reintenta automáticamente. Se conserva el staging y se exige
  una solicitud nueva con un destino nuevo.
- `RUNNING` obsoleto: se considera interrumpido. `inspect` lo muestra y
  `execute` no lo reanuda; se debe crear una solicitud nueva.
- Un fallo antes de publicar deja `destination_published = false`.
- Un fallo después de publicar deja el destino y un reporte `FAILED` con
  `destination_published = true`; nunca se declara éxito parcial.

## 7. Controles de seguridad

| Control | Implementación |
|---|---|
| Aislamiento | Root hijo directo de `.lab` con nombre `phase91*`; sin rutas externas |
| Autorización | Hold activo exige `--authorized` en preparación, solicitud y ejecución |
| Concurrencia | Lock exclusivo; una operación física a la vez |
| Autenticidad | Verificación de firmas y confianza antes de descifrar |
| Confidencialidad | age; identidad receptora privada; no se copia la clave de firma del origen |
| Integridad | SHA-256 de ciphertext, archivo interno, manifiesto y archivos extraídos |
| Path traversal | `safe_relative`, nombres de miembro controlados y raíz de extracción |
| Symlinks/hardlinks | Rechazo explícito durante la verificación del árbol |
| Permisos | Directorios privados; archivos restaurados con modo seguro esperado |
| Límites | 100 archivos, 10 MiB restaurados, 64 MiB de laboratorio, timeout de 60 s |
| No sobrescritura | Destino inexistente y publicación `RENAME_NOREPLACE` |
| Evidencia | Reporte, checkpoint y auditoría persistentes; fuente original intacta |
| Secretos | Reportes y SQLite sin material de clave privada; logs sin credenciales |

## 8. Reporte y verificación

El reporte incluye:

- Identificador de solicitud, artefacto y destino.
- Procedencia `LOCAL_LAB` y fuente (`backup_id`, `system_id`, `job_id`).
- Hashes de ciphertext, archivo interno, manifiesto y checksums.
- Lista de archivos con ruta, tamaño, modo y SHA-256.
- Directorios restaurados, archivos esperados/restaurados y bytes.
- Resultado de autenticidad, descifrado, integridad de archivo, integridad de
  checksums, verificación física y permisos.
- `application_recovery: NOT_CLAIMED`.
- Independencia del origen: sin FTPS, sin clave de firma, sin certificado del
  servidor, sin archivos de origen y sin repositorio de origen.
- Duración, timestamps, checkpoint y referencias de evidencia.

`verify` vuelve a comprobar el destino contra el reporte y devuelve `PASS` sólo
si todos los archivos, hashes y permisos coinciden. `reconcile` es de sólo
lectura: detecta solicitudes completadas sin destino o sin reporte, destinos
huérfanos, reportes pendientes y checkpoints inconsistentes.

## 9. Manejo de fallos

| Código | Etapa | Efecto |
|---|---|---|
| `ciphertext_checksum_mismatch` | Validación | Falla antes de descifrar o publicar |
| `signature_invalid` / clave desconocida | Validación | Falla antes de descifrar |
| `decryption_failed` | Descifrado | Falla sin publicar |
| `archive_integrity_mismatch` | Extracción | Falla sin publicar |
| `recovery_scope_mismatch` | Verificación | Falla sin publicar |
| `recovery_count_limit` / `recovery_size_limit` | Validación | Falla sin publicar |
| `destination_exists` | Publicación | No se reemplaza ningún archivo |
| `recovery_interrupted` | Ejecución | Requiere inspección y solicitud nueva |

Los fallos no convierten un resultado parcial en éxito. La evidencia de staging y
el reporte se conservan para auditoría.

## 10. Separación respecto de la simulación y de Fase 9.2

La recuperación física 9.1 es una ruta separada de la restauración simulada de
la API. `RestoreService` y `artifact_is_recoverable()` no se modificaron para
admitir `LOCAL_LAB` o `REAL`, y no se añadieron endpoints de recuperación física.
La CLI es el único punto de entrada de esta fase.

Fase 9.2 deberá abordar la recuperación lógica de MariaDB: importación del dump
SQL, base destino vacía, inventario de tablas/filas, claves foráneas, rutinas,
vistas, triggers y eventos. Esta fase 9.1 no ejecuta MariaDB ni declara que el
archivo `database.sql.gz` haya sido restaurado. Esa capacidad permanece
planificada y bloqueada por el hold y por las dependencias de laboratorio.

## 11. Decisiones

- Mantener el contrato de evidencia 8.3 sin cambios.
- Exigir una copia local antes de la recuperación; no leer el repositorio de
  origen durante la ejecución.
- No abrir la API ni `REAL` en esta fase.
- No reutilizar un destino fallido.
- No declarar recuperación de aplicación o base de datos.
- Tratar cualquier fallo posterior a la publicación como fallo explícito, no
  como éxito parcial.
- Conservar el hold y no retirar evidencias.
