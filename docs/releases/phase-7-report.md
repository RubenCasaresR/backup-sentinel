# Fase 7 — Security & Audit (Light Development Mode)

## Estado

**PASS técnico de desarrollo local / GO condicionado local.** Entrega **NO-GO**
para producción, integración real, datos reales o exposición de red.

Versión de la entrega Fase 7: `7.0.0-dev`. La previsualización consolidada usa
`v0.7.0`; ver [v0.7.0-preview-readiness.md](v0.7.0-preview-readiness.md).

## Entregado

- Autenticación administrativa con Argon2id, política de contraseña y cambio
  obligatorio inicial.
- Bloqueo temporal por intentos fallidos y errores de login estables.
- RBAC global deny-by-default con `ADMIN`, `OPERATOR`, `AUDITOR`, `VIEWER`.
- Cobertura de rutas validada contra OpenAPI; las rutas sin declaración fallan
  cerradas y el arranque falla con `route_permission_not_configured`.
- Sesiones de servidor con token opaco, hash SHA-256, expiración absoluta de 12 h
  e inactividad de 30 min; cookies `HttpOnly`/`SameSite=Lax`/`Secure` en
  producción.
- CSRF obligatorio en mutaciones, validación de cookie/cabecera/hash/`Origin` y
  CORS explícito con credenciales.
- Administración de usuarios, roles, reseteo de contraseña, revocación de
  sesiones, resumen y eventos de seguridad.
- Auditoría append-only de aplicación y eventos sanitizados.
- Aprobaciones de operaciones sensibles con autoaprobación bloqueada y ejecución
  real siempre deshabilitada.
- CLI interactivo `create-admin`; ni la migración ni el seed crean usuarios.
- Migración reversible `7b2c3d4e5f60` (down `6a1f2c3d4e5f`).
- Frontend con login, cambio de contraseña, restauración de sesión, identidad
  simulada MOCK separada, RBAC visual, usuarios, roles, seguridad y
  aprobaciones.
- Cliente HTTP con `credentials: 'include'`, CSRF desde cookie con fallback en
  memoria, sin tokens en almacenamiento web y evento de sesión expirada.
- Navegación por permisos y grupo Administración; logout y cambio de contraseña
  accesibles también en layout móvil.
- Versión `7.0.0-dev` durante Fase 7; la preview consolida `0.7.0` en backend,
  frontend, footer y mock.

## Validación

| Área | Resultado |
|---|---|
| Backend | 86 tests passed; suite del repositorio 161 passed, 8 skipped |
| Ruff | Limpio |
| Frontend | 35 tests passed, 6 archivos |
| Typecheck / lint / build | Limpios |
| Migración | Reversible sobre SQLite temporal |
| Docker/PostgreSQL/NEUBOX | No ejecutados por `RESOURCE-HOLD` |

Los 8 tests omitidos son dependencias heredadas de Docker/MariaDB/benchmarks.
El único warning es la deprecación FastAPI/Starlette con `httpx`.

## Archivos principales

- Backend: `app/security/`, `app/services/security.py`, `app/api/v1/auth.py`,
  `users.py`, `security_center.py`, `approvals.py`, `app/cli.py`, migración
  `7b2c3d4e5f60`.
- Frontend: `src/app/AuthProvider.tsx`, `src/api/client.ts`,
  `src/features/auth/`, `src/features/security/`, `src/components/layout/`.
- Pruebas: `backend/tests/test_phase7_security.py`,
  `frontend/tests/phase7.test.tsx`.
- Documentación: `docs/security/authentication-rbac.md`,
  `docs/operations/security-administration-guide.md`,
  `docs/testing/phase-7-test-report.md`.

## Límites y riesgos abiertos

- Sin TLS, PostgreSQL validado, SSO/MFA, recuperación por correo, E2E real,
  hardening, alta disponibilidad ni pruebas de carga.
- RBAC global sin aislamiento por tenant/departamento.
- La navegación del frontend oculta según permisos, pero no bloquea rutas
  directas; la autorización efectiva es del backend.
- La inmutabilidad de auditoría es lógica, no física: un administrador del host
  puede alterar SQLite.
- No hay ejecución real de ninguna operación.
- Sin prueba manual en navegador ni E2E.

## Decisión

Aprobado para continuar el desarrollo visual y la validación local con datos
ficticios. Producción e integración real: **NO-GO** hasta completar seguridad de
transporte, base de datos validada, E2E, hardening y operación controlada.
