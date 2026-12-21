# Fase 8.3 — Operational Automation & Backup Orchestration

- Fecha: 2026-12-10
- Repo: `backup-sentinel`
- Base: commit `87a98edd8652a14e845dc9b339fb993687c6a69c` (Fase 8.2)
- Estado: **PASS técnico local**; producción e integración empresarial **NO-GO**
- Restricción: `RESOURCE-HOLD` activo; sin commit ni push

## 1. Resumen ejecutivo

La Fase 8.3 integra el scheduler persistente, una cola única y el motor seguro
8.2 en un laboratorio local aislado. El flujo completo fue ejecutado sobre
`.lab/phase83`: schedule → ocurrencia → job → queue item → FTPS con TLS →
cifrado/firma → descarga → verificación → artefacto → estados finales.

El resultado es una automatización operativa local verificable, de un solo slot
y sin procesos persistentes. No se habilita `REAL`, no se modifica `LOCAL DEMO`,
no se usa Docker/MariaDB/PostgreSQL/NEUBOX y no se declara producción.

## 2. Entregables

### Backend

- `BackupSchedule.execution_mode` con default `SIMULATED` y migración
  `8c3d4e5f6071_phase83_automation.py`.
- `SchedulerService`: creación/validación LOCAL_LAB, autorización interna,
  ocurrencia única, job único, queue item único, bloqueo REAL y avance del
  schedule.
- `JobDispatcher` y `AutomationWorker`: executor LOCAL_LAB inyectable, rechazo
  REAL, claim confirmado y protección contra doble finalización.
- `JobRecoveryService`: recuperación de leases LOCAL_LAB, requeue acotado y
  fallo coherente al agotar intentos.
- `RetryPolicyService`: clasificación ampliada de fallos permanentes.
- Motor 8.2 refactorizado con `run_secure_queue_item()`, reutilización del job y
  queue item, heartbeats por etapa, checkpoints de etapa y registro único del
  artefacto.
- Alertas locales `automation_local_lab` y notificaciones `IN_APP` para fallos
  permanentes/dead-letter.
- Reconciliación de solo lectura para payloads e informes pendientes.

### Laboratorio

- `Phase83LabWorkspace` con root restringido `.lab/phase83`, límites, fixtures,
  claves, TLS y SQLite aislada.
- CLI `python -m backend.app.lab.phase83` con `prepare`, `schedule`, `tick`,
  `process`, `run`, `status`, `inspect`, `verify`, `recover` y `reconcile`.
- Checkpoints en `state/checkpoints/<queue_id>.json`.

### Pruebas

- `backend/tests/test_phase83_automation.py`: 14 pruebas focalizadas.
- Cobertura de rechazo de modo en API, scheduler, dispatcher, worker, recovery,
  dead-letter, alertas, flujo físico, idempotencia, verificación, hold y
  reconciliación.

### Documentación

- `docs/architecture/operational-orchestration.md`
- `docs/operations/local-automation-lab.md`
- `docs/testing/phase-8.3-test-report.md`
- `docs/releases/phase-8.3-report.md`

## 3. Decisiones de diseño

1. **Una sola cola y un solo motor.** No se crea una cola 8.3 paralela ni se
   duplica el motor seguro; el scheduler enlaza job y queue item existentes.
2. **SQLite propia del laboratorio.** Scheduler, job, cola, artefactos, alertas
   y auditoría comparten `.lab/phase83/state/admin.sqlite3`; no se toca la base
   administrativa.
3. **Modo no seleccionable desde API.** `ScheduleCreate` prohíbe campos extra;
   `ScheduleRead` devuelve `execution_mode` de forma aditiva.
4. **LOCAL_LAB es explícito y acotado.** Solo `BACKUP_FILES`, autorización
   interna, hold activo, un slot, límites de tamaño/tiempo y sin `REAL`.
5. **Recuperación segura.** Un lease vencido reencola mientras queden intentos;
   no se confía en parciales ni se publica un artefacto no verificado.
