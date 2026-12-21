# Adaptadores de motores (Fase 3)

## Objetivo

Separar la administración de metadatos de las operaciones de backup/transferencia/restauración. En Fase 3 solo existen implementaciones simuladas; el modo real está cerrado por diseño.

## Interfaces

`backend/app/adapters/base.py` define:

- `BackupEngine.plan(system_id, job_id, size_bytes) -> BackupPlan`
- `TransferEngine.transfer(system_id, job_id, size_bytes) -> TransferPlan`
- `StorageEngine.inspect(location_reference, configured_bytes, available_bytes) -> dict`
- `VerificationEngine.verify(system_id, job_id, sha256) -> VerificationPlan`
- `RestoreEngine.restore(artifact_id, destination) -> RestorePlan`

Todos los resultados incluyen `mode`, `provenance`, `ok` y, cuando aplica, un `reason`. Los planes de backup incluyen tamaño, SHA-256, `key_id`, versión de manifiesto y referencia relativa de almacenamiento.

## Implementaciones simuladas

`backend/app/adapters/simulated.py`:

- Nunca abre archivos, sockets, subprocess ni credenciales.
- Genera SHA-256 determinista a partir de `system_id`, `job_id` y tamaño.
- Devuelve transferencias exitosas y verificaciones con cifrado, autenticidad y verificación simulados.
- Devuelve un reporte de restauración simulado.
- La inspección de almacenamiento devuelve `capacity_verified: false` y `provenance: simulated`.

La simulación es determinista para la misma entrada, pero las referencias incluyen el identificador del job para evitar colisiones de metadatos.

## Fábrica y bloqueo real

`backend/app/adapters/factory.py`:

```python
def build_adapters(mode=ExecutionMode.SIMULATED):
    if mode is not ExecutionMode.SIMULATED:
        raise RealAdaptersDisabled('Real engine adapters are disabled in Phase 3')
    return AdapterBundle(...)
```

Consecuencias:

- `build_adapters(REAL)` lanza `RealAdaptersDisabled`.
- La API rechaza jobs/restauraciones con `execution_mode=REAL` antes de cualquier operación.
- El servicio de simulación rechaza un job si su modo no es `SIMULATED`.
- No existe ruta de código que invoque OpenSSL, FTPS/SFTP real, SSH, mariadb/mysql o shell.

## Integración con servicios

`SimulationService` orquesta el pipeline simulado:

1. Valida que el trabajo no esté en estado terminal o activo indebido.
2. Transiciona por estados explícitos.
3. Obtiene almacenamiento primario activo.
4. Ejecuta plan, transferencia y verificación simulados.
5. Crea `BackupArtifact` con `execution_mode=SIMULATED` e `is_demo` heredado del job.
6. Enlaza el artefacto y registra auditoría.

Si no hay almacenamiento primario activo, el job termina `BLOCKED`; no se inventa un éxito ni se escribe en disco.

## Restauración

La simulación de restauración solo avanza si el artefacto está cifrado, auténtico y verificado. Si no lo está:

- La solicitud se marca `BLOCKED` y `verification_result=BLOCKED`.
- Una simulación posterior no la completa mientras el artefacto siga no recuperable.
- No se ejecuta ningún comando de restauración.

## Contrato para una fase futura

Los adaptadores reales requerirán, como mínimo:

- Identidad y autorización de agente.
- Cifrado y gestión de claves fuera de la API administrativa.
- Almacenamiento con cuotas y verificación real.
- Canal de control autenticado, idempotencia y reintentos.
- Observabilidad sin exponer secretos.
- Pruebas de laboratorio aisladas, no en producción.

Nada de esto se implementó ni se simuló como aprobado en Fase 3.
