# Informe de pruebas — Fase 6

## 1. Resultado

**PASS técnico de desarrollo ligero.** La Fase 6 está validada únicamente con
SQLite temporal, `TestClient` en proceso, datos ficticios y frontend MOCK/local.

- Backend: **72 PASS, 0 FAIL, 1 warning**.
- Frontend: **29 PASS en 5 archivos**, 0 fallos.
- Typecheck: limpio.
- ESLint: limpio.
- Ruff: limpio en `backend/app`, `backend/tests` y migraciones.
- Build: 2170 módulos, sin warning de chunk >500 kB.
- `RESOURCE-HOLD` intacto.
- Sin Docker, PostgreSQL, NEUBOX, discos reales, red externa ni operaciones
  reales.

El warning es la deprecación conocida de FastAPI/Starlette TestClient sobre
`httpx`; no se instaló `httpx2`.

## 2. Comandos ejecutados

Backend:

```bash
cd /ruta/al/proyecto/backup-sentinel
.lab/venv/bin/pytest -q backend/tests
.lab/venv/bin/ruff check backend/app backend/tests backend/migrations/versions
```

Frontend:

```bash
source /home/<USER>/.nvm/nvm.sh
cd frontend
npm run typecheck
npm run lint
npm test
npm run build
```

## 3. Backend

Resultado final: **72 passed, 1 warning in 58.43s**.

Cobertura de Fase 6:

- 17 pruebas de automatización: aritmética de schedules, DST, preview,
  idempotencia, prioridad, concurrencia de un slot, reintentos, fallo
  permanente, dead-letter, leases, recuperación, tick manual, APIs CRUD,
  duplicados `409` y validación.
- 14 pruebas de monitorización: RPO, recuperación, salud de 13 componentes,
  metadatos desconocidos, métricas, deduplicación de alertas, resolución con
  evidencia, notificaciones `IN_APP`, comprobación manual y honestidad antes de
  la primera comprobación.
- 1 prueba de migración con datos: upgrade a Fase 6, `alembic check`, downgrade,
  upgrade nuevamente y preservación de datos de Fase 4.
- Regresión de fases anteriores incluida en la suite.

La suite usa fixtures temporales y no abre puertos. El seed `demo-v1` ahora
incluye 4 schedules, 3 ocurrencias y 1 trabajo cancelado; las notificaciones se
crean al comprobar.

## 4. Frontend

Resultado: **5 archivos, 29 tests aprobados**.

Archivos:

- `tests/lib.test.ts`: 5.
- `tests/api.test.ts`: 10.
- `tests/phase6.test.ts`: 5.
- `tests/components.test.tsx`: 5.
- `tests/app.test.tsx`: 4.

Cobertura nueva:

- API mock de schedules, preview, resumen, historial, cola y tick manual.
- Cálculo mock de salud/RPO, comprobación idempotente y notificaciones locales.
- Reconocimiento y resolución de alertas con evidencia obligatoria.
- Renderizado de `/automation`, `/monitoring` y `/notifications`.
- Enlaces de navegación nuevos y estados de acción.

## 5. Build

- Versión frontend: `6.0.0-dev`.
- Módulos transformados: 2170.
- `index`: 410.71 kB (124.82 kB gzip).
- `DashboardCharts`: 439.50 kB (118.23 kB gzip).
- CSS: 38.93 kB (6.95 kB gzip).
- Nuevas páginas lazy: `AutomationPage` 18.08 kB,
  `MonitoringPage` 9.07 kB, `NotificationsPage` 6.98 kB.
- Sin warning de chunk >500 kB.
- `✓ built in 4.32s`.

## 6. Migración

- Revisión: `6a1f2c3d4e5f`.
- Revisión anterior: `874272c58c9c`.
- Eliminado un `UniqueConstraint('occurrence_id')` redundante; el modelo ya
  define el índice único requerido.
- `alembic check` pasa.
- Upgrade/downgrade/upgrade validado con preservación de datos.
- No se validó PostgreSQL en ejecución.

## 7. Limitaciones de la evidencia

- No hay prueba E2E con navegador real.
- No hay integración real con agentes, motores, discos o NEUBOX.
- No se validó TLS, auth/RBAC, concurrencia multiproceso ni PostgreSQL.
- Las pruebas del frontend usan MOCK y renderizado jsdom.
- Un PASS no demuestra capacidad de recuperación real ni disponibilidad de
  producción.
- No se ejecutaron benchmarks ni pruebas de carga.
- No se modificó ni desactivó `RESOURCE-HOLD`.

## 8. Veredicto

- Desarrollo local visual y contractual: **GO condicionado**.
- Uso con datos reales: **NO-GO**.
- Integración/producción: **NO-GO**.
