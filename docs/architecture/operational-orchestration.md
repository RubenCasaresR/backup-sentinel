# Arquitectura — Orquestación operativa local (Fase 8.3)

- Fecha: 2026-12-10
- Ámbito: scheduler persistente, cola única, dispatcher y motor seguro 8.2 en `LOCAL_LAB`
- Estado: implementación local verificada; producción e integración empresarial **NO-GO**

## 1. Objetivo

La Fase 8.3 conecta la automatización persistente de Fase 6 con el motor de
transferencia segura de Fase 8.2 sin crear un segundo scheduler, una segunda
cola ni un segundo motor. El flujo es explícito, de un solo slot y sin procesos
en segundo plano:

```text
BackupSchedule
  -> ScheduleOccurrence (clave de deduplicación)
  -> BackupJob (un único job por ocurrencia LOCAL_LAB)
  -> JobQueueItem (un único item de cola por ocurrencia)
  -> AutomationWorker / JobDispatcher
  -> run_secure_queue_item (motor 8.2 sobre el mismo job y queue item)
  -> BackupArtifact
  -> ocurrencia, job y cola COMPLETED
```

## 2. Límites de confianza y modos

| Modo | Ejecución | Uso |
|---|---|---|
| `SIMULATED` | Simulación existente | Comportamiento administrativo por defecto |
| `LOCAL_LAB` | Fixtures locales + motor 8.2 aislado | Demostración operativa 8.3 |
| `REAL` | Bloqueado | Nunca disponible en esta fase |

Reglas:

- `REAL` se rechaza en creación de schedule, scheduler, dispatcher y motor.
- `LOCAL_LAB` exige autorización interna explícita (`local_lab_authorized` o
  `--authorized`) y un `RESOURCE-HOLD` respetado.
- El modo se elige solo desde un backend confiable. `ScheduleCreate` no acepta
  `execution_mode`; `ScheduleRead` lo devuelve como campo aditivo.
- El frontend no ofrece selección de modo ni ejecuta operaciones locales.
- `LOCAL_LAB` solo admite `BACKUP_FILES`.

## 3. Aislamiento

- Root: `.lab/phase83` (ignorado por Git).
- SQLite propia: `.lab/phase83/state/admin.sqlite3`.
- Scheduler, ocurrencias, jobs, cola, artefactos, auditoría y alertas comparten
  esa base aislada.
- No se reutiliza la SQLite administrativa de `LOCAL DEMO` ni las bases de
  Fase 8.1/8.2.
- Repositorio de artefactos, fixtures, claves, TLS, staging, informes y
  checkpoints viven bajo el mismo root.
- El servidor FTPS es efímero, escucha solo en loopback y se detiene al finalizar.

Límites predeterminados:

- 10 MiB de origen.
- 100 archivos.
- 64 MiB de laboratorio.
- Timeout de 60 segundos.
- Concurrencia de worker: 1.
- Lease: 300 segundos.
- Máximo de intentos: 3; backoff base 5 segundos.

## 4. Componentes

### 4.1 Scheduler

`SchedulerService` evalúa schedules únicamente mediante un tick explícito. Para
`LOCAL_LAB`:

1. Crea o reutiliza la ocurrencia por `dedupe_key`.
2. Si está fuera de la ventana de catch-up, la marca `MISSED` sin job.
3. Si es válida, crea un `BackupJob` `LOCAL_LAB` en `QUEUED` y lo audita.
4. Encola un `JobQueueItem` no simulado con `real_operations_blocked=true`.
5. Enlaza ocurrencia, job y queue item; después avanza `next_run_at`.

Un schedule `LOCAL_LAB` sin autorización no avanza ni crea registros. Un
schedule `REAL` se contabiliza como bloqueado y no se ejecuta.

### 4.2 Cola y worker

Se reutiliza `JobQueueService` y `AutomationWorker`:

- `LocalLab` usa el mismo item de cola creado por el scheduler; no se crea una
  cola paralela.
- `JobDispatcher` recibe `local_lab_executor`; valida modo, tarea, job y sistema
  antes de invocar el motor.
- El worker confirma el claim antes de ejecutar y vuelve a leer el item para no
  completar dos veces un trabajo que el motor ya finalizó.
- Los fallos transitorios vuelven a `QUEUED`; los permanentes terminan en
  `FAILED` o `DEAD_LETTER` según la política acotada.
- Los heartbeats se actualizan al reclamar y en cada avance del motor.

### 4.3 Motor seguro

`run_secure_queue_item()` es la entrada 8.3 del motor 8.2. Recibe `queue_id`,
`token` y `job_id` preexistentes y:

- valida el lease y el job;
- genera paquete cifrado y firmado;
- publica y transfiere por FTPS con TLS;
- descarga, descifra y verifica;
- registra el artefacto una sola vez;
- completa la ocurrencia y deja el checkpoint final.

El camino CLI histórico de 8.1/8.2 se conserva mediante adaptadores internos.

### 4.4 Checkpoints, recuperación y reconciliación

- Checkpoints: `state/checkpoints/<queue_id>.json` con estado `RUNNING`,
  estados de etapa (`ENCRYPTING`, `TRANSFERRING`, `VERIFYING`), `COMPLETED` o
  `FAILED`, más `last_stage` cuando aplica.
- Un checkpoint no sustituye la validación criptográfica ni el catálogo.
- `JobRecoveryService` recupera leases vencidos: un job `LOCAL_LAB` vuelve a
  `QUEUED` mientras queden intentos; al agotarse termina `FAILED` y la
  ocurrencia `FAILED`.
- No se reanuda un parcial ni se confía en un artefacto no registrado.
- `reconcile()` es estrictamente de lectura: compara payloads registrados,
  payloads huérfanos e informes `VERIFIED_PENDING_DATABASE`. No borra ni
  registra nada.

### 4.5 Alertas y auditoría

- Los fallos `LOCAL_LAB` permanentes crean una `Alert` local deduplicada en la
  base aislada y una notificación `IN_APP`.
- La recuperación revisa items `DEAD_LETTER` y crea o reutiliza la alerta.
- Se auditan creación de schedule, ocurrencia, job, encolado, transiciones
  seguras, verificación, dispatch y recuperación.
- La auditoría no contiene material privado, contraseñas ni contenido de
  fixtures.

## 5. Idempotencia y estados

- La ocurrencia se identifica por `schedule_id` + `scheduled_for`.
- El queue item usa el mismo `dedupe_key` de la ocurrencia.
- El artefacto se registra una sola vez por job.
- Un tick repetido para la misma fecha no debe generar una segunda ejecución;
  el schedule ya avanzó y la ocurrencia existente se reutiliza.
- Estados terminales esperados: ocurrencia `COMPLETED`, job `COMPLETED`, queue
  `COMPLETED`; en fallo permanente: `BLOCKED -> FAILED` en el job y
  `FAILED`/`DEAD_LETTER` en la cola.

## 6. Fuera de alcance

- Scheduler en daemon, cron, systemd o worker persistente.
- Docker, MariaDB, PostgreSQL, Redis, Celery o RabbitMQ.
- Operaciones `REAL`, restauración empresarial, retención destructiva o
  integración con NEUBOX.
- Alta disponibilidad, recuperación multi-host o RPO/RTO de producción.
