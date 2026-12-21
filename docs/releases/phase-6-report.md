# Informe de Fase 6 — Automation & Monitoring Light

## 1. Resumen ejecutivo

Se implementó automatización administrativa ligera sobre la API y la consola
existentes: schedules persistidos, cola con leasing, reintentos, recuperación de
leases, ticks manuales, monitorización de componentes, RPO, alertas con
resolución por evidencia y notificaciones locales.

Resultado: **PASS técnico de desarrollo ligero**, con **GO condicionado** para
demo local y **NO-GO** para integración real o producción.

- Backend: **72 PASS, 1 warning**.
- Frontend: **29 PASS**, typecheck/lint/build limpios.
- OpenAPI: **45 rutas / 58 operaciones**.
- 24 páginas y 25 rutas frontend.
- Migración `6a1f2c3d4e5f` reversible y validada con datos.
- Sin daemon, Docker, PostgreSQL, NEUBOX, discos reales ni operaciones reales.
- `RESOURCE-HOLD` intacto.

## 2. Alcance

Incluido:

- CRUD de schedules diarios, semanales, mensuales, por intervalo y manuales.
- Schedules en UTC con zona IANA, manejo de DST y catch-up acotado.
- Preview sin persistencia.
- Cola con prioridad, idempotencia, disponibilidad, lease, heartbeat, intentos,
  backoff, dead-letter y cancelación.
- Recuperación de leases vencidos y rechazo de tokens tardíos.
- Tick manual que recupera, evalúa schedules, marca perdidas y procesa un
  trabajo.
- API de resumen, historial y trabajos de automatización.
- 13 componentes de monitorización con estados honestos.
- RPO desde artefactos cifrados, auténticos y verificados.
- Alertas deduplicadas con reconocimiento y resolución por evidencia.
- Notificaciones `IN_APP` con entrega local.
- Páginas `/automation`, `/monitoring`, `/notifications`.
- Acciones de alerta en `/alerts/:id`.
- Seed demo con schedules, ocurrencias y cola.
- Documentación de arquitectura, operación, pruebas y entrega.

Excluido:

- Daemon, cron, APScheduler, SSE/WebSocket y workers persistentes.
- Redis, RabbitMQ, Celery, Prometheus, Grafana o nuevas dependencias.
- Auth/RBAC real, TLS, multi-tenant y hardening de producción.
- Motores reales, transferencia real, discos reales y NEUBOX.
- Borrado de artefactos, retención ejecutada y restauración real.
- PostgreSQL validado en ejecución.
- Pruebas E2E, carga, benchmarks o navegador real.

## 3. Decisiones de diseño

- **Tick explícito:** la automatización no corre en segundo plano. Esto evita
  ocultar fallos y mantiene el modo ligero.
- **Persistencia antes que memoria:** schedules, ocurrencias y cola viven en
  SQLite; el frontend MOCK es solo una representación.
- **Idempotencia doble:** restricciones únicas en ocurrencias y en la cola.
- **Fencing por lease:** un resultado tardío nunca se convierte en éxito.
- **Desconocido no es sano:** los componentes sin comprobación se muestran
  `UNKNOWN`.
- **RPO conservador:** solo artefactos cifrados, auténticos y verificados cuentan
  como recuperables.
- **Resolución con evidencia:** no se permite cerrar una alerta sin una
  explicación de al menos 5 caracteres.
- **Sin notificaciones externas:** solo bandeja local `IN_APP`.

## 4. Cambios técnicos

Backend:

- `backend/app/services/automation.py`, `scheduler.py`, `queue.py`, `retry.py`,
  `recovery.py`, `worker.py`, `rpo.py`, `monitoring.py`, `alert_engine.py`,
  `notifications.py`, `metrics.py`.
- `backend/app/api/v1/automation.py`, `monitoring.py`, `notifications.py`.
- `backend/app/models/entities.py`, `enums.py`.
- `backend/app/schemas/automation.py`, `monitoring.py`, `alerts.py`.
- `backend/migrations/versions/6a1f2c3d4e5f_phase6.py`.
- `backend/app/services/demo.py` con bloque Fase 6 idempotente.
- `backend/app/cli.py` y `backend/app/models/__init__.py` actualizados.

Frontend:

- `frontend/src/features/automation/*`, `monitoring/*`, `notifications/*`.
- `frontend/src/features/alerts/AlertDetailPage.tsx` con acciones reales del
  contrato local.
- `frontend/src/api/client.ts`, `mock/api.ts`, `mock/data.ts`.
- `frontend/src/types/api.ts`, `lib/status.ts`.
- `frontend/src/app/App.tsx`, `components/layout/navigation.ts`.
- `frontend/tests/phase6.test.ts`, `app.test.tsx`.
- Versión `6.0.0-dev`.

## 5. API añadida

Schedules:

- `GET /api/v1/schedules`
- `POST /api/v1/schedules`
- `GET /api/v1/schedules/upcoming`
- `POST /api/v1/schedules/preview`
- `GET /api/v1/schedules/{id}`
- `PATCH /api/v1/schedules/{id}`

Automatización:

- `GET /api/v1/automation/summary`
- `GET /api/v1/automation/history`
- `GET /api/v1/automation/jobs`
- `POST /api/v1/automation/run`

Monitorización:

- `GET /api/v1/monitoring/components`
- `GET /api/v1/monitoring/summary`
- `GET /api/v1/monitoring/rpo`
- `POST /api/v1/monitoring/check`

Alertas y notificaciones:

- `PATCH /api/v1/alerts/{id}`
- `GET /api/v1/notifications`
- `PATCH /api/v1/notifications/{id}/read`

## 6. Pruebas

Backend:

```bash
.lab/venv/bin/pytest -q backend/tests
```

Resultado: **72 passed, 1 warning in 58.43s**. El warning es la deprecación de
FastAPI/Starlette con `httpx`; no se instaló `httpx2`.

Frontend:

```bash
npm run typecheck
npm run lint
npm test
npm run build
```

Resultado: typecheck y lint limpios; **29 tests aprobados**; build de 2170
módulos en 4.32s, sin warning de chunk.

Detalle: [informe de pruebas](../testing/phase-6-test-report.md).

## 7. Migración

`6a1f2c3d4e5f` (Fase 6) depende de `874272c58c9c` (Fase 4). Se eliminó una
restricción única redundante en `occurrence_id`; el modelo ya define el índice
único. La prueba de migración con datos valida:

1. upgrade a Fase 6;
2. `alembic check`;
3. downgrade a Fase 4;
4. upgrade a Fase 6;
5. preservación de datos existentes.

PostgreSQL no se ejecutó.

## 8. Riesgos y limitaciones

- Sin autenticación/RBAC real; la API no debe exponerse fuera de loopback.
- Sin bloqueo distribuido ni worker remoto.
- Sin daemon: los schedules no se ejecutan puntualmente.
- Sin medición real de discos, agentes, NEUBOX o motores.
- Sin verificación de restauración real.
- Sin notificaciones externas.
- Sin pruebas E2E, carga, TLS ni PostgreSQL.
- No apto para datos reales, pilotos con clientes ni producción.

## 9. Veredicto

- Demo visual/contractual local: **GO condicionado**.
- Desarrollo con datos ficticios: **GO condicionado**.
- Integración real: **NO-GO**.
- Producción: **NO-GO**.

Mantener `RESOURCE-HOLD` hasta autorización explícita. No avanzar a Fase 7 sin
nuevo alcance aprobado.
