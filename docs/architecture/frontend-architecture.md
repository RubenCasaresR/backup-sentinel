# Arquitectura del frontend — Fases 5–7

## Propósito y estado

La consola administrativa local visualiza los datos de las Fases 3, 4, 6 y 7.
La entrega es una **demo visual y provisional** con dos fuentes de datos
explícitas:

- MOCK: dataset demo en memoria e identidad simulada, sin backend.
- LOCAL DEMO: API local autenticada en `http://127.0.0.1:8000` sobre SQLite.

La Fase 7 añade login, restauración de sesión, RBAC visual, cambio de contraseña,
usuarios, roles, centro de seguridad y aprobaciones. No hay integración real,
despliegue ni operaciones de respaldo/restauración/borrado. El backend sigue
siendo la autoridad y mantiene bloqueadas las operaciones reales.

## Principios

1. **Modo explícito, sin fallback silencioso.** Si LOCAL DEMO falla, la UI
   muestra el error; nunca cambia a MOCK automáticamente.
2. **Contratos tipados.** `src/types/api.ts` y `src/api/client.ts` describen los
   endpoints y el sobre canónico de error de la API.
3. **Una sola superficie visual.** Todas las rutas comparten layout, navegación,
   estados de carga/error, formato en español y tema.
4. **Seguridad por límites.** Solo loopback, sin secretos en el bundle, sin HTML
   arbitrario y sin controles que aparenten permisos que el backend no concede.
5. **Carga ligera.** Las páginas se separan con `React.lazy`; las gráficas se
   cargan en un chunk independiente.

## Vista de componentes

```text
main.tsx
  └── AppProviders
        ├── ThemeProvider
        ├── PreferencesProvider
        ├── QueryClientProvider
        └── ApiModeProvider
              └── AuthProvider
                    └── App
                          └── BrowserRouter
                                ├── ScrollToTop
                                ├── RequireAuth
                                └── AppLayout
                                      ├── Sidebar
                                      ├── Topbar
                                      ├── Suspense / PageLoading
                                      │     └── página lazy
                                      └── FooterStatus

página
  └── useApi() ──> apiForMode(mode)
        ├── mockApi
        └── httpApi ──> fetch(`${API_BASE_URL}${path}`, { credentials: 'include' })
                          ├── CSRF cookie / fallback en memoria
                          └── ApiError / ErrorEnvelope / sesión expirada
```

## Capas

### Entrada y providers

- `src/main.tsx` monta React en `StrictMode` dentro de `AppProviders`.
- `src/app/ThemeProvider.tsx` gestiona tema oscuro/claro y `color-scheme`.
- `src/app/PreferencesProvider.tsx` gestiona formato de fecha, unidades y
  densidad; escribe las preferencias en `localStorage`.
- `src/app/queryClient.ts` define `staleTime` de 20 s, `gcTime` de 5 min, un
  reintento de consultas y ninguno de mutaciones. No refresca al recuperar foco.
- `src/app/ApiModeProvider.tsx` selecciona MOCK/LOCAL DEMO, persiste la elección
  y limpia la caché al cambiar de fuente.
- `src/app/AuthProvider.tsx` restaura la sesión, gestiona login/logout/cambio de
  contraseña, calcula permisos y reacciona al evento de sesión expirada. En MOCK
  usa una identidad simulada separada.

### Router y layout

- `src/app/App.tsx` define `BrowserRouter`, rutas públicas `/login` y
  `/change-password`, `RequireAuth`, redirección de `/` a `/dashboard`, rutas de
  detalle y 404.
- Las páginas de nivel superior y detalle usan `lazy(() => import(...))`.
- `AppLayout` envuelve el `Outlet` en `Suspense` con `PageLoading` y aplica el
  desplazamiento al inicio en cada cambio de ruta.
- `Sidebar` agrupa navegación en Control, Protección y Observabilidad; puede
  contraerse y usa un panel móvil.
- `Topbar` muestra migas, estado de API/MOCK, selector de modo, alertas, tema y
  perfil demostrativo.
- `FooterStatus` recuerda el modo, la versión y que no hay credenciales ni
  operaciones reales.

### Dominios

Las páginas viven en `src/features/<dominio>`:

| Dominio | Pantallas principales |
|---|---|
| dashboard | Resumen, tarjetas, actividad y gráficas |
| accounts | Lista, detalle y alta/edición |
| systems | Lista, detalle y alta/edición |
| agents | Lista y detalle |
| backups | Catálogo, detalle, copias y acceso a restauración |
| jobs | Lista, detalle, creación y simulación |
| storage | Lista, detalle, capacidad, salud, uso y reconciliación |
| retention | Políticas, alta y vista previa dry-run |
| restorations | Lista, solicitud simulada, detalle y simulación |
| alerts | Lista y detalle de solo lectura |
| audit | Eventos append-only con filtros |
| settings | Preferencias, tema, modo y `/health` |

