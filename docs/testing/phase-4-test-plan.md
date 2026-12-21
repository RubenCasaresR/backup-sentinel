# Plan de pruebas — Fase 4

## Objetivo y alcance

Validar el motor de almacenamiento local ligero, catálogo, capacidad, salud de
discos, retención no destructiva, reconciliación y replicación, sin Docker, sin
operaciones reales y sin archivos grandes.

Mínimo exigido: **35 escenarios**, incluida la regresión de Fase 3. La suite
ejecutada contiene 40 casos: 20 de regresión y 20 de Fase 4.

## Límites de ejecución

- Fixtures: máximo 1 MiB por archivo y 10 MiB total.
- SQLite temporal; `TestClient` en proceso; sin puertos ni red externa.
- Ejecución secuencial, sin benchmarks ni servicios persistentes.
- No tocar datos reales, NEUBOX, discos externos ni el repositorio de Fase 2.1.
- Mantener `RESOURCE-HOLD` y Docker detenido.

## Comandos

```bash
.lab/venv/bin/python -m compileall -q backend/app backend/tests
.lab/venv/bin/ruff check backend/app backend/tests
.lab/venv/bin/python -m pytest backend/tests -q -p no:cacheprovider
```

## Regresión Fase 3

| Caso | Escenario | Esperado |
|---|---|---|
| P3-01 | Health, OpenAPI y cabeceras | PASS |
| P3-02 | Auth fail-closed | PASS |
| P3-03 | Credenciales write-only | PASS |
| P3-04 | Cuentas | PASS |
| P3-05 | Sistemas | PASS |
| P3-06 | Políticas | PASS |
| P3-07 | Input hardening | PASS |
| P3-08 | Envelope de error | PASS |
| P3-09 | Paginación | PASS |
| P3-10 | Catálogos | PASS |
| P3-11 | Job exitoso | PASS |
| P3-12 | Job failure/incomplete/blocked | PASS |
| P3-13 | Invariante de completado | PASS |
| P3-14 | Restauración | PASS |
| P3-15 | Modo real | PASS |
| P3-16 | Dashboard | PASS |
| P3-17 | Demo seed | PASS |
| P3-18 | Auditoría | PASS |
| P3-19 | Adaptadores simulados | PASS |
| P3-20 | Migración inicial | PASS |

## Escenarios Fase 4

| Caso | Escenario | Esperado |
|---|---|---|
| P4-01 | CRUD, duplicados, traversal, ruta absoluta, raíz desconocida, REAL y auditoría | PASS |
| P4-02 | Capacidad disponible | `AVAILABLE`, escrituras permitidas |
| P4-03 | Capacidad en warning | `LOW_SPACE`, escrituras permitidas |
| P4-04 | Capacidad crítica | `LOW_SPACE`, escrituras permitidas y alerta |
| P4-05 | Capacidad llena | `FULL`, sin escrituras |
| P4-06 | Disco conectado | `AVAILABLE` |
| P4-07 | Disco desconectado | `OFFLINE` |
| P4-08 | Solo lectura | `READ_ONLY` |
| P4-09 | Disco lleno simulado | `FULL` |
| P4-10 | Dispositivo incorrecto | `UNVERIFIED`, bloqueado |
| P4-11 | Montaje sin dispositivo | `OFFLINE` |
| P4-12 | Identidad incorrecta con capacidad warning | `UNVERIFIED`, bloqueado |
| P4-13 | Summary, uso por sistema y job simulado | PASS |
| P4-14 | Retención con mínimo, pin y ventanas | Candidato correcto; dry-run |
| P4-15 | Reconciliación de archivo ausente | `missing_file`, informe persistido |
| P4-16 | Reconciliación de checksum y huérfano | `checksum_mismatch` + `orphan_file` |
| P4-17 | Reconciliación de duplicado | `duplicate_artifact` |
| P4-18 | Replicación verificada, idempotente y fallida | PASS; origen intacto |
| P4-19 | Symlink fuera de raíz | `422 unsafe_storage_path` |
| P4-20 | Migración sobre BD Fase 3 con datos | Datos preservados y esquema nuevo |

## Criterios de aceptación

- 0 fallos en la suite ligera.
- Lint y compilación limpios.
- Migración reversible y sin pérdida de datos existentes.
- Ninguna operación `REAL`, borrado físico ni escritura fuera de raíces.
- Rutas OpenAPI de Fase 4 disponibles.
- Documentación y limitaciones registradas.

## Evidencia esperada

Resultado detallado en `docs/testing/phase-4-test-report.md`; informe de fase en
`docs/releases/phase-4-report.md`.
