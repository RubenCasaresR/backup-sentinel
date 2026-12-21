# Backup Sentinel — Fase 7.3.2: hotfix de foco en modales

## 1. Resumen ejecutivo

La Fase 7.3.2 corrige el defecto por el cual el foco del formulario **Usuarios → Nuevo usuario** saltaba al botón X después de escribir el primer carácter. El origen estaba en el componente compartido `Modal`, no en el formulario de usuarios.

Resultado:

- Causa raíz identificada y reproducida con una prueba automatizada.
- Corrección aplicada una sola vez en el componente compartido, sin cambios visuales.
- **9 pruebas nuevas** que cubren los 16 requisitos de foco, cierre, restauración, edición, otro modal compartido y creación VIEWER.
- Regresión frontend completa: **51/51** (42 existentes + 9 nuevas), 8 archivos.
- TypeScript, ESLint y build Vite: **PASS**.
- Las pruebas manuales pendientes de la Fase 7.3.1 quedaron **satisfactorias** según la validación comunicada por el usuario.
- No se modificó backend, SQLite, estilos, dependencias ni servicios. `RESOURCE-HOLD` continúa presente.
- La validación manual en navegador de 7.3.2 fue **confirmada como satisfactoria** por el usuario, incluida la corrección de foco en modales.

## 2. Alcance y límites

Dentro del alcance:

- Diagnóstico de la pérdida de foco en el modal de usuarios.
- Corrección central en `frontend/src/components/ui/Modal.tsx`.
- Restauración del foco al elemento que abrió el modal.
- Pruebas de foco, teclado, cierre, creación VIEWER y regresión de otro consumidor del modal.
- Regresión frontend, typecheck, ESLint y build.
- Registro de la validación manual satisfactoria de la Fase 7.3.1.

Fuera del alcance:

- Reiniciar FastAPI o Vite, matar PIDs, modificar la base demo o sus filas.
- Crear, editar o borrar usuarios reales, contraseñas o credenciales.
- Cambiar diseño, colores, espaciados, tipografía o estructura visual.
- Relajar el focus trap, los controles de seguridad o la validación existente.
- Backend, Docker, benchmarks, NEUBOX, datos reales, Fase 8 o Git.
- Declarar validación manual en navegador sin confirmación del usuario.

## 3. Causa raíz

### 3.1 Mecanismo

`frontend/src/components/ui/Modal.tsx` ejecutaba:

```tsx
useEffect(() => {
  if (!open) return;
  const previous = document.activeElement as HTMLElement | null;
  closeRef.current?.focus();
  // ...
  return () => {
    // ...
    previous?.focus();
  };
}, [open, onClose]);
```

`frontend/src/features/security/UsersPage.tsx:269` pasaba:

```tsx
onClose={() => setFormOpen(false)}
```

Esa función se recrea en cada render. Cada pulsación actualizaba el formulario de `UsersPage`, cambiaba la identidad de `onClose` y hacía que el efecto se limpiara y volviera a ejecutar. La limpieza restauraba el foco anterior y la nueva ejecución enfocaba el botón X, por lo que el segundo carácter y siguientes ya no llegaban al campo.

### 3.2 Reproducción

Antes de la corrección, `tests/phase732.test.tsx` escribía `Ana` en Nombre y obtenía:

- valor real: `A`;
- foco real: botón `aria-label="Cerrar"`;
- foco esperado: `<input id="user-name">`.

La reproducción confirmó que el defecto afectaba al componente compartido y no al `onChange` ni a la validación del formulario.

### 3.3 Foco de retorno

El modal contiene campos con `autoFocus` (por ejemplo `UsersPage.tsx:286` y `UsersPage.tsx:374`). El efecto anterior leía `document.activeElement` después de que React aplicara `autoFocus`, por lo que podía guardar el propio input del modal como “elemento anterior”. Al cerrar, ese input ya no existía y el foco caía en `body`.

La corrección captura el elemento activo durante el render de apertura, antes del `autoFocus`, y restaura únicamente si el elemento sigue conectado al documento.

## 4. Cambios aplicados

### 4.1 `frontend/src/components/ui/Modal.tsx`

- `onCloseRef` mantiene actualizado el callback sin volver a ejecutar el efecto de apertura.
- El efecto principal depende únicamente de `[open]`.
- Escape llama a `onCloseRef.current()`.
- `restoreFocusRef` captura el disparador al abrir.
- El cleanup restaura el foco solo si el elemento sigue conectado.
- Se conservan el foco inicial en X, el cierre por backdrop/X/Escape, el bloqueo de scroll y el comportamiento de teclado.

No se modificaron clases, estilos, markup visual, tamaño del modal ni estructura del focus trap.

### 4.2 `frontend/tests/phase732.test.tsx`

Nueve pruebas agrupan los 16 requisitos obligatorios:

- apertura y foco inicial;
- escritura continua en nombre y usuario;
- email, contraseña y roles;
- Tab y Shift+Tab;
- cierre con Escape y con X;
- restauración del foco al disparador;
- edición de usuario;
- otro modal compartido (`AccountFormModal`);
- creación de usuario VIEWER y controles de contraseña.

No se añadieron dependencias ni herramientas nuevas.

## 5. Modales afectados

Todos los formularios que usan `Modal` comparten la corrección central. Se auditaron estos consumidores:

| Archivo | Instancias |
|---|---:|
| `frontend/src/features/accounts/AccountForm.tsx` | 1 |
| `frontend/src/features/systems/SystemForm.tsx` | 1 |
| `frontend/src/features/jobs/JobForm.tsx` | 2 |
| `frontend/src/features/automation/ScheduleForm.tsx` | 1 |
| `frontend/src/features/retention/PolicyForm.tsx` | 1 |
| `frontend/src/features/storage/StorageForm.tsx` | 1 |
| `frontend/src/features/restorations/RestoreForm.tsx` | 2 |
| `frontend/src/features/security/UsersPage.tsx` | 2 |
| `frontend/src/features/security/ApprovalsPage.tsx` | 2 |

Los casos más expuestos eran los que pasan `onClose` inline y actualizan estado mientras el modal está abierto: usuarios, aprobaciones, restauración, trabajos, cuentas, sistemas, políticas y almacenamiento. La regresión automatizada incluye usuarios (crear y editar), el modal de cuentas y la suite completa de páginas.

## 6. Verificación

### Frontend

```bash
cd frontend
node node_modules/vitest/vitest.mjs run
node node_modules/typescript/bin/tsc --noEmit
node node_modules/eslint/bin/eslint.js .
node node_modules/vite/bin/vite.js build
```

| Comprobación | Resultado |
|---|---|
| Vitest | **51/51**, 8 archivos |
| Fase 7.3.2 | **9/9** |
| TypeScript | PASS |
| ESLint | PASS |
| Build Vite | PASS, 2179 módulos |

### Mapeo de los 16 requisitos

| # | Requisito | Cobertura | Estado |
|---:|---|---|---|
| 1 | Abrir modal | `abre el modal y establece el foco inicial una sola vez` | PASS |
| 2 | Foco inicial correcto | misma prueba; foco en X según contrato actual | PASS |
| 3 | Escribir varios caracteres | `mantiene el foco y el valor al escribir varios caracteres...` | PASS |
| 4 | Foco tras actualizar estado | email/contraseña/roles y edición | PASS |
| 5 | Nombre y usuario | misma prueba de nombre y usuario | PASS |
| 6 | Email | prueba de email, contraseña y roles | PASS |
| 7 | Contraseña temporal | misma prueba; valor y foco conservados | PASS |
| 8 | Roles | VIEWER marcado, desmarcado y marcado sin perder foco | PASS |
| 9 | Tab | navegación X → Nombre → Usuario | PASS |
| 10 | Shift+Tab | navegación inversa Usuario → Nombre → X | PASS |
| 11 | Escape | cierra el modal y restaura el foco | PASS |
| 12 | Botón X | cierra el modal y restaura el foco | PASS |
| 13 | Foco de retorno | Escape, X y creación lo devuelven al disparador | PASS |
| 14 | Otros modales | `AccountFormModal` + suite existente 42/42 | PASS |
| 15 | Crear usuario VIEWER | alta exitosa con rol VIEWER por defecto | PASS |
| 16 | Controles de seguridad | contraseña `type=password`, `new-password`, cambio obligatorio y contraseña no visible tras el alta | PASS |

No se ejecutaron pruebas backend porque esta fase no modificó backend. No se instalaron dependencias.

## 7. Validación manual

### 7.1 Fase 7.3.1 — satisfactorias

La validación manual comunicada por el usuario confirmó:

- creación correcta de la cuenta **Servicio Demo**;
- visualización de **4 cuentas** de hosting;
- restauración simulada de **Sede Demo, 180 MiB**, en estado `restore/review`;
- LOCAL DEMO operativo mediante API;
- diseño y comportamiento visual conservados.

Esto cierra como satisfactorias las pruebas manuales que figuraban pendientes en el informe 7.3.1.

### 7.2 Fase 7.3.2 — confirmada

El usuario confirmó como **satisfactorias** las pruebas manuales realizadas, incluyendo:

- la corrección del foco en los modales;
- la creación de usuarios;
- la validación administrativa;
- la conservación del diseño y de los controles de seguridad.

La Fase 7.3.2 queda cerrada funcionalmente en su alcance manual.

## 8. Estado pendiente y riesgos residuales

- **Validación manual 7.3.2: confirmada por el usuario.**
- **Servicios:** no reiniciados. FastAPI PID 64731 y Vite PID 64851 continúan activos; `RESOURCE-HOLD` permanece en `.lab/phase21/RESOURCE-HOLD`.
- **Base SQLite:** no modificada. No se crearon ni alteraron usuarios, contraseñas ni credenciales.
- **Backend:** sin cambios; no se ejecutó la suite backend en esta fase.
- **Diseño:** sin cambios de estilos, colores, espaciados, tipografía ni estructura.
- **Git:** no se ejecutaron commits, tags, push ni operaciones de historial.
- **Riesgo residual:** la restauración del foco depende de que el disparador siga montado; si desaparece mientras el modal está abierto, no se fuerza el foco a un elemento inexistente.

## 9. Próximos pasos autorizados

1. Fase 7.3.3: estabilizar la simulación de restauraciones terminales y cerrar la Fase 7.3.
2. Mantener el `RESOURCE-HOLD` y no reiniciar servicios ni modificar la base demo sin autorización expresa.
3. Preparar el primer commit local solo cuando se autoricen identidad Git, revisión final y operaciones de historial.
