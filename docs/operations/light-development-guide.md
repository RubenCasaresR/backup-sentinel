# Guía de desarrollo ligero

## Contexto

Esta guía respeta el `RESOURCE-HOLD` activo tras el incidente eléctrico. El
backend de Fases 3–7 se desarrolla con SQLite, procesos en primer plano y pruebas
en memoria. No se inicia Docker, no se levantan contenedores y no se ejecutan
benchmarks. Desde Fase 7 la API exige autenticación, RBAC y CSRF.

## Requisitos

- WSL Ubuntu 24.04.
- Python 3.12.
- Espacio libre para el entorno y la BD SQLite administrativa.
- No se requieren credenciales NEUBOX, base de datos real ni red externa.

## Preparar entorno

```bash
cd /ruta/al/proyecto/backup-sentinel
python3.12 -m venv .lab/venv
.lab/venv/bin/pip install -r backend/requirements-dev.txt
```

## Inicializar la BD administrativa

```bash
.lab/venv/bin/python -m backend.app.cli init
.lab/venv/bin/python -m backend.app.cli create-admin
.lab/venv/bin/python -m backend.app.cli seed-demo
.lab/venv/bin/python -m backend.app.cli status
```

`create-admin` es interactivo y crea el primer administrador con cambio de
contraseña obligatorio. Ni la migración ni la semilla crean usuarios.

La semilla es idempotente y no crea archivos de respaldo. Si ya existe `demo-v1`, informa `seeded: false` y no duplica datos.

Configuración opcional:

```bash
export SENTINEL_ADMIN_DATABASE_URL='sqlite+pysqlite:////ruta/absoluta/admin.sqlite3'
export SENTINEL_STORAGE_ROOTS='primary=/ruta/absoluta/primary;secondary=/ruta/absoluta/secondary'
export SENTINEL_STORAGE_MINIMUM_FREE_BYTES=67108864
```

Las raíces deben ser absolutas, existir o poder crearse, y no ser symlinks. Para
pruebas, usar directorios temporales pequeños; no apuntar a discos reales.

## Ejecutar la API

```bash
SENTINEL_ENV=development .lab/venv/bin/uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

- Abrir solo `http://127.0.0.1:8000/docs` e iniciar sesión.
- No usar `0.0.0.0`.
- Detener con `Ctrl+C`.
- No iniciar un servicio systemd ni un contenedor.
- No ejecutar este servidor durante pruebas pesadas o benchmarks.

## Migraciones

```bash
.lab/venv/bin/alembic -c backend/alembic.ini upgrade head
.lab/venv/bin/alembic -c backend/alembic.ini check
.lab/venv/bin/alembic -c backend/alembic.ini downgrade base
```

Siempre probar primero sobre una ruta temporal mediante `SENTINEL_ADMIN_DATABASE_URL`.

## Pruebas seguras

```bash
.lab/venv/bin/python -m compileall -q backend/app backend/tests
.lab/venv/bin/ruff check backend/app backend/tests
.lab/venv/bin/python -m pytest backend/tests -q -p no:cacheprovider
```

Características:

- SQLite temporal por prueba.
- `TestClient` en proceso; no abre puertos.
- Sin red externa, Docker, NEUBOX ni archivos grandes.
- Fixtures de almacenamiento ≤1 MiB por archivo.
- Secuencial por defecto.
- No ejecutar `pytest` completo de fases anteriores mientras el hold siga activo.

## Flujo de trabajo recomendado

1. Cambiar modelos -> revisar migración.
2. Cambiar esquemas -> ejecutar pruebas de contrato.
3. Cambiar servicios -> ejecutar pruebas de flujo.
4. Ejecutar lint y prueba ligera.
5. Actualizar documentación y reporte.

## Errores comunes

### `database_not_initialized`

Ejecutar `.lab/venv/bin/python -m backend.app.cli init`.

### `real_operations_disabled`

Esperado. La API no permite ejecución real. Usar `SIMULATED`.

### Job en `BLOCKED` sin almacenamiento

No hay `storage_location` primario activo. Ejecutar `seed-demo` o configurar metadatos de almacenamiento. No se escribe nada en disco.

### `invalid_credentials` / `too_many_login_attempts`

Credenciales incorrectas o cuenta bloqueada temporalmente. Revisar el mensaje y
`retry_after_seconds`; no desactivar la autenticación.

### `csrf_validation_failed` / `origin_not_allowed`

Falta `X-CSRF-Token`, la cookie no coincide o el `Origin` no está permitido.
Abrir la consola desde un origen configurado en `SENTINEL_CORS_ORIGINS`.

### `change_password_required`

La cuenta tiene `must_change_password=true`. Completar el cambio antes de usar
el resto de la API.

### Error de migración por `sa.false()`

La migración inicial usa booleanos portables. No reemplazar por `0` si se busca compatibilidad PostgreSQL.

### `unauthorized_storage_root` o `unsafe_storage_path`

La ubicación usa una raíz no configurada, una ruta absoluta, traversal o un
symlink. Revisar `SENTINEL_STORAGE_ROOTS` y la referencia relativa.

### `real_operations_disabled` en almacenamiento

La API solo acepta `operation_mode=SIMULATED` en Fase 4. No modificar el código
para habilitar operaciones reales.

### `retention_execution_disabled`

Esperado. La retención solo genera planes dry-run; no se borra ningún archivo.

### `storage_write_blocked`

La ubicación está llena, desconectada, en solo lectura, con identidad incorrecta
o por debajo del mínimo libre. Revisar `/capacity` y `/health`; no forzar umbrales
sin autorización.

## Prohibiciones de esta fase

- Docker/compose.
- Benchmarks y pruebas de carga.
- Datos, credenciales o dominios reales.
- Publicar la API fuera de localhost.
- Borrar la BD administrativa como supuesta “reparación”.
- Modificar el receptor HTTPS o sus SQLite.
- Afirmar que PostgreSQL fue validado sin ejecutarlo.
- Commit/push sin autorización explícita.
