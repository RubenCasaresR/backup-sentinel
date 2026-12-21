# Design system — Backup Sentinel Fase 5

## Identidad

Backup Sentinel es una consola técnica de protección de datos. La interfaz debe
transmitir control, trazabilidad y calma operativa, sin ocultar que el entorno es
una demostración. El lenguaje visual es oscuro por defecto, denso pero legible,
con acentos azules para acciones y semáforos reservados para estado.

Principios:

1. **Claridad operativa.** Jerarquía tipográfica fuerte, etiquetas explícitas y
   datos tabulares fáciles de comparar.
2. **Honestidad de estado.** Lo simulado, bloqueado o no disponible se declara.
   No se usan colores de éxito para acciones que no persisten.
3. **Consistencia.** Tokens, componentes y formatos compartidos en todas las
   pantallas.
4. **Densidad controlada.** La consola prioriza información, pero conserva aire,
   foco visible y objetivos táctiles razonables.
5. **Movimiento discreto.** Transiciones breves; se respeta
   `prefers-reduced-motion`.

## Temas y tokens

Los colores viven en `src/styles/index.css` como variables RGB y se exponen en
Tailwind mediante `rgb(var(--token) / <alpha-value>)`.

### Tema oscuro (por defecto)

| Token | Hex | Uso |
|---|---|---|
| `canvas` | `#0B1120` | Fondo general |
| `sidebar` | `#0F172A` | Navegación lateral |
| `surface` | `#131E30` | Tarjetas y paneles |
| `elevated` | `#1B293E` | Controles, filas y superficies elevadas |
| `line` | `#26364B` | Bordes y divisores |
| `ink` | `#F8FAFC` | Texto principal |
| `muted` | `#94A3B8` | Texto secundario |
| `accent` | `#3B82F6` | Acción principal y selección |
| `success` | `#34D399` | Estado correcto o activo |
| `warning` | `#FBBF24` | Advertencia o acción pendiente |
| `danger` | `#F87171` | Error, fallo o estado crítico |
| `info` | `#38BDF8` | Información y estados en proceso |

### Tema claro

| Token | Hex | Uso |
|---|---|---|
| `canvas` | `#F4F7FC` | Fondo general |
| `sidebar` | `#FFFFFF` | Navegación lateral |
| `surface` | `#FFFFFF` | Tarjetas y paneles |
| `elevated` | `#F8FAFC` | Controles y filas |
| `line` | `#D9E2EE` | Bordes y divisores |
| `ink` | `#0F172A` | Texto principal |
| `muted` | `#5B6C82` | Texto secundario |
| `accent` | `#2563EB` | Acción principal y selección |
| `success` | `#059669` | Estado correcto o activo |
| `warning` | `#B45309` | Advertencia o acción pendiente |
| `danger` | `#DC2626` | Error, fallo o estado crítico |
| `info` | `#0284C7` | Información y estados en proceso |

El tema se aplica con `data-theme="dark|light"` en `<html>` y la clase `dark`.
`index.html` resuelve el tema inicial antes de montar React para evitar destellos.
El color de `meta[name="theme-color"]` se actualiza desde `ThemeProvider`.

Los fondos combinan un gradiente radial azul tenue y otro verde tenue. Las
superficies usan borde de 1 px y sombra `soft`; no se depende de sombras fuertes.

## Tipografía

- Familia: `Inter`, con fallback a la pila del sistema (`ui-sans-serif`,
  `system-ui`, `Segoe UI`, etc.).
- **No se descargan fuentes desde CDN.** Si Inter no está instalada, se usa la
  pila local del sistema.
- Monospace: `ui-monospace`, `SFMono-Regular`, `Cascadia Code`, `Consolas` para
  UUID, hashes, rutas y JSON.
- Escala principal: título de página `1.72rem` en desktop y `1.5rem` en móvil;
  cuerpo `0.875rem`; etiquetas `0.68rem`; texto auxiliar `0.75rem`.
- Los títulos usan `tracking-tight`; los eyebrows son mayúsculas con
  `tracking-[0.18em]`.
- Números y fechas usan `Intl` con locale `es-MX`.

## Espaciado y layout

- Unidad base de Tailwind (4 px); separación típica entre secciones: 24 px.
- Sidebar expandido: `17.5rem`; colapsado: `5.25rem`.
- Topbar: `4.5rem`.
- Ancho máximo del contenido: `1600px`.
- Padding de página: 16 px móvil, 24 px tablet, 32 px desktop.
- Radio: `rounded-xl` en controles y `rounded-2xl` en paneles.
- Transición estándar: `cubic-bezier(0.22, 1, 0.36, 1)`.
- Breakpoints de referencia: `sm` 640 px, `md` 768 px, `lg` 1024 px,
  `xl` 1280 px.

## Componentes

### Botones

