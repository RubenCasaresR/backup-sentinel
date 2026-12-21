# Integración del motor de respaldos con la plataforma administrativa

- Fase: 8.1
- Fecha: 2026-12-09
- Estado: implementación local aislada completada; `REAL` sigue bloqueado
- Referencia: `backend/app/lab/`, `backend/app/models/enums.py`, `backend/app/core/state_machine.py`

## 1. Objetivo

Demostrar que los conceptos del motor de respaldos existente pueden integrarse
con el catálogo administrativo mediante un flujo físico pequeño, verificable y
aislado, sin conectar el motor empresarial completo, sin usar MariaDB y sin
habilitar operaciones reales.

La integración no crea un segundo producto ni duplica las entidades
administrativas. Reutiliza `BackupJob`, `JobQueueItem`, `BackupArtifact`,
`StorageLocation`, auditoría, cola y máquina de estados. El nuevo adaptador vive
en `backend/app/lab/` y se ejecuta únicamente desde su CLI.

## 2. Límites de confianza

| Elemento | Decisión |
|---|---|
| Modo de ejecución | `LOCAL_LAB` |
| Cifrado | No aplicado; `EncryptionStatus.NOT_ENCRYPTED` |
| Base de datos | SQLite privada en `.lab/phase81/state/admin.sqlite3` |
| Origen | Fixture local de 5 archivos, 443 bytes |
| Destino | `.lab/phase81/repository/<YYYY/MM/DD>/<backup_id>/` |
| Red | No se abre ninguna conexión |
| Docker / MariaDB / NEUBOX | No se utilizan |
| Modo `REAL` | Continúa bloqueado por configuración y por la cola |
| Restauración real | No se habilita; el artefacto no es recuperable por el flujo real |
| UI | Sin cambios de diseño; solo se reconocen los nuevos valores de estado |

El hold de recursos `.lab/phase21/RESOURCE-HOLD` se respeta. La CLI exige el
argumento explícito `--authorized` para ejecutar mientras el hold esté activo.

## 3. Componentes

### `backend/app/lab/workspace.py`

Responsable del espacio aislado, límites y validación de rutas:

- Raíz por defecto `.lab/phase81`, con subdirectorios `source`, `staging`,
  `repository`, `reports`, `logs`, `state` y `verification`.
- Rechazo de symlinks, archivos especiales, rutas absolutas, `..` y saltos de
  directorio.
- Límites: 10 MiB de origen, 100 archivos, 64 MiB totales del laboratorio y
  60 segundos por operación.
- Un único lock `fcntl` en `state/lab.lock`.
- `RESOURCE-HOLD` activo sin autorización explícita produce `hold_active`.
- El workspace de preview (`.lab/preview`) está prohibido.

### `backend/app/lab/archive.py`

Construye y verifica el respaldo físico:

- TAR.GZ determinista, con rutas relativas, UID/GID 0 y metadatos controlados.
- Manifiesto externo con identidad, modo, lista de archivos, SHA-256, tamaños,
  límites, estado de cifrado y resultado de verificación.
- `checksums.sha256` para el archivo y el manifiesto.
- Verificación de miembros, enlaces, permisos especiales, duplicados, tamaños,
  hashes y alcance exacto.
- Extracción de verificación en `verification/<backup_id>` y comprobación de
  cada archivo extraído.
- Verificación del artefacto ya publicado contra el manifiesto y el catálogo.

### `backend/app/lab/worker.py`

Orquesta una ejecución one-shot:

1. Abre o crea la base aislada y sus registros de laboratorio.
2. Crea o reutiliza una solicitud idempotente con clave
   `local-lab:phase81:<run_key>`.
3. Reclama un único elemento de cola con concurrencia 1.
4. Ejecuta las transiciones `RUNNING -> TRANSFERRING -> VERIFYING -> COMPLETED`.
5. Construye el archivo y su manifiesto en `staging`.
6. Verifica antes de publicar.
7. Publica de forma atómica en `repository`.
8. Re-verifica el artefacto publicado.
9. Registra el artefacto y completa la cola en una transacción.
10. Escribe auditoría y un informe en `reports/<backup_id>.json`.