### API y datos

`BackupSentinelApi` concentra las operaciones disponibles. `apiForMode` devuelve
`mockApi` o `httpApi`; no hay un tercer adaptador ni fallback.

- `httpApi` usa `fetch`, `credentials: 'omit'`, timeout de 12 s y `AbortController`.
- Los errores canónicos se convierten en `ApiError` con `status`, `code`,
  `message`, `details` y `requestId`.
- Los errores de red y timeout usan códigos locales `network_error` y `timeout`.
- Las consultas usan claves que incluyen el modo (`['systems', mode, ...]`) para
  impedir mezclar caché MOCK y LOCAL DEMO.
- Las mutaciones invalidan las consultas afectadas (`restorations`, `dashboard`,
  etc.) tras una respuesta correcta.
- El modo MOCK clona los datos antes de devolverlos y no persiste cambios al
  recargar.

### Contratos deliberadamente ausentes

La UI refleja lo que la API realmente ofrece:

- No hay reconocimiento ni cierre de alertas.
- No hay búsqueda en la lista de restauraciones, porque el backend solo soporta
  `status` y `artifact_id`.
- La retención solo admite dry-run; no existe ejecución de borrado.
- No hay endpoints `DELETE`.
- No se editan credenciales, seguridad ni variables de entorno desde la UI.

## Estado y persistencia local

| Clave | Contenido | Consumidor |
|---|---|---|
| `bs-api-mode` | `mock` o `local` | `ApiModeProvider` |
| `bs-theme` | `dark` o `light` | `ThemeProvider` / HTML inicial |
| `bs-date-format` | `short` o `long` | `lib/format.ts` |
| `bs-units` | `binary` o `decimal` | `lib/format.ts` |
| `bs-density` | `comfortable` o `compact` | `PreferencesProvider` |
| `bs-sidebar-collapsed` | `true` o `false` | `AppLayout` |

`localStorage` se trata como opcional: si no está disponible, la aplicación
mantiene el estado en memoria y continúa.

## Formato y presentación

- Idioma de interfaz: español.
- Números, fechas, duraciones y porcentajes usan `Intl` con locale `es-MX`.
- Fechas se muestran en hora local del navegador; la API entrega UTC.
- Valores ausentes o inválidos se muestran como `—`; no se inventan métricas.
- Los estados de dominio se traducen con `enumLabel` y se colorean con
  `statusTone` para mantener consistencia.

## Accesibilidad y rendimiento

- Enlace "Saltar al contenido", landmarks, foco visible, etiquetas de formulario
  y roles `status`/`alert` en avisos.
- `prefers-reduced-motion` reduce animaciones y transiciones.
- Navegación responsive con sidebar colapsable y panel móvil.
- Rutas lazy y gráficas en chunk separado; el build final no supera el umbral de
  warning de Vite de 500 kB por chunk.
- Los estados de carga usan skeletons y los errores ofrecen reintento.

No se ejecutaron auditorías axe/Lighthouse ni pruebas E2E de navegador; la
cobertura de accesibilidad es de componentes y revisiones estáticas.

## Seguridad

- El frontend no es una frontera de autorización; los permisos solo controlan
  navegación y controles, y el backend puede devolver 403.
- No se guardan secretos ni tokens en `VITE_*`, `localStorage`,
  `sessionStorage` ni el bundle. La sesión usa cookies del backend con
  `credentials: 'include'`.
- CSRF desde cookie `sentinel_csrf` con fallback en memoria; toda mutación envía
  `X-CSRF-Token`.
- Un 401 limpia la sesión y redirige a login; no hay fallback de identidad.
- La identidad MOCK (`demo-admin`) es simulada y no accede a la API local.
- No se usa `dangerouslySetInnerHTML`; los datos de la API se tratan como texto.
- La API se consume solo en loopback; CORS está limitado a los orígenes locales
  del servidor Vite.
- La UI deshabilita acciones sin contrato backend en lugar de simular éxito.

## Límites y evolución

- RBAC global sin multi-tenant ni aislamiento por departamento.
- Sin SSO, MFA ni recuperación de contraseña por correo.
- Sin integración real con agentes, almacenamiento o proveedores.
- Sin PostgreSQL validado desde el frontend.
- Sin despliegue, TLS, CSP de producción ni revisión de seguridad externa.
- Sin E2E, pruebas visuales, Lighthouse ni pruebas con datos reales.
- Cualquier conexión real o publicación requerirá autorización explícita,
  revisión de seguridad y gates posteriores; no se deduce de esta entrega visual.
