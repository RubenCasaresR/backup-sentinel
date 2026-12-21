# Backup Sentinel — Frontend v0.7.0 Local Development Preview

Dashboard administrativo local para explorar el catálogo simulado de Backup
Sentinel. Es una entrega **visual y provisional**: funciona con datos MOCK o con
la API local autenticada en modo LOCAL DEMO, pero no ejecuta respaldos,
restauraciones, borrados ni operaciones reales.

- Versión: `0.7.0`.
- Estado: **PASS técnico de desarrollo ligero / GO condicionado visual**.
- Producción e integración real: **NO-GO**.
- Stack: React 19, TypeScript estricto, Vite 6, React Router 7, TanStack Query 5,
  Tailwind CSS 3, Lucide y Recharts.
- Pruebas: 6 archivos, 36 tests aprobados.
- Incluye login, cambio de contraseña, usuarios, roles, centro de seguridad y
  aprobaciones, además de automatización, monitorización y notificaciones.

Documentación relacionada:

- [Arquitectura frontend](../docs/architecture/frontend-architecture.md)
- [Design system](../docs/design/backup-sentinel-design-system.md)
- [Operación ligera](../docs/operations/frontend-light-development.md)
- [Administración de seguridad](../docs/operations/security-administration-guide.md)
- [Autenticación y RBAC](../docs/security/authentication-rbac.md)
- [Informe de pruebas Fase 7](../docs/testing/phase-7-test-report.md)
- [Informe de Fase 7](../docs/releases/phase-7-report.md)
- [Preparación de la preview v0.7.0](../docs/releases/v0.7.0-preview-readiness.md)
- [Integración API local Fase 7.2](../docs/releases/phase-7.2-local-api-integration.md)

## Requisitos

- WSL Ubuntu 24.04 o un entorno equivalente con Node nativo.
- Node `>=20.19 <27`; el entorno validado usó Node `v26.13.0` y npm `11.20.0`.
- No usar el Node/npm de Windows para este proyecto WSL.
- NVM local en `/home/<USER>/.nvm`, si aplica.
- No se requieren servicios externos, credenciales, Docker ni datos reales.

## Instalación

```bash
source /home/<USER>/.nvm/nvm.sh
cd /ruta/al/proyecto/backup-sentinel/frontend
npm ci
cp .env.example .env
```

`.env` solo debe contener la URL local de la API. Nunca agregar secretos,
contraseñas, tokens ni claves en variables `VITE_*`: Vite las incorpora al
bundle público.

```dotenv
VITE_API_BASE_URL=http://127.0.0.1:8000
```

Si no existe `.env`, el cliente usa `http://127.0.0.1:8000` por defecto.

## Ejecutar en desarrollo

Con el lanzador local, desde la raíz del repositorio:

```bash
scripts/preview.sh status
BS_PREVIEW_AUTHORIZED=1 scripts/preview.sh start mock
```

Abrir `http://127.0.0.1:5173/?mode=mock`. Para LOCAL DEMO, preparar la base y el
administrador con `scripts/preview.sh prepare` y
`scripts/preview.sh create-admin`, luego ejecutar
`BS_PREVIEW_AUTHORIZED=1 scripts/preview.sh start demo` y abrir
`http://127.0.0.1:5173/?mode=local`.

Arranque manual equivalente:

```bash
source /home/<USER>/.nvm/nvm.sh
cd /ruta/al/proyecto/backup-sentinel/frontend
npm run dev
```

El parámetro `?mode=mock` o `?mode=local` fija el modo inicial y se retira de la
URL; después se puede cambiar desde la interfaz.

- Abrir solo `http://127.0.0.1:5173`.
- El servidor escucha en `127.0.0.1` y no publica en la red.
- Detener con `Ctrl+C`; no dejarlo como servicio persistente.
- El modo MOCK funciona sin backend.
- El modo LOCAL DEMO requiere la API local iniciada manualmente en otra terminal.

