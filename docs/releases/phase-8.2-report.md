# Informe de Fase 8.2 — Transferencia segura en laboratorio local

- Fecha: 2026-12-10
- Repositorio: `/ruta/al/proyecto/backup-sentinel`
- Rama: `main`
- Estado: **PASS técnico local; Fase 8.3 no iniciada**
- Restricción: `RESOURCE-HOLD` en `.lab/phase21/RESOURCE-HOLD`
- Commit: **segundo commit local autorizado; hash se entrega por separado**

## 1. Resumen ejecutivo

La Fase 8.2 quedó implementada y demostrada en `.lab/phase82` con un respaldo
files-only pequeño. El recorrido cifró el contenido con age, firmó el manifiesto
con Ed25519, publicó un bundle exacto de cinco archivos por FTPS loopback,
descargó y verificó el ciphertext, descifró y comparó cinco archivos y cinco
directorios, y publicó un repositorio final cifrado de siete archivos con
catálogo y auditoría.

La demostración formal terminó `COMPLETED`, con TLS 1.3, firma verificada antes
de confiar en metadatos, artefacto de 10 440 bytes y SHA-256
`b19824acc92fb264550438c96bf630dc123714582a35ccbbb583082131f45acc`. La
reejecución con la misma clave fue idempotente y no duplicó el artefacto.

El artefacto es `LOCAL_LAB`, no recuperable por el servicio administrativo y no
satisface RPO. La integración empresarial y producción siguen **NO-GO**.

## 2. Alcance entregado

- Workspace aislado `.lab/phase82` con límites y hold.
- Claves separadas de firma, descifrado y recibo; ancla pública de confianza.
- CA y certificado TLS local con FTPS obligatorio en loopback.
- Paquete interior files-only de Fase 8.1, TAR y cifrado age X25519.
- Manifiesto seguro exterior firmado con Ed25519.
- Bundle FTPS de cinco archivos sin modificar el contrato de `sentinel_pull`.
- Preflight que verifica la firma del manifiesto antes de la descarga.
- Descarga idempotente con worker, verificación de descriptor, hashes y firmas.
- Descifrado a un directorio de verificación y comparación física contra origen.
- Publicación atómica del repositorio cifrado final de siete archivos.
- Cuarentena local/remota con evidencia y sin registro como artefacto válido.
- Catálogo SQLite con `LOCAL_LAB`, `ENCRYPTED`, `VERIFIED`.
- Exclusión de recuperabilidad, almacenamiento y RPO.
- Auditoría de solicitud, cifrado, transferencia, firma, descifrado, publicación
  y re-verificación.
- CLI `prepare`, `run`, `status` y `verify`.
- Ocho pruebas focalizadas y documentación de arquitectura, operación y pruebas.

No se modificó la UI para una pantalla nueva de 8.2. Los cambios frontend
existentes pertenecen a la integración 8.1 y permanecen sin rediseño.

## 3. Evidencia principal

| Elemento | Valor |
|---|---|
| Workspace | `.lab/phase82` |
| Clave de ejecución | `phase82-demo-001` |
| Backup/artifact ID | `31e1052f-381f-45a1-b0d4-f51337404405` |
| Job ID | `32920b76-1228-4ba6-b977-56b6bc94c227` |
| Queue item | `712e2b05-7e79-4bf8-ae1c-d40938c9bf58` |
| Estado | `COMPLETED`; re-verificación `VERIFIED` |
| TLS | `TLSv1.3` |
| Ciphertext | 10 440 bytes |
| SHA-256 ciphertext | `b19824acc92fb264550438c96bf630dc123714582a35ccbbb583082131f45acc` |
| SHA-256 manifiesto | `f55cbff34345083ab30705d4685568376486470650c925a53ecaef254767d50e` |
| Archivo interior | 614 bytes |
| Comparación | 5 archivos, 5 directorios, 443 bytes, `PASSED` |
| Repositorio final | 7 archivos, `0600` |
| Cuarentena formal | 0 |
| RPO | `UNKNOWN`; artefacto no recuperable |

Evidencia detallada: [resultado de pruebas 8.2](../testing/phase-8.2-test-report.md).

## 4. Validación

| Área | Resultado |
|---|---|
| Pruebas focalizadas 8.2 | 8 passed |
| Backend | 133 passed, 1 warning conocido |
| Frontend | 59 passed |
| Ruff | PASS focalizado |
| TypeScript | PASS |
| ESLint | PASS |
| Build | PASS, 2179 módulos |
| FTPS real | PASS local, TLS 1.3 |
| Idempotencia | PASS |
| Firma y manipulación | PASS |
| Cuarentena | PASS local y automática en preflight |
| Catálogo y RPO | PASS exclusión `LOCAL_LAB` |

