# Motor de automatización ligera

## 1. Propósito y alcance

La Fase 6 añade automatización administrativa explícita sobre la API local:
schedules persistidos, ocurrencias, cola con leasing, reintentos acotados,
recuperación de leases vencidos, monitorización y notificaciones locales.

No se añade un daemon, un servicio en segundo plano, APScheduler, Celery, Redis,
RabbitMQ ni un worker distribuido. El avance de schedules y el drenaje de la cola
ocurren únicamente cuando un operador invoca:

```http
POST /api/v1/automation/run
```

Todas las tareas son simuladas. El motor no abre conexiones a NEUBOX, no lee
discos reales, no descarga archivos, no restaura datos y no ejecuta operaciones
destructivas.

## 2. Componentes

| Componente | Responsabilidad |
|---|---|
| `SchedulerService` | CRUD de schedules, preview y avance de ocurrencias |
| `JobQueueService` | Encolado, prioridad, claim, lease, éxito, fallo y cancelación |
| `RetryPolicyService` | Backoff exponencial, fallos transitorios y permanentes |
| `JobRecoveryService` | Leases vencidos y schedules vencidos recuperables |
| `AutomationService` | Tick manual, resumen e historial |
| `WorkerService` | Procesamiento simulado de una tarea |
| `HealthMonitor` | Comprobaciones locales de componentes |
| `RPOMonitor` | Edad del último artefacto recuperable |
| `AlertEngine` | Reglas, deduplicación y resolución de alertas |
| `NotificationService` | Bandeja local `IN_APP` |

## 3. Orden del tick manual

`AutomationService.run_once(now)` ejecuta, en este orden:

1. Recuperar leases de cola vencidos (`recover_expired`).
2. Evaluar schedules vencidos dentro de la ventana de catch-up.
3. Marcar ocurrencias fuera de ventana como `MISSED`.
4. Reclamar como máximo un trabajo disponible.
5. Procesarlo con el worker simulado y registrar el resultado.

La respuesta incluye `due_schedules`, `enqueued`, `missed`, `recovered`,
`recovery_exhausted`, `processed`, `queue_status`, `result` y `notes`.

Un tick puede devolver `processed=0` si no hay trabajo disponible. Esto no
significa que el sistema esté sano: solo indica que la cola está vacía.

## 4. Idempotencia y concurrencia

- Cada ocurrencia usa una clave única `(schedule_id, scheduled_for)`.
- Cada trabajo usa `idempotency_key` única; un encolado repetido devuelve el
  trabajo existente.
- El claim usa un `lease_token` opaco y `lease_expires_at`.
- Completar o fallar con un token anterior devuelve `stale_lease`.
- La concurrencia efectiva es de un solo slot por ciclo.
- La recuperación nunca convierte un trabajo tardío en éxito.

## 5. Auditoría

Se registran acciones como `schedule.create`, `schedule.update`,
`automation.run`, `automation.tick`, `queue.*`, `monitoring.check`,
`alert.acknowledge`, `alert.resolve` y `notification.read`.

La auditoría es append-only. Las operaciones automáticas se marcan como
simuladas y no se presentan como evidencia de ejecución real.

## 6. API

```http
GET    /api/v1/schedules
POST   /api/v1/schedules
GET    /api/v1/schedules/upcoming
POST   /api/v1/schedules/preview
GET    /api/v1/schedules/{id}
PATCH  /api/v1/schedules/{id}
GET    /api/v1/automation/summary
GET    /api/v1/automation/history
GET    /api/v1/automation/jobs
POST   /api/v1/automation/run
```

Filtros relevantes:

- schedules: `system_id`, `enabled`, `kind`.
- historial: `schedule_id`, `status`, `queue_status`.
- cola: `status`, `task_type`, `system_id`.

## 7. Límites de seguridad

- Autenticación y RBAC globales desde Fase 7 (`automation.read/write/run`); no
  existe aislamiento por tenant.
- Sin bloqueo distribuido ni worker remoto.
- Sin garantía de ejecución puntual: no hay daemon.
- Sin motores reales, cifrado real, transferencia real ni restauración real.
- SQLite local; PostgreSQL no validado en ejecución.
- Una automatización correcta en demo no acredita capacidad operativa.
