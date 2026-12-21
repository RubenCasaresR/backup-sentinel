# Máquina de estados de jobs y restauraciones

## Principio

El estado administrativo es metadato. Cambiar de estado no ejecuta motores reales. Las transiciones están centralizadas en `backend/app/core/state_machine.py` y se aplican en `backend/app/services/simulation.py`.

## Job de backup

```mermaid
stateDiagram-v2
    [*] --> REQUESTED
    REQUESTED --> QUEUED
    REQUESTED --> BLOCKED
    REQUESTED --> CANCELLED
    QUEUED --> RUNNING
    QUEUED --> BLOCKED
    QUEUED --> CANCELLED
    RUNNING --> ENCRYPTING
    RUNNING --> FAILED
    RUNNING --> BLOCKED
    RUNNING --> CANCELLED
    ENCRYPTING --> TRANSFERRING
    ENCRYPTING --> FAILED
    ENCRYPTING --> BLOCKED
    ENCRYPTING --> CANCELLED
    TRANSFERRING --> VERIFYING
    TRANSFERRING --> FAILED
    TRANSFERRING --> BLOCKED
    TRANSFERRING --> CANCELLED
    VERIFYING --> COMPLETED
    VERIFYING --> FAILED
    VERIFYING --> BLOCKED
    BLOCKED --> QUEUED
    BLOCKED --> FAILED
    BLOCKED --> CANCELLED
    COMPLETED --> [*]
    FAILED --> [*]
    CANCELLED --> [*]
```

### Invariantes

- `COMPLETED` exige un `backup_artifact_id` enlazado, del mismo `system_id`.
- El artefacto debe estar `ENCRYPTED`, `VERIFIED` en autenticidad y `VERIFIED` en verificación.
- Si falta el artefacto o no está verificado, la transición devuelve 409 (`artifact_not_linked` o `artifact_not_verified`).
- `COMPLETED`, `FAILED` y `CANCELLED` son terminales para simulación.
- `BLOCKED` es recuperable: puede volver a `QUEUED` o terminar en `FAILED`/`CANCELLED`.
- No se permite saltar de `REQUESTED` directamente a `COMPLETED`.

### Escenarios simulados

| Escenario | Flujo | Resultado |
|---|---|---|
| `success` | QUEUED → RUNNING → ENCRYPTING → TRANSFERRING → VERIFYING | Crea artefacto verificado; COMPLETED |
| `failure` | QUEUED → RUNNING | FAILED; sin artefacto |
| `incomplete` | QUEUED → RUNNING → ENCRYPTING → TRANSFERRING | BLOCKED; alerta |
| `blocked` | BLOCKED desde REQUESTED | BLOCKED; alerta |
| `success` desde BLOCKED | BLOCKED → QUEUED → … | Reintento simulado |

Si no hay almacenamiento primario activo, el escenario exitoso termina en `BLOCKED` con alerta; no se crea artefacto.

## Solicitud de restauración

```mermaid
stateDiagram-v2
    [*] --> REQUESTED
    REQUESTED --> VALIDATING
    REQUESTED --> BLOCKED
    REQUESTED --> CANCELLED
    VALIDATING --> READY
    VALIDATING --> FAILED
    VALIDATING --> BLOCKED
    READY --> RUNNING
    READY --> BLOCKED
    READY --> CANCELLED
    RUNNING --> COMPLETED
    RUNNING --> FAILED
    RUNNING --> BLOCKED
    BLOCKED --> VALIDATING
    BLOCKED --> READY
    BLOCKED --> CANCELLED
    COMPLETED --> [*]
    FAILED --> [*]
    REJECTED --> [*]
    CANCELLED --> [*]
```

### Invariantes

- Crear una solicitud no restaura nada.
- Si el artefacto no está cifrado/verificado/auténtico, la solicitud nace `BLOCKED`.
- Una solicitud bloqueada por artefacto no recuperable no se completa con una simulación `success`; sigue `BLOCKED` con `artifact_not_verified`.
- `COMPLETED` vuelve a comprobar la recuperabilidad del artefacto y fija `verification_result=VERIFIED`.
- `COMPLETED`, `FAILED`, `REJECTED` y `CANCELLED` son terminales.
- `BLOCKED` puede reintentarse solo si el artefacto es recuperable.

### Escenarios simulados de restauración

| Escenario | Resultado |
|---|---|
| `success` y artefacto recuperable | VALIDATING → READY → RUNNING → COMPLETED |
| `failure` | VALIDATING → READY → RUNNING → FAILED |
| `incomplete` | Se trata como fallo determinista en esta fase |
| `blocked` | BLOCKED |
| Artefacto no recuperable | BLOCKED; no se ejecuta restauración |

## Errores

- `409 invalid_job_transition`: transición no permitida.
- `409 invalid_restore_transition`: transición no permitida.
- `409 job_finished` / `restore_finished`: estado terminal.
- `409 artifact_not_linked`: falta artefacto para completar.
- `409 artifact_not_verified`: artefacto no verificado.
- `403 real_operations_disabled`: modo REAL.

La máquina de estados se prueba de forma directa e indirecta en las pruebas 11–14.
