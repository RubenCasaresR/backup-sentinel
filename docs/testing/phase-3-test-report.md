# Informe de pruebas — Fase 3

## Resultado

- Fecha de ejecución: 2026-12-07.
- Comando: `.lab/venv/bin/pytest backend/tests -q`
- Resultado: **20 passed, 1 warning in 9.39s**.
- Fallos: 0.
- Advertencia: `StarletteDeprecationWarning` de FastAPI TestClient sobre el uso de `httpx`; no afecta a la API ni a las pruebas.
- Docker: no invocado.
- PostgreSQL: no ejecutado.
- Servidor persistente/puertos: no iniciados.
- Red externa: no utilizada.

## Lint y compilación

`.lab/venv/bin/ruff check backend`: **All checks passed**.

`.lab/venv/bin/python -m compileall -q backend`: sin errores.

`.lab/venv/bin/python -c "from backend.app.main import app; ..."`: la app importa y OpenAPI expone 22 rutas.

## Evidencia por caso

| # | Prueba | Resultado | Observación |
|---|---|---|---|
| 1 | Health/OpenAPI/headers | PASS | Modo simulado y cabeceras |
| 2 | Auth fail closed | PASS | 503 con auth habilitada |
| 3 | Credenciales write-only | PASS | Sin fuga en respuesta/auditoría |
| 4 | Cuentas | PASS | CRUD, duplicados y validación |
| 5 | Sistemas | PASS | Duplicados, paths y dominios |
| 6 | Políticas | PASS | Ventana, duplicado y sistema disabled |
| 7 | Input hardening | PASS | Inyección sin efecto, control chars, paths |
| 8 | Error envelope | PASS | 404/422, request ID |
| 9 | Paginación | PASS | Límites, búsqueda y sort |
| 10 | Catálogos | PASS | Agentes/backups/storage/alertas |
| 11 | Job success | PASS | Artefacto verificado enlazado |
| 12 | Job failure/incomplete/blocked | PASS | Estados y recuperación |
| 13 | Invariante de completado | PASS | Sin artefacto no hay COMPLETED |
| 14 | Restauración | PASS | Éxito, fallo y guardia |
| 15 | Modo real | PASS | 403 y adaptadores REAL bloqueados |
| 16 | Dashboard | PASS | Marcadores simulados y demo/real |
| 17 | Demo seed | PASS | Idempotente, ficticio, sin binarios |
| 18 | Auditoría | PASS | Append-only y request ID |
| 19 | Adaptadores simulados | PASS | Deterministas y locales |
| 20 | Migración | PASS | Upgrade, check y downgrade |

## Smoke test CLI

Con base temporal:

- `init`: `initialized sqlite administrative schema`.
- `seed-demo`: 3 cuentas, 5 sistemas, 3 agentes, 5 políticas, 5 jobs, 4 artefactos, 2 ubicaciones, 3 alertas, 3 restauraciones, 3 eventos de auditoría.
- `status`: `{'database': 'sqlite', 'mode': 'SIMULATED', 'real_operations_enabled': False, ...}`.

La base temporal se eliminó después. No se modificó la BD administrativa de desarrollo ni las bases del receptor.

## Limitaciones

- SQLite únicamente; PostgreSQL no probado.
- Sin pruebas Docker de integración.
- Sin pruebas reales de FTPS/SFTP/SSH/DB.
- Sin benchmark ni concurrencia.
- Sin revisión de seguridad externa.
- La API no es apta para producción.

## Conclusión

Las 20 pruebas definidas para Fase 3 pasan, el lint está limpio y la migración es reversible en SQLite. El resultado es **PASS técnico de desarrollo ligero**, no una aprobación de producción.
