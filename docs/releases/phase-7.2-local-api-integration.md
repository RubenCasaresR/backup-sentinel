# Backup Sentinel — Fase 7.2: integración de API local y validación funcional

## 1. Resumen ejecutivo

La integración LOCAL DEMO entre el frontend React/TypeScript, la API FastAPI y SQLite quedó validada de forma **automatizada y aislada** con datos ficticios. La validación cubre autenticación, CSRF, sesiones, cambio de contraseña, flujos administrativos, persistencia, auditoría, RBAC y bloqueo de operaciones reales.

Resultado global: **PASS técnico automatizado, con validación manual de navegador pendiente**.

- Backend: **98/98 tests passed**; 5 tests de Fase 7.2 y 7 tests de Fase 7.2.1.
- Frontend: **36/36 tests passed**; typecheck, lint y build correctos.
- Ruff backend: limpio.
- Base de preview: migraciones aplicadas y seed `demo-v1` verificados; **0 administradores**.
- MOCK: Vite respondió HTTP 200 durante la validación; al cierre del hotfix no hay servicio persistente y el PID local está obsoleto. Backend detenido.
- LOCAL DEMO con TestClient: contrato funcional y persistencia SQLite verificados.
- LOCAL DEMO manual desde navegador: **NO EJECUTADO**; requiere crear un administrador interactivo con contraseña válida y arrancar FastAPI cuando se autorice.
- Operaciones reales, integración real y producción: **NO-GO**.
- Fase 8: **NO INICIADA**.
- Git: sin commits, sin staging y sin cambios de historial.

No se modificó la identidad visual, la paleta, la tipografía, el layout, los gráficos, las tarjetas, las tablas, la navegación ni el diseño responsive. Los cambios frontend son funcionales y de control de permisos.

## 2. Alcance y límites

Dentro del alcance:

- LOCAL DEMO ligera con FastAPI, SQLite y Vite sobre loopback.
- Datos ficticios del seed `demo-v1` y datos creados por tests.
- Validación del contrato HTTP, errores, autenticación, CSRF, RBAC y persistencia.
- Verificación de que el frontend no inventa endpoints ni ejecuta operaciones reales.
- Corrección de defectos funcionales visibles sin rediseño visual.
- Inventario de trabajo pendiente para Fase 8.

Fuera del alcance:

- Docker, PostgreSQL, MariaDB, benchmarks, cargas, pruebas paralelas o servicios persistentes.
- NEUBOX, cloud, sistemas externos, datos empresariales, credenciales reales y operaciones reales.
- TLS, CSP, hardening de producción, alta disponibilidad, SSO/MFA o recuperación externa.
- E2E real con navegador, pruebas de accesibilidad con herramientas externas y capturas de pantalla.
- Implementación de Fase 8.
- Cualquier commit, tag o push.

`RESOURCE-HOLD` permanece activo en `.lab/phase21/RESOURCE-HOLD`. No se desactivó, no se borraron evidencias y no se arrancó el backend. La autorización de preview no elimina el hold; solo permite procesos ligeros concretos cuando se usa explícitamente `BS_PREVIEW_AUTHORIZED=1`.

## 3. Fuentes revisadas

Se revisaron, entre otras:

- `backend/app/`, `backend/migrations/versions/`, `backend/tests/`.
- `frontend/src/`, `frontend/tests/`.
- `scripts/preview.sh`, `.lab/phase21/RESOURCE-HOLD`.
- `README.md`, `frontend/README.md`, `backend/README.md`.
- `docs/testing/phase-7-test-report.md` y `docs/releases/v0.7.0-preview-readiness.md`.
- OpenAPI y contrato `/api/v1`.
- Base local `.lab/preview/admin.sqlite3` y seed `demo-v1`.

Fecha de validación: 2026-12-08. Entorno: WSL2 Ubuntu 24.04, Python 3.12.3, Node 26.13.0/npm 11.20.0, SQLite local.

## 4. Contrato de API local y autenticación

La API administrativa vive bajo `/api/v1`. El contrato observado y probado incluye:

