# Resultado de pruebas — Fase 8.3

- Fecha: 2026-12-10
- Ámbito: orquestación scheduler → cola → motor seguro 8.2 en `LOCAL_LAB`
- Estado: **PASS técnico local; integración empresarial y producción NO-GO**
- Restricción: `RESOURCE-HOLD` activo; sin Docker, MariaDB, PostgreSQL, NEUBOX,
  benchmarks, daemons ni servicios persistentes.

## 1. Resumen

| Validación | Resultado |
|---|---|
| Pruebas focalizadas 8.3 | **14 passed** |
| Suite backend completa | **147 passed**, 1 warning |
| Pruebas de migración | **3 passed** |
| Alembic upgrade/downgrade en SQLite temporal | **PASS** |
| Ruff focalizado | PASS |
| `py_compile` focalizado | PASS |
| Demostración física oficial `.lab/phase83` | **COMPLETED / VERIFIED** |
| Verificación física posterior | 5 archivos, 5 directorios, PASSED |
| Reconciliación | 1 registrado, 0 huérfanos, 0 pendientes, sin mutación |
| Frontend | **59 passed**; lint, typecheck y build PASS |
| Suite histórica de raíz | NOT RUN; conserva 8 skipped no convertidos en PASS |

No se repitieron benchmarks, pruebas Docker ni la suite global histórica de
Fase 2. Los resultados demuestran el flujo local aislado, no producción.

## 2. Comandos ejecutados

```bash
.lab/venv/bin/python -m pytest backend/tests/test_phase83_automation.py -q
.lab/venv/bin/python -m pytest backend/tests -q -ra
.lab/venv/bin/python -m pytest backend/tests/test_phase3_migrations.py \
  backend/tests/test_phase4_migration_data.py \
  backend/tests/test_phase6_migration_data.py -q

SENTINEL_ADMIN_DATABASE_URL=sqlite+pysqlite:////tmp/phase83-migration-check.sqlite3 \
  .lab/venv/bin/alembic -c backend/alembic.ini upgrade head
SENTINEL_ADMIN_DATABASE_URL=sqlite+pysqlite:////tmp/phase83-migration-check.sqlite3 \
  .lab/venv/bin/alembic -c backend/alembic.ini downgrade 7b2c3d4e5f60
.lab/venv/bin/ruff check backend/app/services/dispatcher.py \
  backend/app/services/scheduler.py backend/app/services/recovery.py \
  backend/app/services/retry.py backend/app/schemas/automation.py \
  backend/app/models/entities.py backend/app/lab/secure.py \
  backend/app/lab/secure_workspace.py backend/app/lab/phase83.py \
  backend/app/lab/phase83_workspace.py \
  backend/migrations/versions/8c3d4e5f6071_phase83_automation.py \
  backend/tests/test_phase83_automation.py \
  backend/tests/test_phase6_automation.py \
  backend/tests/test_phase72_integration.py \
  backend/tests/test_phase3_migrations.py
.lab/venv/bin/python -m py_compile backend/app/lab/secure.py \
  backend/app/lab/phase83.py backend/app/lab/phase83_workspace.py \
  backend/app/services/dispatcher.py backend/app/services/scheduler.py \
  backend/app/services/recovery.py \
  backend/migrations/versions/8c3d4e5f6071_phase83_automation.py

source ~/.nvm/nvm.sh
cd frontend
npm test
npm run lint
npm run typecheck
npm run build
```

La advertencia es la deprecación conocida de `fastapi.testclient`/`httpx`.

## 3. Pruebas focalizadas 8.3

Archivo: `backend/tests/test_phase83_automation.py`.

| Prueba | Cobertura | Resultado |
|---|---|---|
| `test_phase83_workspace_rejects_unsafe_roots` | Rechazo de roots fuera de `.lab/phase83` y de roots de otra fase | PASS |
| `test_schedule_defaults_to_simulated_and_local_creation_requires_authorization` | Default seguro y autorización LOCAL_LAB | PASS |
| `test_scheduler_creates_one_linked_local_job_and_advances` | Un job, un queue item, enlace y avance del schedule | PASS |
| `test_scheduler_blocks_local_without_authorization_and_real` | Hold lógico, autorización y bloqueo REAL | PASS |
| `test_dispatcher_rejects_real_and_unavailable_local` | Dispatcher rechaza REAL y LOCAL_LAB sin executor | PASS |
| `test_dispatcher_local_executor_receives_only_valid_item` | Validación de item local antes del executor | PASS |
| `test_local_schedule_rejects_unsupported_task_updates` | Update LOCAL_LAB no permite tareas no soportadas | PASS |
| `test_worker_routes_local_executor_and_completes_queue` | Worker reclama, enruta y completa | PASS |
| `test_schedule_api_cannot_choose_local_lab` | API no acepta `execution_mode`; default SIMULATED | PASS |
| `test_local_recovery_requeues_job_and_rejects_stale_owner` | Recovery de lease vencido y rechazo de propietario obsoleto | PASS |
| `test_local_recovery_limit_fails_job_and_occurrence` | Agotamiento de recuperaciones termina en fallo coherente | PASS |
| `test_phase83_physical_scheduler_to_secure_artifact` | Flujo físico completo, hold, checkpoint, verificación, idempotencia y reconciliación | PASS |
| `test_phase83_transient_failure_retries_and_then_completes` | Fallo transitorio reencola y el siguiente intento completa | PASS |
| `test_phase83_permanent_failure_creates_local_alert_and_notification` | Fallo permanente, dead-letter, alerta y notificación local | PASS |

