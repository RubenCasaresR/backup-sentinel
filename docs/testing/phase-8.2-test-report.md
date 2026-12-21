# Resultado de pruebas — Fase 8.2

- Fecha: 2026-12-10
- Ámbito: transferencia files-only cifrada, firmada y FTPS en `.lab/phase82`
- Estado: **PASS técnico local; integración empresarial y producción NO-GO**
- Restricción: `RESOURCE-HOLD` activo; sin Docker, MariaDB, NEUBOX, benchmarks ni
  servicios persistentes.

## 1. Resumen

| Validación | Resultado |
|---|---|
| Pruebas focalizadas 8.2 | **8 passed** |
| Suite backend | **133 passed**, 1 warning |
| Pruebas frontend | **59 passed** |
| Ruff focalizado | PASS |
| TypeScript typecheck | PASS |
| ESLint | PASS |
| Build frontend | PASS, 2179 módulos |
| Demostración FTPS formal | **COMPLETED / VERIFIED** |
| Reejecución idempotente | PASS, mismo artifact ID |
| Re-verificación física | 5 archivos y 5 directorios, PASSED |
| Cuarentena en ejecución formal | 0 entradas |
| Artefacto recuperable / RPO | No recuperable; RPO `UNKNOWN` |

La suite global histórica de Fase 2 y los casos Docker no se repitieron. Esta
validación ligera no demuestra producción ni recuperación empresarial.

## 2. Comandos ejecutados

```bash
.lab/venv/bin/python -m pytest backend/tests/test_phase82_secure_transfer.py -q
.lab/venv/bin/python -m pytest backend/tests -q -ra
.lab/venv/bin/ruff check backend/app/lab/secure.py backend/app/lab/secure_cli.py \
  backend/app/lab/secure_workspace.py backend/app/core/state_machine.py \
  backend/app/services/rpo.py backend/app/services/restorations.py \
  backend/app/services/storage_engine.py backend/tests/test_phase82_secure_transfer.py
.lab/venv/bin/python -m py_compile backend/app/lab/secure.py \
  backend/app/lab/secure_cli.py backend/app/lab/secure_workspace.py

source ~/.nvm/nvm.sh
cd frontend
npm test
npm run lint
npm run typecheck
npm run build
```

La advertencia de backend es la deprecación conocida de
`fastapi.testclient`/`httpx`, ya registrada en fases anteriores.

## 3. Pruebas focalizadas

Archivo: `backend/tests/test_phase82_secure_transfer.py`.

| Prueba | Cobertura | Resultado |
|---|---|---|
| `test_full_encrypted_signed_ftps_transfer` | Flujo completo, TLS, 7 archivos finales, permisos, ausencia de TAR plano en repositorio | PASS |
| `test_catalog_and_rpo_exclude_local_lab` | Catálogo `LOCAL_LAB/ENCRYPTED/VERIFIED`, no recuperable, RPO `UNKNOWN`, restauración bloqueada | PASS |
| `test_idempotent_and_reverification` | Misma clave = mismo backup, sin nueva transferencia; re-verificación física | PASS |
| `test_signature_tamper_is_quarantined_without_registration` | Firma manipulada, cuarentena, no registro, conteo de catálogo sin cambios | PASS |
| `test_ciphertext_tamper_and_wrong_identity_are_rejected` | Hash de ciphertext manipulado y clave age incorrecta | PASS |
| `test_automatic_remote_quarantine_on_preflight_failure` | Fallo forzado de preflight, cuarentena remota automática, cero artefactos | PASS |
| `test_hold_requires_explicit_authorization` | Hold bloquea sin `--authorized` y no crea SQLite | PASS |
| `test_audit_has_no_private_key_material` | Eventos de auditoría y ausencia de material privado/contraseñas | PASS |

Resultado: **8 passed** en 8,02 s, con el warning conocido.

## 4. Suite backend

```text
133 passed, 1 warning in 238.33s (0:03:58)
```

Incluye las pruebas de Fase 8.1, 8.2 y las regresiones de restauraciones,
almacenamiento, RPO, automatización y seguridad. No se ejecutaron pruebas
Docker, de rendimiento ni la suite global histórica de Fase 2.

### 4.1 Relación con las 195 pruebas Python anteriores

