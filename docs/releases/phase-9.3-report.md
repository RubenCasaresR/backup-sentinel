# Fase 9.3 — Integral Disaster Recovery

- Fecha: 2026-12-11
- Base Git: `721c121` (`feat: integrate backup orchestration and file disaster recovery`)
- Estado: **recuperación integral PASS LOCAL_LAB** para archivos + MariaDB;
  producción, NEUBOX e integración empresarial **NO-GO**
- Restricción: `RESOURCE-HOLD` activo; sin staging, commit ni push

## 1. Resumen ejecutivo

La Fase 9.3 crea un **Recovery Set** firmado con exactamente dos artefactos: el
paquete físico de archivos de la Fase 9.1 y el paquete lógico MariaDB de la Fase
9.2. El set se verifica contra un pin de confianza, se copia a un directorio
aislado y se recupera sin contactar el origen ni necesitar su clave privada de
firma.

La ejecución oficial del 2026-12-11 completó:

- captura de 5 archivos ficticios: 1.077 bytes en 0,133 s;
- captura de `ventas_demo`: 6 tablas, 23 filas en 0,839 s;
- set `2b973511-29eb-40b0-8a4e-b7287f80d0af` y copia aislada `VERIFIED`;
- recuperación de archivos: 5 archivos, 1.077 bytes, 0,223 s;
- recuperación MariaDB: 6 tablas, 23 filas, 0,647 s;
- consistencia archivos/BD: 4/4 PASS;
- RTO integral: 3,241 s; RPO observado: 0,0 s sin escrituras.

No se declara consistencia transaccional entre filesystem y MariaDB, ni
recuperación empresarial, ni producción. La copia aislada está en el mismo
dispositivo y no demuestra independencia física.

## 2. Entregables

### Backend

- `backend/app/lab/phase93.py`: CLI y orquestación integral.
- `backend/app/lab/phase93_workspace.py`: workspaces y límites 9.3.
- `backend/app/lab/recovery_set.py`: manifiesto canónico, firma, verificación y
  copia del Recovery Set.
- `backend/app/lab/secure.py`: registro del tipo de base de datos y publicación.
- `backend/app/lab/database_*.py`: motor MariaDB de la Fase 9.2 reutilizado.
- `backend/app/models/entities.py` y `models/__init__.py`: metadatos de base.
- `backend/app/services/scheduler.py` y `dispatcher.py`: mapeo de trabajos de
  base de datos local.

### Pruebas, fixtures y documentos

- `backend/tests/test_phase93_integral_recovery.py`: 7 pruebas focalizadas.
- `backend/app/lab/fixtures/phase93_files/`: 5 archivos ficticios.
- `backend/app/lab/fixtures/phase92_ventas_demo.sql` y `.expected.json`:
  fixture y expectativas MariaDB.
- `docs/architecture/integral-disaster-recovery.md`.
- `docs/operations/disaster-recovery-runbook.md`.
- `docs/testing/phase-9.3-test-report.md`.
- `docs/releases/phase-9.3-report.md`.

### Evidencia física

- `.lab/phase93/logs/phase93-preflight.txt`.
- `.lab/phase93/reports/integral-2b973511-29eb-40b0-8a4e-b7287f80d0af.json`.
- `.lab/phase93/reports/set-2b973511-29eb-40b0-8a4e-b7287f80d0af.json`.
- `.lab/phase93/recovery-sets/2b973511-29eb-40b0-8a4e-b7287f80d0af/`.
- `.lab/phase93/isolated-copy/2b973511-29eb-40b0-8a4e-b7287f80d0af/`.

## 3. Decisiones de diseño

1. **Un set, dos roles exactos.** El formato
   `backup-sentinel-recovery-set/1` exige exactamente `files` y `database`; no
   admite miembros adicionales ni roles duplicados.
2. **Manifiesto canónico y firmado.** El set se firma con Ed25519 y la
   recuperación verifica la firma, el pin de confianza y los hashes de los
   miembros antes de descifrar.
3. **Custodia separada.** La identidad age de recuperación vive en
   `.lab/phase93/key-custody/recovery/identity.agekey`. El workspace de
   recuperación no copia la clave privada de firma del origen.
4. **Copia aislada preferida.** La recuperación busca primero
   `isolated-copy/<set_id>`; si no existe, usa `recovery-sets/<set_id>`. La copia
   está en el mismo dispositivo y se documenta como tal.
5. **Instancia destino independiente.** La base se recupera en un datadir
   separado, con socket Unix privado y `--skip-networking`. Una sola instancia
   activa a la vez; el origen se detiene antes de recuperar.
6. **Opciones de destino reescritas.** `_copy_database_credentials` no copia el
   CNF tal cual: reconstruye las opciones y sustituye el socket por el de la
   instancia de recuperación. La prueba exige que no quede ninguna ruta
   `capture/database`.
7. **Host de cliente `localhost`.** Con `protocol=socket` y
   `--skip-networking`, un CNF con `host=127.0.0.1` intenta TCP y falla. La
   configuración 9.3 usa `localhost`; esto se detectó y corrigió durante la
   ejecución física.
