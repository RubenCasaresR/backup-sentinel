# Informe de Fase 3 — Central Management API

## 1. Resumen ejecutivo

Se implementó una Central Management API local para Backup Sentinel con FastAPI, Pydantic, SQLAlchemy, Alembic y SQLite. La API cubre cuentas, sistemas, agentes, políticas, backups, jobs, almacenamiento, alertas, auditoría, restauraciones y dashboard.

La Fase 3 queda en estado **provisional de desarrollo local simulado**:

- 20/20 pruebas ligeras aprobadas.
- Lint limpio.
- Compilación Python correcta.
- Migración inicial probada con upgrade, check y downgrade en SQLite.
- Sin Docker, sin operaciones reales, sin NEUBOX, sin PostgreSQL ejecutado y sin commits.
- La API **no es apta para producción**.

## 2. Alcance y exclusiones

Incluido:

- Backend modular y API bajo `/api/v1`.
- Persistencia administrativa independiente.
- Dataset demo ficticio e idempotente.
- Simulación determinista de jobs y restauraciones.
- Validación estricta y auditoría.
- Contrato para el futuro frontend.
- Migraciones y pruebas.

Excluido:

- Frontend completo.
- Autenticación/RBAC real.
- Motor real de backup, transferencia o restauración.
- Cifrado real y gestión de claves.
- PostgreSQL, Docker, NEUBOX y datos reales.
- Scheduler, SSE/WebSocket, notificaciones y despliegue.

## 3. Estado previo preservado

No se modificaron los artefactos del receptor HTTPS, sus bases SQLite ni las evidencias anteriores.

Estado histórico registrado:

- Fase 1: 39 PASS.
- Fase 2: 47 PASS / 1 BLOCKED en la evidencia registrada; el enunciado de Fase 3 cita 43/5. No se reejecutó por el hold; la discrepancia debe verificarse antes de un informe de aceptación.
- Fase 2.1: 32 PASS / 3 BLOCKED.
- Fase 2.1.1: documentación y correcciones cerradas documentalmente.
- Benchmark SQL 10/100/500 MiB: PASS histórico; 1 GiB pendiente.

El `RESOURCE-HOLD` permanece activo en `.lab/phase21/RESOURCE-HOLD` y Docker permaneció detenido.

## 4. Arquitectura implementada

```text
backend/app
  api/v1        routers y dependencias HTTP
  core          configuración, errores, paginación, tiempo, estados
  db            engine, sesiones, Base y convención de nombres
  models        entidades y enums
  repositories  consultas, filtros, búsqueda y paginación
  schemas       contratos Pydantic de entrada/salida
  services      casos de uso y auditoría
  adapters      interfaces y simuladores
  security      validación y stub de autenticación
  cli           init/seed/status
migrations      Alembic
tests           20 pruebas de Fase 3
```

La separación evita que los routers accedan directamente a SQL o a motores. La API no conoce credenciales reales ni ejecuta comandos.

## 5. Archivos principales

- `backend/app/main.py`: aplicación, middleware, errores, CORS y OpenAPI.
- `backend/app/api/deps.py`: sesión, principal, request ID y paginación.
- `backend/app/api/v1/`: 12 módulos de rutas.
- `backend/app/models/entities.py`: 11 tablas.
- `backend/app/core/state_machine.py`: transiciones.
- `backend/app/services/simulation.py`: pipeline simulado.
- `backend/app/adapters/`: motores simulados y fábrica.
- `backend/app/services/demo.py`: dataset `demo-v1`.
- `backend/migrations/versions/18679ef42aad_initial_administrative_schema.py`: esquema inicial.
- `backend/tests/`: contrato, flujos y migración.
- `backend/README.md` y documentación en `docs/`.

## 6. Modelo de datos

Entidades: `HostingAccount`, `System`, `Agent`, `BackupPolicy`, `BackupJob`, `BackupArtifact`, `StorageLocation`, `RestoreRequest`, `Alert`, `AuditEvent` y `DemoSeed`.

Características:

