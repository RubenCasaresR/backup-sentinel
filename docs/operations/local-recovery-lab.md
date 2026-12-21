# Laboratorio de recuperación física — Fase 9.1

- Fecha: 2026-12-10
- Ámbito: `LOCAL_LAB` aislado
- Estado: **PASS técnico local**; no es un procedimiento de producción
- Dependencia: `RESOURCE-HOLD` activo

## 1. Antes de empezar

Este procedimiento recupera archivos desde una copia de un artefacto cifrado de
Fase 8.3. No contacta al sistema de origen, no usa FTPS de origen, no restaura
MariaDB y no debe ejecutarse contra datos reales.

Requisitos:

- Autorización explícita del usuario para una operación puntual.
- Hold activo: no retirar `.lab/phase21/RESOURCE-HOLD` para esta práctica.
- Entorno virtual `.lab/venv` y dependencias ya instaladas.
- Artefacto 8.3 intacto y su SHA-256 confiado.
- Espacio libre suficiente para la copia y el staging.
- Ningún servicio persistente, daemon, benchmark o carga paralela.
- No ejecutar `git add`, `git commit` ni `git push` como parte del laboratorio.

Variables de referencia:

```bash
ROOT=.lab/phase91
SOURCE=.lab/phase83
ARTIFACT=3c9f0bc5-76dd-4800-81a1-4e0fbd6e09d4
SHA=5fb09acd9f49495d85308bb20a3978e232832ea24e92b697b600f423cfe2e003
```

## 2. Comprobar el hold y el estado del repositorio

```bash
cat .lab/phase21/RESOURCE-HOLD
git status --short
ss -ltnp 2>/dev/null | grep -E ':8000|:5173|:3306|:5432' || true
```

El hold debe seguir presente. Si no hay autorización expresa, detenerse. La
operación física debe ser una sola ejecución supervisada, no un proceso en
segundo plano.

## 3. Preparar el workspace

```bash
.lab/venv/bin/python -m backend.app.lab.phase91 --root "$ROOT" prepare \
  --source-root "$SOURCE" \
  --artifact-id "$ARTIFACT" \
  --expected-sha256 "$SHA" \
  --authorized
```

La preparación copia la evidencia cifrada, la confianza pública y la identidad
receptora. No copia la clave privada de firma del origen. El resultado debe
indicar `status: PREPARED`, `source_agent_version: 8.3`, `hold_active: true` y
`private_origin_key_present: false`.

Verificar el catálogo:

```bash
.lab/venv/bin/python -m backend.app.lab.phase91 --root "$ROOT" artifacts
```

Debe aparecer el artefacto con `eligible_for_local_recovery: true`,
`authenticity_status: VERIFIED` y `recovery_status: NOT_REQUESTED`.

## 4. Crear la solicitud

El destino debe ser exactamente `restore/<un-nombre>`. No se permite anidar ni
salir de `restore/`.

```bash
REQUEST_JSON=$(.lab/venv/bin/python -m backend.app.lab.phase91 --root "$ROOT" request \
  --artifact-id "$ARTIFACT" \
  --destination restore/official-phase91 \
  --authorized)
printf '%s\n' "$REQUEST_JSON"
REQUEST_ID=$(printf '%s' "$REQUEST_JSON" | .lab/venv/bin/python -c 'import json,sys; print(json.load(sys.stdin)["id"])')
```

Guardar el UUID de la solicitud. Si el destino ya existe, elegir otro; no borrar
ni reutilizar un destino fallido.

## 5. Ejecutar la recuperación

```bash
.lab/venv/bin/python -m backend.app.lab.phase91 --root "$ROOT" execute \
  --request-id "$REQUEST_ID" \
  --authorized
```

El resultado esperado es `status: COMPLETED`, `verification: VERIFIED`,
`files_restored: 5` y `bytes_restored: 443` para el artefacto oficial de la
demostración. Un fallo devuelve código de salida 1 y un reporte `FAILED`; no se
debe declarar éxito parcial.

## 6. Verificar, reportar y reconciliar

```bash
.lab/venv/bin/python -m backend.app.lab.phase91 --root "$ROOT" verify \
  --request-id "$REQUEST_ID"
.lab/venv/bin/python -m backend.app.lab.phase91 --root "$ROOT" report \
  --request-id "$REQUEST_ID"
.lab/venv/bin/python -m backend.app.lab.phase91 --root "$ROOT" status
.lab/venv/bin/python -m backend.app.lab.phase91 --root "$ROOT" inspect
.lab/venv/bin/python -m backend.app.lab.phase91 --root "$ROOT" reconcile
```

Resultados de referencia para la demo oficial:

- `verify`: `status: PASS`.
- `report`: `status: COMPLETED`, `application_recovery: NOT_CLAIMED`.
- `status`: una solicitud completada, cero fallidas, cero atascadas.
- `inspect`: sin solicitudes interrumpidas.
- `reconcile`: `status: RECONCILED`, `mutated: false`.

Comprobar el árbol publicado y sus permisos:

```bash
find "$ROOT/restored/restore/official-phase91" -type f \
  -printf '%P %m %s\n' -exec sha256sum {} \; | sort
find "$ROOT/restored/restore/official-phase91" -type d \
  -printf '%P %m\n' | sort
```

Los archivos deben tener modo `0600` y los directorios modo `0700`.

## 7. Comprobar independencia del origen

Antes de preparar, calcular un digest del árbol fuente:

```bash
.lab/venv/bin/python - <<'PY'
import hashlib
from pathlib import Path
root = Path('.lab/phase83')
digest = hashlib.sha256()
count = 0
for path in sorted(root.rglob('*')):
    if path.is_symlink() or not path.is_file():
        continue
    digest.update(path.relative_to(root).as_posix().encode())
    digest.update(path.read_bytes())
    count += 1
print(f'source_files={count} source_tree_sha256={digest.hexdigest()}')
PY
```

Repetir después de la recuperación. El valor debe ser idéntico. La evidencia
oficial debe conservar el mismo digest y no debe modificarse.

## 8. Prueba negativa segura

La prueba negativa se hace en un workspace separado para no contaminar la
evidencia oficial.

```bash
NEG=.lab/phase91-negative
.lab/venv/bin/python -m backend.app.lab.phase91 --root "$NEG" prepare \
  --source-root "$SOURCE" \
  --artifact-id "$ARTIFACT" \
  --expected-sha256 "$SHA" \
  --authorized
```

Alterar únicamente la copia, nunca el original:

```bash
.lab/venv/bin/python - <<'PY'
from pathlib import Path
payload = Path('.lab/phase91-negative/repository/3c9f0bc5-76dd-4800-81a1-4e0fbd6e09d4/payload.age')
data = bytearray(payload.read_bytes())
data[64] ^= 1
payload.write_bytes(data)
print('negative_payload_altered=true')
PY
```

Crear la solicitud y ejecutar:

```bash
NEG_JSON=$(.lab/venv/bin/python -m backend.app.lab.phase91 --root "$NEG" request \
  --artifact-id "$ARTIFACT" \
  --destination restore/altered-copy \
  --authorized)
NEG_ID=$(printf '%s' "$NEG_JSON" | .lab/venv/bin/python -c 'import json,sys; print(json.load(sys.stdin)["id"])')
.lab/venv/bin/python -m backend.app.lab.phase91 --root "$NEG" execute \
  --request-id "$NEG_ID" \
  --authorized || true
.lab/venv/bin/python -m backend.app.lab.phase91 --root "$NEG" report \
  --request-id "$NEG_ID"
test ! -e "$NEG/restored/restore/altered-copy" && echo sin_destino_publicado
```

Resultado esperado: `status: FAILED`, `failure_code:
ciphertext_checksum_mismatch`, `destination_published: false` y ausencia del
destino final. El código de salida de `execute` es 1; eso es el comportamiento
correcto de un fallo.

## 9. Reconciliación e interrupciones

`inspect` es de sólo lectura y muestra checkpoints y reportes interrumpidos.
`reconcile` no modifica la base ni los archivos; devuelve `RECONCILED` o
`ATTENTION` con detalles.

Reglas:

- No editar a mano SQLite, reportes o checkpoints.
- No reanudar una solicitud `RUNNING` obsoleta con el mismo registro.
- Crear una solicitud nueva y un destino nuevo.
- No borrar staging, reportes, destinos ni evidencia original.
- Si hay un fallo posterior a la publicación, conservar el destino y revisar el
  reporte; no asumir que el resultado es válido sólo porque existe el árbol.

## 10. Diagnóstico rápido

| Síntoma | Acción |
|---|---|
| `hold_active` o código de autorización | Añadir `--authorized` sólo con autorización explícita |
| `lab_busy` | Esperar a que termine la única operación en curso; no forzar |
| `destination_exists` | Elegir un destino nuevo; no borrar el anterior |
| `ciphertext_checksum_mismatch` | Verificar la copia; no tocar la evidencia original |
| Firma o clave desconocida | Revisar confianza copiada; no extraer claves del origen |
| `recovery_interrupted` | Ejecutar `inspect`, conservar evidencia y crear solicitud nueva |
| `timeout` | Revisar staging y reporte; no aumentar límites sin autorización |
| `artifact_not_recoverable` | Confirmar que es LOCAL_LAB, cifrado y verificado |

## 11. Cierre

- Detener cualquier operación iniciada; no dejar procesos en segundo plano.
- Mantener `.lab/phase21/RESOURCE-HOLD` salvo decisión expresa del usuario.
- Conservar `.lab/phase83`, `.lab/phase91` y `.lab/phase91-negative` como
  evidencia.
- No hacer commit ni push sin autorización separada.
- Documentar comandos, IDs, hashes, duración y resultado en el informe de fase.

La recuperación física demuestra archivos restaurados y verificados. No
demuestra recuperación de la aplicación, de MariaDB ni de un servicio en
producción.