| Elemento | Evidencia |
|---|---|
| Login | `POST /api/v1/auth/login`; cookie de sesión y permisos efectivos. |
| CSRF | `GET /api/v1/auth/csrf`; cookie `sentinel_csrf` y header `X-CSRF-Token`. |
| Sesión actual | `GET /api/v1/auth/me`. |
| Cambio de contraseña | `POST /api/v1/auth/change-password`, respuesta 204. |
| Logout | `POST /api/v1/auth/logout`, respuesta 204 e invalidación de sesión. |
| Cookies | `sentinel_session` HttpOnly; `sentinel_csrf` para doble envío. |
| ErrorEnvelope | `{ error: { code, message, details? }, request_id }`. |
| Operaciones reales | Rechazadas con 403 `real_operations_disabled`. |

El frontend usa un adaptador global `httpApi` en modo LOCAL y `mockApi` en modo MOCK. La auditoría de rutas confirmó que las llamadas HTTP del frontend corresponden a endpoints existentes; no se añadió una segunda API administrativa ni se inventaron endpoints.

Los códigos de error observados o cubiertos por la suite son: 401, 403, 404, 409, 422 y 429. El envelope de validación real usa `validation_error`; el test nuevo se ajustó a ese contrato. No se simularon timeouts artificiales ni se inventó un código genérico `errors`.

## 5. Preparación de SQLite local

Comando ejecutado:

```bash
cd /ruta/al/proyecto/backup-sentinel
scripts/preview.sh prepare
```

Resultado:

- Base: `.lab/preview/admin.sqlite3`.
- Migraciones hasta `7b2c3d4e5f60`.
- Seed idempotente `demo-v1`.
- Conteos: 3 cuentas, 5 sistemas, 3 agentes, 5 políticas, 5 trabajos, 4 artefactos, 2 ubicaciones de almacenamiento, 3 alertas, 3 solicitudes de restauración, 4 schedules, 3 ocurrencias, 1 trabajo en cola, 0 notificaciones y 3 eventos de auditoría.
- Segunda ejecución: `seeded: False`, mismos conteos y mismo sha256.
- Administradores activos: **0**.

La creación de administrador no se ejecutó porque es interactiva y no debe usar contraseñas por defecto ni solicitar credenciales en el chat:

```bash
scripts/preview.sh create-admin
```

Ese comando queda pendiente para que lo ejecute el usuario cuando autorice la prueba manual.

## 6. Validación automatizada backend

Archivo nuevo: `backend/tests/test_phase72_integration.py`.

Comando:

```bash
.lab/venv/bin/pytest backend/tests/test_phase72_integration.py -q -p no:cacheprovider
```

Resultado: **5 passed**.

Cobertura:

1. `test_p72_auth_session_csrf_and_password_change`: login, CSRF ausente con 403 `csrf_validation_failed`, cambio de contraseña, invalidación de sesión, nuevo login y logout.
2. `test_p72_admin_flow_persists_in_sqlite_and_audit`: creación de cuenta, sistema, política y trabajo; simulación exitosa; reconocimiento y resolución de alerta; solicitud y simulación de restauración; aprobación y autoaprobación bloqueada; evento de auditoría `hosting_account.create`; persistencia al reabrir el cliente TestClient.
3. `test_p72_duplicate_and_validation_error_envelopes`: creación de schedule, duplicado 409 `duplicate_schedule_name`, 404 `not_found`, 422 `validation_error` y duplicado de cuenta 409.
4. `test_p72_rbac_is_enforced_by_backend`: ADMIN accede a usuarios, roles y auditoría; VIEWER lee dashboard y sistemas pero recibe 403 al escribir; AUDITOR accede a usuarios y auditoría pero no a escrituras operativas; OPERATOR accede a automatización pero no a usuarios ni auditoría.
5. `test_p72_real_operations_remain_blocked`: trabajo real, restauración real y almacenamiento real rechazados con 403 `real_operations_disabled`; `/health` reporta `real_operations_enabled=false` y `simulated_only=true`.

Los tests usan SQLite temporal aislada mediante fixtures; no usan la base de preview ni datos reales.

Suite completa:

```bash
.lab/venv/bin/pytest backend/tests -q -p no:cacheprovider
```

Resultado histórico de Fase 7.2: **91 passed, 1 warning**, 174.25 s. Tras el
hotfix 7.2.1 la suite completa es **98 passed, 1 warning** (ver sección 18). El
warning es la deprecación conocida de FastAPI/Starlette con `httpx`. No hay
fallos ni skips nuevos.

Ruff:

```bash
.lab/venv/bin/ruff check backend
```

Resultado: **All checks passed**.

## 7. Validación automatizada frontend

Comandos:

```bash
cd frontend
npm run typecheck
npm run lint
npm test -- --run
npm run build
```

| Comprobación | Resultado |
|---|---|
| TypeScript | PASS |
| ESLint | PASS |
| Vitest | **36/36**, 6 archivos |
| Build Vite | PASS, 2178 módulos |
| Ruff backend | PASS |

La suite frontend no ejecuta un navegador real; usa Vitest y Testing Library. En MOCK, `hasPermission` devuelve `true` por diseño de identidad simulada, por lo que la denegación de permisos no se puede validar desde MOCK. La autorización efectiva se valida en backend con los tests RBAC.

## 8. Correcciones funcionales aplicadas

Sin cambios de diseño:

- `frontend/src/features/alerts/AlertsPage.tsx`: aviso actualizado; la API sí permite reconocer y resolver alertas locales con evidencia.
- `frontend/src/features/accounts/AccountForm.tsx`: placeholder cambiado a una referencia válida `secret-ref://...` para evitar un 422 de validación.
- `frontend/src/features/retention/PolicyForm.tsx`: validación de ventana temporal y exigencia de `UTC`, coherente con la API.
- `frontend/src/features/security/UsersPage.tsx`: creación y edición ocultas sin `users.write`; reset oculto sin `users.reset_password`.
- `frontend/src/features/systems/SystemsPage.tsx` y `SystemDetailPage.tsx`: creación/edición ocultas sin `systems.write`.
- `frontend/src/features/accounts/AccountsPage.tsx` y `AccountDetailPage.tsx`: creación/edición ocultas sin `hosting.write`.
- `frontend/src/features/jobs/JobsPage.tsx` y `JobDetailPage.tsx`: creación oculta sin `jobs.write`; simulación oculta sin `jobs.simulate`.
- `frontend/src/features/restorations/RestorationsPage.tsx` y `RestorationDetailPage.tsx`: creación y simulación ocultas sin permisos de escritura/simulación.
- `frontend/src/features/automation/AutomationPage.tsx`: nuevo schedule y toggle ocultos sin `automation.write`; tick oculto sin `automation.run`.
- `frontend/src/features/monitoring/MonitoringPage.tsx`: comprobación oculta sin `monitoring.check`.
- `frontend/src/features/storage/StoragePage.tsx` y `StorageDetailPage.tsx`: creación/edición ocultas sin `storage.write`; reconciliación oculta sin `storage.reconcile`.
- `frontend/src/features/retention/RetentionPage.tsx`: nueva política oculta sin `policies.write`; vista previa oculta sin `retention.preview`.
- `frontend/src/features/notifications/NotificationsPage.tsx`: marcado como leída oculto sin `notifications.write`.
- `frontend/src/features/alerts/AlertDetailPage.tsx`: reconocimiento y resolución ocultos sin `alerts.write`.
- `frontend/src/features/security/SecurityPage.tsx`: cierre de la sesión propia usa logout; revocación de otras sesiones oculta sin `sessions.revoke`.

La ocultación de controles es solo presentación. La autorización real permanece en backend; las rutas de lectura siguen accesibles y no hay un guard de rol global en `App.tsx`.

## 9. Matriz de módulos

Clasificación usada: `API_CONNECTED`, `PARTIAL`, `MOCK_ONLY`, `BLOCKED`, `NOT_IMPLEMENTED`.

