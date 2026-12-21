# Operación ligera del frontend — Fases 5–7

## Contexto y alcance

Esta guía describe cómo ejecutar y verificar el dashboard local sin Docker,
PostgreSQL, NEUBOX, datos reales ni servidores persistentes. La entrega es visual
y provisional; no autoriza operaciones reales ni despliegue. Desde Fase 7,
LOCAL DEMO exige login, cookies y CSRF.

El `RESOURCE-HOLD` en `.lab/phase21/RESOURCE-HOLD` sigue activo. No iniciar
benchmarks, cargas en segundo plano ni el laboratorio completo. El frontend se
verifica con Vite y tests ligeros, en primer plano y bajo demanda.

## Requisitos

- WSL Ubuntu 24.04.
- Node nativo `>=20.19 <27`; validado con `v26.13.0`.
- npm nativo `11.20.0` en el entorno validado.
- NVM en `/home/<USER>/.nvm`, si está disponible.
- Puerto libre `5173` para Vite y, opcionalmente, `8000` para la API local.
- Espacio para `node_modules`, `dist` y caché de Vite.

No usar Node/npm de Windows dentro de WSL. No instalar paquetes globales ni
dependencias del sistema sin autorización.

## Preparar el entorno

```bash
source /home/<USER>/.nvm/nvm.sh
cd /ruta/al/proyecto/backup-sentinel/frontend
npm ci
node --version
npm --version
```

Si no existe `.env`, crear uno a partir del ejemplo:

```bash
cp .env.example .env
```

Contenido esperado:

```dotenv
VITE_API_BASE_URL=http://127.0.0.1:8000
```

No agregar secretos. Cualquier variable `VITE_*` termina en el bundle del
navegador y debe considerarse pública.

## Modo MOCK

No requiere backend:

```bash
source /home/<USER>/.nvm/nvm.sh
cd /ruta/al/proyecto/backup-sentinel/frontend
npm run dev
```

Abrir `http://127.0.0.1:5173`. El modo inicial es MOCK; el dataset vive en
memoria y se reinicia al recargar la página. Es la forma recomendada para revisar
layout, navegación, estados y formularios sin iniciar servicios.

Detener con `Ctrl+C`. No dejar Vite ejecutándose como servicio.

## Modo LOCAL DEMO

Primero iniciar la API local desde la raíz del repositorio, en otra terminal y
en primer plano:

```bash
cd /ruta/al/proyecto/backup-sentinel
.lab/venv/bin/python -m backend.app.cli init
.lab/venv/bin/python -m backend.app.cli create-admin
.lab/venv/bin/python -m backend.app.cli seed-demo
SENTINEL_ENV=development .lab/venv/bin/uvicorn backend.app.main:app \
  --host 127.0.0.1 --port 8000
```

Comprobar solo en loopback:

```bash
curl -s http://127.0.0.1:8000/health
```

Luego, en otra terminal:

```bash
source /home/<USER>/.nvm/nvm.sh
cd /ruta/al/proyecto/backup-sentinel/frontend
npm run dev
```

Seleccionar **LOCAL DEMO** en la barra superior o en Configuración, iniciar
sesión con el administrador creado por CLI y completar el cambio obligatorio de
contraseña. El cambio de modo limpia la caché de consultas. Si la API no está
disponible, la UI muestra un error y no cambia a MOCK automáticamente.

La API exige autenticación, cookies y CSRF; la comprobación de cliente local es
una defensa adicional. No publicar en `0.0.0.0`, no usar proxies públicos ni
exponer el puerto. MOCK usa una identidad simulada separada y no se autentica
contra la API.

## Verificación ligera

Ejecutar en orden, sin servidores ni cargas paralelas:

```bash
source /home/<USER>/.nvm/nvm.sh
cd /ruta/al/proyecto/backup-sentinel/frontend
npm run typecheck
npm run lint
npm test
npm run build
```

Resultados de referencia del 2026-12-07:

- `typecheck`: limpio.
- `lint`: limpio.
- tests: 4 archivos, 21 aprobados.
- build: 2166 módulos, 7.22 s; sin warning de chunk >500 kB.
- chunks mayores: `DashboardCharts` 439.50 kB y entrada 386.38 kB.

El build genera `frontend/dist/`. Es un artefacto de desarrollo; no se publica en
internet en esta fase.

## Preview local del build

Solo si se requiere revisar el artefacto compilado:

```bash
npm run preview
```

Abrir `http://127.0.0.1:4173`, verificar y detener con `Ctrl+C`. No dejar el
preview activo durante benchmarks ni usar `--host 0.0.0.0`.

## Pruebas

```bash
npm test
```

Características:

- Vitest con entorno `jsdom`.
- `tests/setup.ts` instala un `Storage` en memoria y stubs de `scrollTo`,
  `matchMedia`, `ResizeObserver` e `IntersectionObserver`.
- No se inicia el backend, no se abren puertos y no se usa red externa.
- La prueba de API usa `fetch` simulado para errores HTTP y de red.
- La prueba de aplicación renderiza el dashboard en MOCK y comprueba navegación
  básica.
- No hay pruebas E2E, visuales ni de accesibilidad automatizada.

Para desarrollo interactivo:

```bash
npm run test:watch
```

## Diagnóstico

### La página queda en MOCK

Es el modo inicial y no hay fallback. Revisar `localStorage` (`bs-api-mode`) y el
selector de la barra superior.

### LOCAL DEMO muestra "API no disponible"

- Confirmar que uvicorn está en `127.0.0.1:8000`.
- Ejecutar `curl -s http://127.0.0.1:8000/health`.
- Verificar `VITE_API_BASE_URL` y reiniciar Vite tras cambiarla.
- Revisar que no haya un proxy o firewall local interfiriendo.
- No cambiar a MOCK para ocultar un fallo de integración.

### Conflicto de puerto

Vite usa `strictPort`; si `5173` está ocupado, detener el proceso anterior. No
editar el puerto para exponerlo en la red.

### `localStorage` o APIs de navegador ausentes

El código captura errores de almacenamiento y mantiene el estado en memoria. En
tests se usa el `Storage` de `tests/setup.ts`. No habilitar opciones globales de
Node ni modificar la configuración del sistema para resolverlo.

### Node incorrecto

```bash
source /home/<USER>/.nvm/nvm.sh
which node
node --version
```

Si `which node` apunta a una ruta de Windows o el rango no cumple
`>=20.19 <27`, corregir la sesión antes de ejecutar npm.

## Límites de operación

- No Docker, PostgreSQL/MariaDB, NEUBOX, cloud ni discos reales.
- No benchmarks, pruebas de carga, ejecución paralela de suites ni procesos en
  segundo plano.
- No credenciales, datos de clientes, dominios reales ni secretos.
- No publicar Vite, preview ni `dist/` fuera de loopback.
- No habilitar operaciones reales ni modificar el backend para aparentar
  permisos.
- No borrar la base administrativa ni evidencias como "reparación".
- No afirmar integración real, PostgreSQL validado o producción.

## Checklist de cierre

1. `typecheck`, `lint`, tests y build ejecutados secuencialmente.
2. Servidores detenidos con `Ctrl+C`.
3. Sin procesos Node/Vite residuales.
4. Sin cambios en `.lab`, Docker, bases de datos ni secretos.
5. Documentación y resultados actualizados.
6. `RESOURCE-HOLD` intacto.