8. **Consistencia honesta.** La comprobación es lógica y de captura detenida;
   `cross_engine_transaction` es siempre `false`.
9. **Fallo visible.** La recuperación no reutiliza una solicitud completada ni
   declara éxito con datos parciales. Las pruebas negativas cubren pin, tamper y
   miembro ausente.

## 4. Validación

| Validación | Resultado |
|---|---|
| Pruebas 9.3 | **7 passed** en 27,48 s |
| Pruebas 9.1+9.2+9.3 | **62 passed** en 70,06 s |
| Ruff / `py_compile` | PASS |
| Preparación 9.3 | `PREPARED`, 0 instancias MariaDB |
| Captura de archivos | `COMPLETED/VERIFIED` |
| Captura MariaDB | `COMPLETED/VERIFIED` |
| Set | `VERIFIED`, 2 miembros, pin correcto |
| Copia aislada | `VERIFIED`, mismos hashes |
| Recuperación integral | `PASS_LOCAL_LAB` |
| Consistencia | 4/4 PASS |
| RTO / RPO observados | 3,241 s / 0,0 s sin escrituras |
| Suite completa 199 | NOT RUN post-fix |
| Docker/PostgreSQL/NEUBOX/REAL | BLOCKED |

La advertencia de pytest es la deprecación conocida de
`fastapi.testclient`/`httpx`. No se repitió la suite completa de 199 pruebas; la
evidencia de no regresión es la ejecución focalizada 9.1+9.2+9.3.

## 5. Ejecución física oficial

### 5.1 Artefactos y set

| Elemento | Identificador / hash |
|---|---|
| Set ID | `2b973511-29eb-40b0-8a4e-b7287f80d0af` |
| System ID | `93000000-0000-4000-8000-000000000001` |
| Capture label | `phase93-integral-001` |
| Pin de confianza | `be6688cc16808f1c3693c333abec4d2be5ef5d95bd0d70213c0fcae9d2573450` |
| Manifiesto del set | `76b67c725460075c70762ac949a990bda74ed5a39cf673f5832d9063dd058947` |
| Firma del set | `523071d63ac5fe8359b586d5912fd10fba52ac7f69cd6d8b2b57a5d892f914a7` |
| Artefacto archivos | `96760f58-aef5-46bc-b34f-66de0016df6a` |
| SHA-256 archivos | `83f9ff9bb35350f017c2988010cca54697a34e38eedc8bd6ac95e894c6689823` |
| Artefacto MariaDB | `ddac8b4c-fa42-45a5-8baa-7e617ca9cbbe` |
| SHA-256 MariaDB | `fe32d01508dec3df86ba820c3f7578731ead811577768e60a075307141e929d0` |
| Endpoint origen | `785b1d3bde6844e77f5732493c613fe9f61ccd56f67f6dc0e89d44fa99ed4b04` |
| Endpoint recuperación | `2b288422e3f609bf4bd1607916ebd00d61dd9893ca5fb9bd7829c14ece57d0f6` |

Ambos artefactos pesan 10.440 bytes. El set contiene exactamente los manifiestos
`database` `417a12129749cc744ce5b61b35085e0f53c8eaa41dc6266e57f3d789a8b949be`
y `files` `a26d0e795f740c87fbd36d028fc8cd2627bc92fedae77efdc05965eeec589071`.

### 5.2 Captura

- Archivos: 5 archivos, 5 directorios, 1.077 bytes, 0,133 s,
  `COMPLETED/VERIFIED`.
- MariaDB: 6 tablas, 23 filas, inventario
  `e68500d79443d660895e22bf13dab12e17b5bea26dc0ef3ee053989a5bdb68b0`,
  0,839 s, `COMPLETED/VERIFIED`.
- Objetos MariaDB: 1 vista, 1 trigger, 1 procedimiento, 1 función, 1 evento y
  4 FKs.
- La captura de archivos empezó a las `15:31:42.784 UTC`; la captura de base
  terminó a las `15:47:44.230 UTC`. La ventana de 961,446 s incluye preparación
  manual intermedia y no es una ventana atómica.

### 5.3 Recuperación

| Elemento | Identificador |
|---|---|
| Recuperación de archivos | `16724b63-101b-4e9f-a9e2-ae9f50812cba` |
| Recuperación MariaDB | `57502f4e-4eab-4cd8-8e10-c96d5766c840` |
| Reporte integral | `.lab/phase93/reports/integral-2b973511-29eb-40b0-8a4e-b7287f80d0af.json` |

- Archivos: `COMPLETED/VERIFIED`, 5/5, 1.077 bytes, permisos seguros, 0,223 s.
- Base: `COMPLETED/VERIFIED`, 6 tablas, 23 filas, inventario idéntico, 6/6
  consultas funcionales, 0,647 s.
- Consistencia:
  - `application_system_identity`: PASS;
  - `files_products_match_database`: PASS;
  - `order_document_matches_database`: `66.00` = `66.00`;
  - `inventory_files_match_database`: `4|23` = `4|23`.
