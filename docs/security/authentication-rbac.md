# Autenticación, RBAC y sesiones (Fase 7)

## Alcance

La Fase 7 añade autenticación administrativa real, autorización por permisos,
sesiones de servidor, CSRF, auditoría y aprobaciones simuladas. Sigue siendo una
entrega **local, provisional y solo simulada**: no existe ejecución real de
backups, restauraciones, borrados ni operaciones de motores.

Este documento describe el modelo implementado en el backend y su uso esperado
por la consola. No autoriza despliegues públicos ni uso con datos reales.

## Autenticación

- La autenticación está siempre activa. `SENTINEL_AUTH_MODE` solo acepta
  `enabled`; cualquier otro valor impide el arranque.
- Las contraseñas se almacenan con Argon2id: `time_cost=3`, `memory_cost=65536`,
  `parallelism=4`, `hash_len=32`, `salt_len=16`.
- La política exige entre 12 y 1024 caracteres, sin espacios extremos, al menos
  6 caracteres distintos y rechaza términos comunes. Las contraseñas nunca se
  registran en respuestas ni auditoría.
- Los usuarios tienen estado `ACTIVE`, `DISABLED`, `LOCKED` o
  `PENDING_PASSWORD_CHANGE`. El bloqueo temporal por intentos fallidos usa
  `LOCKED` con expiración.
- Tras 5 fallos en 15 minutos, la cuenta se bloquea 15 minutos. El siguiente
  intento devuelve `429 too_many_login_attempts` con `retry_after_seconds`.
  Credenciales incorrectas devuelven siempre `401 invalid_credentials`.
- Un usuario con `must_change_password=true` solo puede consultar `/auth/me`,
  cambiar su contraseña y cerrar sesión. El resto de rutas devuelve 403 hasta
  completar el cambio.
- El primer administrador se crea únicamente con el CLI interactivo
  `python -m backend.app.cli create-admin`. La migración y `seed-demo` no crean
  usuarios ni contraseñas.

## Roles y permisos

Los roles son globales y no expresan aislamiento por tenant:

| Rol | Uso |
|---|---|
| `ADMIN` | Control administrativo completo; las operaciones reales siguen bloqueadas por código. |
| `OPERATOR` | Gestión operativa sin administración de usuarios, auditoría ni seguridad. |
| `AUDITOR` | Lectura de evidencia operativa, auditoría, sesiones y eventos de seguridad. |
| `VIEWER` | Lectura limitada de dashboard, sistemas, backups, alertas y estado permitido. |

El catálogo cubre lectura/escritura por dominio, simulación de trabajos y
restauraciones, reconciliación, retención, automatización, monitorización,
usuarios, sesiones, roles, seguridad y aprobaciones.

Reglas de autorización:

- Cada operación `/api/v1` tiene un permiso declarado en `PERMISSION_RULES`.
- `GET /health`, `GET /api/v1/auth/csrf` y `POST /api/v1/auth/login` son las
  únicas rutas públicas exactas.
- `/docs`, `/redoc`, `/openapi.json` y el resto de `/api/v1/auth/*` requieren
  autenticación.
- Un endpoint no declarado falla cerrado con permiso `__unmapped__`.
- `validate_route_coverage(app)` impide arrancar si una ruta nueva no tiene
  permiso o declaración auth-only. El error es
  `route_permission_not_configured: METHOD /path`.
- Los permisos del frontend solo ocultan navegación; la autorización efectiva
  siempre ocurre en backend.

## Sesiones y cookies

- El token de sesión es opaco y solo se persiste su SHA-256. La cookie
  `sentinel_session` es `HttpOnly`, `SameSite=Lax` y `Secure` en producción.
- La cookie `sentinel_csrf` es legible por JavaScript, `SameSite=Lax` y también
  `Secure` en producción.
- La sesión expira a las 12 horas absolutas o tras 30 minutos de inactividad.
- Logout, cambio de contraseña, desactivación de usuario y reseteo administrativo
  revierten las sesiones afectadas.
- Los tokens nunca se guardan en `localStorage` ni `sessionStorage`.

## CSRF y CORS

- Toda mutación, incluido el login, exige la cabecera `X-CSRF-Token`.
- El backend valida que cookie, cabecera y hash de sesión coincidan.
- Cuando aplica, se valida el `Origin` contra una lista explícita. Por defecto:
  `http://localhost:5173` y `http://127.0.0.1:5173`.
- CORS usa credenciales y permite `X-CSRF-Token` y los métodos
  `GET/POST/PATCH/DELETE/OPTIONS`.
- Errores esperados: `csrf_validation_failed`, `origin_not_allowed`.

## Aprobar operaciones sensibles

- Las solicitudes de aprobación representan operaciones sensibles simuladas.
- Un usuario no puede aprobar su propia solicitud.
- La decisión se envía como `APPROVE` o `REJECT`; el estado resultante es
  `APPROVED` o `REJECTED`. Una solicitud ya decidida no puede volver a decidirse.
- Toda aprobación mantiene `execution_allowed=false` y
  `blocked_reason='effective_simulation_only'`.
- No existe endpoint de ejecución real. Aprobar no habilita ninguna operación.

## Auditoría

- La API expone lectura de eventos; no ofrece endpoints de modificación ni
  borrado.
- Se auditan login, logout, cambios de contraseña, administración de usuarios,
  revocación de sesiones, eventos de seguridad y decisiones de aprobación.
- El modelo es append-only a nivel de aplicación. SQLite no garantiza
  inmutabilidad física ni resistencia a un administrador del host.
- Los eventos se sanitizan para no incluir contraseñas, tokens, hashes ni
  secretos.

## Límites

- NO-GO para producción: faltan TLS, PostgreSQL validado, hardening, E2E,
  pruebas de carga, gestión de secretos y operación real.
- El aislamiento por tenant/departamento no está implementado.
- La autenticación es local; no hay SSO, MFA, recuperación por correo ni
  federación de identidades.
- La consola MOCK usa una identidad simulada separada y no concede acceso a la
  API local.
