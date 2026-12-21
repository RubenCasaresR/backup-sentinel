# Backup Sentinel — Fase 7.3.1: hotfix funcional de cuentas y restauración

## 1. Resumen ejecutivo

La Fase 7.3.1 corrige dos defectos funcionales confirmados en LOCAL DEMO y una inconsistencia del seed de automatización, sin reiniciar servicios ni modificar la base demo existente.

Resultado global: **PASS técnico automatizado**, con validación manual en navegador y reparación de la base demo existente **pendientes de autorización**.

- Defecto A: la creación de cuentas fallaba porque el backend exige `credentials_reference` con formato `secret-ref://...`; el frontend no lo validaba antes de enviar ni mapeaba el detalle 422 al campo. Corregido.
- Defecto B: el selector de artefactos de restauración aparecía vacío al elegir un sistema activo sin artefactos elegibles, incluido Backup Sentinel QA, y no explicaba el motivo. Corregido con filtros completos, aviso explícito y bloqueo del envío.
- Defecto adicional: `BackupDetailPage` exigía `catalog_status=VERIFIED` y deshabilitaba la restauración de artefactos demo `CATALOGED` que el backend sí considera recuperables. Corregido con un helper compartido.
- Scheduler: el seed generaba `next_run_at` con offsets arbitrarios; Negocio Demo quedaba en jueves 19:16 UTC aunque su regla es lunes 03:00 UTC. Corregido para bases nuevas.
- Almacenamiento: los valores 12 GiB configurados, 8.8 GiB disponibles y 754 MiB usados son valores simulados/independientes, no una reconciliación física. No se alteraron datos.
- Backend: **192 passed, 8 skipped**; nuevo archivo 7.3.1: **19 passed**.
- Frontend: **42 passed**; typecheck, ESLint y build Vite correctos. Ruff backend limpio.
- Servicios existentes no reiniciados; `RESOURCE-HOLD` continúa presente. Operaciones reales, NEUBOX, Fase 8 y Git permanecen fuera de alcance.

## 2. Alcance y límites

Dentro del alcance:

- Corrección funcional de cuentas de hosting y mensajes de validación.
- Corrección de elegibilidad y estado vacío en restauración simulada.
- Alineación de `BackupDetailPage` con `artifact_is_recoverable` del backend.
- Corrección del seed de schedules para datasets nuevos.
- Pruebas backend/frontend y verificación estática.
- Explicación de las métricas simuladas de almacenamiento.

Fuera del alcance:

- Reiniciar FastAPI o Vite, matar PIDs, recrear la base demo o modificar sus filas.
- Crear/modificar usuarios, contraseñas, credenciales o datos reales.
- Ejecutar backups/restauraciones reales, Docker, NEUBOX o conexiones externas.
- Rediseño visual, nuevos módulos, Fase 8, commits, tags o push.

La base existente `.lab/preview/admin.sqlite3` no fue modificada. El backend activo (PID 29761) mantiene el código anterior hasta que se autorice un reinicio; el scheduler ya persistido en la base existente seguirá mostrando el valor antiguo hasta una reparación controlada.

## 3. Hallazgos confirmados

### 3.1 Defecto A — referencia de credenciales

El payload con `host=servicio-demo.example`, `provider=NEUBOX`, `connection_protocol=FTPS`, `status=ACTIVE` es válido. El error 422 se debía exclusivamente a `credentials_reference`.

Referencia aceptada:

```text
secret-ref://demo/servicio-demo-ftps
```

Regla del backend:

```text
^secret-ref://[a-z0-9][a-z0-9_-]{0,63}/[a-z0-9][a-z0-9._/-]{0,127}$
```

El backend devolvía un envelope seguro, sin repetir el valor:

```json
{
  "error": {
    "code": "validation_error",
    "message": "Request validation failed",
    "details": [
      {
        "loc": ["body", "credentials_reference"],
        "msg": "Value error, credentials_reference must be a secret-ref:// reference",
        "type": "value_error"
      }
    ]
  }
}
```

El frontend solo mostraba el mensaje superior. En SQLite temporal se comprobó que una referencia válida crea la cuenta (201) y seis referencias inválidas producen 422 sin dejar filas parciales.

### 3.2 Defecto B — selector de artefactos vacío

El log de preview registró una consulta a:

```text
/api/v1/backups?page=1&page_size=100&system_id=765305c2-8a2b-4189-8eb9-6f52d9397b49
```

Ese ID corresponde a **Backup Sentinel QA** (`is_demo=0`), sistema activo sin artefactos. La UI mostraba el selector vacío sin explicar que el sistema no tenía artefactos elegibles.

La elegibilidad real del backend exige:

- `encryption_status=ENCRYPTED`
- `authenticity_status=VERIFIED`
- `verification_status=VERIFIED`
- `catalog_status` distinto de `INVALID` y `MISSING`

Resultado por sistema demo:

| Sistema | Artefactos elegibles |
|---|---:|
| Sede Demo | 1 |
| Negocio Demo | 1 |
| Sistema empresarial Demo | 1 |
| HelpDesk | 0 (artefacto `PENDING`) |
| Sitio web Demo | 0 |

### 3.3 Defecto adicional — detalle del artefacto

`BackupDetailPage` calculaba:

```text
verification_status === 'VERIFIED'
&& catalog_status === 'VERIFIED'
&& recovery_status !== 'BLOCKED'
```

Los artefactos demo están `CATALOGED`, no `VERIFIED`, por lo que el botón “Solicitar restauración” quedaba deshabilitado aunque el backend los aceptara.

### 3.4 Scheduler

El seed generaba `next_run_at` con sumas arbitrarias (`now + horas/días`). Negocio Demo, con regla semanal lunes 03:00 UTC, terminaba en `2026-12-10 19:16 UTC` (jueves). Se sustituyó por `next_for_schedule` para schedules habilitados.

### 3.5 Almacenamiento

Datos demo observados:

- Capacidad configurada: `8 GiB + 4 GiB = 12 GiB`.
- Disponible declarado: `5.2 GiB + 3.6 GiB = 8.8 GiB`.
- Suma de artefactos: `180 + 420 + 64 + 90 = 754 MiB`.
- Verificados: `180 + 420 + 64 = 664 MiB`.

`available_bytes` se seedea de forma independiente y no se reconcilia con capacidad ni con artefactos. Por tanto, la diferencia de 3.2 GiB no demuestra por sí sola un error de cálculo; se mantiene como valor simulado declarado y no se inventó una reserva ni se modificó la base. El backend ya expone `capacity_verified=false` y `simulated=true`.

## 4. Cambios aplicados

- `frontend/src/features/accounts/AccountForm.tsx`
  - Validación cliente del mismo regex de referencia.
  - Hint y placeholder con formato seguro `secret-ref://<ámbito>/<nombre>`.
  - Mapeo de `ApiError.details` 422 a errores por campo.
  - Mensaje específico para credenciales/hostname, sin mostrar el valor rechazado.
- `frontend/src/lib/restore.ts` (nuevo)
  - Helper único `isRestoreEligible`.
  - Requisitos compartidos de elegibilidad.
- `frontend/src/features/restorations/RestoreForm.tsx`
  - Consulta con `verification_status`, `authenticity_status` y `encryption_status`.
  - Filtro local adicional por catalogación.
  - Aviso “Sin artefactos elegibles” y aviso de error de carga.
  - Bloqueo del envío si el artefacto no es elegible.
- `frontend/src/features/backups/BackupDetailPage.tsx`
  - Usa el helper compartido; un artefacto `CATALOGED` elegible ya habilita la solicitud.
- `frontend/src/features/restorations/RestorationsPage.tsx`
  - Copy de estado vacío alineado con “artefacto elegible”.
- `backend/app/services/restorations.py`
  - `artifact_is_recoverable` rechaza también `catalog_status INVALID/MISSING`.
- `backend/app/services/demo.py`
  - `next_run_at` de schedules nuevos calculado con `next_for_schedule`.
- `backend/tests/test_phase731_functional_hotfix.py` (nuevo)
  - 19 pruebas de cuentas, elegibilidad, bloqueo, persistencia, scheduler y almacenamiento.
- `frontend/tests/phase731.test.tsx` (nuevo)
  - 6 pruebas de validación de formulario, mapeo 422, helper, estados vacíos, selección y detalle.

No se relajó la validación del backend. La referencia de credenciales sigue siendo de solo escritura y no se devuelve en las respuestas.

## 5. Verificación

### Backend

```bash
.lab/venv/bin/python -m pytest -q
```

Resultado: **192 passed, 8 skipped**.