| Módulo | Clasificación | Evidencia / límite |
|---|---|---|
| Autenticación, sesión, CSRF, cambio de contraseña | API_CONNECTED | Test 7.2 y suite Fase 7. |
| Dashboard | API_CONNECTED | Ruta y servicio auditados; render MOCK probado; sin flujo de escritura propio. |
| Cuentas de hosting | API_CONNECTED | CRUD y duplicado 409 en TestClient. |
| Sistemas | API_CONNECTED | Creación y lectura; escritura protegida por RBAC. |
| Agentes | PARTIAL | Lectura contractual; no hay agente real ni runtime validado. |
| Políticas | API_CONNECTED | Creación y validación administrativa. |
| Retención | PARTIAL | Dry-run y UI auditados; no se repitió el flujo completo en 7.2. |
| Trabajos | API_CONNECTED | Creación y simulación exitosa; operación real bloqueada. |
| Artefactos/backups | PARTIAL | Catálogo y lectura; no verificación de bytes ni archivos reales. |
| Almacenamiento | PARTIAL | Lectura, salud simulada y preview de reconciliación; operación real bloqueada. |
| Alertas | API_CONNECTED | Reconocimiento, resolución y auditoría local. |
| Notificaciones | PARTIAL | Contrato de lectura/marcado; seed con 0 notificaciones y sin flujo dedicado 7.2. |
| Restauraciones | API_CONNECTED | Solicitud y simulación; restauración real bloqueada. |
| Aprobaciones | API_CONNECTED | Creación y autoaprobación rechazada; ejecución siempre deshabilitada. |
| Automatización/schedules | API_CONNECTED | Creación/duplicado de schedule; tick manual existente; sin daemon. |
| Monitorización | PARTIAL | Comprobación ligera y componentes simulados/desconocidos; sin agentes reales. |
| Usuarios, roles y auditoría | API_CONNECTED | RBAC backend y lectura/escritura administrativa probadas. |
| Sesiones administrativas | PARTIAL | Ruta y UI auditadas; revocación no cubierta por nuevo test 7.2. |
| Configuración/ajustes | PARTIAL | Contrato revisado; no forma parte del flujo administrativo nuevo. |
| Operaciones reales | BLOCKED | 403 `real_operations_disabled`; flags de salud coherentes. |
| Integraciones externas/NEUBOX/cloud | NOT_IMPLEMENTED | Fuera del alcance y sin credenciales reales. |
| Fase 8 | NOT_IMPLEMENTED | No iniciada. |

No quedó ningún módulo funcional en `MOCK_ONLY`: el selector de modo cambia el adaptador global; el modo MOCK es una identidad ficticia separada.

## 10. Matriz de roles y permisos

| Rol | Lectura | Escritura/operación | Evidencia 7.2 | Comportamiento UI |
|---|---|---|---|---|
| ADMIN | Amplia | Amplia | 200 en usuarios, roles y auditoría | Controles de escritura visibles. |
| OPERATOR | Operativa | Operativa permitida | 200 en automatización; 403 en usuarios y auditoría | Creación/edición/simulación según permisos. |
| AUDITOR | Auditoría y lectura | Sin escritura operativa | 200 en usuarios/auditoría; 403 al crear sistema o usuario | No se muestran controles sin permiso en las páginas corregidas. |
| VIEWER | Lectura básica | Sin escritura | 200 en dashboard/sistemas; 403 en escrituras | Controles de escritura ocultos en las páginas corregidas. |

Los 403 de RBAC usan el envelope `forbidden`. La defensa efectiva es backend; la UI no es una frontera de seguridad. Pueden persistir controles no ocultos en rutas no incluidas en esta pasada, pero no pueden saltarse el RBAC del servidor.

## 11. Flujos administrativos validados

| # | Flujo | Resultado |
|---|---|---|
| 1 | Login administrativo | PASS |
| 2 | Rechazo de mutación sin CSRF | PASS, 403 |
| 3 | Cambio de contraseña e invalidación de sesión | PASS |
| 4 | Nuevo login y logout | PASS |
| 5 | Crear cuenta de hosting | PASS |
| 6 | Duplicado de cuenta | PASS, 409 |
| 7 | Crear sistema | PASS |
| 8 | Crear política | PASS |
| 9 | Crear schedule | PASS |
| 10 | Duplicado de schedule | PASS, 409 |
| 11 | Crear y simular trabajo | PASS |
| 12 | Reconocer alerta | PASS |
| 13 | Resolver alerta con evidencia | PASS |
| 14 | Crear solicitud de restauración | PASS |
| 15 | Simular restauración | PASS |
| 16 | Crear aprobación | PASS |
| 17 | Autoaprobación | PASS, rechazada |
| 18 | Persistencia SQLite y evento de auditoría | PASS |
| 19 | RBAC ADMIN/OPERATOR/AUDITOR/VIEWER | PASS |
| 20 | Rechazo de operaciones reales | PASS, 403 |