- `btn-primary`: azul sólido, texto blanco, sombra azul sutil.
- `btn-secondary`: superficie elevada con borde; acción secundaria.
- `btn-ghost`: sin fondo, para acciones terciarias.
- `btn-danger`: fondo rojo translúcido para acciones destructivas o bloqueadas.
- `icon-button`: cuadrado de 36 px para topbar y acciones compactas.
- Altura típica: 40–44 px. Foco visible con anillo azul y offset.

### Campos

- `Field` compone etiqueta, control, ayuda y error.
- Controles: `TextInput`, `TextArea`, `SelectInput` y `CheckboxField`.
- Fondo `elevated`, borde `line`, foco con borde y anillo `accent`.
- Etiquetas en mayúsculas pequeñas; ayuda en `muted`; error en `danger`.
- Los formularios de simulación y creación muestran el alcance permitido antes
  de enviar.

### Paneles y tablas

- `Card`/`CardHeader`/`CardBody`: contenedor estándar de contenido.
- `PageHeader`: eyebrow, título, descripción y acciones.
- `data-table`: cabecera en mayúsculas, filas con hover, borde inferior y scroll
  horizontal en pantallas pequeñas.
- `DetailList`/`DetailItem`: pares etiqueta/valor para detalles.
- `Pagination` y `SearchField` para listas.
- `Tabs` para secciones dentro de un detalle.

### Estados

- `Badge`/`StatusBadge`: chip con punto y tono semántico.
- `Notice`: aviso `info`, `success`, `warning` o `danger`; los peligrosos usan
  `role="alert"` y el resto `role="status"`.
- `LoadingState`: skeleton con filas.
- `EmptyState`: mensaje y acción opcional.
- `ErrorState`: mensaje, código e identificación de petición; botón de reintento.
- `Modal`: diálogo con título, descripción, cierre y footer de acciones.
- `JsonBlock`: JSON con formato seguro en `<pre>`.

### Gráficas

Recharts se carga en un chunk independiente. Las gráficas usan los tokens
semánticos y muestran ejes y leyendas legibles en ambos temas. No se presentan
como telemetría real: el dashboard declara que el entorno es simulado.

## Semántica de estado

Los tonos se asignan centralmente en `src/lib/status.ts`:

- `success`: activo, disponible, completado, verificado, conectado.
- `info`: solicitado, en cola, en ejecución, procesando, catalogado.
- `warning`: pendiente, pausado, espacio bajo, degradado, alerta abierta.
- `danger`: fallo, error, bloqueado, crítico, inválido, fuera de línea.
- `neutral`: deshabilitado, desconocido, no solicitado.
- `accent`: selección, modo LOCAL DEMO y acciones principales.

`REAL` se trata como peligro en esta fase porque no está habilitado. `SIMULATED`
se muestra como información, no como éxito.

## Accesibilidad

- Enlace de salto al contenido al inicio del layout.
- Landmarks `aside`, `header`, `main`, `footer` y navegación etiquetada.
- Foco visible global con anillo de 2 px y offset.
- Etiquetas asociadas por `htmlFor`/`id`; textos `sr-only` cuando el control no
  tiene etiqueta visible.
- Avisos con roles adecuados; iconos decorativos con `aria-hidden`.
- Estados no dependen solo del color: incluyen texto.
- `prefers-reduced-motion` desactiva animaciones y scroll suave.
- Formularios con mensajes de error explícitos y botones deshabilitados cuando
  falta un requisito.

El contraste de las paletas está pensado para texto legible, pero **no se ejecutó
una auditoría axe/Lighthouse formal**. Cualquier declaración de conformidad AA
requiere esa validación.

## Responsive

- Sidebar fijo en desktop; panel deslizante con overlay en móvil.
- Topbar adaptable: migas en desktop, título corto en móvil.
- Grids de tarjetas pasan de 1 a 2–3 columnas según el ancho.
- Tablas con scroll horizontal; no se ocultan columnas críticas.
- Modales con altura máxima y scroll interno.

## Contenido y tono

- Español claro, sin jerga innecesaria.
- Los estados simulados se nombran como tales.
- Las acciones no disponibles explican por qué, en lugar de ocultarse sin
  contexto.
- No se usan emojis en la interfaz.
- Las cifras desconocidas se muestran como `—`; nunca se rellenan con valores
  inventados.
- El pie recuerda versión, modo, ausencia de credenciales y loopback.

## Reglas de uso

1. No introducir colores fuera de los tokens sin justificar el caso.
2. No usar `success` para operaciones simuladas, bloqueadas o no persistidas.
3. Reutilizar `Card`, `PageHeader`, `Badge`, `Notice` y estados compartidos antes
   de crear variantes locales.
4. Toda pantalla debe declarar su alcance cuando pueda confundirse con una
   operación real.
5. Mantener el foco visible y probar teclado en componentes nuevos.
6. Evitar animaciones decorativas; priorizar lectura y comparación de datos.