```bash
.lab/venv/bin/ruff check backend
```

Resultado: **All checks passed**.

### Frontend

```bash
cd frontend
node node_modules/vitest/vitest.mjs run
node node_modules/typescript/bin/tsc --noEmit
node node_modules/eslint/bin/eslint.js .
node node_modules/vite/bin/vite.js build
```

Resultados:

| Comprobación | Resultado |
|---|---|
| Vitest | **42/42**, 7 archivos |
| TypeScript | PASS |
| ESLint | PASS |
| Build Vite | PASS, 2179 módulos |

### Pruebas obligatorias

| # | Requisito | Cobertura | Estado |
|---:|---|---|---|
| 1 | Crear cuenta válida | `test_phase731_valid_account_reference_creates_and_persists` | PASS |
| 2 | Hostname válido | misma prueba + `test_phase731_invalid_hostname_is_rejected` | PASS |
| 3 | Referencia de credenciales válida | misma prueba + variantes inválidas | PASS |
| 4 | 422 seguro sin secretos | `test_phase731_invalid_account_reference_is_safe_422_without_partial_records` y mapeo frontend | PASS |
| 5 | Sin registros parciales | conteo 0 tras cada 422 | PASS |
| 6 | Artefactos por sistema | `test_phase731_restore_eligibility_filters_match_seeded_systems` | PASS |
| 7 | Artefacto elegible | helper frontend + `test_phase731_eligible_artifacts_create_simulated_requests_and_persist` | PASS |
| 8 | Artefacto no elegible | `test_phase731_pending_verification_is_blocked` + catálogo inválido | PASS |
| 9 | Estado vacío explicado | `RestoreFormModal` con sistema sin artefactos | PASS |
| 10 | Solicitud SIMULATED | creación 201 `REQUESTED`/`SIMULATED` | PASS |
| 11 | Persistencia | GET posterior de cuenta y restauración | PASS |
| 12 | Bloqueo de restauración real | suite existente de operaciones reales | PASS |
| 13 | Cálculo de schedules | suite Fase 6 + `test_phase731_seeded_weekly_schedule_matches_monday_at_0300_utc` | PASS |
| 14 | Duplicados | `test_phase731_duplicate_account_is_rejected_without_duplicate_rows` + suite 7.2 | PASS |
| 15 | Flujo de job simulado | suite Fase 6 | PASS |
| 16 | Métricas de almacenamiento | `test_phase731_seeded_storage_values_remain_independent_and_explicit` | PASS |
| 17 | Deduplicación de alertas | suite Fase 6 | PASS |
| 18 | Permisos ADMIN/VIEWER | suite Fase 7 | PASS |

## 6. Estado pendiente y riesgos residuales

- **Validación manual en navegador: BLOCKED.** No se reiniciaron servicios ni se ejecutó un navegador real. El backend activo mantiene el código anterior; se requiere autorización para reiniciar.
- **Base demo existente: sin cambios.** Conserva el `next_run_at` incorrecto de Negocio Demo (`2026-12-10 19:16 UTC`). El seed corregido solo aplica a bases nuevas. La reparación de la fila existente requiere un procedimiento controlado y autorización explícita.
- **Frontend dev server:** puede recargar cambios por HMR, pero no se declara validación visual ni funcional en navegador.
- **Almacenamiento:** los valores siguen siendo simulados y no reconciliados; no se alteró la base ni se creó una reserva ficticia.
- El filtro de restauración ahora puede ocultar artefactos pendientes/incompletos por diseño; HelpDesk queda sin artefactos elegibles hasta completar verificación.
- No se modificaron datos, usuarios, contraseñas, credenciales ni configuraciones de servicios.
- No se ejecutaron operaciones reales, NEUBOX, Docker, Fase 8 ni Git.

## 7. Próximos pasos autorizados

1. Revisar y aprobar el reinicio controlado de FastAPI para cargar el cambio de elegibilidad backend.
2. Definir si se repara la fila existente del scheduler o se recrea la base demo, sin ejecutarlo hasta recibir autorización.
3. Ejecutar una validación manual breve en LOCAL DEMO: crear cuenta Servicio Demo, verificar restauración de Sede Demo/Negocio Demo/ERP y comprobar el aviso de HelpDesk/QA.
4. Revisar este informe y decidir el cierre de Fase 7.3.1.
