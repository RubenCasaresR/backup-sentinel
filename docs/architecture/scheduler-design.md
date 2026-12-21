# Diseño del scheduler persistido

## 1. Modelo

Un `BackupSchedule` pertenece a un sistema y, opcionalmente, a una política.
Define:

- `kind`: `DAILY`, `WEEKLY`, `MONTHLY`, `INTERVAL` o `MANUAL`.
- `timezone`: zona IANA, por ejemplo `Europe/Madrid`.
- `local_time`: hora local `HH:MM` para cadencias de calendario.
- `weekday`: lunes `0` a domingo `6` para `WEEKLY`.
- `day_of_month`: 1 a 31 para `MONTHLY`.
- `interval_minutes`: intervalo para `INTERVAL`.
- `task_type`, `priority`, `enabled`, `max_attempts`,
  `retry_backoff_seconds` y `catch_up_grace_minutes`.
- `next_run_at` y `last_run_at` en UTC.

`MANUAL` no calcula `next_run_at`; se ejecuta solo mediante una acción explícita
del operador o mediante una ocurrencia manual futura.

## 2. Cálculo de la siguiente ejecución

El cálculo se realiza con `zoneinfo` y persiste siempre en UTC.

- `DAILY`: siguiente hora local válida.
- `WEEKLY`: siguiente día de semana y hora local.
- `MONTHLY`: siguiente día del mes; si no existe, se usa el último día válido.
- `INTERVAL`: `now + interval_minutes` desde la referencia.
- `MANUAL`: `null`.

Casos DST:

- Hora local inexistente: se desplaza al primer minuto válido, con un límite de
  180 minutos.
- Hora local ambigua: se usa `fold=0`.
- Un cambio de hora no duplica ocurrencias ni ejecuta dos veces el mismo
  `(schedule_id, scheduled_for)`.

La previsualización usa la misma aritmética sin persistir nada:

```http
POST /api/v1/schedules/preview
```

## 3. Evaluación de vencidos

En cada tick manual:

1. Se seleccionan schedules `enabled` con `next_run_at <= now`.
2. Si `now - scheduled_for` supera `catch_up_grace_minutes`, la ocurrencia se
   marca `MISSED` y el schedule avanza sin encolar.
3. Si está dentro de la ventana, se crea una ocurrencia `QUEUED` y se encola un
   trabajo idempotente.
4. La ocurrencia pasa por `QUEUED`, `RUNNING` y `COMPLETED` o `FAILED` según el
   resultado del worker simulado.
5. El schedule avanza `next_run_at` y actualiza `last_run_at`.

La ocurrencia usa `dedupe_key` y una restricción única para impedir duplicados.

## 4. Sin daemon

No hay proceso permanente, cron del sistema, timer, SSE ni WebSocket. El
scheduler solo avanza cuando se llama a:

```http
POST /api/v1/automation/run
```

Esto es deliberado para el modo de desarrollo ligero. Un scheduler de producción
requeriría bloqueo distribuido, identidad de worker, métricas, recuperación ante
caídas y autorización, que no forman parte de esta fase.

## 5. API de gestión

```http
GET   /api/v1/schedules
POST  /api/v1/schedules
GET   /api/v1/schedules/upcoming
POST  /api/v1/schedules/preview
GET   /api/v1/schedules/{id}
PATCH /api/v1/schedules/{id}
```

Cambiar `kind` en un schedule existente devuelve `409 invalid_schedule`; se debe
crear una definición nueva. Un nombre repetido para el mismo sistema devuelve
`409 duplicate_schedule_name`. Deshabilitar un schedule limpia `next_run_at`.

## 6. Límites

- No hay garantía de ejecución puntual ni de recuperación tras reinicio.
- No hay calendario de días festivos, ventanas de exclusión ni dependencias
  entre schedules.
- No hay ejecución paralela.
- No se ha validado contra PostgreSQL ni contra un servicio real.
- Los schedules demo no demuestran que un respaldo real pueda completarse.
