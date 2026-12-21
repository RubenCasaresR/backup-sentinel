# Guía de almacenamiento externo — Fase 4

## Alcance

Esta guía cubre el uso administrativo de ubicaciones locales o externas
**simuladas** en Fase 4. No monta discos, no formatea, no usa `sudo` y no
acredita compatibilidad con un disco físico o con NEUBOX. Las rutas deben estar
dentro de raíces configuradas explícitamente.

## Configuración de raíces

```bash
export SENTINEL_STORAGE_ROOTS='primary=/home/<USER>/backup-sentinel-data/primary;secondary=/home/<USER>/backup-sentinel-data/secondary'
export SENTINEL_STORAGE_MINIMUM_FREE_BYTES=67108864
export SENTINEL_STORAGE_WARNING_PERCENT=75
export SENTINEL_STORAGE_CRITICAL_PERCENT=90
export SENTINEL_STORAGE_BLOCK_PERCENT=95
```

Las rutas deben ser absolutas. No usar `/`, `..`, symlinks ni rutas de sistema.
Para desarrollo, las pruebas usan directorios temporales dentro del proyecto.
La API rechaza una raíz no autorizada con `422 unauthorized_storage_root`.

## Crear una ubicación

```http
POST /api/v1/storage

{
  "name": "Disco externo simulado",
  "storage_type": "EXTERNAL",
  "root_alias": "secondary",
  "location_reference": "external/demo",
  "configured_capacity_bytes": 8388608,
  "total_bytes": 8388608,
  "available_bytes": 8388608,
  "reserved_bytes": 0,
  "minimum_free_bytes": 0,
  "warning_percent": 75,
  "critical_percent": 90,
  "block_percent": 95,
  "is_primary": false,
  "operation_mode": "SIMULATED"
}
```

`operation_mode=REAL` devuelve `403 real_operations_disabled`. Para tipos
`LOCAL` y `WINDOWS_DIRECTORY`, el motor crea el directorio de ubicación con modo
privado. Para `EXTERNAL`, `HDD`, `SSD` y `NAS`, no se crea un montaje ni se
inventa capacidad.

## Consulta operativa

```bash
BASE=http://127.0.0.1:8000/api/v1
curl "$BASE/storage"
curl "$BASE/storage/summary"
curl "$BASE/storage/usage-by-system"
curl "$BASE/storage/{location_id}/capacity"
curl "$BASE/storage/{location_id}/health"
curl "$BASE/storage/alerts"
```

`capacity` persiste una instantánea administrativa. `health` sin escenario
inspecciona de forma read-only la ruta autorizada; con `scenario` simula un
estado sin escribir.

## Escenarios de salud

| Escenario | Estado esperado | Escrituras |
|---|---|---|
| `connected` | `AVAILABLE` | Sí, si espacio suficiente |
| `disconnected` | `OFFLINE` | No |
| `read_only` | `READ_ONLY` | No |
| `full` | `FULL` | No |
| `wrong_device` | `UNVERIFIED` | No |
| `mountpoint_without_device` | `OFFLINE` | No |

Los escenarios son deterministas y no representan un disco real. La identidad
de dispositivo puede declararse con `device_identity`; si no coincide con
`.sentinel-volume.json` o `dev:<st_dev>`, se bloquean las escrituras.

## Capacidad y bloqueo

- `warning_percent` marca `LOW_SPACE` con nivel `warning`; las escrituras siguen
  permitidas.
- `critical_percent` marca `LOW_SPACE` con nivel `critical`; siguen permitidas
  mientras no se alcance el bloqueo.
- `block_percent` marca `FULL` y bloquea escrituras.
- `minimum_free_bytes` reserva margen adicional; si el espacio libre después de
  reservas es menor o igual, se bloquea.
- El mínimo efectivo es el mayor entre la ubicación y
  `SENTINEL_STORAGE_MINIMUM_FREE_BYTES`.
- `capacity_verified=false` y `source=SIMULATED` indican que la capacidad no fue
  medida físicamente.

## Reconciliación

```http
POST /api/v1/storage/reconciliation/preview

{
  "storage_location_id": null,
  "include_orphans": true,
  "max_files": 200
}
```

Es una operación de solo lectura: crea un informe y auditoría, no adopta
huérfanos ni borra archivos. Un informe `PARTIAL` indica incidencias o límite de
escaneo.

## Comprobaciones antes de operar

1. La raíz está en `SENTINEL_STORAGE_ROOTS` y no es symlink.
2. La ubicación tiene una referencia relativa y única.
3. `operation_mode` es `SIMULATED`.
4. La capacidad está etiquetada como simulada/no verificada.
5. El estado `health` permite escrituras.
6. La reconciliación no muestra archivos perdidos o hashes distintos.
7. No se confunde una copia local con protección física independiente.

## Prohibiciones

No montar o formatear discos, escribir fuera de las raíces, usar datos reales,
publicar la API en red, ni presentar una métrica simulada como capacidad real.