La cifra **195 passed + 8 skipped** corresponde a una ejecución histórica de
`pytest -q` desde la raíz. Esa recolección tenía 203 pruebas: 120 de
`backend/tests` y 83 de los módulos heredados de `tests/`, de las cuales 75
pasaron y 8 quedaron omitidas.

La cifra actual **133** corresponde solo a `backend/tests`: 120 pruebas base más
5 de Fase 8.1 y 8 de Fase 8.2. No incluye las 83 pruebas heredadas de `tests/`;
por eso no es comparable directamente con 195 y la diferencia no es una
regresión. Si se recolectaran ambas raíces ahora habría 216 pruebas, pero la
suite de raíz no se repitió en esta ventana por la restricción de recursos.

Las ocho omisiones históricas se conservan y siguen sin convertirse en PASS:

```text
tests/test_phase2.py::test_10_recovery_private_keys_not_on_agent
tests/test_phase2.py::test_35_remote_encrypted_sql_restore
tests/test_phase2.py::test_36_remote_restore_without_source
tests/test_phase2.py::test_37_progressive_performance
tests/test_phase2.py::test_38_full_pipeline
tests/test_phase21.py::test_25_mariadb_restore_local_ciphertext
tests/test_phase21.py::test_26_restore_without_hosting
tests/test_phase21.py::test_30_full_capture_ftps_restore
```

Dependen de Docker, MariaDB, FTPS, montajes, claves de laboratorio o benchmarks
completos. Su omisión mantiene bloqueada la recuperación SQL remota y la
integración empresarial.

## 5. Frontend

| Comprobación | Resultado |
|---|---|
| `npm test` | 9 archivos, **59 passed** |
| `npm run lint` | PASS |
| `npm run typecheck` | PASS |
| `npm run build` | PASS; `index-CPuwulb7.js` 433,30 kB, `DashboardCharts-Bv_iRfRK.js` 439,50 kB |

No se rediseñó la interfaz. Esta fase no añadió una pantalla específica de
transferencia segura; el artefacto se inspecciona mediante CLI, SQLite y los
documentos de evidencia.

## 6. Demostración física formal

Workspace: `.lab/phase82`. Clave: `phase82-demo-001`.

### 6.1 Preparación

| Campo | Valor |
|---|---|
| Sistema | `a2ee6f74-7983-45d8-912c-f24545ecd22e` |
| Storage location | `b500c1b5-c72c-4ea0-b73e-7c76d1005859` |
| Fixtures | 5 archivos, 443 bytes |
| Clave pública de firma SHA-256 | `3a9be86c10bfc35093f0514b92de779c9495fe77b6b31e7aa3d67fa47532bd7f` |

### 6.2 Ejecución

| Campo | Valor |
|---|---|
| Estado | `COMPLETED` |
| Backup/artifact | `31e1052f-381f-45a1-b0d4-f51337404405` |
| Job | `32920b76-1228-4ba6-b977-56b6bc94c227` |
| Queue item | `712e2b05-7e79-4bf8-ae1c-d40938c9bf58` |
| Ciphertext | `payload.age`, 10 440 bytes |
| SHA-256 ciphertext | `b19824acc92fb264550438c96bf630dc123714582a35ccbbb583082131f45acc` |
| Manifiesto seguro | 1 403 bytes; SHA-256 `f55cbff34345083ab30705d4685568376486470650c925a53ecaef254767d50e` |
| TLS | `TLSv1.3` |
| Firma | `VERIFIED` antes de confiar en metadatos |
| Archivo interior | 614 bytes; SHA-256 `148f264c19fb3fabd235edd0f8d5e1df92a840fa441b85ed17d95d486ad1215e` |
| Chequeos interiores | SHA-256 `f502a132d98643d0ecc4396633e209193330f851a1a9086e6ae014fd4136fd72` |
| Comparación física | 5 archivos, 5 directorios, 443 bytes, `PASSED` |
| Cuarentena | 0 |

### 6.3 Repositorio final

```text
repository/31e1052f-381f-45a1-b0d4-f51337404405/
  payload.age             10 440  0600
  transfer.json              375  0600
  transfer.sig                64  0600
  publication.json           348  0600
  publication.sig             64  0600
  secure-manifest.json     1 403  0600
  secure-manifest.sig         64  0600
```