Estos flujos se validaron con TestClient y SQLite temporal, no con navegador real.

## 12. Persistencia y auditoría

- Las entidades creadas en el mismo archivo SQLite temporal se recuperaron al cerrar y reabrir el cliente TestClient.
- Se observó el evento `hosting_account.create` en auditoría.
- El seed de preview es idempotente y no duplica datos.
- No se imprimieron contraseñas, hashes, tokens ni cookies.
- La auditoría es append-only a nivel de aplicación; no es inmutable frente al administrador del host ni sustituye un almacenamiento WORM.
- La base SQLite local no está cifrada en reposo.

## 13. ErrorEnvelope y códigos comprobados

| Caso | Evidencia |
|---|---|
| 401 sin sesión | Suite de autenticación Fase 7. |
| 403 CSRF ausente | `csrf_validation_failed` en test 7.2. |
| 403 RBAC | `forbidden` en test 7.2. |
| 403 operación real | `real_operations_disabled` en test 7.2. |
| 404 recurso inexistente | `not_found` en test 7.2. |
| 409 duplicados | `duplicate_schedule_name`, `duplicate_hosting_account`. |
| 422 validación | `validation_error` en test 7.2. |
| 429 bloqueo de login | Cubierto por la suite Fase 7; no se repitió específicamente en 7.2. |
| Timeouts/errores de red | No simulados; no se declaran PASS. |

## 14. Seguridad y operaciones reales

Controles observados:

- RBAC deny-by-default en backend y 403 comprobados por rol.
- CSRF de doble envío obligatorio para mutaciones; el fallo se validó con 403.
- Cookies de sesión HttpOnly y expiración local.
- Cambio de contraseña invalida la sesión anterior.
- Autoaprobación bloqueada y ejecución real deshabilitada.
- Operaciones reales de trabajo, restauración y almacenamiento rechazadas con 403.
- `/health` declara `real_operations_enabled=false` y `simulated_only=true`.

Riesgos residuales:

- No hay TLS ni CSP; solo es aceptable para loopback local.
- `Origin` es opcional en CSRF; el token sigue siendo obligatorio.
- No hay rate limit distribuido; solo lockout local.
- MOCK no es una frontera de seguridad.
- La auditoría no es inmutable a nivel de host/SQLite.
- SQLite, logs y evidencias locales no están cifrados en reposo.
- La UI no tiene guard de rol global; la autorización efectiva está en backend.
- No se ejecutó validación manual de navegador.

## 15. Evidencia de validación

| Comprobación | Resultado |
|---|---|
| `pytest backend/tests/test_phase72_integration.py` | 5 passed |
| `pytest backend/tests/test_phase721_admin_creation.py` | 7 passed |
| `pytest backend/tests` | 98 passed, 1 warning |
| `ruff check backend` | PASS |
| `npm run typecheck` | PASS |
| `npm run lint` | PASS |
| `npm test -- --run` | 36/36 |
| `npm run build` | PASS, 2178 módulos |
| `bash -n scripts/preview.sh` | PASS |
| `scripts/preview.sh status` | Vite no persistente/PID obsoleto; backend detenido; 0 admins |
| MOCK HTTP | 200 durante la validación 7.2 |
| LOCAL DEMO navegador | NO EJECUTADO |
| Docker/MariaDB/PostgreSQL | NO EJECUTADO |
| Benchmarks/carga | NO EJECUTADO |

Las 8 pruebas omitidas de la suite global siguen siendo las heredadas de Fase 2/Fase 21 que requieren Docker, MariaDB, aislamiento de mounts o benchmarks completos. No se convierten en PASS.

