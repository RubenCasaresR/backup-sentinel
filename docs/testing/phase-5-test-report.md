# Informe de pruebas — Fase 5

## Resultado

- Fecha: 2026-12-07.
- Alcance: dashboard frontend, cliente API, modo MOCK y verificación de build.
- Comandos ejecutados en `frontend/` con Node `v26.13.0` y npm `11.20.0`.
- `npm run typecheck`: **sin errores**.
- `npm run lint`: **sin errores**.
- `npm test`: **4 archivos, 21 tests aprobados**.
- `npm run build`: **2166 módulos**, `✓ built in 7.22s`, sin warning de chunk.
- Backend, Docker, PostgreSQL, NEUBOX, navegador real, red externa y servidor
  persistente: **no invocados**.
- `RESOURCE-HOLD`: intacto.

## Entorno

- WSL Ubuntu 24.04.
- Node nativo administrado mediante NVM; no se usó el Node de Windows.
- Vitest `3.2.7`, jsdom `26.1.0`, Testing Library React `16.3.0`.
- Vite `6.4.6` en la ejecución de build.
- Sin variables de entorno con secretos.
- Sin API local iniciada durante las pruebas.

## Pruebas automatizadas

| Archivo | Casos | Cobertura |
|---|---:|---|
| `tests/lib.test.ts` | 5 | Formatos numéricos, bytes, duración, estados y acciones |
| `tests/api.test.ts` | 10 | Selección de modo, errores, red, mock, paginación, retención y restauración |
| `tests/components.test.tsx` | 5 | Encabezados, campos, badges, avisos, vacío y reintento |
| `tests/app.test.tsx` | 1 | Render del dashboard en MOCK y navegación básica |

Total: **21/21 PASS**.

La prueba de aplicación usa `AppProviders` y `App`, resuelve el `Suspense` de la
ruta lazy, comprueba el título del dashboard, el modo MOCK y el enlace a Sistemas.
No inicia backend ni realiza peticiones de red; MOCK no usa `fetch`.

`tests/setup.ts` proporciona:

- `Storage` en memoria para evitar depender de `localStorage` experimental de
  Node.
- Stub de `window.scrollTo` para jsdom.
- Stubs de `matchMedia`, `ResizeObserver` e `IntersectionObserver`.
- Limpieza automática de Testing Library después de cada test.

## Typecheck y lint

```bash
npm run typecheck
npm run lint
```

Resultado final: ambos comandos terminan con código 0 y sin salida de error.

Correcciones realizadas durante la fase:

1. `Notice.tsx`: el título condicional ahora produce `undefined` en lugar de
   `false` para el tipo de `className`.
2. `StorageDetailPage.tsx`: se eliminó `SelectInput` sin uso y se ajustó la
   severidad a mayúsculas para `statusTone`.
3. `tests/setup.ts`: se tiparon los stubs de `IntersectionObserver` mediante
   aserción explícita.
4. `api/mock/api.ts`: se reemplazó el destructuring no usado de eventos de
   auditoría por mapeo explícito, eliminando `_details` y `_requestId`.
5. `eslint.config.js`: se desactivó `react-refresh/only-export-components` solo
   para `src/app/*Provider.tsx`, que exportan provider y hook por diseño.
6. `styles/index.css`: se corrigió `tracing-tight` por `tracking-tight`.
7. Se alinearon parámetros de ruta (`locationId` y `artifactId`) con las páginas
   de detalle.
8. Se eliminó la búsqueda de restauraciones porque el backend no la soporta.
9. Se añadió paridad de búsqueda a `listAlerts` y `listAuditEvents` en el mock.
10. Se corrigió el test de aplicación para aceptar el modo MOCK repetido en
    dashboard y footer/storage, y se silenció el `scrollTo` no implementado por
    jsdom.

## Build

```bash
npm run build
```

Resultado:

- 2166 módulos transformados.
- `dist/index.html`: 1.33 kB (0.63 kB gzip).
- `dist/assets/index-*.css`: 38.67 kB (6.93 kB gzip).
- Entrada `index-*.js`: 386.38 kB (118.52 kB gzip).
- `DashboardCharts-*.js`: 439.50 kB (118.23 kB gzip).
- Chunks de páginas: entre 1.47 kB y 15.87 kB.
- Sin warning de Vite por chunks mayores de 500 kB.

Antes de introducir lazy loading, la build producía un chunk principal de
1,003.02 kB y el warning de tamaño. La carga diferida de rutas y gráficas eliminó
ese warning en la validación final.

## Capacidades implementadas (revisión de código)

Estas capacidades están implementadas y compiladas; no se realizó un recorrido
manual en navegador real.

- Navegación completa por las rutas de cuentas, sistemas, agentes, respaldos,
  trabajos, almacenamiento, retención, restauración, alertas, auditoría y
  configuración.
- Alta de cuentas, sistemas, políticas, trabajos y almacenamiento; edición de
  cuentas, sistemas y almacenamiento, con validaciones del cliente.
- Catálogo de respaldos, copias y acceso a restauración.
- Simulación de trabajos y restauraciones, sin ejecución real.
- Retención solo dry-run; ejecución declarada como bloqueada.
- Alertas de solo lectura; reconocimiento deshabilitado por ausencia de endpoint.
- Auditoría con búsqueda, outcome, paginación y detalle JSON.
- Preferencias de tema, fecha, unidades y densidad; modo MOCK/LOCAL DEMO; health.
- Estados de carga, vacío, error y reintento.
- Tokens, temas oscuro/claro y layout responsive en el código y los tests de
  componentes.

## Fallos e incidencias

| Incidencia | Estado | Resolución |
|---|---|---|
| Errores TS en `Notice` y `StorageDetailPage` | Corregida | Ajuste de tipos e imports |
| Stub de `IntersectionObserver` mal tipado | Corregida | Aserción `unknown as typeof` |
| Lint por destructuring no usado en mock | Corregida | Mapeo explícito |
| Warning de react-refresh en providers | Corregida | Override limitado a `src/app/*Provider.tsx` |
| Test de app: `scrollTo` no implementado | Corregida | Stub en setup |
| Test de app: múltiples "Modo MOCK" | Corregida | `getAllByText` |
| Chunk principal >500 kB | Corregida | Lazy routes + gráficas |

No quedaron fallos abiertos en typecheck, lint, tests o build.

## Limitaciones

- No se ejecutaron pruebas E2E en navegador real.
- No se ejecutó revisión visual manual ni captura de pantalla.
- No se ejecutaron axe, Lighthouse, pruebas de contraste ni auditoría formal AA.
- No se probó el frontend contra la API local en ejecución; la integración de
  contrato se valida por tipos y por el cliente, no por una suite de servidor.
- No se probaron flujos con datos reales, volúmenes grandes, concurrencia ni
  latencia de red real.
- No se probaron autenticación, RBAC, sesión, TLS ni despliegue.
- No se repitió la suite backend en esta fase; se conserva el resultado histórico
  de Fase 4: 40 passed, 1 warning.
- jsdom no reproduce completamente layout, CSS, foco ni APIs de gráficas.

## Conclusión

La Fase 5 pasa la validación ligera de desarrollo: typecheck y lint limpios,
21/21 tests aprobados, build de producción correcta y warning de chunk eliminado
mediante carga diferida.

Es un **PASS técnico de demo visual local**, no una aprobación de integración
real ni de producción. La siguiente validación debe incluir navegador real,
recorridos manuales, accesibilidad automatizada y, solo con autorización, una
prueba controlada contra la API local.
