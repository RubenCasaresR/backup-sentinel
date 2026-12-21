# Informe de Fase 5 — Enterprise Management Dashboard (entrega visual)

## 1. Resumen ejecutivo

Se implementó la consola administrativa local de Backup Sentinel sobre la API de
Fases 3 y 4. La entrega incluye navegación completa, dashboard, gestión de
entidades, catálogo de respaldos, almacenamiento, retención dry-run,
restauraciones simuladas, alertas, auditoría, configuración y operación en dos
modos explícitos: MOCK y LOCAL DEMO.

Resultado: **PASS técnico de desarrollo ligero**, con **GO condicionado** para
revisión visual/demo y **NO-GO** para integración real o producción.

- 21/21 tests frontend aprobados.
- Typecheck y lint limpios.
- Build de producción correcta, 2166 módulos, sin warning de chunk.
- 21 páginas y 22 rutas, con carga diferida.
- Sin backend nuevo, migraciones, Docker, PostgreSQL, NEUBOX, datos reales ni
  servidor persistente.
- `RESOURCE-HOLD` intacto.
- No se ejecutaron operaciones reales.

## 2. Alcance

Incluido:

- Scaffold React 19 + TypeScript estricto + Vite 6 + Tailwind 3.
- Layout responsive con sidebar, topbar, migas, footer, tema oscuro/claro y
  navegación agrupada.
- Dashboard con métricas, estados, actividad y gráficas Recharts.
- Cuentas de hosting: lista, detalle, alta y edición.
- Sistemas: lista, detalle, alta y edición.
- Agentes: lista y detalle.
- Respaldos: catálogo, filtros, detalle, copias y estado de recuperabilidad.
- Trabajos: lista, detalle, alta y simulación.
- Almacenamiento: lista, detalle, alta/edición, capacidad, salud, uso,
  reconciliación dry-run y alertas asociadas.
- Retención: políticas, alta y vista previa dry-run; ejecución declarada como
  bloqueada.
- Restauraciones: lista, detalle, solicitud simulada y simulación de escenarios.
- Alertas: lista y detalle; reconocimiento deshabilitado por falta de endpoint.
- Auditoría: solo lectura, búsqueda, filtro por outcome, paginación y detalle JSON.
- Configuración: tema, preferencias locales, modo de datos y diagnóstico `/health`.
- Cliente HTTP tipado, errores canónicos, timeout y modo MOCK en memoria.
- Estados de carga, vacío, error, reintento y página 404.
- Tests, documentación de arquitectura, design system, operación, pruebas y este
  informe.

Excluido:

- Autenticación, RBAC, sesión real, permisos y multi-tenant.
- Operaciones reales de backup, restauración, cifrado o borrado.
- Scheduler, workers, agentes remotos o integración con proveedores.
- Docker, PostgreSQL/MariaDB, NEUBOX, cloud y datos reales.
- Despliegue, TLS, CSP de producción, CDN y publicación en internet.
- Pruebas E2E, visuales, Lighthouse, axe o auditoría formal de accesibilidad.
- Cambios en el backend, base administrativa o evidencias anteriores.

## 3. Estado previo preservado

No se modificaron:

- el repositorio cifrado de Fase 2.1;
- las bases del receptor HTTPS;
- los datos demo de la BD administrativa de desarrollo;
- las migraciones ni el código backend de Fases 3 y 4;
- las evidencias históricas de pruebas;
- el `RESOURCE-HOLD`.

Resultados históricos:

- Fase 1: 39 PASS.
- Fase 2: 47 PASS / 1 BLOCKED.
- Fase 2.1: 32 PASS / 3 BLOCKED.
- Fase 3: 20 PASS / 1 warning.
- Fase 4: 40 PASS / 1 warning.
- Fase 5: 21 PASS frontend, typecheck/lint/build limpios.

La suite backend no se repitió durante Fase 5. El warning histórico de
FastAPI/Starlette sobre `httpx` sigue documentado y no se instaló `httpx2`.

## 4. Arquitectura implementada

```text
main.tsx
  -> AppProviders (tema, preferencias, QueryClient, modo)
  -> BrowserRouter + App
  -> AppLayout (sidebar, topbar, Suspense, footer)
  -> página lazy por ruta
  -> useApi()
       -> mockApi (dataset en memoria)
       -> httpApi (fetch loopback + ApiError)
```

