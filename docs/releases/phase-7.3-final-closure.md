# Backup Sentinel — Fase 7.3: cierre final

## 1. Resumen ejecutivo

La Fase 7.3.3 corrige el defecto que permitía abrir el modal **Simular restauración** sobre solicitudes ya terminales. El backend ya rechazaba correctamente esas operaciones; el fallo estaba en la interfaz, que ofrecía la acción basándose solo en el permiso.

Resultado:

- Corrección frontend aplicada sin cambios visuales ni relajación del backend.
- **3 pruebas backend nuevas** y **8 pruebas frontend nuevas**.
- Regresión completa: **195 passed, 8 skipped** en Python y **59/59** en frontend.
- TypeScript, ESLint, Ruff y build Vite: **PASS**.
- La validación manual de 7.3.1 y 7.3.2 fue confirmada como satisfactoria por el usuario, incluida la corrección de foco en modales.
- No se reiniciaron servicios, no se modificó SQLite, no se ejecutaron operaciones reales y no se realizaron operaciones Git.
- El `RESOURCE-HOLD` permanece activo.

La Fase 7.3 queda cerrada técnicamente con dos condiciones administrativas explícitas: la reparación del `next_run_at` histórico de Negocio Demo requiere autorización, y la comprobación visual específica de 7.3.3 en navegador queda recomendada pero no se declara ejecutada.

## 2. Alcance y restricciones respetadas

Se mantuvieron las restricciones solicitadas:

- Sin cambios de diseño, colores, espaciados, tipografía ni estructura visual.
- Sin Docker, benchmarks, dependencias nuevas, NEUBOX, credenciales empresariales ni operaciones reales.
- Sin borrado de registros, reinicialización de SQLite, reinicio de servicios, Git (`add`, commit, tag, push) ni Fase 8.
- Pruebas ligeras ejecutadas de forma secuencial.
- `RESOURCE-HOLD` activo en `.lab/phase21/RESOURCE-HOLD`.

## 3. Causa raíz

`frontend/src/features/restorations/RestorationDetailPage.tsx` calculaba la acción así:

```tsx
const canSimulate = hasPermission('restorations.simulate');
```

No comprobaba el estado de la solicitud ni el modo de ejecución. Por eso una solicitud `COMPLETED` seguía mostrando **Simular**. Al ejecutar, el backend respondía correctamente:

```text
The restore request is already in a terminal state
```

El backend ya aplicaba la regla correcta:

- `RESTORE_TERMINAL = {COMPLETED, FAILED, REJECTED, CANCELLED}`.
- Las transiciones de restauración no permiten salir de un estado terminal.
- Solo se aceptan solicitudes `SIMULATED`.
- El endpoint exige el permiso `restorations.simulate`.

El mock frontend tampoco replicaba el rechazo terminal, lo que impedía reproducir fielmente el comportamiento en MOCK.

## 4. Corrección aplicada

### 4.1 Elegibilidad central

`frontend/src/lib/restore.ts` ahora define:

- `RESTORE_TERMINAL_STATUSES`.
- `isRestoreTerminal(status)`.
- `isRestoreSimulationEligible(request)`, que exige modo `SIMULATED` y estado no terminal.
- `restoreSimulationErrorMessage(code)` con mensajes en español para conflictos y errores conocidos.
- `RESTORE_TERMINAL_SIMULATION_MESSAGE` para estados terminales.

### 4.2 Detalle de restauración

`frontend/src/features/restorations/RestorationDetailPage.tsx`:

- El botón **Simular** solo aparece con permiso, modo simulado y estado no terminal.
- El modal recibe la solicitud completa, no solo el identificador.
- Una solicitud terminal no ofrece una nueva ejecución.

### 4.3 Modal de simulación

`frontend/src/features/restorations/RestoreForm.tsx`:

- Verifica elegibilidad antes de enviar.
- Bloquea doble envío con estado de mutación y una referencia inmediata.
- En un `409`, muestra un mensaje español, bloquea reintentos sobre la misma solicitud y refresca los datos.
- En éxito, actualiza inmediatamente el detalle con `setQueryData` e invalida:
  - `restoration`;
  - `restorations`;
  - `dashboard`;
  - `audit`.
- Mantiene el resultado y el historial; no borra ni reinicia solicitudes terminales.
- No declara que una simulación haya restaurado archivos físicos.

### 4.4 Paridad del mock

`frontend/src/api/mock/api.ts` ahora rechaza simulaciones sobre solicitudes terminales con `409 restore_finished`, igual que el backend, y bloquea modos reales. Esto permite probar la UI y el flujo de conflicto sin backend.

## 5. Verificación automatizada

### 5.1 Pruebas específicas

Backend:

```bash
.lab/venv/bin/python -m pytest backend/tests/test_phase733_restore_stability.py -q
```

Resultado: **3 passed**.

Frontend:

```bash
cd frontend
node node_modules/vitest/vitest.mjs run tests/phase733.test.tsx
```

Resultado: **8 passed**.

### 5.2 Regresión completa

Backend, desde la raíz:

```bash
.lab/venv/bin/python -m pytest -q
```

Resultado final: **195 passed, 8 skipped**.

Una primera ejecución mostró un fallo transitorio de red en `tests/test_phase2.py::test_08_rotation`; la prueba aislada pasó y la segunda ejecución completa también pasó. No se modificó código para ocultar ese fallo.

Frontend:

```bash
cd frontend
node node_modules/vitest/vitest.mjs run
node node_modules/typescript/bin/tsc --noEmit
node node_modules/eslint/bin/eslint.js .
node node_modules/vite/bin/vite.js build
```

| Comprobación | Resultado |
|---|---|
| Vitest | **59/59**, 9 archivos |
| TypeScript | PASS |
| ESLint | PASS |
| Build Vite | PASS, 2179 módulos |
| Ruff backend | PASS |

### 5.3 Cobertura de requisitos

| # | Requisito | Cobertura | Estado |
|---:|---|---|---|
| 1 | Simulación exitosa | `actualiza el detalle inmediatamente...` + flujo backend | PASS |
| 2 | Simulación fallida | `conserva el resultado de una simulación fallida...` | PASS |
| 3 | Actualización inmediata del estado | `setQueryData` y prueba de detalle | PASS |
| 4 | Resultado conservado | Resultado y verificación visibles; fila mock/backend intacta | PASS |
| 5 | Historial conservado | La solicitud sigue en el listado; no se elimina | PASS |
| 6 | Solicitud terminal sin nueva simulación | Ocultamiento en UI + `409 restore_finished` backend | PASS |
| 7 | Datos obsoletos/conflicto | Mensaje español y bloqueo tras `409` | PASS |
| 8 | Doble envío | Botón deshabilitado y referencia de bloqueo | PASS |
| 9 | Caché invalidada | `setQueryData` + invalidación de consultas relacionadas | PASS |
| 10 | Errores comprensibles | Mapeo de `ApiError.code` a español | PASS |
| 11 | Roles y permisos | Viewer/Auditor 403; Operator autorizado; UI exige permiso | PASS |
| 12 | Restauración real bloqueada | Suite existente de operaciones reales + mock/backend | PASS |
| 13 | Transiciones inválidas | Máquina de estados y pruebas de terminales | PASS |

## 6. Validación manual

### 6.1 Fases 7.3.1 y 7.3.2

El usuario confirmó como satisfactorias las pruebas manuales realizadas, incluyendo:

- creación de la cuenta **Servicio Demo**;
- visualización de **4 cuentas**;
- restauración simulada de Sede Demo;
- LOCAL DEMO operativo;
- corrección del foco en modales;
- creación de usuarios y validación administrativa;
- conservación del diseño.

El informe `docs/releases/phase-7.3.2-modal-focus-hotfix.md` fue actualizado para registrar esa confirmación.

### 6.2 Fase 7.3.3

La corrección se verificó mediante pruebas de integración de la interfaz con jsdom, incluido el detalle real, el modal, el mock y el conflicto terminal. No se ejecutó un navegador real ni se reinició FastAPI.

Comprobación manual recomendada, sin modificar datos:

1. Refrescar LOCAL DEMO para recibir el HMR de Vite.
2. Abrir una restauración `COMPLETED`; confirmar que **Simular** no aparece.
3. Abrir una restauración `REQUESTED`; simular éxito o fallo y confirmar el resultado.
4. Cerrar el modal y verificar que el botón **Simular** desaparece.
5. Repetir sobre una solicitud ya terminal; no debe ofrecerse nueva ejecución.

Hasta completar ese recorrido en navegador, 7.3.3 se registra como **cerrada por pruebas automatizadas, con smoke visual pendiente**.

## 7. Revisión administrativa y dry-run del scheduler

### 7.1 Estado observado de la base demo

Base examinada en modo solo lectura: `.lab/preview/admin.sqlite3` (733,184 bytes).

Schedules habilitados:

| Schedule | Estado observado | Evaluación |
|---|---|---|
| Respaldo completo | `2026-12-10 08:00:00` | Coincide con la regla diaria en America/Mexico_City |
| Respaldo nocturno Sede Demo | `2026-12-10 01:30:00` | Coincide con la regla diaria en Europe/Madrid |
| Respaldo semanal Negocio Demo | `2026-12-10 19:16:25.873368` | **Incorrecto**: regla lunes 03:00 UTC; dry-run esperado `2026-12-14T03:00:00Z` |
| Verificación HelpDesk | `2026-12-09 22:09:36.040988` | Futuro; intervalo de 360 min; sin acción inmediata |

El `next_run_at` de Negocio Demo es la única fila claramente incompatible con su definición semanal.

### 7.2 Procedimiento de reparación propuesto — no ejecutado

Requiere autorización explícita y una ventana sin escrituras concurrentes:

1. Realizar copia consistente de SQLite con la API de backup de SQLite, no copiando el archivo en caliente.
2. Abrir transacción `BEGIN IMMEDIATE`.
3. Seleccionar la fila `backup_schedules.id = 'bfed35a158e756cc91c3b441f35fb7bf'` (`Respaldo semanal Negocio Demo`).
4. Recalcular con `next_for_schedule` en el momento de la reparación; no reutilizar una fecha fija del informe.
5. Actualizar solo si el valor actual sigue siendo `2026-12-10 19:16:25.873368`; exigir `rowcount = 1`.
6. Registrar un evento de auditoría con valor anterior, valor nuevo, actor y motivo.
7. Verificar que las demás filas y los conteos de ocurrencias no cambiaron.
8. Confirmar con una lectura posterior y conservar la copia de respaldo hasta validar.

No se modificó ninguna fila.

### 7.3 Ocurrencia simulada, deduplicación y persistencia

- El procesamiento de una ocurrencia simulada completa está cubierto por `test_manual_tick_api_jobs_history_and_summary`: crea un job, registra historial y actualiza el resumen.
- La deduplicación de alertas está cubierta por `test_alert_engine_deduplicates_and_creates_in_app_notifications`: una segunda evaluación no crea alertas ni notificaciones adicionales.
- La persistencia SQLite está cubierta por las pruebas de las fases 7.2 y 7.3.1 y por lecturas posteriores de los registros.
- En la base demo actual no hay grupos duplicados por `categoría + título + sistema`; hay 8 alertas abiertas y 6 notificaciones.
- No se ejecutó un tick real sobre la base demo para evitar nuevas escrituras.

## 8. Auditoría de seguridad antes del primer commit

Se auditaron los **381 archivos candidatos** no ignorados (2,394,894 bytes antes de este informe):

- Sin claves privadas, tokens de GitHub/OpenAI/Slack, claves AWS ni `AGE-SECRET-KEY` detectados.
- Solo existen `.env.example` en raíz y frontend; no hay valores secretos.
- `.env`, `.lab/`, SQLite, logs, claves, certificados y respaldos están cubiertos por `.gitignore`.
- `frontend/node_modules` y `frontend/dist` están ignorados por `frontend/.gitignore`.
- `backend/var/admin.sqlite3` está ignorado por `*.sqlite*`.
- No hay archivos world-writable en las carpetas revisadas.
- Se detectó el archivo accidental `typescript`, de 4 líneas y sin contenido útil; debe eliminarse antes del commit o añadirse a `.gitignore`.

## 9. Estado Git y propuesta de primer commit

Estado actual:

- Rama `main`.
- **0 commits**.
- Sin remotos configurados.
- Todos los archivos del proyecto están sin seguimiento.
- Identidad Git configurada con marcadores placeholder:
  - `user.name = TU NOMBRE`
  - `user.email = TU CORREO`
- No hay hooks personalizados.
- No se ejecutaron `git add`, commit, tag ni push.

El primer commit no debe ejecutarse hasta:

1. Definir una identidad Git real para el repositorio.
2. Retirar `typescript` o justificar su exclusión.
3. Revisar el `git status --short` final y confirmar que no aparecen secretos, `.lab`, SQLite, logs, `dist` ni `node_modules`.
4. Autorizar expresamente la operación.

Mensaje propuesto:

```text
feat: establish Backup Sentinel v0.7.0 local development preview
```

## 10. Veredictos independientes

| Área | Veredicto | Condición |
|---|---|---|
| Cierre administrativo de Fase 7.3 | **Listo con pendientes controlados** | Smoke visual 7.3.3 y autorización para reparar Negocio Demo |
| Primer commit local | **Condicional** | Identidad Git, retirar `typescript`, revisión final y autorización |
| Inicio de Fase 8.1 | **No autorizado** | Requiere plan, alcance y aprobación explícita |
| Integración empresarial | **No listo** | Operaciones reales bloqueadas, sin credenciales ni validación externa |
| Producción | **No listo** | Sin despliegue, hardening, backup/restore real ni validación operativa |

## 11. Riesgos y pendientes residuales

- **Negocio Demo:** `next_run_at` incorrecto en la base demo existente; corregir solo con autorización y procedimiento transaccional.
- **Smoke visual 7.3.3:** pendiente en navegador; las pruebas automatizadas cubren UI, mock, permisos y persistencia del estado.
- **Servicios:** FastAPI PID 64731 y Vite PID 64851 responden `200`; no fueron reiniciados.
- **Backend:** sin cambios funcionales en esta fase; solo pruebas nuevas. La protección terminal ya existía.
- **Restauración real:** sigue bloqueada por diseño. Una simulación no recupera archivos.
- **Git:** identidad placeholder y archivo accidental `typescript` impiden un primer commit limpio.
- **`RESOURCE-HOLD`:** activo; no eliminar sin resolver el incidente de estabilidad y obtener autorización.

## 12. Próximos pasos autorizados

1. Completar el smoke visual de 7.3.3 en LOCAL DEMO.
2. Autorizar o rechazar la reparación transaccional de `next_run_at` de Negocio Demo.
3. Definir identidad Git, retirar `typescript` y revisar el primer commit sin ejecutarlo hasta autorización.
4. Mantener Fase 8.1, integración empresarial y producción fuera de alcance.