No hay `*.tar.gz` dentro de `repository/`. El staging y las verificaciones
conservan material plano temporal bajo `.lab/phase82`; no forman parte del
repositorio cifrado.

### 6.4 Idempotencia y re-verificación

La segunda ejecución con la misma clave devolvió:

- `status=COMPLETED`;
- `idempotent=true`;
- mismo `backup_id`;
- `transfer=null`;
- `restore_test=PREVIOUSLY_VERIFIED`.

Una verificación posterior con el código final devolvió `status=VERIFIED`,
firma `VERIFIED`, 5 archivos comparados y `restore_test=PASSED`.

### 6.5 Catálogo y RPO

| Campo | Valor |
|---|---|
| `execution_mode` | `LOCAL_LAB` |
| `encryption_status` | `ENCRYPTED` |
| `authenticity_status` | `VERIFIED` |
| `verification_status` | `VERIFIED` |
| `catalog_status` | `VERIFIED` |
| `recovery_status` | `NOT_REQUESTED` |
| `storage_reference` | `31e1052f-381f-45a1-b0d4-f51337404405/payload.age` |
| `artifact_is_recoverable` | `False` |
| `_is_recoverable` | `False` |
| Job | `COMPLETED`, `LOCAL_LAB` |
| RPO | `UNKNOWN`: no existe artefacto recuperable |

La restauración de este artefacto queda bloqueada por el servicio, no se ofrece
como recuperación empresarial y no altera el RPO.

### 6.6 Auditoría

Se registraron 10 eventos en la primera demostración y re-verificación, sin
claves privadas ni contraseñas. El estado final del laboratorio contiene 11
eventos porque se ejecutó una re-verificación adicional con el código final:

```text
lab.secure.requested
lab.secure.started
lab.secure.encrypted
lab.secure.transfer.started
lab.secure.download.verified
lab.secure.signature.verified
lab.secure.decrypted
lab.secure.artifact.published
lab.secure.completed
lab.secure.reverified
```

## 7. Fallos detectados y corregidos

| Hallazgo | Corrección |
|---|---|
| La simulación local rechazaba el flujo de estados seguro | Se añadió la transición local necesaria en `state_machine.py` y `simulation.py` |
| Límite de metadatos insuficiente para el manifiesto | Se ajustó el límite acotado del manifiesto |
| Extracción de verificación con destino incorrecto | El destino ahora queda bajo el workspace y es relativo en la salida |
| El repositorio final de siete archivos no era aceptado | La verificación admite 5 archivos de bundle o 7 con manifiesto seguro |
| Error de clave `manifest_sha256` en el resumen | Se corrigió el acceso al campo |
| Publicación histórica demasiado estricta | Se amplió la antigüedad de verificación de publicación |
| Fallo de preflight no conservaba evidencia | Se añadió cuarentena remota automática y se preservan detalles del error |

## 8. Evidencia y rutas

- `.lab/phase82/reports/31e1052f-381f-45a1-b0d4-f51337404405.json`;
- `.lab/phase82/state/admin.sqlite3`;
- `.lab/phase82/logs/ftps-server.log`;
- `.lab/phase82/repository/31e1052f-381f-45a1-b0d4-f51337404405/`;
- `.lab/phase82/verification/31e1052f-381f-45a1-b0d4-f51337404405-secure/`;
- `.lab/phase82/verification/31e1052f-381f-45a1-b0d4-f51337404405-verify-16e7ec60/`.

## 9. Limitaciones

- No se ejecutó navegador real ni smoke visual adicional para 8.2.
- No se probaron Docker, MariaDB, NEUBOX, cloud ni una base de datos real.
- No se probó apagón, corrupción física, borrado seguro ni recuperación
  multi-región.
- El material plano temporal permanece en staging/verification del laboratorio.
- La suite global histórica de Fase 2 no se repitió.
- La persistencia visual del smoke 7.3.3 tras recarga sigue sin confirmación.

## 10. Veredicto

**PASS técnico de Fase 8.2 en laboratorio local.** Cifrado, firma, integridad,
FTPS, descarga, cuarentena, catálogo, auditoría y exclusión de RPO fueron
demostrados con evidencia física pequeña. **Integración empresarial: NO-GO.**
**Producción: NO-GO.**
