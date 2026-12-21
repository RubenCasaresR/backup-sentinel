# Plan de pruebas — Fase 3

## Objetivo

Verificar que la Central Management API funciona de forma local, aislada y reproducible, sin operaciones reales, sin Docker y sin servidores persistentes.

## Alcance

Incluye:

- Contrato HTTP, OpenAPI y errores.
- Validación de entrada y redacción de secretos.
- CRUD administrativo de cuentas, sistemas y políticas.
- Lectura de agentes, backups, almacenamiento y alertas.
- Creación y simulación de jobs.
- Creación y simulación de restauraciones.
- Invariantes de estados y artefactos.
- Dashboard simulado y dataset demo.
- Auditoría append-only.
- Migración Alembic SQLite.
- Determinismo de adaptadores simulados.

Excluye:

- Docker, PostgreSQL, NEUBOX y red externa.
- Motor real de backup/restauración.
- Cifrado real, scheduler, SSE/WebSocket y frontend.
- Pruebas de carga, benchmark y concurrencia.
- Autenticación y RBAC reales.

## Entorno

- Fecha: 2026-12-07.
- Python 3.12.
- FastAPI 0.165.1, Pydantic 2.14.4, SQLAlchemy 2.1.10, Alembic 1.20.1, pytest 9.2.0.
- SQLite temporal por prueba.
- `TestClient` en proceso.
- `RESOURCE-HOLD` activo; Docker detenido.

## Casos

| # | Caso | Criterio |
|---|---|---|
| 1 | Salud, OpenAPI y cabeceras | `/health` 200, modo simulado, docs y cabeceras |
| 2 | Auth fail closed | Escritura con auth habilitada devuelve 503 |
| 3 | Credenciales write-only | No se exponen en respuesta ni auditoría |
| 4 | Cuentas | Crear/listar/actualizar, duplicado 409, host/ref inválidos 422 |
| 5 | Sistemas | CRUD, duplicados, rutas y dominios inválidos |
| 6 | Políticas | Crear, duplicado, ventana inválida, sistema deshabilitado |
| 7 | Endurecimiento de entrada | Inyección inocua, control chars, sort, paths |
| 8 | Envelope de errores | 404/422 estables, request ID, sin input |
| 9 | Paginación | Límites, páginas, búsqueda y orden |
| 10 | Catálogos de lectura | Agentes, backups, storage y alertas; sin POST de agentes |
| 11 | Job exitoso | Estado COMPLETED, artefacto verificado enlazado |
| 12 | Job fallido/incompleto/bloqueado | FAILED/BLOCKED y recuperación controlada |
| 13 | Invariante de completado | Sin artefacto no se completa |
| 14 | Restauración | Éxito, fallo y guardia de artefacto no verificado |
| 15 | Modo real | 403 y `RealAdaptersDisabled` |
| 16 | Dashboard | Marcadores simulados y separación demo/real |
| 17 | Semilla demo | Idempotente, ficticia y sin binarios |
| 18 | Auditoría | Append-only, request ID, sin DELETE |
| 19 | Adaptadores | Determinismo y ausencia de side effects reales |
| 20 | Migración | Upgrade, `check`, downgrade en SQLite temporal |

## Ejecución

```bash
.lab/venv/bin/python -m compileall -q backend
.lab/venv/bin/ruff check backend
.lab/venv/bin/pytest backend/tests -q
```

## Criterios de aprobación

- 20/20 pruebas aprobadas.
- Sin fallos de lint ni compilación.
- Sin apertura de puertos ni contenedores.
- Sin llamadas de red externa.
- Sin ejecución real.
- Advertencia de deprecación de TestClient documentada si aparece.
- Migración aplicable y reversible.

## Riesgos y limitaciones

- SQLite no representa el comportamiento de PostgreSQL.
- Las pruebas no sustituyen una revisión de seguridad externa.
- La ausencia de Docker impide validar integración con servicios.
- La API no es apta para producción.
- Las pruebas no miden rendimiento; solo confirman bajo consumo y alcance acotado.