- UUID, UTC, timestamps e `is_demo`.
- FKs con `RESTRICT`.
- Unicidad por cuenta/sistema/nombre/dominio.
- Checks de tamaños, presupuestos, retención, prioridad y capacidad.
- Enums no nativos para portabilidad.
- JSON para listas, perfiles y ventanas.
- Auditoría append-only.
- Sin borrado destructivo desde API.

El esquema completo está en `docs/architecture/database-schema.md`.

## 7. API y contratos

Se expusieron 22 rutas OpenAPI:

- Salud y dashboard.
- Cuentas: listar, crear, consultar, actualizar.
- Sistemas: listar, crear, consultar, actualizar.
- Agentes: listar, consultar.
- Políticas: listar, crear, consultar.
- Backups: listar, consultar.
- Jobs: listar, crear, consultar, simular.
- Storage: listar.
- Alertas: listar, crear, consultar.
- Auditoría: listar.
- Restauraciones: listar, crear, consultar, simular.

Convenciones:

- UUID, ISO 8601 UTC, paginación 1–100.
- Enums de dominio en mayúsculas; escenarios `success/failure/incomplete/blocked`.
- Envelope de error estable con `code`, `message`, `details`, `request_id`.
- `X-Request-ID` y cabeceras de seguridad.
- Sin endpoints `DELETE`.

Contrato detallado en `docs/architecture/central-management-api.md`.

## 8. Modo simulado

`build_adapters(SIMULATED)` devuelve motores que no tocan disco, red, subprocess ni credenciales. Generan un SHA-256 determinista, transferencias simuladas, verificación simulada y reportes simulados.

`build_adapters(REAL)` lanza `RealAdaptersDisabled`. La API rechaza jobs/restauraciones con `execution_mode=REAL` con HTTP 403.

Un job solo alcanza `COMPLETED` si tiene un artefacto enlazado del mismo sistema, cifrado, auténtico y verificado. Una restauración solo avanza si el artefacto es recuperable; si no, queda `BLOCKED`.

Documentación: `docs/architecture/engine-adapters.md` y `docs/architecture/job-state-machine.md`.

## 9. Seguridad

Implementado:

- API local con comprobación de cliente y CORS local.
- Validación de hosts, dominios, referencias, listas, ventanas, búsquedas, orden y destinos.
- `extra="forbid"` contra mass assignment.
- Credenciales write-only; no aparecen en respuestas ni auditoría.
- Consultas parametrizadas y sort por allowlist.
- Errores sin trazas ni secretos.
- Auth stub que falla cerrado (503) si se habilita sin implementación.
- Sin ejecución real.

Limitaciones:

- Sin autenticación/RBAC efectivos.
- Sin TLS, rate limiting, proxy seguro ni revisión externa.
- La comprobación local no es una frontera de seguridad.
- No apta para producción.

Detalle: `docs/security/api-security-design.md`.

## 10. Persistencia y migraciones

- BD por defecto: `backend/var/admin.sqlite3`.
- Independiente de las bases del receptor.
- `SENTINEL_ADMIN_DATABASE_URL` permite otra ruta.
- SQLite con `PRAGMA foreign_keys=ON`.
- Migración inicial `18679ef42aad`.
- Prueba 20: upgrade, `alembic check` y downgrade en SQLite temporal.
- Tipos portables a PostgreSQL, pero PostgreSQL no fue ejecutado.

## 11. Dataset demo

`seed-demo` crea el dataset `demo-v1`:

- 3 cuentas: Sede Demo, Negocio Demo, HelpDesk.
- 5 sistemas, incluidos “Sistema empresarial Demo” y “Sitio web Demo”.
- 3 agentes, 5 políticas, 5 jobs y 4 artefactos.
- 2 ubicaciones de almacenamiento, 3 alertas y 3 restauraciones.
- 3 eventos de auditoría y una marca de semilla.

Todo es ficticio:

- Dominios `.example`.
- Referencias `secret-ref://demo/...`.
- Sin credenciales válidas.
- Sin archivos `.age`, `.tar`, `.zip` ni binarios.
- Semilla idempotente; no duplica datos.

## 12. Pruebas

Resultado final:

```text
20 passed, 1 warning in 9.39s
```

Cobertura funcional: salud, auth fail-closed, credenciales, cuentas, sistemas, políticas, input hardening, errores, paginación, catálogos, jobs exitosos/fallidos/bloqueados, invariantes, restauraciones, modo real, dashboard, demo, auditoría, adaptadores y migración.

La advertencia es de FastAPI TestClient por `httpx`; no es un fallo.

Detalle: `docs/testing/phase-3-test-plan.md` y `docs/testing/phase-3-test-report.md`.

## 13. Lint, compilación y CLI

- `ruff check backend`: All checks passed.
- `compileall backend`: sin errores.
- Importación de la app: correcta; 22 rutas OpenAPI.
- CLI:
  - `init`: esquema SQLite creado.
  - `seed-demo`: conteos correctos.
  - `status`: `SIMULATED`, `real_operations_enabled=False`.

La prueba CLI se realizó sobre una base temporal eliminada después.

## 14. Recursos y hold

- Docker no fue invocado.
- No se iniciaron contenedores.
- No se abrieron puertos.
- No se ejecutaron benchmarks.
- No se usaron datos grandes.
- No se ejecutó PostgreSQL.
- No se tocó NEUBOX ni el receptor HTTPS.
- `RESOURCE-HOLD` sigue presente.
- Las pruebas fueron secuenciales y finalizaron en menos de 10 segundos.

## 15. Limitaciones y bloqueos

Bloqueos externos:

- Docker, pruebas SQL de fases previas, benchmark de 1 GiB y repeticiones integrales siguen sujetos al hold y al incidente de hardware.
- Diagnóstico de apagados sin causa raíz confirmada.

Limitaciones de Fase 3:

- Sin autenticación/RBAC real.
- Sin PostgreSQL validado.
- Sin integración real con agentes.
- Sin motor real, scheduler ni SSE.
- Sin frontend.
- Sin pruebas de carga o penetración.
- La API solo debe usarse en localhost.

## 16. Git y dependencias

- Git: rama `main` sin commits; todo el contenido permanece sin trackear.
- No se realizaron commits, amend, push ni PR.
- Dependencias instaladas con autorización en `.lab/venv`:
  - SQLAlchemy 2.1.10.
  - Alembic 1.20.1.
  - httpx 0.29.0.
- Ya existían FastAPI 0.165.1, Pydantic 2.14.4, pytest 9.2.0 y uvicorn 0.55.0.
- Se crearon `backend/requirements.txt` y `backend/requirements-dev.txt`.

## 17. Uso y contrato para frontend

El frontend futuro debe:

- Consumir `/api/v1`.
- Mostrar siempre `mode: SIMULATED`.
- Diferenciar registros demo de reales.
- No mostrar ni solicitar referencias de credenciales.
- Marcar la capacidad de almacenamiento como no verificada.
- Usar `SIMULATED` explícitamente en jobs/restauraciones.
- No presentar simulaciones como operaciones reales.

El backend no incluye frontend ni servidor de desarrollo del frontend.

## 18. Recomendaciones para Fase 4

1. Definir autenticación, RBAC y auditoría de identidad antes de exponer la API.
2. Diseñar el frontend contra el contrato actual y sus marcadores de simulación.
3. Añadir configuración administrativa de almacenamiento; hoy el job exitoso requiere una ubicación primaria activa.
4. Validar PostgreSQL en un laboratorio autorizado, sin reutilizar el hold.
5. Diseñar adaptadores reales aislados con gestión de claves y autorización.
6. Incorporar SSE o polling controlado para estados de jobs.
7. Completar pruebas de integración cuando el hardware y el hold lo permitan.
8. Resolver la discrepancia histórica de conteos de Fase 2 antes de una aceptación formal.

## 19. Veredicto provisional

**PASS técnico de desarrollo ligero, aprobación provisional como base local simulada.**

La API funciona, las 20 pruebas pasan, el lint está limpio y la migración es reversible en SQLite. No se aprueba su uso en producción, con datos reales, en red pública ni como sustituto del motor real. Fase 4 no se inició.