Resultado: **14 passed** en 29,96 s. La prueba física usa un root temporal
aislado bajo `.lab/` y no toca la evidencia oficial.

## 4. Suite backend

```text
147 passed, 1 warning in 240.15s (0:04:00)
```

Incluye las regresiones de automatización, migraciones, cola, seguridad,
almacenamiento, restauración, RPO y las pruebas 8.1/8.2. No incluye las pruebas
Docker/rendimiento ni la suite histórica de `tests/` de raíz.

La migración `8c3d4e5f6071` se probó además con Alembic sobre una SQLite
temporal: `upgrade head` dejó la columna `execution_mode`, y el downgrade a
`7b2c3d4e5f60` la retiró correctamente. No se aplicó a `LOCAL DEMO`.

Las ocho omisiones históricas de Fase 2 siguen sin ejecutarse y no se convierten
en PASS. Dependen de Docker, MariaDB, FTPS, montajes, claves de laboratorio o
benchmarks completos; mantienen bloqueada la recuperación SQL remota y la
integración empresarial.

## 5. Demostración física oficial

Root: `.lab/phase83`. Hold activo; operaciones automáticas ejecutadas con
`--authorized` de forma puntual.

| Elemento | Valor |
|---|---|
| Schedule | `cf66157d-cea3-436d-8368-78a1b2807eb0` |
| Ocurrencia | `99b62bbf-f6ff-4fa4-988c-7cb8fb4fbad7` |
| Job | `72a10bcd-c6dc-4dee-b888-f8e3136df422` |
| Queue item | `52dd6a86-bbfa-40a7-9ec4-9fff2f5c5e8a` |
| Artefacto | `3c9f0bc5-76dd-4800-81a1-4e0fbd6e09d4` |
| Tamaño | 10.440 bytes |
| SHA-256 | `5fb09acd9f49495d85308bb20a3978e232832ea24e92b697b600f423cfe2e003` |
| Manifest SHA-256 | `8d182edb0f79b8dc68f8f8ea44d939b35e20615135efe82f67bf7f44ec4eefcb` |
| TLS | `TLSv1.3` |
| Transferencia | FTPS loopback efímero |
| Verificación | 5 archivos, 5 directorios, archive SHA-256 `d0a26d4de2498f5b10194ad076d29cf83d630b148d54e016124852edc0330e71` |
| Firma | `VERIFIED` |
| Cifrado | `ENCRYPTED` |
| Estado final | ocurrencia/job/cola `COMPLETED`; artefacto `VERIFIED` |
| Reconciliación | 1 registrado, 0 huérfanos, 0 pendientes, `mutated=false` |

El smoke previo en `.lab/phase83-smoke` también fue físico y exitoso, pero no se
usa como evidencia final. La evidencia final es la ejecución oficial anterior.

## 6. Frontend y regresión visual

No se modificó código frontend para 8.3. `ScheduleRead` incorpora un campo
aditivo (`execution_mode`) y el frontend no lo consume.

| Comprobación | Resultado |
|---|---|
| `npm test` | 9 archivos, **59 passed** |
| `npm run lint` | PASS |
| `npm run typecheck` | PASS |
| `npm run build` | PASS, 2179 módulos |

La verificación visual 7.3.3 de persistencia tras recarga sigue
**NO CONFIRMADA**; no se declara un PASS visual nuevo.

## 7. Veredicto

- Fase 8.3 local: **PASS técnico**, con evidencia física, verificación,
  idempotencia, retry acotado, recovery, checkpoints, alertas y reconciliación
  de solo lectura.
- Integración empresarial, producción, recuperación SQL remota, alta
  disponibilidad y Fase 9: **NO-GO / BLOCKED**.
- 8 omisiones históricas de Fase 2: **SKIPPED**, no convertidas en PASS.
- Suite histórica de raíz, Docker/MariaDB/PostgreSQL, NEUBOX y benchmarks:
  **NOT RUN**.
- Persistencia visual 7.3.3: **NO CONFIRMADA**.
- Hold: **ACTIVO**; no se eliminó.
- Git: sin commit ni push en esta fase.
