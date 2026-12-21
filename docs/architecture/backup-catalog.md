# Catálogo de respaldos — Fase 4

## Propósito

El catálogo administrativo registra metadatos de artefactos de respaldo y de sus
copias secundarias. No es el journal del repositorio local-first de Fase 2.1:
aquel conserva paquetes cifrados y offsets de descarga; este catálogo conserva
identidad, ubicación, hashes y estado lógico para la API administrativa.

Estado: **IMPLEMENTED**, **SIMULATED**, **RUNTIME VERIFIED** solo con archivos
pequeños y rutas temporales autorizadas.

## Modelo

### `backup_artifacts`

- `id` UUID.
- `system_id`, `hosting_account_id` y `retention_policy_id` opcionales cuando el
  origen no los conoce.
- `storage_location_id` obligatorio.
- `backup_type`: `FULL`, `FILES` o `DATABASE`.
- `agent_identity` opcional.
- `size_bytes >= 0`, `sha256` hexadecimal de 64 caracteres.
- `encryption_status`, `authenticity_status`, `verification_status`.
- `catalog_status`: `CATALOGED`, `RECEIVED`, `AUTHENTICATED`, `VERIFIED`,
  `RESTORED`, `INVALID` o `MISSING`.
- `recovery_status`: `NOT_REQUESTED`, `REQUESTED`, `COMPLETED`, `FAILED` o
  `BLOCKED`.
- `storage_reference` relativa a la ubicación; única por ubicación.
- `manifest_version`, `manifest_valid`, `key_id`.
- `physical_expected`: indica si debe existir un archivo físico.
- `is_pinned`, `pin_reason`.
- `last_verified_at`, `execution_mode`, timestamps e `is_demo`.

### `backup_copies`

- `artifact_id` y `storage_location_id`; únicos en conjunto.
- `size_bytes`, `sha256`, `storage_reference` únicos por ubicación.
- `status`: `PENDING`, `COPYING`, `VERIFIED`, `FAILED` o `MISSING`.
- `attempts`, `last_error`, `verified_at`.
- timestamps e `is_demo`.

## Registro desde archivo

`BackupCatalogService.register_from_file` solo acepta una referencia relativa y
un archivo regular dentro de una raíz autorizada. Rechaza symlinks, escapes,
referencias duplicadas y archivos ausentes. Calcula tamaño y SHA-256, crea el
artefacto con `physical_expected=True` y `execution_mode=SIMULATED`, y registra
la acción `backup.register` en auditoría.

El servicio no ejecuta cifrado, no verifica firmas reales y no acredita que el
archivo sea un respaldo restaurable. Los estados iniciales son conservadores:
`RECEIVED`, cifrado/autenticidad/verificación pendientes.

## Recuperabilidad

Un artefacto se considera recuperable para la retención y el catálogo cuando:

- `verification_status == VERIFIED`;
- `authenticity_status == VERIFIED`;
- `encryption_status == ENCRYPTED`;
- `catalog_status` no es `INVALID` ni `MISSING`.

Esta condición es administrativa. No demuestra que una restauración real haya
sido ejecutada.

## Consulta

- `GET /api/v1/backups` con filtros `system_id`, `storage_location_id`,
  `catalog_status`, `recovery_status`, `backup_type`, `is_pinned`,
  `verification_status`, `authenticity_status` y `encryption_status`.
- `GET /api/v1/backups/{id}`.
- `GET /api/v1/backups/{id}/copies`.

La paginación usa `page`, `page_size`, `search`, `sort` y `order` con allowlist.

## Límites

- Catálogo y archivos físicos son conceptos separados; una fila puede ser
  huérfana o apuntar a un archivo dañado.
- No se adopta automáticamente un archivo huérfano.
- No se borran artefactos ni copias.
- No hay deduplicación física ni garbage collection.
- Los hashes de archivos físicos solo detectan corrupción; no sustituyen firmas.
- La integración con el motor real y Restic queda fuera de Fase 4.
