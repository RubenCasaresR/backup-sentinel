# Informe de pruebas — Fase 4

## Resultado

- Fecha: 2026-12-07.
- Comando: `.lab/venv/bin/python -m pytest backend/tests -q -p no:cacheprovider`.
- Resultado: **40 passed, 1 warning in 41.63s**.
- Fallos: 0.
- Casos: 20 de regresión Fase 3 + 20 de Fase 4.
- Docker: no invocado.
- PostgreSQL: no ejecutado.
- Red externa, puertos y servidor persistente: no usados.
- Archivos de prueba: pequeños, temporales y bajo raíces autorizadas.

## Lint y compilación

- `.lab/venv/bin/ruff check backend/app backend/tests`: **All checks passed**.
- `.lab/venv/bin/python -m compileall -q backend/app backend/tests`: sin errores.
- OpenAPI: **31 rutas**, incluidas todas las rutas Fase 4 requeridas.
- CLI smoke en SQLite temporal: `init`, `seed-demo` y `status` correctos.

## Evidencia funcional

| Área | Caso | Resultado |
|---|---|---|
| Storage CRUD y validación | `test_21...` | PASS |
| Capacidad available/warning/critical/full | `test_22...` (4) | PASS |
| Salud de disco | `test_23...` (6) | PASS |
| Identidad de dispositivo | `test_23b...` | PASS |
| Summary, uso y job | `test_24...` | PASS |
| Retención | `test_25...` | PASS |
| Reconciliación | `test_26...`, `test_27...`, `test_28...` | PASS |
| Replicación | `test_29...` | PASS |
| Path/symlink | `test_30...` | PASS |
| Migración con datos Fase 3 | `test_31...` | PASS |

## Migración

- `874272c58c9c_phase.py` aplica sobre `18679ef42aad`.
- Se probó `upgrade head`, `alembic check`, `downgrade` a la revisión inicial y
  `upgrade head` de nuevo sobre una BD con una cuenta existente.
- La cuenta de prueba se preservó en todas las etapas.
- No se probó PostgreSQL.

## CLI y dataset

Smoke en base temporal eliminada después:

- `init`: esquema SQLite creado.
- `seed-demo`: 3 cuentas, 5 sistemas, 3 agentes, 5 políticas, 5 jobs,
  4 artefactos, 2 ubicaciones, 3 alertas, 3 restauraciones, 3 eventos.
- `status`: `SIMULATED`, `real_operations_enabled=False`.
- La semilla es idempotente.

## Incidencias encontradas y corregidas

1. `ReplicationService` devolvía `created=True` para una copia ya verificada y
   `False` para una copia nueva. Se invirtió la semántica y se añadió cobertura
   de idempotencia.
2. La comprobación de identidad de dispositivo estaba después de los umbrales de
   capacidad; una ubicación con warning podía permitir escrituras con identidad
   incorrecta. Se movió antes de los umbrales y se añadió `test_23b`.
3. El helper de pruebas pasaba IDs de texto al servicio de catálogo; se
   normalizaron a UUID.
4. Se eliminaron ramas sin efecto en el cálculo semanal/mensual de retención.

## Advertencia

`StarletteDeprecationWarning: Using httpx with starlette.testclient is
deprecated; install httpx2 instead.` Proviene de FastAPI/Starlette al importar
`TestClient`. No afecta a resultados ni a la API. No se añadió `httpx2` porque
sería una dependencia nueva no autorizada; se documenta como limitación.

## Limitaciones

- Solo SQLite; PostgreSQL no validado.
- Sin Docker, integración real, discos físicos ni datos reales.
- Sin pruebas de carga, concurrencia o fallo eléctrico.
- Sin autenticación/RBAC, TLS ni revisión de seguridad externa.
- La capacidad es simulada o administrativa; no se presenta como medición real.
- No se probó restauración real ni criptografía de producción.

## Conclusión

La Fase 4 pasa la validación ligera: 40/40 pruebas, lint limpio, compilación
correcta, migración reversible con preservación de datos y contrato OpenAPI
completo. Es un **PASS técnico de desarrollo local simulado**, no una aprobación
de producción ni una autorización para iniciar Fase 5 real.