## 16. Limitaciones, bloqueos y pendientes

- No hay administrador definitivo en la base de preview; `scripts/preview.sh create-admin` debe ejecutarse interactivamente con una contraseña válida.
- El defecto que ocultaba el campo/regla de validación al crear el administrador fue corregido en Fase 7.2.1; el detalle está en la sección 18.
- FastAPI no se arrancó en esta fase; la prueba funcional usó TestClient aislado y SQLite temporal.
- El hold continúa activo y no se debe iniciar el laboratorio completo.
- El navegador real no se abrió para LOCAL DEMO; no hay capturas ni E2E.
- Los flujos de notificaciones, reconciliación de almacenamiento, retención completa y revocación de sesiones no tienen un test dedicado 7.2, aunque sus rutas y controles fueron auditados.
- El warning FastAPI/Starlette con `httpx` sigue presente y no bloquea la demo.
- El primer test 7.2 falló por una expectativa incorrecta del envelope (`validation` frente a `validation_error`); se corrigió el test, no el producto. La segunda ejecución y la suite completa pasaron.
- No se ejecutaron pruebas de carga, resiliencia, TLS, CSP, HA ni recuperación real.

## 17. Comandos de reproducción, veredictos e inventario de Fase 8

Preparación y validación automatizada:

```bash
cd /ruta/al/proyecto/backup-sentinel

scripts/preview.sh status
scripts/preview.sh prepare

.lab/venv/bin/pytest backend/tests/test_phase72_integration.py -q -p no:cacheprovider
.lab/venv/bin/pytest backend/tests/test_phase721_admin_creation.py -q -p no:cacheprovider
.lab/venv/bin/pytest backend/tests -q -p no:cacheprovider
.lab/venv/bin/ruff check backend

cd frontend
npm run typecheck
npm run lint
npm test -- --run
npm run build
```

Prueba manual LOCAL DEMO, pendiente:

```bash
cd /ruta/al/proyecto/backup-sentinel
scripts/preview.sh status
scripts/preview.sh create-admin
BS_PREVIEW_AUTHORIZED=1 scripts/preview.sh start demo
```

Abrir `http://127.0.0.1:5173/?mode=local` y usar el administrador creado interactivamente. No compartir la contraseña por chat ni incluirla en argumentos o archivos. Al finalizar:

```bash
scripts/preview.sh stop
```

Veredictos independientes:

| Área | Veredicto |
|---|---|
| Contrato backend LOCAL DEMO | PASS automatizado |
| Persistencia SQLite y auditoría | PASS automatizado |
| RBAC backend | PASS automatizado |
| Bloqueo de operaciones reales | PASS automatizado |
| Integración frontend con API | PASS técnico; build/tests correctos, sin E2E |
| Validación manual de navegador | NO EJECUTADA / PENDIENTE |
| Preview LOCAL DEMO completa | PASS condicionado a admin interactivo y prueba manual |
| Integración real | NO-GO |
| Producción | NO-GO |
| Fase 8 | NO INICIADA |
| Commit/push | NO EJECUTADO |

### Inventario inicial para Fase 8

No implementado en esta fase:

- Ejecución real controlada y orquestación de agentes.
- Integraciones reales de almacenamiento, NEUBOX/cloud, motores de base de datos y recuperación.
- Verificación de bytes, restauración real y pruebas de recuperación ante desastres.
- TLS, CSP, gestión de secretos, MFA/SSO, rate limiting distribuido y hardening de producción.
- Cola distribuida, leasing multi-proceso, HA y recuperación de auditoría.
- Entrega real de notificaciones (correo/webhook) y gestión de incidentes.
- E2E de navegador, accesibilidad formal, pruebas de carga y resiliencia.
- Migración a PostgreSQL y validación de concurrencia.
- Empaquetado, despliegue, CI/CD, observabilidad de producción y runbooks operativos.
- Informes/exportaciones y multi-tenant, si el producto los requiere.

Fase 8 no se inició y no debe mezclarse con la validación local de Fase 7.2.