La UI no es una frontera de autorización. El backend sigue validando y
bloqueando operaciones reales. El modo LOCAL DEMO consume `/health`, dashboard y
`/api/v1/*`; el modo MOCK reproduce el contrato sin red y se reinicia al recargar.

Toda la selección de datos es explícita. No existe fallback silencioso de LOCAL
DEMO a MOCK. Al cambiar de modo se limpia la caché de TanStack Query.

## 5. Rutas y pantallas

| Ruta | Pantalla |
|---|---|
| `/` | Redirección a dashboard |
| `/dashboard` | Estado de la protección |
| `/hosting-accounts` | Lista de cuentas |
| `/hosting-accounts/:accountId` | Detalle de cuenta |
| `/systems` | Lista de sistemas |
| `/systems/:systemId` | Detalle de sistema |
| `/agents` | Lista de agentes |
| `/agents/:agentId` | Detalle de agente |
| `/backups` | Catálogo de respaldos |
| `/backups/:artifactId` | Detalle de artefacto |
| `/jobs` | Lista de trabajos |
| `/jobs/:jobId` | Detalle de trabajo |
| `/storage` | Ubicaciones de almacenamiento |
| `/storage/:locationId` | Detalle de almacenamiento |
| `/retention` | Políticas y preview dry-run |
| `/restorations` | Solicitudes de restauración |
| `/restorations/:restorationId` | Detalle de restauración |
| `/alerts` | Alertas |
| `/alerts/:alertId` | Detalle de alerta |
| `/audit` | Auditoría |
| `/settings` | Preferencias y entorno |
| `*` | Página no encontrada |

Las 21 páginas se cargan con `React.lazy`; el layout permanece montado y muestra
`PageLoading` durante la carga del módulo.

## 6. Experiencia y diseño

- Tema oscuro por defecto con paleta azul marino, superficies elevadas y semáforos
  semánticos; tema claro coherente.
- Tipografía del sistema; no se descargan fuentes desde CDN.
- Sidebar colapsable, panel móvil, topbar con migas y selector de modo.
- Componentes reutilizables: paneles, tablas, badges, avisos, formularios,
  modales, paginación, skeletons y estados de error/vacío.
- Formato `es-MX` mediante `Intl`; valores ausentes como `—`.
- Preferencias de fecha, unidades y densidad; tema persistido.
- Enlace "Saltar al contenido", foco visible, landmarks, roles de aviso y respeto
  a `prefers-reduced-motion`.
- Gráficas en chunk separado y rutas lazy para controlar el tamaño del bundle.

El diseño busca declarar con claridad cuándo un dato es simulado, cuándo una
acción está bloqueada y cuándo una función no existe en el backend.

## 7. API y modos

El cliente cubre los grupos disponibles:

- salud y dashboard;
- cuentas, sistemas, agentes, políticas;
- respaldos y copias;
- trabajos y simulación;
- almacenamiento, capacidad, salud, uso, alertas, reconciliación;
- retención dry-run;
- restauraciones y simulación;
- alertas;
- auditoría.

Convenciones respetadas:

- JSON tipado, UUID, UTC y enums de dominio.
- Error envelope `{"error": {...}, "request_id": ...}` convertido a `ApiError`.
- Sin `DELETE`.
- Sin fallback automático.
- Sin credenciales en el frontend.
- Sin afirmar endpoints inexistentes: no hay reconocimiento/cierre de alertas,
  búsqueda de restauraciones, pin mutación ni ejecución de retención.

## 8. Archivos principales

- `frontend/src/app/App.tsx`, `providers.tsx`, `queryClient.ts`.
- `frontend/src/app/ApiModeProvider.tsx`, `ThemeProvider.tsx`,
  `PreferencesProvider.tsx`.
- `frontend/src/api/client.ts`, `index.ts`, `mock/api.ts`, `mock/data.ts`.
- `frontend/src/components/layout/*` y `components/ui/*`.
- `frontend/src/components/charts/DashboardCharts.tsx`.
- `frontend/src/features/**` con las 21 páginas y formularios.
- `frontend/src/types/api.ts`, `src/lib/status.ts`, `src/lib/format.ts`.
- `frontend/src/styles/index.css`, `tailwind.config.js`, `index.html`.
- `frontend/tests/setup.ts`, `lib.test.ts`, `api.test.ts`,
  `components.test.tsx`, `app.test.tsx`.
- `frontend/README.md`.
- `docs/architecture/frontend-architecture.md`.
- `docs/design/backup-sentinel-design-system.md`.
- `docs/operations/frontend-light-development.md`.
- `docs/testing/phase-5-test-report.md`.
- `docs/releases/phase-5-report.md`.

