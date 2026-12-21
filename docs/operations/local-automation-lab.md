# Guía — Laboratorio de automatización local (Fase 8.3)

- Fecha: 2026-12-10
- Ámbito: operación manual del scheduler, cola y transferencia segura en `.lab/phase83`
- Estado: **PASS local**; no usar como guía de producción

## 1. Requisitos y seguridad

- Ejecutar desde `/ruta/al/proyecto/backup-sentinel`.
- Entorno virtual: `.lab/venv/bin/python`.
- Mantener `.lab/phase21/RESOURCE-HOLD` activo. No borrarlo ni modificarlo.
- No ejecutar Docker, MariaDB, PostgreSQL, NEUBOX ni servicios persistentes.
- No modificar la SQLite de `LOCAL DEMO`.
- No borrar artefactos, informes ni checkpoints de evidencia.
- No ejecutar `REAL`, retención destructiva ni operaciones con datos reales.
- No hay daemon, cron ni worker en segundo plano. Cada paso es explícito y de
  un solo slot.

La autorización es de doble control:

1. El hold debe existir.
2. El comando debe incluir `--authorized` para tick, process y recover.

`--authorized` no elimina el hold; autoriza una operación local concreta.

## 2. Preparación

```bash
.lab/venv/bin/python -m backend.app.lab.phase83 --root .lab/phase83 prepare
```

Crea fixtures, claves, material TLS y la SQLite aislada. La salida incluye
`hold_active`, límites, `system_id`, `storage_location_id` y estado
`PREPARED`. `prepare` no ejecuta transferencias.

## 3. Crear un schedule

```bash
.lab/venv/bin/python -m backend.app.lab.phase83 --root .lab/phase83 \
  schedule --name phase83-official --due-now
```

El schedule es `LOCAL_LAB`, `BACKUP_FILES`, no simulado y con `next_run_at`
inmediato cuando se usa `--due-now`. No existe flag para crear `REAL`.

## 4. Evaluar y procesar

```bash
.lab/venv/bin/python -m backend.app.lab.phase83 --root .lab/phase83 \
  tick --authorized

.lab/venv/bin/python -m backend.app.lab.phase83 --root .lab/phase83 \
  process --authorized
```

- `tick` crea a lo sumo una ocurrencia, un job y un queue item por schedule
  vencido. Devuelve `due_schedules`, `enqueued`, `enqueued_local_lab`, `missed`
  y bloqueos.
- `process` reclama un solo item y ejecuta el motor seguro completo. Un fallo
  transitorio vuelve a la cola; uno permanente termina en `FAILED` o
  `DEAD_LETTER` y genera alerta local.
- No repetir `process` esperando una segunda transferencia si no hay trabajo:
  devuelve `IDLE`.

También existe el flujo de una orden:

```bash
.lab/venv/bin/python -m backend.app.lab.phase83 --root .lab/phase83 \
  run --authorized --name phase83-official
```

## 5. Verificación e inspección

```bash
.lab/venv/bin/python -m backend.app.lab.phase83 --root .lab/phase83 \
  inspect --queue-id <QUEUE_ID>

.lab/venv/bin/python -m backend.app.lab.phase83 --root .lab/phase83 \
  verify --backup-id <ARTIFACT_ID>
```

`inspect` muestra queue, job, ocurrencia, artefacto y conteos por estado.
`verify` vuelve a comparar el payload descargado con los fixtures y actualiza la
fecha de última verificación; no publica un artefacto nuevo.

## 6. Recuperación y reconciliación

```bash
.lab/venv/bin/python -m backend.app.lab.phase83 --root .lab/phase83 \
  recover --authorized

.lab/venv/bin/python -m backend.app.lab.phase83 --root .lab/phase83 \
  reconcile
```

- `recover` procesa leases vencidos con un máximo de 10 jobs. No confía en
  parciales y no duplica artefactos.
- `reconcile` es de solo lectura. Revisa payloads registrados, huérfanos e
  informes pendientes. No borra, registra ni repara automáticamente.

## 7. Estado del laboratorio

```bash
.lab/venv/bin/python -m backend.app.lab.phase83 --root .lab/phase83 status
```

Muestra existencia de base, claves y TLS, hold, artefactos, jobs, schedules,
ocurrencias, cola, cuarentena y uso de disco.

## 8. Evidencia oficial 2026-12-10

Flujo ejecutado sobre `.lab/phase83` con `--authorized` y hold activo:

| Elemento | Valor |
|---|---|
| Sistema | `5211dce5-5f7a-4a8a-aa78-46a9db4c9694` |
| Storage | `b6f16dcd-308f-45c2-bc51-7301bb67087c` |
| Schedule | `cf66157d-cea3-436d-8368-78a1b2807eb0` |
| Ocurrencia | `99b62bbf-f6ff-4fa4-988c-7cb8fb4fbad7` |
| Job | `72a10bcd-c6dc-4dee-b888-f8e3136df422` |
| Queue item | `52dd6a86-bbfa-40a7-9ec4-9fff2f5c5e8a` |
| Artefacto | `3c9f0bc5-76dd-4800-81a1-4e0fbd6e09d4` |
| Tamaño | 10.440 bytes |
| SHA-256 | `5fb09acd9f49495d85308bb20a3978e232832ea24e92b697b600f423cfe2e003` |
| Manifest SHA-256 | `8d182edb0f79b8dc68f8f8ea44d939b35e20615135efe82f67bf7f44ec4eefcb` |
| Informe | `reports/3c9f0bc5-76dd-4800-81a1-4e0fbd6e09d4.json` |
| TLS | `TLSv1.3` sobre FTPS loopback efímero |
| Verificación | 5 archivos y 5 directorios, `PASSED` |
| Checkpoint | `state/checkpoints/52dd6a86-bbfa-40a7-9ec4-9fff2f5c5e8a.json` |
| Reconciliación | 1 registrado, 0 huérfanos, 0 pendientes, `mutated=false` |
| Estado final | ocurrencia/job/cola `COMPLETED`; artefacto `VERIFIED` |

## 9. Diagnóstico

- `hold_active` en `prepare` es normal; el hold debe permanecer activo.
- Sin `--authorized`, `tick`, `process` o `recover` fallan con código
  `hold_active` y no ejecutan trabajo.
- `IDLE` significa que no hay items disponibles; no es un fallo.
- Un `DEAD_LETTER` requiere revisar la alerta local y el checkpoint; no se
  reintenta automáticamente fuera de la política.
- Si `reconcile` muestra `pending_database_reports`, no asumir éxito ni borrar
  el informe; conservar la evidencia y revisar el registro.
- Un `unsafe_lab_root` indica que el root no es `.lab/phase83`; no forzar rutas
  externas.

## 10. Cierre

No se elimina el laboratorio ni la evidencia. No se hace commit, push ni
staging como parte de esta guía. Cualquier limpieza requiere autorización
explícita y preservación de los informes y artefactos de evidencia.
