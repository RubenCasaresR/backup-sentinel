# Guía de administración de seguridad local (Fase 7)

Guía operativa para el entorno **ligero, local y solo simulado**. No usar con
datos reales ni publicar fuera de loopback.

## 1. Preparar el entorno

Desde la raíz del repositorio:

```bash
python3.12 -m venv .lab/venv
.lab/venv/bin/pip install -r backend/requirements-dev.txt
.lab/venv/bin/python -m backend.app.cli init
.lab/venv/bin/python -m backend.app.cli seed-demo
```

`seed-demo` crea datos ficticios, pero no crea usuarios. No incluye contraseñas
ni credenciales reales.

## 2. Crear el primer administrador

```bash
.lab/venv/bin/python -m backend.app.cli create-admin
```

El comando es interactivo y solicita usuario, nombre visible, email opcional,
contraseña y confirmación. Crea un usuario `ADMIN` con
`must_change_password=true`; el primer acceso obliga a cambiar la contraseña.

- La contraseña debe tener 12–1024 caracteres, al menos 6 caracteres distintos
  y no puede ser un término común; tampoco puede empezar o terminar con
  espacios.
- La contraseña no se muestra, no se guarda en el historial y no se registra.
- Si la creación falla, el comando devuelve
  `create_admin_failed: <campo>: <regla>` sin incluir el valor introducido.
- Un administrador recién creado queda en `PENDING_PASSWORD_CHANGE` y cuenta
  como administrador para `status` y `start demo`; el primer acceso sigue
  obligando a cambiar la contraseña.

## 3. Iniciar API y consola

```bash
SENTINEL_ENV=development .lab/venv/bin/uvicorn backend.app.main:app \
  --host 127.0.0.1 --port 8000
```

En otra terminal:

```bash
source /home/<USER>/.nvm/nvm.sh
cd frontend
npm run dev
```

Abrir `http://127.0.0.1:5173`, seleccionar **LOCAL DEMO**, iniciar sesión y
cambiar la contraseña inicial. El modo MOCK usa `demo-admin`, una identidad
simulada independiente que no obtiene acceso a la API local.

## 4. Configuración relevante

| Variable | Valor por defecto | Nota |
|---|---|---|
| `SENTINEL_ENV` | `development` | `production` exige cookies seguras. |
| `SENTINEL_AUTH_MODE` | `enabled` | Cualquier otro valor impide arrancar. |
| `SENTINEL_SECURE_COOKIES` | `true` en producción | Obligatorio en producción. |
| `SENTINEL_CORS_ORIGINS` | localhost/127.0.0.1:5173 | Lista explícita separada por comas; `*` no es válido. |
| `SENTINEL_ADMIN_DATABASE_URL` | SQLite local | PostgreSQL futuro, no validado. |
| `SENTINEL_LOCAL_ONLY` | `true` | No puede desactivarse. |

No configurar `SENTINEL_ENV=production` para pruebas HTTP locales sin TLS: las
cookies `Secure` no se enviarán por HTTP. El modo de desarrollo debe seguir en
loopback y con datos ficticios.

## 5. Operación diaria

- **Usuarios**: crear usuarios, asignar roles y desactivar cuentas desde
  Administración → Usuarios. No eliminar el último administrador activo.
- **Reseteo de contraseña**: solo un usuario con `users.reset_password`; revoca
  las sesiones del afectado y obliga cambio en el siguiente acceso.
- **Roles**: `ADMIN`, `OPERATOR`, `AUDITOR`, `VIEWER`. Los permisos son globales.
- **Sesiones**: revisar y revocar sesiones desde Seguridad. Revocar la sesión
  actual fuerza el cierre de sesión.
- **Eventos**: consultar eventos de autenticación y seguridad. El frontend no
  permite modificarlos ni borrarlos.
- **Aprobaciones**: solicitar, aprobar o rechazar operaciones sensibles
  simuladas. Un usuario no puede decidir su propia solicitud.
- **Ejecución real**: siempre bloqueada. La UI debe mostrar
  `execution_allowed=false` y el motivo de simulación.

## 6. Bloqueos y errores esperados

| Situación | Respuesta |
|---|---|
| Credenciales incorrectas | `401 invalid_credentials` |
| 5 fallos en 15 minutos | `429 too_many_login_attempts` con `retry_after_seconds=900` |
| Cambio de contraseña pendiente | 403 en rutas no permitidas |
| CSRF ausente o inválido | `csrf_validation_failed` |
| Origen no permitido | `origin_not_allowed` |
| Sesión expirada | 401; la consola vuelve al login |
| Autoaprobación | Rechazada; no se crea una decisión válida |
| Ejecución real | Bloqueada por código y por contrato |

## 7. Migración y rollback local

```bash
.lab/venv/bin/alembic -c backend/alembic.ini upgrade head
.lab/venv/bin/alembic -c backend/alembic.ini downgrade 6a1f2c3d4e5f
```

La migración Fase 7 es `7b2c3d4e5f60`. Antes de un downgrade, hacer una copia
del SQLite local. Probado con upgrade, `check`, downgrade y upgrade; PostgreSQL
no se ejecutó.

## 8. Verificación

```bash
.lab/venv/bin/python -m pytest backend/tests -q -p no:cacheprovider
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

Mantener los comandos en secuencia, sin paralelismo pesado, y conservar
`RESOURCE-HOLD` activo.

## 9. Límites y NO-GO

No hay TLS, PostgreSQL validado, SSO, MFA, recuperación por correo, operación
real, alta disponibilidad ni hardening de producción. Esta guía solo cubre
desarrollo local con datos ficticios. Producción e integración real siguen
**NO-GO**.
