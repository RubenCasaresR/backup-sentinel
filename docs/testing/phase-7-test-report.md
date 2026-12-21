# Informe de pruebas — Fase 7

## Resultado

**PASS técnico de desarrollo local.** La Fase 7 queda aprobada solo para el
entorno ligero, local y simulado. Integración real y producción siguen **NO-GO**.

Fecha de validación: 2026-12-08.

> La preparación de la preview v0.7.0 añadió una prueba frontend para el modo
> inicial `?mode=local`. La suite frontend actual es **36/36**; la evidencia
> histórica de Fase 7 se conserva en 35/35. Ver
> [v0.7.0-preview-readiness.md](../releases/v0.7.0-preview-readiness.md).
>
> La Fase 7.2 añadió cinco tests de integración local en
> `backend/tests/test_phase72_integration.py`; la Fase 7.2.1 añadió siete tests
> de creación del administrador inicial en
> `backend/tests/test_phase721_admin_creation.py`. La suite backend actual es
> **98/98**. Ver
> [phase-7.2-local-api-integration.md](../releases/phase-7.2-local-api-integration.md).

## Backend

```bash
.lab/venv/bin/pytest backend/tests -q -p no:cacheprovider
.lab/venv/bin/ruff check backend/app backend/tests backend/migrations/versions
```

| Comprobación | Resultado |
|---|---|
| Tests backend | **98 passed** (86 de Fase 7 + 5 de Fase 7.2 + 7 de Fase 7.2.1) |
| Suite completa del repositorio | **161 passed, 8 skipped, 1 warning** |
| Ruff | Limpio |
| Migración Fase 7 | Upgrade/downgrade/upgrade y `check` sobre SQLite temporal |
| PostgreSQL | No ejecutado |

Los 8 tests omitidos son comprobaciones heredadas de Fase 2/Fase 21 que requieren
Docker, MariaDB, aislamiento de mounts o benchmarks completos, bloqueadas por
`RESOURCE-HOLD`. El warning es la deprecación conocida de FastAPI/Starlette con
`httpx` (`StarletteDeprecationWarning`).

### Cobertura funcional Fase 7

`backend/tests/test_phase7_security.py` contiene 14 tests que cubren 35
escenarios:

- CSRF público y login válido/ inválido.
- Cookies, `HttpOnly`, `SameSite`, `Secure` y ausencia de tokens en JSON.
- Bloqueo temporal, sexto intento y `retry_after_seconds`.
- Política de contraseña y cambio obligatorio.
- Restricción de rutas durante `must_change_password`.
- RBAC por rol, ruta no declarada y cobertura OpenAPI.
- Creación/edición de usuarios, roles y protección del último administrador.
- Reseteo administrativo y revocación de sesiones.
- Sesiones inactivas/absolutas y revocación de la sesión actual.
- Eventos de seguridad y sanitización.
- Aprobaciones, autoaprobación bloqueada y ejecución siempre deshabilitada.
- CORS, cabeceras de seguridad y errores de origen.
- Conservación de la regresión de Fases 3, 4 y 6.

## Frontend

```bash
source /home/<USER>/.nvm/nvm.sh
cd frontend
npm run typecheck
npm run lint
npm test
npm run build
```

| Comprobación | Resultado |
|---|---|
| TypeScript | Limpio |
| ESLint | Limpio |
| Vitest | **35 passed en 6 archivos** |
| Build Vite | Correcto |
| Tests nuevos Fase 7 | **6 passed** |

`frontend/tests/phase7.test.tsx` valida:

- Redirección a login sin sesión en LOCAL DEMO.
- Cookies/CSRF y llamadas autenticadas en el cliente.
- Identidad simulada y páginas de administración en MOCK.
- Catálogo de roles y permisos.
- Centro de seguridad con sesiones y eventos.
- Aprobaciones con ejecución bloqueada.

## Límites de la evidencia

- No hubo E2E con navegador real ni prueba manual visual.
- No se probó PostgreSQL, TLS, Docker, MariaDB, NEUBOX, discos reales ni
  operaciones reales.
- No se ejecutaron benchmarks ni pruebas de carga.
- La autorización del frontend es solo de presentación; la evidencia de
  seguridad efectiva está en los tests de backend.
- `RESOURCE-HOLD` permaneció activo durante toda la validación.
