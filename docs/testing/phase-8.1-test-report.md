# Fase 8.1 — Informe de pruebas

- Fecha de ejecución: 2026-12-09
- Repositorio: `/ruta/al/proyecto/backup-sentinel`
- Rama: `main`
- Entorno: WSL2 Ubuntu 24.04, Python 3.12.3, SQLAlchemy 2.1.10,
  FastAPI 0.165.1, Pydantic 2.14.4, Ruff 0.17.6, pytest 9.2.0
- Node para frontend: v26.13.0 mediante `nvm`; npm 11.20.0
- Restricción vigente: `RESOURCE-HOLD` activo; ejecución física autorizada y
  one-shot
- Estado global: **PASS técnico de Fase 8.1; smoke manual 7.3.3 PENDIENTE**

## 1. Alcance ejecutado

Se validaron:

- El adaptador `LOCAL_LAB`, sus límites, rutas y hold.
- La creación y verificación de TAR.GZ y manifiesto.
- La publicación atómica y la re-verificación del artefacto.
- La idempotencia de la solicitud.
- La integración con cola, trabajos, catálogo y auditoría.
- Las regresiones del backend y del frontend afectadas por los nuevos valores
  de enum.
- La compilación y el build del frontend.
- Una demostración física pequeña bajo autorización explícita.

No se ejecutaron Docker, MariaDB, PostgreSQL, NEUBOX, restauraciones reales ni
servicios persistentes. No se repitió la suite completa de raíz de fases
anteriores.

## 2. Pruebas automatizadas

| Comando | Resultado |
|---|---|
| `.lab/venv/bin/ruff check backend/app/lab backend/tests/test_phase81_local_lab.py` | PASS |
| `.lab/venv/bin/ruff check` sobre los módulos backend modificados | PASS |
| `.lab/venv/bin/python -m compileall -q backend/app/lab ...` | PASS |
| `pytest backend/tests/test_phase81_local_lab.py -q` | 5 passed |
| `pytest backend/tests -q` | 125 passed, 1 warning |
| `npm run lint` | PASS |
| `npm run typecheck` | PASS |
| `npm test -- --run` | 59 passed en 9 archivos |
| `npm run build` | PASS |

La advertencia de pytest es la deprecación existente de
`starlette.testclient` con `httpx`; no es un fallo de esta fase.

La suite de backend pasó de 120 a 125 pruebas por las cinco pruebas nuevas de
Fase 8.1. No se observaron regresiones en las suites existentes. Los ocho IDs
omitidos documentados en la línea base de Fase 7.4 no se repitieron en esta
ventana.

## 3. Cobertura nueva

`backend/tests/test_phase81_local_lab.py` cubre:

1. Flujo completo con 5 archivos, 443 bytes, archivo y manifiesto verificados,
   estado `COMPLETED`, artefacto `LOCAL_LAB`/`NOT_ENCRYPTED` y auditoría.
2. Rechazo por `hold_active` sin autorización, sin crear la base.
3. Rechazo de symlinks en el origen.
4. Límite de 100 archivos y límite de 10 MiB.
5. Detección de manipulación del archivo publicado mediante SHA-256.

## 4. Demostración física

Comandos ejecutados:

```bash
.lab/venv/bin/python -m backend.app.lab.cli prepare
.lab/venv/bin/python -m backend.app.lab.cli run --key phase81-demo-001 --authorized
.lab/venv/bin/python -m backend.app.lab.cli verify --backup-id 3b03b1ff-6118-4349-83a4-0e9a47fd32ef
.lab/venv/bin/python -m backend.app.lab.cli status
```

Evidencia principal:

| Dato | Valor |
|---|---|
| `backup_id` / `artifact_id` | `3b03b1ff-6118-4349-83a4-0e9a47fd32ef` |
| `job_id` | `2a93f480-024a-4279-aabb-24fc4fa12258` |
| `queue_item_id` | `62b24506-2aad-4ab8-9413-6ffba03db860` |
| `system_id` | `ddbe4b59-9296-4623-9b6b-79a37f67194a` |
| Archivo | `repository/2026/12/09/3b03b1ff-6118-4349-83a4-0e9a47fd32ef/files.tar.gz` |
| Tamaño del archivo | 615 bytes |
| SHA-256 del archivo | `99d5523422ce3c56cb405badd19cb19a48ec3b86e61aeebee46c87ae264cd5f9` |
| Manifiesto | `repository/2026/12/09/3b03b1ff-6118-4349-83a4-0e9a47fd32ef/manifest.json` |
| SHA-256 del manifiesto | `754839e32c1e6842346c8a277f41fc6dfc1e57dc6899a0cb2e8fe15d5ad1bb6c` |
| Archivos comparados | 5 |
| Directorios comparados | 5 |
| Verificación de restauración | `PASSED` |
| Cifrado | `NOT_ENCRYPTED` |
| Estado final | `COMPLETED` |
| Re-verificación | `VERIFIED` |
| Segunda ejecución misma clave | `idempotent: true` |

Comprobaciones de integridad:

- `sha256sum` del archivo y del manifiesto coincide con `checksums.sha256`.
- `tar -tzvf` muestra 5 directorios y 5 archivos, sin enlaces ni entradas
  especiales.
- `verification/<backup_id>` contiene los mismos 5 archivos y directorios.
- `state/admin.sqlite3`: `integrity_check=ok` y `foreign_key_check=[]`.
- `backup_jobs`: 1 trabajo `COMPLETED`, `execution_mode=LOCAL_LAB`,
  `attempts=1`.
- `job_queue_items`: 1 elemento `COMPLETED`, `is_simulated=0`,
  `real_operations_blocked=1`.
- `backup_artifacts`: 1 artefacto `LOCAL_LAB`, `NOT_ENCRYPTED`, autenticidad,
  verificación y catálogo en `VERIFIED`, recuperación `NOT_REQUESTED`.
- `audit_events`: 5 eventos (`requested`, `started`, `published`, `verified`,
  `completed`), todos con `request_id=lab:phase81-demo-001`.
- `storage_locations`: modo `LOCAL_LAB`, capacidad total 67108864 bytes,
  disponible > 66 MiB, estado `AVAILABLE`.
- El árbol `.lab/phase81` usa directorios `0700`, archivos `0600` y la base
  SQLite `0600`.
- `.lab/preview/admin.sqlite3` no se utilizó en esta fase.

## 5. Pruebas no ejecutadas

- `pytest -q` completo desde la raíz del repositorio. La línea base previa es
  195 passed / 8 skipped; no se repitió por la restricción de recursos.
- Migraciones Alembic nuevas: no se añadieron; no hay cambio de esquema.
- Docker, MariaDB, PostgreSQL, FTPS, NEUBOX y almacenamiento externo.
- Restauración real, cifrado, retención y replicación.
- Smoke manual 7.3.3: sigue sin confirmación humana.

## 6. Veredicto

La implementación de Fase 8.1 y su demostración física local pasan las
validaciones automáticas y de integridad registradas. El flujo es seguro dentro
de sus límites: no toca producción, no usa datos reales, no cifra ni restaura,
y mantiene `REAL` bloqueado.

La Fase 8.1 no se declara cerrada manualmente mientras el smoke de 7.3.3 siga
pendiente. No se inicia Fase 8.2.