## 9. Pruebas y build

Comandos finales:

```bash
npm run typecheck
npm run lint
npm test
npm run build
```

Resultados:

- Typecheck: limpio.
- Lint: limpio.
- Tests: 4 archivos, 21 tests aprobados, 0 fallos.
- Build: 2166 módulos, `✓ built in 7.22s`.
- Mayor chunk: `DashboardCharts` 439.50 kB (118.23 kB gzip).
- Entrada: 386.38 kB (118.52 kB gzip).
- CSS: 38.67 kB (6.93 kB gzip).
- Sin warning de chunk >500 kB.

La build anterior al lazy loading tenía un chunk de 1,003.02 kB y el warning
correspondiente. La separación de rutas y gráficas lo eliminó.

Detalle en [informe de pruebas](../testing/phase-5-test-report.md).

## 10. Incidencias corregidas

- Errores de TypeScript en `Notice` y `StorageDetailPage`.
- Imports y variables sin uso detectados por ESLint.
- Stubs de `IntersectionObserver` y `localStorage` en tests.
- `scrollTo` no implementado por jsdom.
- Múltiples coincidencias de texto en el test de aplicación.
- Override de react-refresh limitado a providers.
- Tipografía `tracking-tight` mal escrita.
- Parámetros de ruta de almacenamiento y respaldos.
- Búsqueda no soportada en restauraciones eliminada de la UI.
- Paridad de búsqueda en alertas/auditoría del mock.
- Chunk principal sobredimensionado.

No quedaron fallos abiertos en las validaciones ejecutadas.

## 11. Seguridad y privacidad

- Solo loopback; sin exposición pública.
- Sin secretos en `VITE_*`, código, `localStorage` o documentación.
- Sin `dangerouslySetInnerHTML`.
- Sin autenticación simulada presentada como real; el perfil es demo.
- Acciones sin contrato backend están deshabilitadas y explicadas.
- No se habilitó el modo REAL ni se alteró la política del backend.
- No se usaron datos de clientes, dominios ni credenciales reales.
- No se instalaron dependencias globales ni servicios.

## 12. Limitaciones y riesgos

- No hay validación en navegador real, E2E ni revisión visual manual.
- No hay auditoría axe/Lighthouse ni conformidad AA certificada.
- No se probó la UI contra la API local en ejecución; la integración se apoya en
  tipos, contratos y cliente, no en una suite de extremo a extremo.
- No hay autenticación/RBAC, TLS, CSP, despliegue ni hardening.
- No hay pruebas de carga, concurrencia, latencia real ni datos grandes.
- MOCK no persiste cambios; LOCAL DEMO depende de SQLite y de un backend manual.
- La retención y las restauraciones siguen siendo simuladas.
- La ausencia de endpoints limita alertas y algunas operaciones.
- El warning de deprecación de TestClient/httpx sigue vigente en backend.
- No apto para producción ni para datos reales.

## 13. Veredicto

- **GO condicionado** para demo visual local y revisión de UX con datos MOCK o
  LOCAL DEMO.
- **NO-GO** para integración real: faltan autenticación, RBAC, TLS, validación de
  API en ejecución, E2E y controles operativos.
- **NO-GO** para producción: faltan PostgreSQL validado, hardening, observabilidad,
  recuperación real, almacenamiento independiente y revisión de seguridad.

## 14. Próximos gates sugeridos

1. Ejecutar recorrido manual en navegador real con MOCK y capturas autorizadas.
2. Probar LOCAL DEMO contra la API local en una sesión controlada y detener ambos
   procesos al terminar.
3. Añadir E2E ligero y auditoría automatizada de accesibilidad.
4. Revisar contraste y foco en ambos temas.
5. Validar autenticación/RBAC antes de cualquier entorno compartido.
6. Mantener `RESOURCE-HOLD` y no iniciar Fase 6 real sin autorización explícita.

## 15. Referencias

- [README del frontend](../../frontend/README.md)
- [Arquitectura frontend](../architecture/frontend-architecture.md)
- [Design system](../design/backup-sentinel-design-system.md)
- [Operación ligera](../operations/frontend-light-development.md)
- [Informe de pruebas Fase 5](../testing/phase-5-test-report.md)
- [API administrativa](../architecture/central-management-api.md)
- [Informe de Fase 4](phase-4-report.md)
- [Incidente de estabilidad](../testing/phase-2.1-resource-incident.md)