- RTO: 3,241 s para archivos + base + consistencia. No incluye inicialización,
  arranque previo del destino ni recuperación del sistema operativo.
- RPO: 0,0 s con base `QUIESCED_LOGICAL_CAPTURE_WITHOUT_WRITES`; no es una
  medición de producción.

### 5.4 Independencia y claves

- El origen se detuvo antes de recuperar; su socket desapareció y no se contactó
  la base de origen.
- La recuperación usó la copia aislada, no la captura de origen.
- Los CNF de recuperación apuntan sólo a
  `recovery/database/database-recovery/mariadb.sock` y no contienen rutas
  `capture/database`.
- El workspace de recuperación contiene `keys/receiver/identity.agekey` y
  `keys/trust/trusted-signing-public.pem`; no contiene
  `keys/origin/signing-private.pem`.
- La clave privada de firma del origen existe en captura, pero no fue necesaria
  ni copiada para recuperar.
- La recuperación de la identidad age desde una custodia externa no se probó.

### 5.5 Copia secundaria

- Set original y copia aislada: `VERIFIED`.
- Mismos SHA-256 de manifiesto, firma y miembros.
- La copia está en `isolated-copy/`, dentro del mismo dispositivo.
- Veredicto: copia aislada verificada; **independencia física NO demostrada**.

## 6. Veredictos

| Veredicto | Resultado |
|---|---|
| Recuperación integral | **PASS LOCAL_LAB**: archivos físicos + restauración lógica MariaDB + consistencia |
| Consistencia | **PASS lógico y detenido**; no transaccional entre motores |
| Independencia del origen | **PASS** para origen detenido, no contactado y sin clave privada de firma |
| Recuperación de claves | **PASS** de uso de la identidad de recuperación; no se probó custodia externa |
| Almacenamiento secundario | **PASS** de copia verificada; independencia física **NO** |
| NEUBOX | **NOT_EVALUATED / BLOCKED** |
| Producción | **NO-GO** |

## 7. Recursos y estado final

- Preflight: 7.613 MiB RAM, 6.136 MiB disponibles, 942 GiB libres, 12 CPUs,
  load 0,16.
- Durante la recuperación: MariaDB RSS ~104 MiB, 6.054 MiB disponibles.
- Al cierre: 6.138 MiB disponibles, 942 GiB libres, load 0,47.
- `.lab/phase93`: 240.008.980 bytes; datadirs de origen y recuperación de 114 MiB
  cada uno.
- Sin procesos `mariadbd`, sin sockets 9.3, sin listeners en 3318/3319.
- `RESOURCE-HOLD` presente.
- Sin `sudo`, `apt install`, `dpkg -i`, systemd, Docker, XAMPP, PostgreSQL,
  NEUBOX ni `REAL`.

## 8. Limitaciones

- Recuperación de archivos física y restauración MariaDB **lógica**; no hay
  snapshot físico del datadir ni transacción distribuida.
- Fixture de laboratorio; no base real, aplicación empresarial ni datos
  personales.
- Sin PITR, binlogs, réplica, conmutación por error, gran volumen, concurrencia
  ni pruebas de caída.
- Copia en el mismo dispositivo; no protección ante pérdida física.
- Sin KMS/HSM, custodia externa ni restauración de la identidad age desde una
  copia independiente.
- Sin integración automática integral en scheduler, API pública o interfaz.
- Sin NEUBOX, `REAL` ni Docker.
- No se repitió la suite completa de 199 pruebas después de los cambios físicos.

## 9. Bloqueadores para Fase 10.1

1. Almacenamiento físicamente independiente y copia fuera del dispositivo.
2. Recuperación de claves desde custodia externa y procedimiento de custodia
   offline verificable.
3. Consistencia transaccional o snapshot coordinado entre filesystem y BD si el
   alcance de producción lo exige.
4. Automatización integral en scheduler y recuperación operada por API/UI.
5. Pruebas con base real, volumen, concurrencia, caída y ventanas de
   mantenimiento.
6. Política de RPO/RTO de producción y medición representativa.
7. Integración empresarial, NEUBOX, `REAL`, seguridad de credenciales y
   aprobaciones de operación.
8. Repetición controlada de la suite completa y revisión de regresión posterior
   a los cambios físicos.

## 10. Git y evidencia

- `HEAD`: `721c121912eb1e680d7effb034bcb79d54d9932c`.
- No se ejecutó `git add`, `git commit` ni `git push`.
- Cambios 9.2/9.3 permanecen en el árbol de trabajo.
- Evidencia bajo `.lab/phase93/` preservada.
- No se modificó `LOCAL DEMO`, no se habilitó `REAL` y no se dejó MariaDB en
  ejecución.
- Los CNF siguen en `0600`; las contraseñas no se publicaron.
- Inventario seguro para una futura revisión: código, tests, fixtures y docs
  9.2/9.3; excluir `.lab/`, `typescript` y `frontend/tsconfig.tsbuildinfo`.