API local opcional, desde la raíz del repositorio:

```bash
cd /ruta/al/proyecto/backup-sentinel
.lab/venv/bin/python -m backend.app.cli init
.lab/venv/bin/python -m backend.app.cli create-admin
.lab/venv/bin/python -m backend.app.cli seed-demo
SENTINEL_ENV=development .lab/venv/bin/uvicorn backend.app.main:app \
  --host 127.0.0.1 --port 8000
```

No usar `--host 0.0.0.0`. La API exige login, cookies de sesión y CSRF. El primer
acceso fuerza el cambio de contraseña. `/docs` también requiere autenticación.

## Modos de datos

| Modo | Fuente | Persistencia | Uso |
|---|---|---|---|
| MOCK | Dataset demo en memoria e identidad simulada | Se reinicia al recargar | Exploración visual sin API |
| LOCAL DEMO | API local autenticada en loopback | SQLite administrativo local | Verificación de contratos, RBAC y estados |

El modo se selecciona explícitamente en la barra superior o en Configuración. La
selección se guarda en `localStorage` como `bs-api-mode`; el valor inicial es
MOCK. Al cambiar de modo se limpia la caché de TanStack Query. **No existe
fallback automático**: si LOCAL DEMO falla, la consola muestra el error y no
reemplaza los datos con MOCK.

- MOCK usa `demo-admin`, una identidad simulada separada que nunca concede
  acceso a la API local.
- LOCAL DEMO no guarda tokens en `localStorage`/`sessionStorage`; usa cookies
  `sentinel_session`/`sentinel_csrf` con `credentials: 'include'`.
- Las mutaciones envían `X-CSRF-Token`; si la cookie no es legible se usa un
  fallback en memoria obtenido de `/auth/csrf`.
- Ante un 401, la sesión se limpia y la consola redirige a login.

## Scripts

```bash
npm run dev         # Vite en 127.0.0.1:5173
npm run typecheck   # tsc --noEmit
npm run lint        # ESLint 9
npm test            # Vitest run, jsdom
npm run test:watch  # Vitest interactivo
npm run build       # typecheck + build de producción
npm run preview     # Vite preview en 127.0.0.1:4173
```

La verificación ligera recomendada es secuencial:

```bash
npm run typecheck
npm run lint
npm test
npm run build
```

El build no requiere backend, Docker ni red externa. `dist/` no debe publicarse
en internet en esta fase.

## Rutas

| Ruta | Pantalla |
|---|---|
| `/login` | Inicio de sesión LOCAL DEMO o identidad MOCK |
| `/change-password` | Cambio obligatorio o voluntario de contraseña |
| `/` | Redirección a `/dashboard` |
| `/dashboard` | Resumen de protección, métricas y actividad |
| `/hosting-accounts` | Cuentas de hosting |
| `/hosting-accounts/:accountId` | Detalle de cuenta |
| `/systems` | Sistemas administrados |
| `/systems/:systemId` | Detalle de sistema |
| `/agents` | Agentes |
| `/agents/:agentId` | Detalle de agente |
| `/backups` | Catálogo de artefactos |
| `/backups/:artifactId` | Detalle de artefacto, copias y recuperabilidad |
| `/jobs` | Trabajos simulados |
| `/jobs/:jobId` | Detalle y simulación de trabajo |
| `/storage` | Ubicaciones, capacidad y salud |
| `/storage/:locationId` | Detalle de almacenamiento |
| `/retention` | Políticas y vista previa dry-run |
| `/restorations` | Solicitudes de restauración simuladas |
| `/restorations/:restorationId` | Detalle y simulación de restauración |
| `/alerts` | Alertas |
| `/alerts/:alertId` | Detalle, reconocimiento y resolución con evidencia |
| `/automation` | Schedules, próximo tick, historial y cola |
| `/monitoring` | Componentes, RPO, métricas y comprobación manual |
| `/notifications` | Bandeja local `IN_APP` |
| `/audit` | Auditoría append-only |
| `/users` | Administración de usuarios (solo con permiso) |
| `/roles` | Roles y catálogo de permisos |
| `/security` | Resumen, sesiones y eventos de seguridad |
| `/approvals` | Solicitudes y decisiones de operaciones sensibles |
| `/settings` | Preferencias, tema, modo y salud |
| `*` | Página 404 |