Una segunda ejecución con la misma clave devuelve el resultado ya completado con
`idempotent: true`; no crea otro artefacto.

### `backend/app/lab/cli.py`

Interfaz sin servidor HTTP:

```bash
.lab/venv/bin/python -m backend.app.lab.cli prepare
.lab/venv/bin/python -m backend.app.lab.cli run --key phase81-demo-001 --authorized
.lab/venv/bin/python -m backend.app.lab.cli status
.lab/venv/bin/python -m backend.app.lab.cli verify --backup-id <uuid>
```

`prepare`, `status` y `verify` no realizan un respaldo nuevo. `run` es la única
operación física y exige autorización cuando el hold está activo.

## 4. Integración con la máquina de estados

Se añadió `ExecutionMode.LOCAL_LAB` y un mapa específico
`LOCAL_LAB_JOB_TRANSITIONS`. El flujo de laboratorio no pasa por `ENCRYPTING`
porque no cifra archivos y no debe simular esa etapa. El flujo conserva las
validaciones de autenticidad y verificación, y solo permite completar con
`NOT_ENCRYPTED` cuando tanto el trabajo como el artefacto son `LOCAL_LAB`.

El artefacto se registra con:

- `execution_mode = LOCAL_LAB`
- `encryption_status = NOT_ENCRYPTED`
- `authenticity_status = VERIFIED`
- `verification_status = VERIFIED`
- `catalog_status = VERIFIED`
- `recovery_status = NOT_REQUESTED`
- `physical_expected = true`
- `manifest_version = 8.1`
- `key_id = local-lab-no-encryption`

La restauración real sigue requiriendo un artefacto cifrado, por lo que estos
artefactos no habilitan recuperación empresarial.

## 5. Cola y seguridad de operaciones

`JobQueueService.enqueue()` conserva sus valores seguros por defecto:
`is_simulated=True` y `real_operations_blocked=True`. El laboratorio usa una
solicitud explícita con:

- `is_simulated=False`, porque la escritura física sí ocurre.
- `real_operations_blocked=True`, porque sigue siendo un laboratorio y no una
  operación de producción.
- `backup_job_id` enlazado al trabajo administrativo.
- `max_attempts=1`, sin reintentos automáticos.

El worker valida esos campos antes de reutilizar una solicitud. Un elemento que
no sea `BACKUP_FILES`, que no declare `LOCAL_LAB` o que no mantenga bloqueadas
las operaciones reales se rechaza.

## 6. Errores y evidencia

Los fallos se registran en:

- `reports/failed-<backup_id>.json`
- un evento de auditoría `lab.backup.failed`
- el estado del trabajo y de la cola cuando ya existe una solicitud

La evidencia buena se escribe después de la publicación y la verificación. El
informe se actualiza a `COMPLETED` solo después del registro en SQLite. Un fallo
posterior a la publicación no sustituye el artefacto ya verificado.

## 7. Migraciones

No se añadió una migración para `LOCAL_LAB` ni `NOT_ENCRYPTED`. Los enums de
SQLAlchemy usan `native_enum=False`; SQLite almacena cadenas y no impone una
restricción de valores. La base aislada se crea con `Base.metadata.create_all`.
Las migraciones existentes no se modificaron.

## 8. Limitaciones deliberadas

- No hay endpoint HTTP para `LOCAL_LAB`; el flujo es CLI one-shot.
- No hay cifrado, firma criptográfica, retención, replicación ni restauración
  real en este flujo.
- El TAR.GZ no es un formato de producción ni reemplaza al motor empresarial.
- La integración demuestra persistencia, cola, catálogo, auditoría y
  verificación; no demuestra compatibilidad con MariaDB, Docker o NEUBOX.
- El smoke manual pendiente de 7.3.3 no se resuelve con esta fase.

## 9. Relación con fases posteriores

Fase 8.1 termina con un adaptador local demostrable y aislado. Cualquier
integración con el motor completo, cifrado, restauración real, MariaDB o
producción requiere una fase posterior, autorización expresa y una revisión de
seguridad independiente. No se inicia Fase 8.2 en este trabajo.
