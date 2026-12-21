# Cola de trabajos con leasing

## 1. Propósito

La cola de Fase 6 coordina tareas simuladas de automatización sin añadir un
broker externo. Persiste cada trabajo en SQLite y expone su estado mediante la
API administrativa.

No sustituye a la cola de trabajos de respaldo de fases anteriores: es una capa
administrativa de automatización.

## 2. Modelo `JobQueueItem`

Campos principales:

- `occurrence_id`: opcional, único; vincula una ocurrencia de schedule.
- `system_id` y `backup_job_id`: contexto opcional.
- `task_type`: por ejemplo `BACKUP_FULL`, `VERIFY_BACKUP` o `AGENT_CHECK`.
- `status`: `QUEUED`, `RUNNING`, `COMPLETED`, `FAILED`, `CANCELLED` o
  `DEAD_LETTER`.
- `priority`: 0 a 100; mayor prioridad se reclama antes.
- `idempotency_key`: única.
- `available_at`: no se reclama antes de esta fecha.
- `attempts` y `max_attempts`: 1 a 10.
- `retry_base_seconds` y `retry_cap_seconds`: backoff.
- `lease_token`, `lease_expires_at` y `heartbeat_at`: fencing.
- `recovery_count`, `last_error_code`, `last_error` y `result`.
- `payload`, `is_simulated` y `real_operations_blocked`.

## 3. Ciclo de vida

```text
QUEUED -> RUNNING -> COMPLETED
                 -> FAILED
                 -> DEAD_LETTER
QUEUED -> CANCELLED
RUNNING -> (lease vencido) -> QUEUED
RUNNING -> (lease vencido, límite) -> DEAD_LETTER
```

- `enqueue` es idempotente por `idempotency_key`.
- `claim_next` selecciona el trabajo disponible de mayor prioridad y más antiguo,
  y emite un `lease_token` nuevo.
- `complete` exige el token vigente.
- `fail` decide si reintenta, falla de forma permanente o agota intentos.
- Un fallo permanente (`signature_invalid`, validación, política) pasa
  directamente a `DEAD_LETTER`.
- Un fallo transitorio se reencola con `available_at = now + backoff`.
- Al agotar `max_attempts`, el estado final es `FAILED`.

## 4. Reintentos

El backoff es exponencial y acotado:

```text
delay = min(retry_cap_seconds, retry_base_seconds * 2 ** (attempts - 1))
```

La cola no reintenta `DEAD_LETTER`. Un operador debe revisar el error y crear una
nueva tarea; no existe endpoint de resolución manual de la cola en esta fase.

## 5. Leases y recuperación

El claim establece un lease de corta duración. Si el proceso no completa ni falla
antes de `lease_expires_at`:

1. `JobRecoveryService.recover_expired(now)` encuentra el trabajo `RUNNING`.
2. Incrementa `recovery_count`.
3. Reencola con un nuevo `lease_token` si no se superó el límite.
4. Si se superó, marca `DEAD_LETTER` con `recovery_limit_exceeded`.
5. Un `complete` o `fail` con el token anterior devuelve `stale_lease`.

La recuperación es manual: ocurre al inicio del tick o cuando se invoca el
servicio. No hay monitor de leases en segundo plano.

## 6. API

```http
GET /api/v1/automation/jobs
```

Filtros: `status`, `task_type`, `system_id`, paginación y búsqueda.

```http
GET /api/v1/automation/history
```

Filtros: `schedule_id`, `status` de ocurrencia y `queue_status`.

```http
POST /api/v1/automation/run
```

Procesa como máximo un trabajo disponible por tick.

## 7. Límites

- Un solo slot de concurrencia; sin workers paralelos.
- Sin broker, sin bloqueo distribuido y sin fencing entre procesos reales.
- Sin prioridad con aging ni cuotas por sistema.
- Sin reintento manual desde la API.
- Sin garantía de entrega exactly-once más allá de la idempotencia local.
- Los trabajos demo son metadatos; no ejecutan transferencia ni restauración.
