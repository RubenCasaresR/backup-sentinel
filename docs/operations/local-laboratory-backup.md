# Operación del laboratorio local de respaldos

- Fase: 8.1
- Fecha: 2026-12-09
- Ámbito: `.lab/phase81/`
- Modo: `LOCAL_LAB`, sin cifrado y sin operaciones reales de producción

## 1. Propósito

Ejecutar un respaldo físico pequeño de archivos, verificar su contenido y
registrarlo en una base administrativa aislada sin servicios persistentes, sin
Docker, sin MariaDB, sin NEUBOX y sin tocar la base de preview.

La operación es one-shot. No crea un daemon ni un endpoint. La única operación
que escribe un respaldo es `run`.

## 2. Requisitos

- Repositorio en `/ruta/al/proyecto/backup-sentinel`.
- Entorno virtual `.lab/venv` con las dependencias del backend.
- `RESOURCE-HOLD` en `.lab/phase21/RESOURCE-HOLD`.
- Autorización explícita para una ejecución pequeña bajo el hold.
- No ejecutar en paralelo con el preview ni con otras pruebas que usen `.lab`.
- No usar `.lab/preview/admin.sqlite3` como base del laboratorio.

## 3. Rutas y límites

| Ruta | Uso |
|---|---|
| `.lab/phase81/source/` | Fixture local de entrada |
| `.lab/phase81/staging/` | Construcción temporal |
| `.lab/phase81/repository/` | Artefactos publicados |
| `.lab/phase81/verification/` | Extracción de verificación |
| `.lab/phase81/reports/` | Informes por respaldo o fallo |
| `.lab/phase81/logs/` | Reservado para evidencia local |
| `.lab/phase81/state/admin.sqlite3` | Catálogo SQLite aislado |
| `.lab/phase81/state/lab.lock` | Lock de ejecución única |

Límites:

- 10 MiB de origen por ejecución.
- 100 archivos.
- 64 MiB totales del laboratorio.
- 60 segundos por operación.
- Una ejecución simultánea.

Todo el árbol se crea con permisos `0700` para directorios y `0600` para
archivos. El respaldo no se cifra; el manifiesto declara explícitamente
`encryption.applied=false`, `algorithm=NONE` y `key_id=null`.

## 4. Comandos

Ejecutar desde la raíz del repositorio:

```bash
.lab/venv/bin/python -m backend.app.lab.cli status
.lab/venv/bin/python -m backend.app.lab.cli prepare
.lab/venv/bin/python -m backend.app.lab.cli run --key phase81-demo-001 --authorized
.lab/venv/bin/python -m backend.app.lab.cli verify --backup-id <uuid>
```

`status` es de solo lectura para el catálogo, aunque crea la estructura vacía si
no existe. `prepare` crea el fixture y la base; no respalda. `run` crea el
archivo, lo verifica, lo publica y lo registra. `verify` vuelve a comprobar el
último artefacto o el indicado por `--backup-id`.

El argumento `--authorized` es obligatorio mientras el hold exista. Sin él, la
CLI responde con código de error `hold_active` y no abre la base ni escribe un
archivo.

## 5. Resultado esperado de una ejecución correcta

El JSON de `run` debe incluir, como mínimo:

```json
{
  "status": "COMPLETED",
  "mode": "LOCAL_LAB",
  "encryption": "NOT_ENCRYPTED",
  "idempotent": false,
  "backup_id": "<uuid>",
  "job_id": "<uuid>",
  "queue_item_id": "<uuid>",
  "verification": {
    "passed": true,
    "files_compared": 5,
    "restore_test": "PASSED"
  }
}
```

La segunda ejecución con la misma clave debe devolver `idempotent: true` y el
mismo `backup_id`.

## 6. Verificación manual

1. Confirmar que el JSON declara `COMPLETED` y `NOT_ENCRYPTED`.
2. Confirmar que el archivo y el manifiesto existen bajo el `backup_id`.
3. Comprobar el manifiesto:

```bash
cd .lab/phase81/repository/<YYYY/MM/DD>/<backup_id>
sha256sum files.tar.gz manifest.json
cat checksums.sha256
cat manifest.json
```

4. Confirmar que `sha256sum` coincide con el manifiesto y con
   `checksums.sha256`.
5. Confirmar que `verification/<backup_id>` contiene la misma estructura y los
   mismos bytes que el origen.
6. Ejecutar `verify --backup-id <uuid>` y confirmar `status: VERIFIED`.
7. Consultar el catálogo aislado si se necesita evidencia de estado:

```bash
.lab/venv/bin/python - <<'PY'
import sqlite3
con = sqlite3.connect('.lab/phase81/state/admin.sqlite3')
print(con.execute('pragma integrity_check').fetchone())
print(con.execute('pragma foreign_key_check').fetchall())
print(con.execute('select action from audit_events order by rowid').fetchall())
PY
```

## 7. Idempotencia y fallos

- La clave de ejecución debe cumplir `[A-Za-z0-9][A-Za-z0-9._-]{0,79}`.
- Una solicitud completada con la misma clave devuelve el artefacto existente.
- Un fallo deja un informe `reports/failed-*.json` y un evento
  `lab.backup.failed` cuando ya existe una solicitud.
- Una solicitud fallida no se reintenta automáticamente; requiere una clave
  nueva y una nueva autorización.
- Un fallo de verificación no registra el artefacto como completado.
- No se debe editar el archivo publicado para "corregirlo"; la verificación
  posterior fallará y la evidencia debe conservarse.

## 8. Separación del preview

La base de preview `.lab/preview/admin.sqlite3` está fuera del laboratorio y no
se usa en ningún comando de esta guía. El laboratorio tampoco levanta FastAPI ni
Vite, no abre puertos y no modifica el frontend desplegado.

## 9. Limpieza y conservación

No borrar el hold, la base aislada, los artefactos ni los informes durante una
revisión. La evidencia de Fase 8.1 se conserva para auditoría y para el informe
de pruebas. Cualquier limpieza requiere autorización expresa y no forma parte de
esta fase.

## 10. Advertencias

- El respaldo no está cifrado y no debe usarse con datos reales.
- El TAR.GZ es una demostración de integración, no una copia de producción.
- No se realizan restauraciones reales.
- No se habilita `REAL` ni se conecta a MariaDB, Docker, NEUBOX o destinos
  externos.
- El smoke manual de 7.3.3 sigue pendiente y no se cubre con esta operación.