Las páginas de detalle se cargan con `React.lazy` y `Suspense`; el resto de la
navegación comparte layout, sidebar, topbar y footer.

## Estructura

```text
src/
  api/          Cliente HTTP tipado, mock determinista y datasets demo
  app/          Providers, AuthProvider, router, QueryClient y preferencias
  components/   Layout, UI reutilizable y gráficas
  features/     Páginas y formularios por dominio (auth, security, ...)
  hooks/        API por modo, debounce y título de documento
  lib/          Formato, estados, clases y utilidades
  styles/       Tokens, temas y componentes CSS
  types/        Contratos TypeScript de la API
tests/          Pruebas de helpers, API, componentes y app
```

## Límites de esta fase

- Datos y resultados simulados; no hay respaldo, restauración ni borrado real.
- La autenticación y el RBAC son reales solo en LOCAL DEMO; la autorización
  efectiva siempre está en backend. Ocultar navegación no bloquea rutas directas.
- MOCK usa una identidad simulada con permisos de exploración y no accede a la
  API local.
- No hay SSO, MFA, recuperación por correo ni aislamiento por tenant.
- La automatización no corre en segundo plano: el botón de tick solo llama a la
  API y procesa como máximo un trabajo simulado.
- No hay notificaciones por correo, SMS o webhook; solo bandeja `IN_APP` local.
- La monitorización externa, motores, agentes, NEUBOX y RPO son simulados o
  desconocidos.
- La retención solo calcula un plan dry-run; no existe botón de ejecución.
- No se ofrece eliminación de entidades.
- El modo REAL de operaciones permanece bloqueado por backend.
- Solo loopback; sin despliegue público, TLS ni hardening de producción.
- No apto para datos reales, clientes reales ni entornos compartidos.

## Solución de problemas

### API no disponible en LOCAL DEMO

Iniciar uvicorn en `127.0.0.1:8000`, comprobar `/health` y reintentar. La consola
no cae a MOCK automáticamente.

### `EADDRINUSE` en el puerto 5173

Detener el proceso anterior; Vite usa `strictPort` y no cambia de puerto solo.

### Node o npm incorrectos

```bash
source /home/<USER>/.nvm/nvm.sh
node --version
npm --version
```

No ejecutar `npm` de Windows dentro de WSL.

### `localStorage` no disponible en Node

Las pruebas instalan un `Storage` en memoria en `tests/setup.ts`. Esto evita
depender del almacenamiento experimental de Node y mantiene los tests aislados.

## Seguridad

- No colocar secretos en `.env`, `VITE_*` ni en el repositorio.
- No publicar la API ni el frontend fuera de loopback.
- No guardar tokens de sesión en almacenamiento web ni desactivar CSRF.
- No habilitar operaciones reales ni modificar el backend para simular permisos.
- No presentar una acción visual como autorización de backend.
- Mantener `RESOURCE-HOLD` activo hasta que el usuario autorice lo contrario.

## Resultado de validación

Última ejecución registrada el 2026-12-08:

- `npm run typecheck`: limpio.
- `npm run lint`: limpio.
- `npm test`: 6 archivos, 36 tests aprobados.
- `npm run build`: correcto con typecheck + Vite.

Detalle completo en el
[informe de pruebas Fase 7](../docs/testing/phase-7-test-report.md) y en la
[validación de integración local 7.2](../docs/releases/phase-7.2-local-api-integration.md).