6. **Reconciliación read-only.** Detecta huérfanos y pendientes sin reparar ni
   borrar evidencia automáticamente.
7. **Alertas locales.** Los fallos permanentes crean alerta y notificación en la
   SQLite aislada, con deduplicación por título/categoría.

## 4. Evidencia física oficial

| Elemento | Valor |
|---|---|
| Root | `.lab/phase83` |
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
| Checkpoint | `state/checkpoints/52dd6a86-bbfa-40a7-9ec4-9fff2f5c5e8a.json` |
| TLS | `TLSv1.3` |
| Verificación | 5 archivos, 5 directorios, `PASSED` |
| Firma | `VERIFIED` |
| Cifrado | `ENCRYPTED` |
| Estado final | ocurrencia/job/cola `COMPLETED`; artefacto `VERIFIED` |
| Reconciliación | 1 registrado, 0 huérfanos, 0 pendientes, `mutated=false` |

También existe un smoke previo en `.lab/phase83-smoke` con SHA-256
`7e4dc24f17f7cb8f943fc3d62e74ec0459c23cf3fa5f7ec60037e47b481b4cbf`; se
conserva como antecedente, no como evidencia final.

## 5. Validación

| Validación | Resultado |
|---|---|
| Tests focalizados 8.3 | 14 passed |
| Suite backend | 147 passed, 1 warning |
| Migraciones | 3 passed |
| Alembic upgrade/downgrade | PASS en SQLite temporal |
| Ruff focalizado | PASS |
| `py_compile` focalizado | PASS |
| Demostración oficial | COMPLETED / VERIFIED |
| Re-verificación | PASSED |
| Reconciliación | Sin mutación |
| Frontend | 59 passed; lint, typecheck y build PASS |
| Suite histórica de raíz | NOT RUN; 8 skipped históricos no convertidos |

### 5.1 Veredictos por categoría

| Categoría | Elementos |
|---|---|
| **PASS** | Flujo local 8.3, 14 pruebas focalizadas, 147 pruebas backend, migración, Ruff, compilación, frontend 59 pruebas/lint/typecheck/build, demostración y re-verificación |
| **FAIL** | Ninguno dentro del alcance local 8.3 |
| **BLOCKED** | `REAL`, producción, integración empresarial, recuperación SQL remota, alta disponibilidad |
| **SKIPPED** | 8 omisiones históricas de Fase 2 (Docker/MariaDB/benchmarks) |
| **NOT RUN** | Suite histórica de raíz, benchmarks, pruebas Docker/MariaDB/PostgreSQL y NEUBOX |
| **NO CONFIRMADA** | Persistencia visual 7.3.3 tras recarga |
| **HOLD** | `RESOURCE-HOLD` activo; no se eliminó ni se modificó |

## 6. Limitaciones y riesgos

- No se ejecutó migración contra `LOCAL DEMO`; solo se validó en pruebas.
- No se demostró recuperación SQL remota ni restauración empresarial; siguen
  bloqueadas por las 8 omisiones históricas.
- Los key IDs de protocolo conservan nombres `phase82-*` por compatibilidad; el
  material de claves es propio del laboratorio 8.3.
- No hay scheduler en daemon, alta disponibilidad, RPO/RTO de producción ni
  integración multi-host.
- La persistencia visual 7.3.3 tras recarga sigue **NO CONFIRMADA**.
- El frontend no consume `execution_mode`; es un campo aditivo de respuesta.
- El hold permanece activo; cualquier operación física adicional requiere
  autorización explícita.

## 7. Git y cierre

- Sin staging, commit ni push.
- HEAD permanece en `87a98edd8652a14e845dc9b339fb993687c6a69c`.
- Los cambios 8.3 y la documentación quedan en el árbol de trabajo para
  revisión.
- No se eliminaron artefactos, informes, checkpoints ni evidencias.
- Veredicto: **PASS técnico local 8.3**; **NO-GO** para producción, integración
  empresarial y Fase 9.