No se ejecutaron Docker, MariaDB, NEUBOX, cloud, benchmarks, pruebas de
navegador, suite global histórica de Fase 2 ni recuperación real.

## 5. Veredictos independientes

| Ámbito | Veredicto | Motivo |
|---|---|---|
| Cifrado age | **GO LOCAL_LAB** | Ciphertext real, hash verificado y descifrado solo con identidad separada |
| Firma Ed25519 | **GO LOCAL_LAB** | Firma verificada, manipulación rechazada y cuarentena |
| Integridad del bundle | **GO LOCAL_LAB** | Comparación de 5 archivos, 5 directorios y 443 bytes |
| FTPS | **GO LOCAL_LAB** | Servidor efímero loopback, TLS 1.3 y transferencia real |
| Almacenamiento cifrado | **GO LOCAL_LAB** | Repositorio de 7 archivos sin TAR plano |
| Catálogo y auditoría | **GO LOCAL_LAB** | Artefacto verificado y 11 eventos sin secretos |
| Recuperación / RPO | **CORRECTO COMO EXCLUSIÓN** | El artefacto no cuenta como recuperación ni satisface RPO |
| Smoke visual 7.3.3 | **PARCIAL** | Evidencia funcional aportada; persistencia tras recarga no confirmada |
| Preparación de Fase 8.3 | **LISTA PARA PLANIFICACIÓN** | Hay base cifrada y trazable; 8.3 no se inicia |
| Integración empresarial | **NO-GO** | Faltan identidad, KMS/HSM, base real, red empresarial y recuperación |
| Producción | **NO-GO** | Sin inmutabilidad, observabilidad, recuperación real ni operación validada |

## 6. Bloqueadores y pendientes

1. Push y publicación: **no autorizados**; el segundo commit es exclusivamente
   local.
2. Confirmación humana de persistencia visual de 7.3.3 tras recarga.
3. Planificación separada de Fase 8.3; no iniciarla por inercia.
4. Cualquier integración real requiere identidad, claves, red, base de datos,
   catálogo, recuperación y pruebas empresariales independientes.

## 7. Inventario de cambios

### 7.1 Nuevos de Fase 8.2

- `backend/app/lab/secure.py`
- `backend/app/lab/secure_cli.py`
- `backend/app/lab/secure_workspace.py`
- `backend/tests/test_phase82_secure_transfer.py`
- `docs/architecture/secure-transfer-integration.md`
- `docs/operations/local-secure-transfer-lab.md`
- `docs/testing/phase-8.2-test-report.md`
- `docs/releases/phase-8.2-report.md`
- `docs/testing/phase-7.3.3-manual-evidence.md`

### 7.2 Modificados para Fase 8.2

- `backend/app/core/state_machine.py`
- `backend/app/services/restorations.py`
- `backend/app/services/rpo.py`
- `backend/app/services/storage_engine.py`

### 7.3 Cambios de Fase 8.1 aún no comprometidos

- `backend/app/models/enums.py`
- `backend/app/services/queue.py`
- `backend/app/services/simulation.py`
- `backend/app/lab/archive.py`
- `backend/app/lab/cli.py`
- `backend/app/lab/workspace.py`
- `backend/app/lab/worker.py`
- `backend/tests/test_phase81_local_lab.py`
- `frontend/src/features/jobs/JobDetailPage.tsx`
- `frontend/src/features/jobs/JobsPage.tsx`
- `frontend/src/features/restorations/RestorationDetailPage.tsx`
- `frontend/src/lib/status.ts`
- `frontend/src/types/api.ts`
- `docs/architecture/core-backup-integration.md`
- `docs/operations/local-laboratory-backup.md`
- `docs/testing/phase-8.1-test-report.md`
- `docs/releases/phase-8.1-report.md`

### 7.4 Exclusiones

No deben entrar al commit `.lab/**`, claves, SQLite, logs, reportes, fixtures,
`frontend/node_modules/**`, `frontend/dist/**`, cachés, `typescript` ni
`frontend/tsconfig.tsbuildinfo`. El hold `.lab/phase21/RESOURCE-HOLD` debe
permanecer intacto.

## 8. Limitaciones

- El laboratorio conserva material plano temporal en staging y verificaciones.
- No se declara borrado seguro, inmutabilidad ni aislamiento frente a un
  administrador del host.
- El formato no es compatible con el paquete files+database del receptor
  empresarial.
- La transferencia usa un servidor efímero local, no una red o servicio real.
- La evidencia 7.3.3 es parcial y no cierra el smoke manual.

## 9. Próximos pasos

1. Mantener el segundo commit exclusivamente local; no hacer push.
2. Confirmar la persistencia de 7.3.3 en una recarga real.
3. Planificar Fase 8.3 de forma separada, sin reutilizar esta evidencia como
   aprobación empresarial.
4. Mantener `RESOURCE-HOLD` hasta decisión explícita del usuario.