## 18. Fase 7.2.1 — Corrección de la creación del administrador

Fecha del hotfix: 2026-12-09. Resultado: **PASS automatizado**; la creación del
administrador definitivo sigue **NO EJECUTADA** porque debe hacerla el usuario
de forma interactiva.

### Causa raíz

- El campo afectado es `password`. `backend/app/security/passwords.py:19-34`
  valida longitud, espacios, términos comunes y variedad; la reproducción
  automatizada activó la regla de término común
  (`passwords.py:29-31`, `password is too common for this environment`).
- `backend/app/schemas/security.py:33-37` convertía `PasswordPolicyError` en un
  `ValueError` genérico y Pydantic lo envolvía en `ValidationError`.
- `backend/app/cli.py:81-83` capturaba ese `ValidationError` como `ValueError`
  y solo imprimía el nombre del tipo. Por eso el síntoma visible era
  `create_admin_failed: ValidationError`, sin campo ni regla.
- No se pudo reconstruir a posteriori cuál de las reglas concretas se activó
  con la contraseña exacta del usuario porque no se solicitó ni se registró.
  El nuevo mensaje identifica el campo y la regla sin exponer el valor.
- Defecto adicional: `scripts/preview.sh:286` contaba solo usuarios `ACTIVE`.
  Un administrador recién creado queda `PENDING_PASSWORD_CHANGE`; por tanto
  `status` informaba 0 administradores y `start demo` podía bloquearse tras
  una creación correcta. Ahora cuenta `ACTIVE` y `PENDING_PASSWORD_CHANGE`,
  igual que `active_admin_count()` en `backend/app/services/security.py`.

### Corrección

- `backend/app/cli.py`: captura explícita de `ValidationError`, mensaje seguro
  `create_admin_failed: <campo>: <regla>`, requisitos de contraseña visibles
  antes de solicitarla y sin cambios en el flujo interactivo aprobado.
- `scripts/preview.sh`: conteo de administradores iniciales pendientes de
  cambio de contraseña.
- `backend/tests/test_phase721_admin_creation.py`: 7 pruebas nuevas.

No se relajó ninguna regla de contraseña, no se añadió contraseña por defecto,
no se registran valores y no se arrancaron servicios persistentes.

### Evidencia

| Comprobación | Resultado |
|---|---|
| `pytest backend/tests/test_phase721_admin_creation.py` | 7 passed |
| `pytest backend/tests` | **98 passed**, 1 warning |
| `ruff check backend` | PASS |
| `bash -n scripts/preview.sh` | PASS |
| Flujo real `scripts/preview.sh create-admin` sobre SQLite temporal | PASS, admin `PENDING_PASSWORD_CHANGE` |
| `scripts/preview.sh status` sobre la misma base temporal | `Administradores activos: 1` |
| Filas parciales tras contraseña inválida, email inválido, confirmación distinta o duplicado | Ninguna |
| Base `.lab/preview/admin.sqlite3` | 0 usuarios, 0 administradores; no modificada |
| Frontend | Sin cambios; se conserva 36/36 |

La suite nueva cubre: primer admin con email válido, email vacío, username con
espacios/mayúsculas normalizado, contraseña válida, contraseña inválida,
confirmación distinta, username duplicado, rol `ADMIN`, persistencia SQLite,
ausencia de filas parciales, mensajes seguros y flujo real del lanzador.

Comando exacto para crear el administrador definitivo, pendiente de ejecución
interactiva del usuario:

```bash
cd /ruta/al/proyecto/backup-sentinel
scripts/preview.sh status
scripts/preview.sh create-admin
```

Elegir una contraseña que cumpla los requisitos mostrados por el comando; no
compartirla por chat ni pasarla como argumento. El comando no inicia servicios.
`start demo` sigue sujeto a autorización explícita y al `RESOURCE-HOLD`.

Veredicto del hotfix: **PASS automatizado**. La validación manual de navegador,
la creación del administrador definitivo y el arranque de LOCAL DEMO continúan
**PENDIENTES**. Integración real y producción: **NO-GO**. Fase 8: **NO INICIADA**.
No se hizo commit ni push.
