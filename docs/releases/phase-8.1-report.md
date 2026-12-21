# Fase 8.1 — Integración local del motor de respaldos

- Fecha: 2026-12-09
- Repositorio: `/ruta/al/proyecto/backup-sentinel`
- Rama: `main`
- Estado: **PASS técnico; operación one-shot ejecutada; smoke manual 7.3.3
  pendiente**
- Restricción: `RESOURCE-HOLD` activo
- Commit: no creado en esta fase
- Push/remotos: no ejecutados

## 1. Resumen ejecutivo

Fase 8.1 queda implementada y demostrada con un flujo físico pequeño, aislado y
verificable de archivos. El flujo:

- Lee un fixture local de 5 archivos y 443 bytes.
- Construye un TAR.GZ real de 615 bytes.
- Genera un manifiesto externo y `checksums.sha256`.
- Verifica miembros, tamaños, hashes, alcance y extracción.
- Publica el artefacto de forma atómica.
- Re-verifica el artefacto publicado.
- Registra trabajo, cola, artefacto, almacenamiento y auditoría en una SQLite
  exclusiva.
- Devuelve el mismo artefacto si se repite la clave de ejecución.

No se habilitó `REAL`, no se usó Docker, MariaDB, NEUBOX, cloud, datos
empresariales ni restauración real. La UI conserva su diseño; solo se añadió el
reconocimiento de los nuevos valores `LOCAL_LAB` y `NOT_ENCRYPTED`.

## 2. Cambios de implementación

### Backend

- `backend/app/models/enums.py`: `ExecutionMode.LOCAL_LAB` y
  `EncryptionStatus.NOT_ENCRYPTED`.
- `backend/app/core/state_machine.py`: `LOCAL_LAB_JOB_TRANSITIONS` sin etapa de
  cifrado ficticia.
- `backend/app/services/simulation.py`: transiciones y finalización
  conscientes de `LOCAL_LAB`.
- `backend/app/services/queue.py`: `enqueue()` acepta `backup_job_id`,
  `is_simulated` y `real_operations_blocked`, con defaults seguros.
- `backend/app/lab/workspace.py`: workspace, límites, fixture, lock y rutas
  seguras.
- `backend/app/lab/archive.py`: TAR.GZ determinista, manifiesto, checksums,
  verificación y anti-tamper.
- `backend/app/lab/worker.py`: bootstrap aislado, solicitud idempotente, cola,
  publicación, catálogo, auditoría, fallo controlado y re-verificación.
- `backend/app/lab/cli.py`, `__init__.py` y `__main__.py`: interfaz
  `prepare/run/status/verify` sin servidor HTTP.
- `backend/tests/test_phase81_local_lab.py`: cinco pruebas focalizadas.

### Frontend

- `frontend/src/types/api.ts`: `LOCAL_LAB` y `NOT_ENCRYPTED` en los contratos.
- `frontend/src/lib/status.ts`: etiquetas y tono para laboratorio local.
- Vistas de trabajos y restauraciones: etiqueta de modo genérica y tono de
  peligro reservado a `REAL`.

No se modificó el diseño visual, la paleta, la tipografía, la distribución ni
los componentes existentes.

### Datos y migraciones

No se creó una migración. Los enums usan `native_enum=False`; SQLite almacena
cadenas y la base aislada se crea con `Base.metadata.create_all`. Las
migraciones existentes permanecen intactas.

## 3. Demostración

Comando autorizado:

```bash
.lab/venv/bin/python -m backend.app.lab.cli run --key phase81-demo-001 --authorized
```

Resultado:

- `backup_id`: `3b03b1ff-6118-4349-83a4-0e9a47fd32ef`
- `job_id`: `2a93f480-024a-4279-aabb-24fc4fa12258`
- Archivo: 615 bytes
- SHA-256: `99d5523422ce3c56cb405badd19cb19a48ec3b86e61aeebee46c87ae264cd5f9`
- Manifiesto: 2607 bytes, SHA-256
  `754839e32c1e6842346c8a277f41fc6dfc1e57dc6899a0cb2e8fe15d5ad1bb6c`
- 5 archivos y 5 directorios verificados
- Restauración de verificación: `PASSED`
- Estado final: `COMPLETED`; re-verificación `VERIFIED`
- Segunda ejecución con la misma clave: idempotente
- SQLite: `integrity_check=ok`, sin violaciones de clave foránea
- Auditoría: 5 eventos de laboratorio
- Preview: no utilizado

La evidencia se conserva en `.lab/phase81/`, que está ignorado por Git. No se
añadieron bases, archivos comprimidos ni secretos al repositorio.

## 4. Validación

| Validación | Resultado |
|---|---|
| Pruebas nuevas Fase 8.1 | 5 passed |
| Suite backend | 125 passed |
| Suite frontend | 59 passed |
| Ruff | PASS |
| ESLint | PASS |
| TypeScript | PASS |
| Build Vite | PASS |

El detalle está en `docs/testing/phase-8.1-test-report.md`.

## 5. Seguridad y límites

- El hold se respeta; `run` exige `--authorized`.
- El laboratorio está aislado de `.lab/preview`.
- No se aceptan symlinks, archivos especiales, rutas absolutas ni `..`.
- Límites de 10 MiB, 100 archivos, 64 MiB y 60 segundos.
- Un solo lock de ejecución.
- Sin cifrado: el manifiesto declara `NOT_ENCRYPTED`.
- Sin restauración real: el artefacto no es recuperable por el flujo real.
- Sin red, Docker, MariaDB, NEUBOX ni almacenamiento externo.
- Un fallo no sustituye un artefacto válido ni se reintenta automáticamente.

## 6. Pendientes y riesgos

- El smoke manual 7.3.3 sigue pendiente; no se declara cierre manual global.
- La suite completa de raíz no se repitió en esta ventana; la línea base es
  195 passed / 8 skipped.
- El adaptador es local y no demuestra compatibilidad con el motor empresarial,
  MariaDB, Docker, cifrado, retención, replicación o restauración real.
- El TAR.GZ no es un formato de producción.
- No se creó commit ni push; el árbol de trabajo contiene los cambios de Fase
  8.1 sin publicar.
- Los artefactos no ignorados preexistentes `typescript` y
  `frontend/tsconfig.tsbuildinfo` no forman parte de esta fase y no se tocaron.

## 7. Veredicto y siguiente paso

Fase 8.1 cumple el objetivo técnico: el motor existente se integra con el
catálogo administrativo mediante un flujo físico local verificable, con
idempotencia, auditoría y evidencia reproducible, sin habilitar operaciones
reales.

No se inicia Fase 8.2. Cualquier avance requiere nueva autorización, ventana de
recursos y una revisión de alcance.
