# Operación del laboratorio de transferencia segura — Fase 8.2

- Ámbito: `.lab/phase82`
- Estado: **operación one-shot autorizada; `RESOURCE-HOLD` activo**
- No iniciar servicios persistentes ni ejecutar cargas en paralelo.

## 1. Requisitos

- Repositorio en `/ruta/al/proyecto/backup-sentinel`.
- `.lab/phase21/RESOURCE-HOLD` presente mientras el hold siga vigente.
- `.lab/venv` con Python, SQLAlchemy, `cryptography` y `pyftpdlib`.
- Binarios `.lab/tools/usr/bin/age` y `age-keygen`.
- Permiso explícito del usuario para cada operación física pequeña.
- No usar Docker, MariaDB, PostgreSQL, NEUBOX, cloud ni credenciales reales.

El CLI no necesita Node ni el frontend. Todos los comandos se ejecutan desde la
raíz del repositorio.

## 2. Preparación

```bash
.lab/venv/bin/python -m backend.app.lab.secure_cli prepare
```

La preparación crea el workspace `.lab/phase82`, fixtures ficticios, claves
separadas, CA/certificado TLS, configuración FTPS, SQLite y registros base. Es
idempotente para el material existente y no imprime claves privadas.

Resultado formal de referencia:

| Campo | Valor |
|---|---|
| Estado | `PREPARED` |
| Sistema | `a2ee6f74-7983-45d8-912c-f24545ecd22e` |
| Almacenamiento | `b500c1b5-c72c-4ea0-b73e-7c76d1005859` |
| Fixtures | 5 archivos, 443 bytes |
| Firma pública SHA-256 | `3a9be86c10bfc35093f0514b92de779c9495fe77b6b31e7aa3d67fa47532bd7f` |

## 3. Ejecución autorizada

```bash
.lab/venv/bin/python -m backend.app.lab.secure_cli run \
  --key phase82-demo-001 --authorized
```

`--authorized` es obligatorio mientras exista el hold. La clave es el
identificador de idempotencia. Reutilizar la misma clave devuelve el artefacto
existente y marca `idempotent=true`; no se debe inventar una clave nueva para
repetir una operación ya completada.

El comando inicia un servidor FTPS en `localhost`, transfiere un único bundle
pequeño, lo descarga, verifica, descifra, compara y lo publica cifrado. El
servidor se detiene al terminar el bloque, incluso si hay error.

## 4. Estado y verificación

```bash
.lab/venv/bin/python -m backend.app.lab.secure_cli status
```

`status` es de solo lectura. No inicia FTPS, no descarga y no modifica el
catálogo. Debe mostrar el hold activo, una base SQLite existente y el último
artefacto cifrado/verificado.

```bash
.lab/venv/bin/python -m backend.app.lab.secure_cli verify \
  --backup-id 31e1052f-381f-45a1-b0d4-f51337404405
```

`verify` vuelve a comprobar firma, hash, ciphertext, descifrado y comparación
física. Genera una nueva extracción bajo `verification/`; no inicia FTPS y no
vuelve a transferir. Sin `--backup-id` verifica el último artefacto disponible.

## 5. Evidencia formal disponible

| Dato | Valor |
|---|---|
| Clave de ejecución | `phase82-demo-001` |
| Backup/artifact ID | `31e1052f-381f-45a1-b0d4-f51337404405` |
| Job ID | `32920b76-1228-4ba6-b977-56b6bc94c227` |
| Queue item ID | `712e2b05-7e79-4bf8-ae1c-d40938c9bf58` |
| Estado | `COMPLETED`; reejecución idempotente |
| TLS | `TLSv1.3` |
| Ciphertext | 10 440 bytes |
| SHA-256 ciphertext | `b19824acc92fb264550438c96bf630dc123714582a35ccbbb583082131f45acc` |
| SHA-256 manifiesto seguro | `f55cbff34345083ab30705d4685568376486470650c925a53ecaef254767d50e` |
| Archivo interior | 614 bytes; SHA-256 `148f264c19fb3fabd235edd0f8d5e1df92a840fa441b85ed17d95d486ad1215e` |
| Comparación | 5 archivos, 5 directorios, 443 bytes, `PASSED` |
| Cuarentena | 0 entradas |
| Repositorio final | 7 archivos, permisos `0600` |

Rutas de evidencia:

- `reports/31e1052f-381f-45a1-b0d4-f51337404405.json`;
- `state/admin.sqlite3`;
- `logs/ftps-server.log`;
- `repository/31e1052f-381f-45a1-b0d4-f51337404405/`;
- `verification/31e1052f-381f-45a1-b0d4-f51337404405-secure/`.

No copiar claves privadas ni material plano a documentos, tickets o repositorios
externos.

## 6. Consultas de comprobación

Catálogo:

```bash
sqlite3 .lab/phase82/state/admin.sqlite3 \
  "select execution_mode,encryption_status,authenticity_status,verification_status,storage_reference,size_bytes from backup_artifacts;"
```

Auditoría:

```bash
sqlite3 .lab/phase82/state/admin.sqlite3 \
  "select occurred_at,action,outcome from audit_events order by occurred_at;"
```

La consulta no debe mostrar material de claves, contraseñas ni destinos
empresariales. El artefacto debe seguir siendo `LOCAL_LAB` y no recuperable por
el servicio de restauraciones.

## 7. Fallos y cuarentena

Ante un fallo de transferencia, firma, hash, descifrado o comparación:

1. No borrar el workspace.
2. Revisar el código de error y `reports/`.
3. Revisar `quarantine/<backup_id>-<sufijo>/reason.json` si existe.
4. Confirmar que no se creó un artefacto válido ni se contabilizó RPO.
5. Detener cualquier servidor FTPS residual.
6. Corregir la causa antes de un nuevo intento autorizado.
7. Usar una clave de idempotencia nueva para el reintento; no reutilizar una
   clave fallida.

La cuarentena conserva evidencia; no es un mecanismo de recuperación.

## 8. Condiciones de parada

Detener la operación y no reintentar si ocurre:

- apagado inesperado, reinicio sin apagado limpio, Kernel-Power 41 o pantalla
  azul;
- ruido anómalo de ventiladores, calor excesivo u olor a recalentado;
- error de hardware o WHEA;
- crecimiento anormal de CPU, memoria, disco o duración;
- servidor FTPS que no se detiene;
- escritura fuera de `.lab/phase82`.

Conservar logs, SQLite, reportes y evidencia. No borrar `.lab/phase82`.

## 9. Limpieza y alcance

No se elimina automáticamente el material temporal. `.lab/phase82` conserva
staging, verificaciones y claves para auditoría local. La limpieza destructiva
requiere autorización explícita y no forma parte de Fase 8.2.

La operación demuestra cifrado, firma, integridad, FTPS, catálogo y exclusión de
RPO en el laboratorio. No demuestra operación empresarial, recuperación real,
inmutabilidad ni producción.
