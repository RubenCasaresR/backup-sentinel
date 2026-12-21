# Motor de retención — Fase 4

## Principio

La retención de Fase 4 es **solo de previsualización**. Calcula qué artefactos
podrían quedar fuera de las ventanas y cuánto espacio sería recuperable, pero no
borra archivos, filas, copias ni evidencias. La ejecución física queda
deshabilitada por código.

## Configuración por política

Cada `BackupPolicy` aporta:

- `retention_days`: ventana diaria en días.
- `weekly_retention_weeks`: ventana semanal; el motor usa
  `weekly_retention_weeks * 7` días.
- `monthly_retention_months`: ventana mensual; el motor usa
  `monthly_retention_months * 30` días para la elegibilidad.
- `minimum_copies`: mínimo de copias recuperables que deben conservarse.
- `protect_pinned`: conserva artefactos fijados.

Solo se evalúan políticas habilitadas. Si no hay políticas habilitadas, el plan
devuelve una advertencia y cero candidatos.

## Reglas de protección

Antes de declarar un candidato, el motor conserva:

1. Artefactos fijados cuando la política lo permite.
2. El último respaldo recuperable.
3. Las primeras `minimum_copies` copias recuperables más recientes.
4. La única copia recuperable del sistema.
5. Artefactos que no son recuperables, para revisión manual.
6. Artefactos dentro de la ventana diaria.
7. El representante semanal más reciente dentro de la ventana semanal.
8. El representante mensual más reciente dentro de la ventana mensual.

Las reglas semanal y mensual se aplican después de la ventana diaria. Un
artefacto protegido aparece en `retained`; los demás aparecen en `candidates`.

## Endpoint

```http
POST /api/v1/retention/preview

{
  "system_id": null,
  "policy_id": null,
  "dry_run": true
}
```

Respuesta resumida:

```json
{
  "dry_run": true,
  "execution_enabled": false,
  "deletion_performed": false,
  "candidates": [],
  "retained": [],
  "reclaimable_bytes": 0,
  "warnings": ["Retention execution is disabled in Phase 4; this is a dry-run plan only."]
}
```

`dry_run=false` devuelve `403 retention_execution_disabled`. La previsualización
autenticada registra `retention.preview` en auditoría; no modifica artefactos ni
archivos.

## Relación con la API de almacenamiento

`GET /api/v1/storage/summary` incluye `retention_candidates` y
`reclaimable_bytes` calculados con la misma previsualización global. Son
métricas de planificación, no una autorización de borrado.

## Pruebas y límites

La prueba `test_25_retention_preview_protects_minimum_and_pinned` verifica
ventanas, mínimo de copias, pin, último respaldo y respuesta de ejecución
deshabilitada. Fase 4 no implementa:

- ejecución de borrado;
- aprobación de dos personas;
- retención legal/WORM;
- compactación del catálogo;
- cálculo de espacio real frente a cuotas del sistema de archivos.
